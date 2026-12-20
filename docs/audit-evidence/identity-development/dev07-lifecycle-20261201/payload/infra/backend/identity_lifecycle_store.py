"""Isolated lifecycle capability with a SEPARATE, explicit identity writer.

No privileged DSN default; no writer fallback. Ordinary login connections retain
their earlier restrictions. Domain connections/SQL Lab never receive this writer.
"""
from dataclasses import dataclass, field
import hmac
from uuid import UUID, uuid4

from werkzeug.security import check_password_hash
from identity_http import POLICY
from identity_login_store import (AuthFailure, LoginStore, encode_password, login_name,
    opaque, password_shape, valid_hash, valid_token)
from identity_store import IdentityStore, digest

LIFECYCLE_LOCK=(485761017,3)


@dataclass(frozen=True)
class GrantScope:
    installation_id: str
    key: str

    def __post_init__(self):
        UUID(self.installation_id)
        if not self.key or len(self.key)>256:raise ValueError('invalid_scope')


@dataclass(frozen=True)
class InvitationIssued:
    id: str
    token: str=field(repr=False)


class LifecycleStore(LoginStore):
    def __init__(self, connect, generation, installation_id, *, writer_connect, invitation_scopes):
        super().__init__(connect,generation,installation_id)
        if writer_connect is None:raise ValueError('explicit_identity_writer_required')
        self.writer=IdentityStore(writer_connect,generation)
        self.scopes=dict(invitation_scopes)

    def _event(self,cur,action,actor_id=None,*,allowed=False,reason='invalid_credentials',target=None):
        if target is None:return super()._event(cur,action,actor_id,allowed=allowed,reason=reason)
        cur.execute("""INSERT INTO hc_identity.event
            (actor_id,action,installation_id,resource,decision,reason,correlation_id)
            VALUES (%s,%s,%s,%s,%s,%s,%s)""",(actor_id,action,self.installation_id,target,
                'allow' if allowed else 'deny',reason,str(uuid4())))

    def _admit_lifecycle(self,cur):
        cur.execute('SELECT pg_try_advisory_xact_lock(%s,%s) AS admitted',LIFECYCLE_LOCK)
        return None if cur.fetchone()['admitted'] else AuthFailure(429,'identity_busy')

    def _grants(self,cur,principal):
        cur.execute("""SELECT installation_id,role,resource,actions,expires_at
            FROM hc_identity.binding WHERE principal_id=%s
            AND (expires_at IS NULL OR expires_at>clock_timestamp())""",(principal,))
        return cur.fetchall()

    def _allowed(self,grants,action,resource,deadline=None):
        if action not in POLICY['permissions']:return False
        for grant in grants:
            role=POLICY['human_roles'].get(grant['role'],{})
            if (str(grant['installation_id'])==self.installation_id
                and grant['resource'] in ('*',resource)
                and action in grant['actions'] and action in role.get('permissions',[])
                and (deadline is None or grant['expires_at'] is None or grant['expires_at']>=deadline)):
                return True
        return False

    def _actor(self,cur,token,csrf=None,*,fresh=False,write=False):
        if not valid_token(token,'hcs_'):return AuthFailure(401,'authentication_required')
        locks='FOR UPDATE OF s FOR NO KEY UPDATE OF p' if write else 'FOR UPDATE OF s'
        cur.execute("""SELECT p.id,p.auth_version,s.csrf_hash,s.expires_at,s.created_at,
                s.authenticated_at>clock_timestamp()-interval '5 minutes' AS fresh
            FROM hc_identity.session s JOIN hc_identity.principal p ON p.id=s.principal_id
            WHERE s.token_hash=%s AND s.generation=%s AND s.revoked_at IS NULL
             AND s.expires_at>clock_timestamp() AND s.last_seen_at>clock_timestamp()-interval '30 minutes'
             AND p.active AND p.kind='human' AND p.auth_version=s.auth_version """+locks,
            (digest('session',token),self.generation))
        actor=cur.fetchone()
        if not actor:return AuthFailure(401,'authentication_required')
        if csrf is not None and (not valid_token(csrf,'hcc_') or not hmac.compare_digest(actor['csrf_hash'],digest('csrf',csrf))):
            return AuthFailure(403,'csrf_required')
        if fresh and not actor['fresh']:return AuthFailure(403,'fresh_auth_required')
        actor['grants']=self._grants(cur,actor['id'])
        return actor

    def _can_delegate(self,grants,role,resource,actions,deadline):
        if role not in ('admin','family','guest','support'):return False
        if (resource=='*' and role!='admin') or (role=='guest' and resource=='installation'):return False
        ceiling=POLICY['human_roles'][role]['permissions']
        return (bool(actions) and len(set(actions))==len(actions)
            and all(a in ceiling for a in actions)
            and self._allowed(grants,'identity.users.manage','installation',deadline)
            and all(self._allowed(grants,a,resource,deadline) for a in actions))

    def list_sessions(self,token):
        def listing(cur):
            actor=self._actor(cur,token)
            if isinstance(actor,AuthFailure):return actor
            cur.execute("""SELECT public_id AS id,created_at,last_seen_at,expires_at,revoked_at,
                token_hash=%s AS current FROM hc_identity.session
                WHERE principal_id=%s AND generation=%s AND auth_version=%s
                ORDER BY created_at DESC,public_id LIMIT 100""",
                (digest('session',token),actor['id'],self.generation,actor['auth_version']))
            return [dict(row,id=str(row['id'])) for row in cur.fetchall()]
        return self._transaction(listing)

    def revoke_sessions(self,token,csrf,*,session_id=None,others=False):
        def revoke(cur):
            failure=self._admit_lifecycle(cur)
            if failure:return failure
            actor=self._actor(cur,token,csrf,fresh=True,write=True)
            if isinstance(actor,AuthFailure):return actor
            if others:
                cur.execute("""UPDATE hc_identity.session SET revoked_at=clock_timestamp()
                    WHERE principal_id=%s AND generation=%s AND token_hash<>%s""",
                    (actor['id'],self.generation,digest('session',token)))
                current=False
            else:
                try:public_id=str(UUID(str(session_id)))
                except ValueError:return AuthFailure(400,'invalid_session_id')
                cur.execute("""UPDATE hc_identity.session SET revoked_at=clock_timestamp()
                    WHERE public_id=%s AND principal_id=%s AND generation=%s
                    RETURNING token_hash=%s AS current""",(public_id,actor['id'],self.generation,digest('session',token)))
                row=cur.fetchone()
                if not row:return AuthFailure(404,'session_not_found')
                current=row['current']
            self._event(cur,'identity.sessions.revoke',actor['id'],allowed=True,reason='self_session_revoked',
                        target='principal:'+str(actor['id'])+'/sessions/others' if others else 'session:'+public_id)
            return {'ok':True,'current_revoked':current}
        return self.writer._transaction(revoke)

    def change_password(self,token,csrf,current_password,new_password,source):
        if not password_shape(current_password) or not password_shape(new_password) or current_password==new_password:
            return AuthFailure(400,'invalid_password_change')
        def change(cur):
            failure=self._admit_kdf(cur,source,'password-change:'+digest('session',token))
            if failure:return failure
            failure=self._admit_lifecycle(cur)
            if failure:return failure
            actor=self._actor(cur,token,csrf,fresh=True,write=True)
            if isinstance(actor,AuthFailure):return actor
            cur.execute('SELECT password_hash FROM hc_identity.credential WHERE principal_id=%s FOR UPDATE',(actor['id'],))
            row=cur.fetchone()
            if not row or not valid_hash(row['password_hash']):return AuthFailure(503,'identity_store_unavailable')
            if not check_password_hash(row['password_hash'],current_password):
                self._event(cur,'identity.password.change',actor['id'])
                return AuthFailure(401,'invalid_credentials')
            hashed=encode_password(new_password)
            # DB trigger bumps auth_version and revokes ALL prior sessions/tokens/invites.
            cur.execute('UPDATE hc_identity.credential SET password_hash=%s WHERE principal_id=%s',(hashed,actor['id']))
            cur.execute('SELECT auth_version FROM hc_identity.principal WHERE id=%s',(actor['id'],))
            version=cur.fetchone()['auth_version']
            issued=self._new_session(cur,actor['id'],version,expires_at=actor['expires_at'],created_at=actor['created_at'])
            if isinstance(issued,AuthFailure):raise RuntimeError('locked_principal_changed')
            self._event(cur,'identity.password.change',actor['id'],allowed=True,reason='credential_rotated',target='principal:'+str(actor['id']))
            return issued
        return self.writer._transaction(change)

    def create_invitation(self,token,csrf,role,scope_selector,actions,duration_seconds):
        scope=self.scopes.get(scope_selector) if isinstance(scope_selector,str) else None
        if (scope is None or scope.installation_id!=self.installation_id
            or type(duration_seconds) is not int or not 60<=duration_seconds<=604800
            or not isinstance(actions,list) or not 1<=len(actions)<=128
            or any(not isinstance(a,str) for a in actions)
            or not isinstance(role,str) or role not in ('admin','family','guest','support')
            or (role in ('guest','support') and duration_seconds>86400)):
            return AuthFailure(403,'invitation_not_permitted')
        invitation=InvitationIssued(str(uuid4()),opaque('hci_'))
        def create(cur):
            failure=self._admit_lifecycle(cur)
            if failure:return failure
            actor=self._actor(cur,token,csrf,fresh=True,write=True)
            if isinstance(actor,AuthFailure):return actor
            cur.execute("SELECT clock_timestamp()+(%s*interval '1 second') AS deadline",(duration_seconds,))
            deadline=cur.fetchone()['deadline']
            if not self._can_delegate(actor['grants'],role,scope.key,actions,deadline):return AuthFailure(403,'invitation_not_permitted')
            if not self._budget(cur,'invite-create:'+str(actor['id']),20):return AuthFailure(429,'authentication_rate_limited')
            cur.execute("""INSERT INTO hc_identity.invitation
                (id,token_hash,generation,issuer_id,issuer_version,installation_id,role,resource,actions,membership_expires_at,expires_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,least(%s,clock_timestamp()+interval '15 minutes'))""",
                (invitation.id,digest('invitation',invitation.token),self.generation,actor['id'],actor['auth_version'],
                 self.installation_id,role,scope.key,actions,deadline,deadline))
            self._event(cur,'identity.invitation.create',actor['id'],allowed=True,reason='delegated_invitation',target='invitation:'+invitation.id)
            return invitation
        return self.writer._transaction(create)

    def list_invitations(self,token):
        def listing(cur):
            actor=self._actor(cur,token)
            if isinstance(actor,AuthFailure):return actor
            if not self._allowed(actor['grants'],'identity.users.manage','installation'):return AuthFailure(403,'permission_denied')
            cur.execute("""SELECT id,role,resource,actions,membership_expires_at,expires_at,consumed_at,revoked_at
                FROM hc_identity.invitation WHERE issuer_id=%s AND installation_id=%s AND generation=%s
                ORDER BY created_at DESC,id LIMIT 100""",(actor['id'],self.installation_id,self.generation))
            return [dict(row,id=str(row['id'])) for row in cur.fetchall()]
        return self._transaction(listing)

    def revoke_invitation(self,token,csrf,invitation_id):
        try:invitation_id=str(UUID(str(invitation_id)))
        except ValueError:return AuthFailure(400,'invalid_invitation_id')
        def revoke(cur):
            failure=self._admit_lifecycle(cur)
            if failure:return failure
            actor=self._actor(cur,token,csrf,fresh=True,write=True)
            if isinstance(actor,AuthFailure):return actor
            if not self._allowed(actor['grants'],'identity.users.manage','installation'):return AuthFailure(403,'permission_denied')
            cur.execute("""UPDATE hc_identity.invitation SET revoked_at=clock_timestamp()
                WHERE id=%s AND issuer_id=%s AND generation=%s AND installation_id=%s RETURNING id""",
                (invitation_id,actor['id'],self.generation,self.installation_id))
            if not cur.fetchone():return AuthFailure(404,'invitation_not_found')
            self._event(cur,'identity.invitation.revoke',actor['id'],allowed=True,reason='invitation_revoked',target='invitation:'+invitation_id)
            return {'ok':True}
        return self.writer._transaction(revoke)

    def accept_invitation(self,invite_token,name,password,challenge_cookie,challenge_csrf,source):
        if not valid_token(invite_token,'hci_') or not password_shape(password):return AuthFailure(400,'invalid_enrollment')
        try:name=login_name(name)
        except ValueError:return AuthFailure(400,'invalid_enrollment')
        def accept(cur):
            failure=self._admit_kdf(cur,source,'enroll:'+digest('invitation',invite_token))
            if failure:return failure
            failure=self._admit_lifecycle(cur)
            if failure:return failure
            if not valid_token(challenge_cookie,'hca_') or not valid_token(challenge_csrf,'hcl_'):
                return AuthFailure(403,'login_challenge_required')
            cur.execute("""SELECT csrf_hash FROM hc_identity.login_challenge
                WHERE token_hash=%s AND generation=%s AND consumed_at IS NULL
                AND expires_at>clock_timestamp() FOR UPDATE""",(digest('challenge',challenge_cookie),self.generation))
            challenge=cur.fetchone()
            if not challenge or not hmac.compare_digest(challenge['csrf_hash'],digest('login-csrf',challenge_csrf)):
                return AuthFailure(403,'login_challenge_required')
            cur.execute('UPDATE hc_identity.login_challenge SET consumed_at=clock_timestamp() WHERE token_hash=%s',
                        (digest('challenge',challenge_cookie),))
            cur.execute("""SELECT * FROM hc_identity.invitation WHERE token_hash=%s AND generation=%s
                AND installation_id=%s AND consumed_at IS NULL AND revoked_at IS NULL
                AND expires_at>clock_timestamp() AND membership_expires_at>clock_timestamp() FOR UPDATE""",
                (digest('invitation',invite_token),self.generation,self.installation_id))
            invite=cur.fetchone()
            if not invite:return AuthFailure(403,'invitation_unavailable')
            cur.execute("""SELECT auth_version FROM hc_identity.principal
                WHERE id=%s AND active AND kind='human' FOR NO KEY UPDATE""",(invite['issuer_id'],))
            issuer=cur.fetchone()
            grants=self._grants(cur,invite['issuer_id'])
            if (not issuer or issuer['auth_version']!=invite['issuer_version']
                or not self._can_delegate(grants,invite['role'],invite['resource'],invite['actions'],invite['membership_expires_at'])):
                return AuthFailure(403,'invitation_unavailable')
            hashed=encode_password(password)
            person=str(uuid4())
            cur.execute('SAVEPOINT enrollment')
            cur.execute("INSERT INTO hc_identity.principal(id,kind) VALUES (%s,'human')",(person,))
            cur.execute("""INSERT INTO hc_identity.credential(principal_id,login_name,password_hash)
                VALUES (%s,%s,%s) ON CONFLICT(login_name) DO NOTHING RETURNING principal_id""",(person,name,hashed))
            if not cur.fetchone():
                cur.execute('ROLLBACK TO SAVEPOINT enrollment')
                return AuthFailure(409,'login_name_unavailable')
            cur.execute("""INSERT INTO hc_identity.binding(principal_id,installation_id,role,resource,actions,expires_at)
                VALUES (%s,%s,%s,%s,%s,%s)""",(person,self.installation_id,invite['role'],invite['resource'],invite['actions'],invite['membership_expires_at']))
            cur.execute('UPDATE hc_identity.invitation SET consumed_at=clock_timestamp() WHERE id=%s',(invite['id'],))
            self._event(cur,'identity.invitation.accept',person,allowed=True,reason='new_human_enrolled',target='invitation:'+str(invite['id']))
            return {'ok':True}
        return self.writer._transaction(accept)

    def disable_user(self,token,csrf,principal_id):
        try:principal_id=str(UUID(str(principal_id)))
        except ValueError:return AuthFailure(400,'invalid_principal_id')
        def disable(cur):
            failure=self._admit_lifecycle(cur)
            if failure:return failure
            actor=self._actor(cur,token,csrf,fresh=True,write=True)
            if isinstance(actor,AuthFailure):return actor
            if not self._allowed(actor['grants'],'identity.users.manage','installation'):return AuthFailure(403,'permission_denied')
            if principal_id==str(actor['id']):return AuthFailure(403,'self_disable_not_permitted')
            cur.execute("SELECT id,kind FROM hc_identity.principal WHERE id=%s FOR NO KEY UPDATE",(principal_id,))
            target=cur.fetchone()
            if not target or target['kind']!='human':return AuthFailure(404,'principal_not_found')
            # Include expired owner/foreign bindings: no owner or cross-installation reset backdoor.
            cur.execute('SELECT installation_id,role,resource,actions FROM hc_identity.binding WHERE principal_id=%s',(principal_id,))
            bindings=cur.fetchall()
            if any(g['role']=='owner' for g in bindings):return AuthFailure(403,'owner_protected')
            if not bindings or any(str(g['installation_id'])!=self.installation_id for g in bindings):return AuthFailure(404,'principal_not_found')
            for binding in bindings:
                if (binding['role'] not in POLICY['human_roles']
                    or any(not self._allowed(actor['grants'],action,binding['resource'])
                           for action in binding['actions'] if action in POLICY['human_roles'][binding['role']]['permissions'])):
                    return AuthFailure(403,'delegation_ceiling_exceeded')
            cur.execute('UPDATE hc_identity.principal SET active=false,auth_version=auth_version+1 WHERE id=%s',(principal_id,))
            cur.execute('UPDATE hc_identity.session SET revoked_at=clock_timestamp() WHERE principal_id=%s',(principal_id,))
            cur.execute('UPDATE hc_identity.service_token SET revoked_at=clock_timestamp() WHERE principal_id=%s',(principal_id,))
            cur.execute('UPDATE hc_identity.invitation SET revoked_at=clock_timestamp() WHERE issuer_id=%s AND consumed_at IS NULL',(principal_id,))
            self._event(cur,'identity.user.disable',actor['id'],allowed=True,reason='scoped_human_disabled',target='principal:'+principal_id)
            return {'ok':True}
        return self.writer._transaction(disable)
