-- Optional derived v1 rollups. Source samples/configuration are not rewritten.
BEGIN;
SET LOCAL lock_timeout='5s';
SET LOCAL statement_timeout='30s';
SELECT pg_advisory_xact_lock(721950081);
ALTER TABLE hc.energy_site_sample ADD COLUMN IF NOT EXISTS rollup_version smallint
 CHECK(rollup_version IS NULL OR rollup_version=1);
CREATE INDEX IF NOT EXISTS ix_energy_site_unprocessed_rollup
 ON hc.energy_site_sample(revision,source_id,metric,received_at)
 WHERE rollup_version IS DISTINCT FROM 1;
CREATE TABLE IF NOT EXISTS hc.energy_site_counter_rollup (
 revision text NOT NULL,
 configuration_sha256 text NOT NULL,
 boundary_id text NOT NULL,
 source_id text NOT NULL,
 metric text NOT NULL,
 algorithm_version smallint NOT NULL CHECK(algorithm_version=1),
 cursor_state jsonb NOT NULL CHECK(jsonb_typeof(cursor_state)='object'),
 last_received_at timestamptz NOT NULL,
 last_sample_id uuid NOT NULL REFERENCES hc.energy_site_sample(sample_id),
 dirty boolean NOT NULL,
 PRIMARY KEY(revision,source_id,metric,algorithm_version),
 FOREIGN KEY(revision,configuration_sha256,boundary_id)
   REFERENCES hc.energy_site_revision(revision,configuration_sha256,boundary_id)
);
CREATE TABLE IF NOT EXISTS hc.energy_site_hour_rollup (
 revision text NOT NULL,
 configuration_sha256 text NOT NULL,
 boundary_id text NOT NULL,
 source_id text NOT NULL,
 metric text NOT NULL,
 algorithm_version smallint NOT NULL CHECK(algorithm_version=1),
 bucket_start timestamptz NOT NULL,
 energy_kwh numeric NOT NULL CHECK(energy_kwh>=0 AND energy_kwh::text NOT IN ('NaN','Infinity','-Infinity')),
 coverage_seconds numeric NOT NULL CHECK(coverage_seconds>0 AND coverage_seconds<=3600),
 first_at timestamptz NOT NULL,
 last_at timestamptz NOT NULL,
 run_token uuid NOT NULL,
 mixed_context boolean NOT NULL,
 edge_count bigint NOT NULL CHECK(edge_count>0),
 last_received_at timestamptz NOT NULL,
 PRIMARY KEY(revision,source_id,metric,algorithm_version,bucket_start),
 FOREIGN KEY(revision,configuration_sha256,boundary_id)
   REFERENCES hc.energy_site_revision(revision,configuration_sha256,boundary_id),
 CHECK(date_trunc('hour',bucket_start AT TIME ZONE 'UTC')=bucket_start AT TIME ZONE 'UTC'),
 CHECK(first_at>=bucket_start AND first_at<last_at AND last_at<=bucket_start+interval '1 hour'),
 CHECK(last_received_at>=last_at)
);
REVOKE ALL ON hc.energy_site_counter_rollup,hc.energy_site_hour_rollup FROM PUBLIC,hc_app,hc_lab;
GRANT SELECT,INSERT,UPDATE ON hc.energy_site_counter_rollup,hc.energy_site_hour_rollup TO hc_app;
GRANT SELECT ON hc.energy_site_counter_rollup,hc.energy_site_hour_rollup TO hc_lab;
-- No source UPDATE/DELETE grant. Only an operator rebuild may mark old evidence
-- as processed, in the same transaction that replaces the derived tables.
COMMENT ON COLUMN hc.energy_site_sample.rollup_version IS 'Derived processing marker; new writer sets atomically, old rows remain NULL until explicit operator rebuild. Never a measured-origin backfill.';
COMMENT ON TABLE hc.energy_site_hour_rollup IS 'Derived UTC hours. Mixed continuity tokens or incomplete coverage are not eligible as complete physical balance input.';
COMMIT;
