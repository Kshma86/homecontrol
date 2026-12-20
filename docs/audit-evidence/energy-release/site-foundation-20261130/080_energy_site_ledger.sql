-- Optional DEV-06 site ledger. No rows/backfill, no production execution here.
BEGIN;
SET LOCAL lock_timeout='5s';
SET LOCAL statement_timeout='30s';
SELECT pg_advisory_xact_lock(721950080);
CREATE TABLE IF NOT EXISTS hc.energy_site_revision (
 revision text PRIMARY KEY CHECK(length(revision) BETWEEN 1 AND 160),
 configuration_sha256 text NOT NULL CHECK(configuration_sha256 ~ '^[0-9a-f]{64}$'),
 boundary_id text NOT NULL CHECK(length(boundary_id) BETWEEN 1 AND 160),
 effective_from timestamptz NOT NULL UNIQUE,
 recorded_at timestamptz NOT NULL DEFAULT transaction_timestamp(),
 configuration jsonb NOT NULL CHECK(jsonb_typeof(configuration)='object'),
 UNIQUE(revision,configuration_sha256,boundary_id),
 CHECK(coalesce(configuration->>'schema'='hc.energy.site.v1',false)),
 CHECK(configuration ?& ARRAY['revision','boundary_id','effective_from','sources','channels','topology']),
 CHECK(coalesce(configuration->>'revision'=revision,false)),
 CHECK(coalesce(configuration->>'boundary_id'=boundary_id,false)),
 CHECK(coalesce((configuration->>'effective_from')::timestamptz=effective_from,false))
);
CREATE OR REPLACE FUNCTION hc.energy_site_revision_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
 IF TG_OP <> 'INSERT' THEN RAISE EXCEPTION 'Energy site revisions are immutable'; END IF;
 IF NEW.effective_from < transaction_timestamp() OR NEW.recorded_at <> transaction_timestamp()
 THEN RAISE EXCEPTION 'Energy site revisions cannot be backdated'; END IF;
 -- Serialize operator activation so concurrent future revisions cannot race.
 PERFORM pg_advisory_xact_lock(721950080);
 IF EXISTS(SELECT 1 FROM hc.energy_site_revision WHERE effective_from >= NEW.effective_from)
 THEN RAISE EXCEPTION 'Energy site activation must advance'; END IF;
 RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION hc.energy_site_revision_guard() FROM PUBLIC;
DROP TRIGGER IF EXISTS energy_site_revision_guard ON hc.energy_site_revision;
CREATE TRIGGER energy_site_revision_guard BEFORE INSERT OR UPDATE OR DELETE
 ON hc.energy_site_revision FOR EACH ROW EXECUTE FUNCTION hc.energy_site_revision_guard();
CREATE TABLE IF NOT EXISTS hc.energy_site_sample (
 sample_id uuid PRIMARY KEY,
 revision text NOT NULL,
 configuration_sha256 text NOT NULL,
 boundary_id text NOT NULL,
 source_id text NOT NULL CHECK(length(source_id) BETWEEN 1 AND 160),
 metric text NOT NULL CHECK(length(metric) BETWEEN 1 AND 160),
 received_at timestamptz NOT NULL,
 measured_at timestamptz,
 sample jsonb NOT NULL CHECK(jsonb_typeof(sample)='object'),
 FOREIGN KEY(revision,configuration_sha256,boundary_id)
   REFERENCES hc.energy_site_revision(revision,configuration_sha256,boundary_id),
 CHECK(coalesce(sample->>'schema'='hc.energy.sample.v1',false)),
 CHECK(sample ?& ARRAY['configuration_version','source_id','metric','received_at','measured_at','origin']),
 CHECK(coalesce(sample->>'configuration_version'=revision,false)),
 CHECK(coalesce(sample->>'source_id'=source_id AND sample->>'metric'=metric,false)),
 CHECK(coalesce((sample->>'received_at')::timestamptz=received_at,false)),
 CHECK((sample->>'measured_at')::timestamptz IS NOT DISTINCT FROM measured_at),
 CHECK(coalesce(sample->>'origin' IN ('measured','estimated','simulated','unknown'),false))
);
CREATE INDEX IF NOT EXISTS ix_energy_site_counter_period
 ON hc.energy_site_sample(revision,source_id,metric,received_at,sample_id);
REVOKE ALL ON hc.energy_site_revision,hc.energy_site_sample FROM PUBLIC,hc_app,hc_lab;
GRANT SELECT ON hc.energy_site_revision,hc.energy_site_sample TO hc_app,hc_lab;
GRANT INSERT ON hc.energy_site_sample TO hc_app;
COMMENT ON TABLE hc.energy_site_revision IS 'Operator-only, append-only prospective configuration. Application cannot modify topology, source bindings or historical evidence.';
COMMENT ON TABLE hc.energy_site_sample IS 'Optional analytical stream; immutable original normalized samples, no raw payload or inferred legacy origin. Independent of legacy utility P1 history.';
COMMIT;
