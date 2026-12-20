"""Isolated foundation: no environment defaults, account bootstrap or HTTP login.

Issuance methods are INTERNAL capabilities for a future verified login/bootstrap.
Never expose them directly to request payloads. Runtime DB role cannot edit grants.
"""
from dataclasses import dataclass, field
import hashlib
import re
import secrets
from uuid import UUID

import psycopg
from psycopg.rows import dict_row


class StoreUnavailable(Exception):
    pass


def digest(kind, token):
    return hashlib.sha256((kind + ':' + token).encode('ascii')).hexdigest()


@dataclass(frozen=True)
class IssuedSession:
    token: str = field(repr=False)
    csrf: str = field(repr=False)


@dataclass(frozen=True)
class Actor:
    principal_id: str
    kind: str
    grants: tuple
    fresh: bool
    csrf_hash: str = field(repr=False)


class IdentityStore:
    def __init__(self, connect, generation):
        # Generation must come from outside a restored database at future rollout.
        self.connect = connect
        self.generation = str(UUID(str(generation)))

    def _transaction(self, operation):
        try:
            with self.connect() as conn:
                with conn.cursor(row_factory=dict_row) as cur:
                    # Bound waits; never fall back to a local owner or cached actor.
                    cur.execute("SET LOCAL statement_timeout = '2000ms'")
                    cur.execute("SET LOCAL lock_timeout = '1000ms'")
                    return operation(cur)
        except (psycopg.Error, OSError):
            raise StoreUnavailable('identity_store_unavailable') from None

    def issue_session(self, verified_principal_id):
        """Trusted internal caller ONLY; this does not authenticate a password."""
        issued = IssuedSession('hcs_' + secrets.token_urlsafe(32),
                               'hcc_' + secrets.token_urlsafe(32))
        def issue(cur):
            cur.execute("""INSERT INTO hc_identity.session
                (token_hash, principal_id, auth_version, generation, csrf_hash, expires_at)
                SELECT %s,id,auth_version,%s,%s,clock_timestamp()+interval '8 hours'
                FROM hc_identity.principal WHERE id=%s AND active AND kind='human'
                RETURNING token_hash""", (digest('session', issued.token), self.generation,
                    digest('csrf', issued.csrf), verified_principal_id))
            if not cur.fetchone():
                raise ValueError('verified_human_required')
            return issued
        return self._transaction(issue)

    def issue_service_token(self, verified_principal_id):
        """Trusted provisioner ONLY; no human-role inheritance, even with bad bindings."""
        token = 'hct_' + secrets.token_urlsafe(32)
        def issue(cur):
            cur.execute("""INSERT INTO hc_identity.service_token
                (token_hash,principal_id,auth_version,generation,expires_at)
                SELECT %s,id,auth_version,%s,clock_timestamp()+interval '8 hours'
                FROM hc_identity.principal WHERE id=%s AND active AND kind='service'
                RETURNING token_hash""", (digest('service', token), self.generation,
                                           verified_principal_id))
            if not cur.fetchone():
                raise ValueError('verified_service_required')
            return token
        return self._transaction(issue)

    def resolve(self, token, *, service=False):
        prefix, table, kind = ('hct_', 'service_token', 'service') if service else ('hcs_', 'session', 'human')
        if not isinstance(token, str) or not re.fullmatch(prefix + r'[A-Za-z0-9_-]{43}', token):
            return None
        token_hash = digest('service' if service else 'session', token)
        def load(cur):
            # Table name is chosen above, never interpolated from a request.
            extra = ("false AS fresh, '' AS csrf_hash" if service else
                     "s.authenticated_at > clock_timestamp()-interval '5 minutes' AS fresh, s.csrf_hash")
            idle = '' if service else "AND s.last_seen_at > clock_timestamp()-interval '30 minutes'"
            cur.execute(f"""SELECT p.id,p.kind,{extra}
                FROM hc_identity.{table} s JOIN hc_identity.principal p ON p.id=s.principal_id
                WHERE s.token_hash=%s AND s.generation=%s AND s.revoked_at IS NULL
                AND s.expires_at>clock_timestamp() AND p.active AND p.kind=%s
                AND p.auth_version=s.auth_version {idle} FOR UPDATE OF s""",
                (token_hash, self.generation, kind))
            row = cur.fetchone()
            if row is None:
                return None
            cur.execute("""SELECT installation_id,role,resource,actions FROM hc_identity.binding
                WHERE principal_id=%s AND (expires_at IS NULL OR expires_at>clock_timestamp())""",
                (row['id'],))
            grants = tuple((str(g['installation_id']), g['role'], g['resource'], tuple(g['actions']))
                           for g in cur.fetchall())
            if not service:
                cur.execute("UPDATE hc_identity.session SET last_seen_at=clock_timestamp() WHERE token_hash=%s",
                            (token_hash,))
            return Actor(str(row['id']), row['kind'], grants, row['fresh'], row['csrf_hash'])
        return self._transaction(load)

    def revoke_session(self, token):
        return self._transaction(lambda cur: cur.execute(
            "UPDATE hc_identity.session SET revoked_at=clock_timestamp() WHERE token_hash=%s",
            (digest('session', token),)))

    def audit(self, actor, action, resource, allowed, reason, correlation_id):
        def append(cur):
            cur.execute("""INSERT INTO hc_identity.event
                (actor_id,action,installation_id,resource,decision,reason,correlation_id)
                VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                (actor.principal_id if actor else None, action,
                 resource.installation_id if resource else None,
                 resource.key if resource else None,
                 'allow' if allowed else 'deny', reason, correlation_id))
        self._transaction(append)
