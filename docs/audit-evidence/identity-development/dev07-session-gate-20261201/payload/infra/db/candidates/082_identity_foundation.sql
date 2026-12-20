-- ISOLATED CANDIDATE ONLY. Not wired to the production migration runner.
-- Apply as schema owner; provision runtime/ingest/SQL roles separately.
BEGIN;
CREATE SCHEMA hc_identity;
REVOKE ALL ON SCHEMA hc_identity FROM PUBLIC;
CREATE TABLE hc_identity.principal (
 id uuid PRIMARY KEY,
 kind text NOT NULL CHECK (kind IN ('human','service')),
 active boolean NOT NULL DEFAULT true,
 auth_version bigint NOT NULL DEFAULT 1 CHECK (auth_version > 0)
);
CREATE TABLE hc_identity.binding (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 principal_id uuid NOT NULL REFERENCES hc_identity.principal(id),
 installation_id uuid NOT NULL,
 role text CHECK (role IN ('owner','admin','family','guest','support')),
 resource text NOT NULL CHECK (length(resource) BETWEEN 1 AND 256),
 actions text[] NOT NULL CHECK (cardinality(actions) > 0),
 expires_at timestamptz,
 CHECK (role NOT IN ('guest','support') OR expires_at IS NOT NULL)
);
CREATE TABLE hc_identity.session (
 token_hash text PRIMARY KEY CHECK (length(token_hash)=64),
 principal_id uuid NOT NULL REFERENCES hc_identity.principal(id),
 auth_version bigint NOT NULL,
 generation uuid NOT NULL,
 csrf_hash text NOT NULL CHECK (length(csrf_hash)=64),
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 authenticated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 last_seen_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 expires_at timestamptz NOT NULL,
 revoked_at timestamptz
);
CREATE INDEX session_principal ON hc_identity.session(principal_id);
CREATE TABLE hc_identity.service_token (
 token_hash text PRIMARY KEY CHECK (length(token_hash)=64),
 principal_id uuid NOT NULL REFERENCES hc_identity.principal(id),
 auth_version bigint NOT NULL,
 generation uuid NOT NULL,
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 expires_at timestamptz NOT NULL,
 revoked_at timestamptz
);
CREATE TABLE hc_identity.event (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 actor_id uuid,
 action text NOT NULL,
 installation_id uuid,
 resource text,
 decision text NOT NULL CHECK (decision IN ('allow','deny')),
 reason text NOT NULL,
 correlation_id uuid NOT NULL
);
REVOKE ALL ON ALL TABLES IN SCHEMA hc_identity FROM PUBLIC;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA hc_identity FROM PUBLIC;
-- No credential/login/bootstrap/restore schema is implied by these tables.
COMMIT;
