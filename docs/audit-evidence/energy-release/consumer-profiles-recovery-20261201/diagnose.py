import json,subprocess
from pathlib import Path
KIT=Path(__file__).resolve().parent
sql="""with rows as (
 select sample_id,received_at,source_id,topic,recording_mode,invalid_fields,field_values,
 field_values->>'meter_serial_number' serial
 from hc.utility_p1_sample_with_provenance
 where adapter_key='ada-1' and received_at>=date_trunc('day',now() at time zone 'Europe/Budapest') at time zone 'Europe/Budapest'
 and coalesce(field_values->>'meter_serial_number','')<>'SIMULATED-METER'
), counters as (
 select sample_id,received_at,source_id,topic,serial,metric,
 (field_values->>metric)::numeric value,
 lag((field_values->>metric)::numeric) over(partition by serial,metric order by received_at,sample_id) previous,
 lag(received_at) over(partition by serial,metric order by received_at,sample_id) previous_at
 from rows cross join unnest(array['active_import_energy_total','active_export_energy_total']) metric
 where field_values ? metric and field_values->>metric ~ '^[0-9]+([.][0-9]+)?$' and not metric=any(coalesce(invalid_fields,array[]::text[]))
) select received_at,previous_at,source_id,topic,metric,value,previous,value-previous delta
 from counters where value<previous order by received_at limit 30"""
code="""import json,psycopg2
from psycopg2.extras import RealDictCursor
import mqtt_ingest_multi as runtime
c=psycopg2.connect(runtime.PG_DSN);runtime.verify_runtime_role(c);c.rollback();c.set_session(readonly=True)
try:
 with c.cursor(cursor_factory=RealDictCursor) as cur:
  cur.execute("set local statement_timeout='5000ms'")
  cur.execute(SQL);print(json.dumps({'read_only':True,'counter_drops':list(cur.fetchall())},default=str))
finally:c.rollback();c.close()
""".replace('SQL',repr(sql))
p=subprocess.run(['docker','exec','-i','homecontrol-ingest','python','-B','-c',code],capture_output=True,timeout=30)
if p.returncode:raise SystemExit('Read-only anomaly probe failed (details suppressed)')
r=json.loads(p.stdout);(KIT/'counter-drops.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
