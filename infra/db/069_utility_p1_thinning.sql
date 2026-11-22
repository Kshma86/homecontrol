-- Additive test policy. The singleton starts OFF; no existing sample is changed.
BEGIN;
CREATE TABLE IF NOT EXISTS hc.utility_p1_recording_policy (
 adapter_key text PRIMARY KEY CHECK (adapter_key='ada-1'),
 thinning_enabled boolean NOT NULL DEFAULT false,
 policy_version smallint NOT NULL DEFAULT 1 CHECK(policy_version=1),
 revision bigint NOT NULL DEFAULT 1 CHECK(revision>0),
 updated_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO hc.utility_p1_recording_policy(adapter_key) VALUES('ada-1') ON CONFLICT DO NOTHING;
ALTER TABLE hc.utility_p1_sample
 ADD COLUMN IF NOT EXISTS recording_mode text NOT NULL DEFAULT 'full'
   CHECK(recording_mode IN ('full','thinned','checkpoint')),
 ADD COLUMN IF NOT EXISTS policy_revision bigint,
 ADD COLUMN IF NOT EXISTS continuity_break boolean NOT NULL DEFAULT false;
COMMENT ON COLUMN hc.utility_p1_sample.field_values IS
 'full/checkpoint: all contract fields; thinned: stored fields plus clock/identity context. Absent key is not a missing measurement.';
REVOKE ALL ON hc.utility_p1_recording_policy FROM PUBLIC,hc_app,hc_lab;
GRANT SELECT ON hc.utility_p1_recording_policy TO hc_app,hc_lab;
GRANT UPDATE(thinning_enabled,revision,updated_at) ON hc.utility_p1_recording_policy TO hc_app;
-- Existing sample access stays append-only: SELECT, INSERT only.
COMMIT;
