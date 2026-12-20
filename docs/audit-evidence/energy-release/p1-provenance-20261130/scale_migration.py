import hashlib,json,time
from pathlib import Path
import psycopg
from psycopg import sql

DSN='postgresql://postgres@127.0.0.1:5432/hc_energy_e2e_test'
body=Path('/src/infra/db/079_energy_p1_provenance.sql').read_text()
with psycopg.connect(DSN,autocommit=True) as conn:
    start=time.monotonic()
    conn.execute("""insert into hc.utility_p1_sample(sample_id,adapter_key,received_at,source_time,source_timestamp,topic,contract_version,field_values,invalid_fields,payload_hash,recording_mode,policy_revision,continuity_break)
      select md5('p1-release-synthetic-'||g)::uuid,'ada-1',date_trunc('second',now())-interval '3 seconds'*(250001-g),
      date_trunc('second',now())-interval '3 seconds'*(250001-g),null,
      'homecontrol/tele/p1/esp-p1-1/telemetry',2,
      (select jsonb_object_agg(field_key,'1.000000') from hc.utility_p1_field where contract_version=2)
      || jsonb_build_object('active_import_energy_total',(1000+g*.0001)::text,'active_export_energy_total',(500+g*.00001)::text,'meter_serial_number','SYNTHETIC-RELEASE-METER','cosem_logical_device_name','LAB','instantaneous_power_import','1.2','instantaneous_power_export','0.0','current_phase_l1','2.1','current_phase_l2','2.2','current_phase_l3','2.3'),
      '{}'::text[],repeat('0',64),'full',1,false from generate_series(1,250000) g""",prepare=False)
    conn.execute('analyze hc.utility_p1_sample')
    before=conn.execute('select count(*),sum(octet_length(field_values::text)),pg_total_relation_size(\'hc.utility_p1_sample\') from hc.utility_p1_sample').fetchone()
    report={'seed_seconds':time.monotonic()-start,'parent_rows':before[0],'field_json_bytes':before[1],'parent_total_bytes':before[2]}
    # Hold a real legacy writer's RowExclusiveLock. The FK migration must abort
    # on its explicit 5-second timeout and leave no half-created provenance.
    writer=psycopg.connect(DSN)
    writer.execute('lock table hc.utility_p1_sample in row exclusive mode')
    started=time.monotonic()
    try:
        try:conn.execute(body,prepare=False)
        except psycopg.errors.LockNotAvailable:
            conn.execute('rollback');report['lock_timeout_sqlstate']='55P03'
        else:raise AssertionError('Expected migration lock timeout')
    finally:writer.rollback();writer.close()
    report['lock_timeout_seconds']=time.monotonic()-started
    assert conn.execute("select to_regclass('hc.utility_p1_provenance')").fetchone()[0] is None
    started=time.monotonic();conn.execute(body,prepare=False)
    report['apply_seconds']=time.monotonic()-started
    conn.execute(body,prepare=False)
    assert conn.execute('select count(*) from hc.utility_p1_sample').fetchone()[0]==before[0]
    assert conn.execute('select count(*) from hc.utility_p1_provenance').fetchone()[0]==0
    report['legacy_rows_not_backfilled']=True
    report['replay_idempotent']=True
    # Synthetic 20% new-writer sidecars, old and new readers share one corpus.
    conn.execute("""insert into hc.utility_p1_provenance select sample_id,1,'esp-p1-1','esp-p1-1','p1-esp-p1-1','unconfigured','legacy-unconfigured-v1','unknown','measured','reader_metadata',true,'reader_reported','unknown',null,'p1-mqtt-unverified-publisher','unknown',false,false from hc.utility_p1_sample order by received_at desc limit 50000""")
    conn.execute('analyze hc.utility_p1_provenance')
    plans={}
    for key,query in {
        'latest':"select sample_id,origin from hc.utility_p1_sample_with_provenance order by received_at desc,sample_id desc limit 1",
        'day':"select sample_id,origin from hc.utility_p1_sample_with_provenance where received_at>=now()-interval '1 day' order by received_at,sample_id limit 30000"
    }.items():
        plan=conn.execute('explain (analyze,buffers,format json) '+query).fetchone()[0]
        plans[key]=plan
        assert plan[0]['Execution Time']<5000,(key,plan[0]['Execution Time'])
    report['plans']=plans
    report['sidecar_rows']=50000
    report['ok']=True
print(json.dumps(report))
