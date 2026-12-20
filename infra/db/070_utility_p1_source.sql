-- Explicit deployment prerequisite. No automatic source failover.
BEGIN;
CREATE TABLE IF NOT EXISTS hc.utility_p1_source (
 singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
 source_id text NOT NULL DEFAULT 'ada-1' CHECK(source_id IN ('ada-1','esp-p1-1')),
 revision bigint NOT NULL DEFAULT 1 CHECK(revision>0),
 updated_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO hc.utility_p1_source(singleton) VALUES(true) ON CONFLICT DO NOTHING;
REVOKE ALL ON hc.utility_p1_source FROM PUBLIC,hc_app,hc_lab;
GRANT SELECT ON hc.utility_p1_source TO hc_app,hc_lab;
GRANT UPDATE(source_id,revision,updated_at) ON hc.utility_p1_source TO hc_app;
COMMENT ON TABLE hc.utility_p1_source IS
 'Active transport for the existing electricity meter series (legacy adapter_key ada-1). Original MQTT topic preserves sample provenance.';
COMMIT;
