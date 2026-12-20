"""Isolated verified-login primitives. Explicit connections; no global auth fallback.

No account-management HTTP API. Bootstrap uses a separate privileged local caller.
Rate limits and nonblocking KDF admission are shared by all PostgreSQL clients.
"""
from dataclasses import dataclass, field
import base64
import hashlib
import hmac
import re
import secrets
from uuid import UUID, uuid4

from werkzeug.security import generate_password_hash, check_password_hash
from identity_store import IdentityStore, IssuedSession, digest

PASSWORD_METHOD = 'scrypt:32768:8:3'
# Public, non-account dummy hash: valid format, same KDF cost for unknown names.
DUMMY_HASH = PASSWORD_METHOD + '$0123456789ABCDEF$' + '0' * 128
KDF_LOCK = (485761017, 1)
BOOTSTRAP_LOCK = (485761017, 2)


@dataclass(frozen=True)
class AuthFailure:
    status: int
    error: str


@dataclass(frozen=True)
class Challenge:
    cookie: str = field(repr=False)
    csrf: str = field(repr=False)


def opaque(prefix):
    return prefix + secrets.token_urlsafe(32)


def valid_token(token, prefix):
    return isinstance(token, str) and re.fullmatch(re.escape(prefix)+r'[A-Za-z0-9_-]{43}', token) is not None


def login_name(value):
    if not isinstance(value, str):
        raise ValueError('invalid_login_name')
    value = value.strip().lower()
    if not re.fullmatch(r'[a-z0-9][a-z0-9_.-]{2,63}', value):
        raise ValueError('invalid_login_name')
    return value


def password_shape(value):
    try:
        return isinstance(value, str) and 15 <= len(value) <= 128 and len(value.encode('utf-8')) <= 512
    except UnicodeError:
        return False


def encode_password(value):
    if not password_shape(value):
        raise ValueError('password_length_15_to_128_required')
    return generate_password_hash(value, method=PASSWORD_METHOD, salt_length=16)


def valid_hash(value):
    return isinstance(value, str) and re.fullmatch(r'scrypt:32768:8:3\$[A-Za-z0-9]{16}\$[0-9a-f]{128}', value) is not None


def session_csrf(token):
    # Derivable by the server from the HttpOnly session secret; only hash stored.
    raw = hmac.new(token.encode('ascii'), b'hc.identity.session.csrf.v1', hashlib.sha256).digest()
    return 'hcc_' + base64.urlsafe_b64encode(raw).decode('ascii').rstrip('=')


class LoginStore(IdentityStore):
    def __init__(self, connect, generation, installation_id):
        super().__init__(connect, generation)
        self.installation_id = str(UUID(str(installation_id)))

    def _event(self, cur, action, actor_id=None, *, allowed=False, reason='invalid_credentials'):
        cur.execute("""INSERT INTO hc_identity.event
            (actor_id,action,installation_id,resource,decision,reason,correlation_id)
            VALUES (%s,%s,%s,'identity',%s,%s,%s)""",
            (actor_id, action, self.installation_id, 'allow' if allowed else 'deny', reason, str(uuid4())))

    def _budget(self, cur, key, limit):
        # Never store raw usernames/IPs in the rate-limit table.
        key_hash = hashlib.sha256(key.encode('utf-8')).hexdigest()
        cur.execute("""INSERT INTO hc_identity.rate_bucket(key_hash,attempts,expires_at)
            VALUES (%s,1,clock_timestamp()+interval '5 minutes')
            ON CONFLICT(key_hash) DO UPDATE SET
             attempts=CASE WHEN hc_identity.rate_bucket.expires_at<=clock_timestamp()
                THEN 1 ELSE least(hc_identity.rate_bucket.attempts+1,1000000) END,
             expires_at=CASE WHEN hc_identity.rate_bucket.expires_at<=clock_timestamp()
                THEN clock_timestamp()+interval '5 minutes' ELSE hc_identity.rate_bucket.expires_at END
            RETURNING attempts""", (key_hash,))
        return cur.fetchone()['attempts'] <= limit

    def challenge(self, source):
        challenge = Challenge(opaque('hca_'), opaque('hcl_'))
        def create(cur):
            if not self._budget(cur,'challenge-global',120) or not self._budget(cur,'challenge-source:'+source,20):
                return AuthFailure(429,'authentication_rate_limited')
            cur.execute("""DELETE FROM hc_identity.login_challenge WHERE token_hash IN
                (SELECT token_hash FROM hc_identity.login_challenge
                 WHERE expires_at<clock_timestamp()-interval '1 hour' LIMIT 1000)""")
            cur.execute("""DELETE FROM hc_identity.rate_bucket WHERE key_hash IN
                (SELECT key_hash FROM hc_identity.rate_bucket
                 WHERE expires_at<clock_timestamp()-interval '1 day' LIMIT 1000)""")
            cur.execute("""INSERT INTO hc_identity.login_challenge
                (token_hash,csrf_hash,generation,expires_at)
                VALUES (%s,%s,%s,clock_timestamp()+interval '5 minutes')""",
                (digest('challenge',challenge.cookie),digest('login-csrf',challenge.csrf),self.generation))
            return challenge
        return self._transaction(create)

    def _new_session(self, cur, principal_id, version, *, expires_at=None, created_at=None):
        token = opaque('hcs_')
        issued = IssuedSession(token, session_csrf(token))
        cur.execute("""INSERT INTO hc_identity.session
            (token_hash,principal_id,auth_version,generation,csrf_hash,expires_at,created_at)
            SELECT %s,id,auth_version,%s,%s,coalesce(%s,clock_timestamp()+interval '8 hours'),
                    coalesce(%s,clock_timestamp()) FROM hc_identity.principal
            WHERE id=%s AND auth_version=%s AND active AND kind='human' RETURNING token_hash""",
            (digest('session',token),self.generation,digest('csrf',issued.csrf),expires_at,created_at,principal_id,version))
        if not cur.fetchone():return AuthFailure(401,'invalid_credentials')
        return issued

    def _admit_kdf(self, cur, source, name):
        # Transaction-scoped lock auto-releases after crash; no stale lease.
        cur.execute('SELECT pg_try_advisory_xact_lock(%s,%s) AS admitted', KDF_LOCK)
        if not cur.fetchone()['admitted']:
            return AuthFailure(429,'authentication_busy')
        for key,limit in [('login-global',20),('login-source:'+source,10),('login-name:'+name,5)]:
            if not self._budget(cur,key,limit):
                return AuthFailure(429,'authentication_rate_limited')
        return None

    def authenticate(self, name, password, challenge_cookie, challenge_csrf, source, old_session=None):
        # HTTP layer validates names/password shape and fixed-size token syntax.
        def login(cur):
            failure=self._admit_kdf(cur,source,name)
            if failure:
                self._event(cur,'identity.login',reason=failure.error)
                return failure
            if not valid_token(challenge_cookie,'hca_') or not valid_token(challenge_csrf,'hcl_'):
                self._event(cur,'identity.login',reason='login_challenge_required')
                return AuthFailure(403,'login_challenge_required')
            cur.execute("""SELECT csrf_hash FROM hc_identity.login_challenge
                WHERE token_hash=%s AND generation=%s AND consumed_at IS NULL
                AND expires_at>clock_timestamp() FOR UPDATE""",
                (digest('challenge',challenge_cookie),self.generation))
            challenge=cur.fetchone()
            if not challenge or not hmac.compare_digest(challenge['csrf_hash'],digest('login-csrf',challenge_csrf)):
                self._event(cur,'identity.login',reason='login_challenge_required')
                return AuthFailure(403,'login_challenge_required')
            cur.execute('UPDATE hc_identity.login_challenge SET consumed_at=clock_timestamp() WHERE token_hash=%s',
                        (digest('challenge',challenge_cookie),))
            cur.execute("""SELECT c.principal_id,c.password_hash,p.auth_version,p.active,p.kind
                FROM hc_identity.credential c JOIN hc_identity.principal p ON p.id=c.principal_id
                WHERE c.login_name=%s""",(name,))
            credential=cur.fetchone()
            hashed=credential['password_hash'] if credential else DUMMY_HASH
            if not valid_hash(hashed):
                self._event(cur,'identity.login',reason='credential_store_invalid')
                return AuthFailure(503,'identity_store_unavailable')
            matches=check_password_hash(hashed,password)
            if not credential or not matches or not credential['active'] or credential['kind']!='human':
                self._event(cur,'identity.login')
                return AuthFailure(401,'invalid_credentials')
            issued=self._new_session(cur,credential['principal_id'],credential['auth_version'])
            if isinstance(issued,AuthFailure):
                self._event(cur,'identity.login')
                return issued
            if valid_token(old_session,'hcs_'):
                cur.execute('UPDATE hc_identity.session SET revoked_at=clock_timestamp() WHERE token_hash=%s AND generation=%s',
                            (digest('session',old_session),self.generation))
            self._event(cur,'identity.login',credential['principal_id'],allowed=True,reason='authenticated')
            return issued
        return self._transaction(login)

    def reauthenticate(self, token, csrf, password, source):
        def reauth(cur):
            failure=self._admit_kdf(cur,source,'reauth:'+digest('session',token))
            if failure:return failure
            cur.execute("""SELECT s.principal_id,s.auth_version,s.csrf_hash,s.expires_at,s.created_at,
                    c.password_hash
                FROM hc_identity.session s JOIN hc_identity.principal p ON p.id=s.principal_id
                JOIN hc_identity.credential c ON c.principal_id=p.id
                WHERE s.token_hash=%s AND s.generation=%s AND s.revoked_at IS NULL
                AND s.expires_at>clock_timestamp() AND s.last_seen_at>clock_timestamp()-interval '30 minutes'
                AND p.active AND p.kind='human' AND p.auth_version=s.auth_version FOR UPDATE OF s""",
                (digest('session',token),self.generation))
            row=cur.fetchone()
            if not row or not hmac.compare_digest(row['csrf_hash'],digest('csrf',csrf)):
                return AuthFailure(401,'authentication_required')
            if not valid_hash(row['password_hash']):return AuthFailure(503,'identity_store_unavailable')
            if not check_password_hash(row['password_hash'],password):
                self._event(cur,'identity.reauthenticate',row['principal_id'])
                return AuthFailure(401,'invalid_credentials')
            issued=self._new_session(cur,row['principal_id'],row['auth_version'],
                                     expires_at=row['expires_at'],created_at=row['created_at'])
            if isinstance(issued,AuthFailure):return issued
            cur.execute('UPDATE hc_identity.session SET revoked_at=clock_timestamp() WHERE token_hash=%s',
                        (digest('session',token),))
            self._event(cur,'identity.reauthenticate',row['principal_id'],allowed=True,reason='authenticated')
            return issued
        return self._transaction(reauth)

    def logout(self, token, actor):
        def revoke(cur):
            cur.execute('UPDATE hc_identity.session SET revoked_at=clock_timestamp() WHERE token_hash=%s AND principal_id=%s AND generation=%s',
                        (digest('session',token),actor.principal_id,self.generation))
            self._event(cur,'identity.logout',actor.principal_id,allowed=True,reason='revoked')
        self._transaction(revoke)


class LocalBootstrap(LoginStore):
    """Use ONLY a separate local operator connection, never runtime/HTTP injection."""
    def prepare(self):
        token=opaque('hcb_')
        def prepare(cur):
            cur.execute('SELECT pg_advisory_xact_lock(%s,%s)',BOOTSTRAP_LOCK)
            cur.execute("SELECT 1 FROM hc_identity.binding WHERE role='owner' LIMIT 1")
            if cur.fetchone():raise ValueError('bootstrap_already_completed')
            cur.execute("""INSERT INTO hc_identity.bootstrap
                (singleton,token_hash,generation,installation_id,expires_at)
                VALUES (true,%s,%s,%s,clock_timestamp()+interval '15 minutes')
                ON CONFLICT(singleton) DO UPDATE SET token_hash=excluded.token_hash,
                 generation=excluded.generation,installation_id=excluded.installation_id,expires_at=excluded.expires_at
                WHERE hc_identity.bootstrap.consumed_at IS NULL
                 AND hc_identity.bootstrap.expires_at<clock_timestamp()
                RETURNING singleton""",(digest('bootstrap',token),self.generation,self.installation_id))
            if not cur.fetchone():raise ValueError('bootstrap_pending_or_consumed')
            self._event(cur,'identity.bootstrap.prepare',allowed=True,reason='local_operator')
            return token
        return self._transaction(prepare)

    def complete(self, token, name, password):
        if not valid_token(token,'hcb_'):raise ValueError('invalid_bootstrap')
        name=login_name(name)
        hashed=encode_password(password)
        def complete(cur):
            cur.execute('SELECT pg_advisory_xact_lock(%s,%s)',BOOTSTRAP_LOCK)
            cur.execute("""SELECT 1 FROM hc_identity.bootstrap WHERE singleton AND token_hash=%s
                AND generation=%s AND installation_id=%s AND consumed_at IS NULL
                AND expires_at>clock_timestamp() FOR UPDATE""",(digest('bootstrap',token),self.generation,self.installation_id))
            if not cur.fetchone():raise ValueError('invalid_bootstrap')
            cur.execute("SELECT 1 FROM hc_identity.binding WHERE role='owner' LIMIT 1")
            if cur.fetchone():raise ValueError('bootstrap_already_completed')
            from identity_http import POLICY
            person=str(uuid4())
            cur.execute("INSERT INTO hc_identity.principal(id,kind) VALUES (%s,'human')",(person,))
            cur.execute('INSERT INTO hc_identity.credential(principal_id,login_name,password_hash) VALUES (%s,%s,%s)',(person,name,hashed))
            cur.execute("""INSERT INTO hc_identity.binding(principal_id,installation_id,role,resource,actions)
                VALUES (%s,%s,'owner','*',%s)""",(person,self.installation_id,POLICY['human_roles']['owner']['permissions']))
            cur.execute('UPDATE hc_identity.bootstrap SET consumed_at=clock_timestamp() WHERE singleton')
            self._event(cur,'identity.bootstrap.complete',person,allowed=True,reason='local_operator')
            return person
        return self._transaction(complete)
