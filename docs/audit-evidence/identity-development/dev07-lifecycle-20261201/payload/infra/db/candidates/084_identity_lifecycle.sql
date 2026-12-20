-- ISOLATED CANDIDATE ONLY. No production migration/role wiring.
BEGIN;
ALTER TABLE hc_identity.session ADD COLUMN public_id uuid NOT NULL DEFAULT gen_random_uuid() UNIQUE;
CREATE TABLE hc_identity.invitation (
 id uuid PRIMARY KEY,
 token_hash text NOT NULL UNIQUE CHECK(length(token_hash)=64),
 generation uuid NOT NULL,
 issuer_id uuid NOT NULL REFERENCES hc_identity.principal(id),
 issuer_version bigint NOT NULL,
 installation_id uuid NOT NULL,
 role text NOT NULL CHECK(role IN ('admin','family','guest','support')),
 resource text NOT NULL,
 actions text[] NOT NULL CHECK(cardinality(actions)>0),
 membership_expires_at timestamptz NOT NULL,
 expires_at timestamptz NOT NULL,
 consumed_at timestamptz,
 revoked_at timestamptz,
 created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
REVOKE ALL ON hc_identity.invitation FROM PUBLIC;
-- A password-hash update must invalidate sessions even if a future caller
-- forgets the application-side revocation. No caller-supplied SQL or search path.
CREATE FUNCTION hc_identity.invalidate_changed_credential() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
 IF NEW.password_hash IS DISTINCT FROM OLD.password_hash THEN
  UPDATE hc_identity.principal SET auth_version=auth_version+1 WHERE id=NEW.principal_id;
  UPDATE hc_identity.session SET revoked_at=clock_timestamp() WHERE principal_id=NEW.principal_id;
  UPDATE hc_identity.service_token SET revoked_at=clock_timestamp() WHERE principal_id=NEW.principal_id;
  UPDATE hc_identity.invitation SET revoked_at=clock_timestamp()
    WHERE issuer_id=NEW.principal_id AND consumed_at IS NULL;
 END IF;
 RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION hc_identity.invalidate_changed_credential() FROM PUBLIC;
CREATE TRIGGER invalidate_changed_credential AFTER UPDATE OF password_hash ON hc_identity.credential
FOR EACH ROW EXECUTE FUNCTION hc_identity.invalidate_changed_credential();
COMMIT;
