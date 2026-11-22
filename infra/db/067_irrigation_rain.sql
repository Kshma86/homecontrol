-- S12 additive storage. Applied explicitly by the release installer, never at worker startup.
BEGIN;
CREATE TABLE IF NOT EXISTS hc.irrigation_rain_segment (
 device_id text NOT NULL,
 segment_id text NOT NULL CHECK(segment_id ~ '^[0-9a-f]{16}$'),
 gateway_boot_id text NOT NULL CHECK(gateway_boot_id ~ '^[0-9a-f]{8}$'),
 sample_id bigint NOT NULL CHECK(sample_id BETWEEN 1 AND 4294967295),
 uptime_ms bigint NOT NULL CHECK(uptime_ms >= 0),
 enabled boolean NOT NULL,
 valid boolean NOT NULL,
 overflow boolean NOT NULL,
 raw_count bigint NOT NULL CHECK(raw_count BETWEEN 0 AND 4294967295),
 accepted_count bigint NOT NULL CHECK(accepted_count BETWEEN 0 AND raw_count),
 calibration_nm_per_tip integer NOT NULL CHECK(calibration_nm_per_tip BETWEEN 10000 AND 2000000),
 debounce_ms integer NOT NULL CHECK(debounce_ms BETWEEN 50 AND 5000),
 first_received_at timestamptz NOT NULL,
 last_received_at timestamptz NOT NULL,
 PRIMARY KEY(device_id,segment_id),
 CHECK(valid=(enabled AND NOT overflow))
);
CREATE INDEX IF NOT EXISTS ix_irrigation_rain_recent ON hc.irrigation_rain_segment(device_id,last_received_at DESC);
GRANT SELECT, INSERT, UPDATE ON hc.irrigation_rain_segment TO hc_app;
COMMIT;
