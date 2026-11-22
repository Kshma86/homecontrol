-- Explicit additive migration for temporary full-resolution P1 recording.
BEGIN;
CREATE TABLE IF NOT EXISTS hc.utility_p1_schema_version (
 version smallint PRIMARY KEY,
 description text NOT NULL,
 installed_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO hc.utility_p1_schema_version(version,description)
 VALUES(1,'ADA V1-2.4.5: all 72 Utility display fields, original values') ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS hc.utility_p1_field (
 contract_version smallint NOT NULL REFERENCES hc.utility_p1_schema_version(version),
 field_key text NOT NULL,
 label text NOT NULL,
 unit text NOT NULL,
 obis text NOT NULL,
 field_group text NOT NULL,
 value_type text NOT NULL CHECK(value_type IN ('number','text','boolean')),
 PRIMARY KEY(contract_version,field_key)
);
INSERT INTO hc.utility_p1_field(contract_version,field_key,label,unit,obis,field_group,value_type) VALUES
 (1,'voltage_phase_l1','L1 feszültség','V','32.7.0','Fázisadatok','number'),
 (1,'voltage_phase_l2','L2 feszültség','V','52.7.0','Fázisadatok','number'),
 (1,'voltage_phase_l3','L3 feszültség','V','72.7.0','Fázisadatok','number'),
 (1,'current_phase_l1','L1 áram','A','31.7.0','Fázisadatok','number'),
 (1,'current_phase_l2','L2 áram','A','51.7.0','Fázisadatok','number'),
 (1,'current_phase_l3','L3 áram','A','71.7.0','Fázisadatok','number'),
 (1,'frequency','Frekvencia','Hz','14.7.0','Fázisadatok','number'),
 (1,'active_import_energy_total','Vételezett energia','kWh','1.8.0','Energia','number'),
 (1,'active_export_energy_total','Visszatáplált energia','kWh','2.8.0','Energia','number'),
 (1,'total_active_energy','Kombinált hatásos energia','kWh','15.8.0','Energia','number'),
 (1,'active_import_energy_tariff_1','Vételezés · T1','kWh','1.8.1','Tarifák','number'),
 (1,'active_import_energy_tariff_2','Vételezés · T2','kWh','1.8.2','Tarifák','number'),
 (1,'active_import_energy_tariff_3','Vételezés · T3','kWh','1.8.3','Tarifák','number'),
 (1,'active_import_energy_tariff_4','Vételezés · T4','kWh','1.8.4','Tarifák','number'),
 (1,'active_export_energy_tariff_1','Visszatáplálás · T1','kWh','2.8.1','Tarifák','number'),
 (1,'active_export_energy_tariff_2','Visszatáplálás · T2','kWh','2.8.2','Tarifák','number'),
 (1,'active_export_energy_tariff_3','Visszatáplálás · T3','kWh','2.8.3','Tarifák','number'),
 (1,'active_export_energy_tariff_4','Visszatáplálás · T4','kWh','2.8.4','Tarifák','number'),
 (1,'instantaneous_power_import','Vételezési teljesítmény','kW','1.7.0','Teljesítmény','number'),
 (1,'instantaneous_power_export','Visszatáplálási teljesítmény','kW','2.7.0','Teljesítmény','number'),
 (1,'power_factor','Összesített teljesítménytényező','','13.7.0','Teljesítménytényezők','number'),
 (1,'power_factor_l1','L1 teljesítménytényező','','33.7.0','Teljesítménytényezők','number'),
 (1,'power_factor_l2','L2 teljesítménytényező','','53.7.0','Teljesítménytényezők','number'),
 (1,'power_factor_l3','L3 teljesítménytényező','','73.7.0','Teljesítménytényezők','number'),
 (1,'reactive_import_energy','Meddő vételezett energia','kvarh','3.8.0','Meddő adatok','number'),
 (1,'reactive_export_energy','Meddő visszatáplált energia','kvarh','4.8.0','Meddő adatok','number'),
 (1,'reactive_energy_qi','Meddő energia · QI','kvarh','5.8.0','Meddő adatok','number'),
 (1,'reactive_energy_qii','Meddő energia · QII','kvarh','6.8.0','Meddő adatok','number'),
 (1,'reactive_energy_qiii','Meddő energia · QIII','kvarh','7.8.0','Meddő adatok','number'),
 (1,'reactive_energy_qiv','Meddő energia · QIV','kvarh','8.8.0','Meddő adatok','number'),
 (1,'instantaneous_reactive_power_qi','Meddő teljesítmény · QI','kvar','5.7.0','Meddő adatok','number'),
 (1,'instantaneous_reactive_power_qii','Meddő teljesítmény · QII','kvar','6.7.0','Meddő adatok','number'),
 (1,'instantaneous_reactive_power_qiii','Meddő teljesítmény · QIII','kvar','7.7.0','Meddő adatok','number'),
 (1,'instantaneous_reactive_power_qiv','Meddő teljesítmény · QIV','kvar','8.7.0','Meddő adatok','number'),
 (1,'instantaneous_power_import_l1','L1 vételezési teljesítmény','kW','21.7.0','További kapott adatok','number'),
 (1,'instantaneous_power_import_l2','L2 vételezési teljesítmény','kW','41.7.0','További kapott adatok','number'),
 (1,'instantaneous_power_import_l3','L3 vételezési teljesítmény','kW','61.7.0','További kapott adatok','number'),
 (1,'instantaneous_power_export_l1','L1 visszatáplálási teljesítmény','kW','22.7.0','További kapott adatok','number'),
 (1,'instantaneous_power_export_l2','L2 visszatáplálási teljesítmény','kW','42.7.0','További kapott adatok','number'),
 (1,'instantaneous_power_export_l3','L3 visszatáplálási teljesítmény','kW','62.7.0','További kapott adatok','number'),
 (1,'current_phase_Bl1','L1 számított áram (ADA)','A','','További kapott adatok','number'),
 (1,'current_phase_Bl2','L2 számított áram (ADA)','A','','További kapott adatok','number'),
 (1,'current_phase_Bl3','L3 számított áram (ADA)','A','','További kapott adatok','number'),
 (1,'timestamp','Mérő által küldött idő','','0-0:1.0.0.255','Azonosítás és állapot','text'),
 (1,'meter_serial_number','Mérő gyári száma','','0-0:96.1.0.255','Azonosítás és állapot','text'),
 (1,'current_tariff','Aktív tarifa','','0-0:96.14.0.255','Azonosítás és állapot','text'),
 (1,'circuit_breaker_status','Megszakító állapota','','96.50.68 / 96.3.10','Azonosítás és állapot','text'),
 (1,'cosem_logical_device_name','COSEM logikai készüléknév','','0-0:42.0.0.255','Azonosítás és állapot','text'),
 (1,'limiter_threshold','Limiter határérték (egység nem jelzett)','','0-0:17.0.0.255','Kiolvasott korlátok','number'),
 (1,'current_limit_l1','L1 áramkorlátozási határérték','A','31.4.0','Kiolvasott korlátok','number'),
 (1,'current_limit_l2','L2 áramkorlátozási határérték','A','51.4.0','Kiolvasott korlátok','number'),
 (1,'current_limit_l3','L3 áramkorlátozási határérték','A','71.4.0','Kiolvasott korlátok','number'),
 (1,'quarter_hour.from','Negyedóra kezdete','','','ADA negyedórás adatok','text'),
 (1,'quarter_hour.to','Negyedóra vége','','','ADA negyedórás adatok','text'),
 (1,'quarter_hour.elapsed_seconds','Eltelt idő a negyedórából','s','','ADA negyedórás adatok','number'),
 (1,'quarter_hour.valid','Negyedórás adatok érvényesek','','','ADA negyedórás adatok','boolean'),
 (1,'quarter_hour.invalid_reason','Érvénytelenség oka','','','ADA negyedórás adatok','text'),
 (1,'quarter_hour.import.energy_kwh','Vételezés · negyedórás energia','kWh','','ADA negyedórás adatok','number'),
 (1,'quarter_hour.import.average_power_kw','Vételezés · átlagteljesítmény','kW','','ADA negyedórás adatok','number'),
 (1,'quarter_hour.import.projected_power_kw','Vételezés · előrevetített teljesítmény (ADA)','kW','','ADA negyedórás adatok','number'),
 (1,'quarter_hour.export.energy_kwh','Visszatáplálás · negyedórás energia','kWh','','ADA negyedórás adatok','number'),
 (1,'quarter_hour.export.average_power_kw','Visszatáplálás · átlagteljesítmény','kW','','ADA negyedórás adatok','number'),
 (1,'quarter_hour.export.projected_power_kw','Visszatáplálás · előrevetített teljesítmény (ADA)','kW','','ADA negyedórás adatok','number'),
 (1,'quarter_hour.import.valid','Vételezés · negyedórás adat érvényes','','','ADA negyedórás adatok','boolean'),
 (1,'quarter_hour.export.valid','Visszatáplálás · negyedórás adat érvényes','','','ADA negyedórás adatok','boolean'),
 (1,'client_id','Adapter azonosítója','','','Adapteradatok','text'),
 (1,'os_version','ADA firmware-verzió','','','Adapteradatok','text'),
 (1,'local_ip','Adapter helyi IP-címe','','','Adapteradatok','text'),
 (1,'license_valid','ADA licenc érvényes','','','Adapteradatok','boolean'),
 (1,'rules_global_enabled','ADA szabálymotor engedélyezve','','','Adapteradatok','boolean'),
 (1,'time_hm','Adapter által küldött óra/perc','','','Adapteradatok','text'),
 (1,'current_stock_price','Tőzsdei ár (ADA, egység nem jelzett)','','','Adapteradatok','text')
ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS hc.utility_p1_sample (
 sample_id uuid PRIMARY KEY,
 adapter_key text NOT NULL CHECK(length(adapter_key) BETWEEN 1 AND 40),
 received_at timestamptz NOT NULL,
 source_time timestamptz,
 source_timestamp text CHECK(length(source_timestamp)<=160),
 topic text NOT NULL CHECK(length(topic)<=256),
 contract_version smallint NOT NULL REFERENCES hc.utility_p1_schema_version(version),
 field_values jsonb NOT NULL CHECK(jsonb_typeof(field_values)='object'),
 invalid_fields text[] NOT NULL DEFAULT '{}',
 payload_hash text NOT NULL CHECK(payload_hash ~ '^[0-9a-f]{64}$')
);
CREATE INDEX IF NOT EXISTS ix_utility_p1_received ON hc.utility_p1_sample(adapter_key,received_at DESC);
CREATE INDEX IF NOT EXISTS ix_utility_p1_source ON hc.utility_p1_sample(adapter_key,source_time DESC) WHERE source_time IS NOT NULL;
REVOKE ALL ON hc.utility_p1_schema_version,hc.utility_p1_field,hc.utility_p1_sample FROM PUBLIC,hc_app,hc_lab;
GRANT SELECT ON hc.utility_p1_schema_version,hc.utility_p1_field TO hc_app,hc_lab;
GRANT SELECT,INSERT ON hc.utility_p1_sample TO hc_app;
GRANT SELECT ON hc.utility_p1_sample TO hc_lab;
COMMIT;
