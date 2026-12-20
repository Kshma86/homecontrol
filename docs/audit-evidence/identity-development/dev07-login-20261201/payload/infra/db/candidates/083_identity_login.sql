-- ISOLATED CANDIDATE. Requires candidate 082. No production migration wiring.
BEGIN;
CREATE TABLE hc_identity.credential (
 principal_id uuid PRIMARY KEY REFERENCES hc_identity.principal(id),
 login_name text UNIQUE NOT NULL CHECK (login_name ~ '^[a-z0-9][a-z0-9_.-]{2,63}$'),
 password_hash text NOT NULL CHECK (length(password_hash) BETWEEN 1 AND 512)
);
CREATE TABLE hc_identity.login_challenge (
 token_hash text PRIMARY KEY CHECK (length(token_hash)=64),
 csrf_hash text NOT NULL CHECK (length(csrf_hash)=64),
 generation uuid NOT NULL,
 expires_at timestamptz NOT NULL,
 consumed_at timestamptz
);
CREATE TABLE hc_identity.rate_bucket (
 key_hash text PRIMARY KEY CHECK (length(key_hash)=64),
 attempts integer NOT NULL CHECK (attempts BETWEEN 1 AND 1000000),
 expires_at timestamptz NOT NULL
);
CREATE TABLE hc_identity.bootstrap (
 singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
 token_hash text NOT NULL CHECK (length(token_hash)=64),
 generation uuid NOT NULL,
 installation_id uuid NOT NULL,
 expires_at timestamptz NOT NULL,
 consumed_at timestamptz
);
REVOKE ALL ON hc_identity.credential,hc_identity.login_challenge,
 hc_identity.rate_bucket,hc_identity.bootstrap FROM PUBLIC;
-- Runtime must NOT be granted credential/bootstrap/principal/binding mutation.
COMMIT;
