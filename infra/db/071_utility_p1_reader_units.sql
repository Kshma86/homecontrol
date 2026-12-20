-- Additive catalog entry. Existing v1 samples and ADA semantics stay intact.
BEGIN;
SET LOCAL lock_timeout = '3s';
INSERT INTO hc.utility_p1_schema_version(version,description)
 VALUES(2,'HC P1 Reader: 72 fields; OBIS 17.0.0 limiter explicitly in kW')
 ON CONFLICT DO NOTHING;
INSERT INTO hc.utility_p1_field(contract_version,field_key,label,unit,obis,field_group,value_type)
 SELECT 2,field_key,
        CASE WHEN field_key='limiter_threshold' THEN 'Limiter határérték' ELSE label END,
        CASE WHEN field_key='limiter_threshold' THEN 'kW' ELSE unit END,
        obis,field_group,value_type
 FROM hc.utility_p1_field WHERE contract_version=1
 ON CONFLICT DO NOTHING;
COMMIT;
