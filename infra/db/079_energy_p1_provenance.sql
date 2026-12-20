-- DEV-05 candidate. Apply only after disposable DB compatibility verification.
-- Sidecar preserves old inserts/readers; no historical origin is backfilled.
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '30s';
SELECT pg_advisory_xact_lock(721950079);
CREATE TABLE IF NOT EXISTS hc.utility_p1_provenance (
 sample_id uuid PRIMARY KEY REFERENCES hc.utility_p1_sample(sample_id) ON DELETE CASCADE,
 provenance_version smallint NOT NULL CHECK(provenance_version=1),
 source_id text NOT NULL CHECK(length(source_id) BETWEEN 1 AND 160),
 device_id text NOT NULL CHECK(length(device_id) BETWEEN 1 AND 160),
 adapter_id text NOT NULL CHECK(length(adapter_id) BETWEEN 1 AND 160),
 measurement_point text NOT NULL CHECK(length(measurement_point) BETWEEN 1 AND 160),
 configuration_version text NOT NULL CHECK(length(configuration_version) BETWEEN 1 AND 160),
 topology text NOT NULL CHECK(topology IN ('grid_pv_no_storage','storage','unknown')),
 origin text NOT NULL CHECK(origin IN ('measured','estimated','simulated','unknown')),
 origin_evidence text NOT NULL CHECK(length(origin_evidence) BETWEEN 1 AND 160),
 crc_validated boolean,
 crc_evidence text NOT NULL CHECK(length(crc_evidence) BETWEEN 1 AND 160),
 authentication text NOT NULL CHECK(authentication IN ('authenticated','unauthenticated','unknown')),
 principal_id text CHECK(length(principal_id) BETWEEN 1 AND 160),
 channel_id text NOT NULL CHECK(length(channel_id) BETWEEN 1 AND 160),
 data_path text NOT NULL CHECK(data_path IN ('local','cloud','unknown')),
 retained boolean NOT NULL,
 replayed boolean NOT NULL,
 CHECK((authentication='authenticated' AND principal_id IS NOT NULL)
    OR (authentication<>'authenticated' AND principal_id IS NULL))
);
REVOKE ALL ON hc.utility_p1_provenance FROM PUBLIC,hc_app,hc_lab;
GRANT SELECT,INSERT ON hc.utility_p1_provenance TO hc_app;
GRANT SELECT ON hc.utility_p1_provenance TO hc_lab;
COMMENT ON TABLE hc.utility_p1_provenance IS
 'Append-only v1 receiver/reader evidence. Missing sidecar means unknown origin, never inferred measured. Insert atomically with parent sample. No credentials or raw payload.';
CREATE OR REPLACE VIEW hc.utility_p1_sample_with_provenance WITH (security_invoker=true) AS
 SELECT s.*, p.provenance_version, p.source_id, p.device_id, p.adapter_id,
        p.measurement_point, p.configuration_version, p.topology, p.origin,
        p.origin_evidence, p.crc_validated, p.crc_evidence, p.authentication,
        p.principal_id, p.channel_id, p.data_path, p.retained, p.replayed
 FROM hc.utility_p1_sample s LEFT JOIN hc.utility_p1_provenance p USING(sample_id);
REVOKE ALL ON hc.utility_p1_sample_with_provenance FROM PUBLIC,hc_app,hc_lab;
GRANT SELECT ON hc.utility_p1_sample_with_provenance TO hc_app,hc_lab;
COMMIT;
