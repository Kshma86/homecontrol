"""Disposable PG16 + actual backend image; production is never addressed."""
from datetime import datetime
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import time

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('lab_daily_worker',HERE/'runtime/worker.py')
w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)
CONFIG=json.loads((HERE/'runtime/config.json').read_text())
PG='hc-p1-daily-lab-pg-20261202';BE='hc-p1-daily-lab-reader-20261202'
PG_IMAGE='sha256:f992505e18f114c1e5102ac4dcf00f791b44462f6a423d899320f0bbf80e386f'
BACKEND_IMAGE='sha256:45b265689ceddf0bc94bc8d46d17a7ff4a34984a28e77763241e8d96c219ace8'


def command(args,data=None):return w.command(args,data=data,timeout=120)


class LabEngine(w.Engine):
    def __init__(self):super().__init__(CONFIG);self.calls=[];self.crash_after_commit=False

    def sql(self,code,*,readonly=True):
        prefix="set default_transaction_read_only=on;set statement_timeout='7s';\n" if readonly else ''
        raw=command(['docker','exec','-i','--user','postgres',PG,'psql','-XAt','-v','ON_ERROR_STOP=1','-U','postgres'],(prefix+code).encode())
        rows=[json.loads(line) for line in raw.decode().splitlines() if line.startswith('{')]
        if self.crash_after_commit and not readonly:
            self.crash_after_commit=False;raise w.Failure('simulated_lost_commit_response')
        return rows[-1] if rows else None

    def backend(self,action,bucket,**extra):
        self.calls.append((action,bucket))
        payload=dict(action=action,source=CONFIG['source'],day=bucket,end=w.next_day(bucket),sources=CONFIG['backend_sources'],**extra)
        # Only the clock is injected, in the disposable reader. The actual
        # immutable modules and production BACKEND_CODE are otherwise used.
        code=w.BACKEND_CODE.replace('DayCollection(None,None).plan',"DayCollection(None,None,clock=lambda:'2027-01-01T12:00:00Z').plan")
        return json.loads(command(['docker','exec','-i','--user','1000',BE,'python','-B','-c',code],json.dumps(payload).encode()))


def rows(engine):
    return engine.sql("select json_build_object('count',(select count(*) from hc.energy_tariff_p1_day),'role',exists(select 1 from pg_roles where rolname='"+w.ROLE+"'))")


FIXTURE_CODE='''import psycopg,json
from psycopg.types.json import Jsonb
from uuid import uuid4
from datetime import datetime,timezone,timedelta
base=datetime(2026,12,2,10,tzinfo=timezone.utc)
with psycopg.connect('postgresql://postgres@127.0.0.1/postgres') as db:
 for seconds,imp,exp in [(0,'100','20'),(300,'100.1','20.02')]:
  timestamp=base+timedelta(seconds=seconds)
  row=dict(sample_id=uuid4(),received_at=timestamp,source_time=timestamp,source_timestamp=timestamp.isoformat(),
   contract_version=2,invalid_fields=[],recording_mode='checkpoint',continuity_break=False,topic='hc/p1/esp-p1-1/telemetry',
   provenance_version=1,origin='measured',source_id='esp-p1-1',configuration_version='configured-v1',
   authentication='unauthenticated',principal_id=None,channel_id='fixture-channel',adapter_id='esp-p1-1',device_id='esp-p1-1',
   measurement_point='grid',topology='configured',origin_evidence='fixture',crc_validated=True,crc_evidence='fixture',
   data_path='local',retained=False,replayed=False,
   field_values=Jsonb(dict(active_import_energy_total=imp,active_export_energy_total=exp,meter_serial_number='SYNTHETIC-TEST-METER',cosem_logical_device_name='SYNTHETIC-DEVICE')))
  columns=list(row)
  db.execute('insert into hc.tariff_p1_fixture ('+','.join(columns)+') values ('+','.join(['%s']*len(columns))+')',list(row.values()))
'''


def run():
    made=[];checks=[]
    try:
        command(['docker','run','-d','--name',PG,'--network','none','--user','999:999','--memory','384m',
                 '--tmpfs','/var/lib/postgresql/data:rw,uid=999,gid=999,mode=0700','-e','POSTGRES_HOST_AUTH_METHOD=trust',PG_IMAGE]);made.append(PG)
        for _ in range(60):
            ready=subprocess.run(['docker','exec',PG,'pg_isready','-h','127.0.0.1','-U','postgres'],capture_output=True)
            if ready.returncode==0:break
            time.sleep(.25)
        else:raise AssertionError('pg_not_ready')
        engine=LabEngine();release=HERE.with_name('tariff-costs-20261202')
        engine.sql('create schema hc;create role hc_app login noinherit;create role tariff_reader nologin noinherit;grant usage on schema hc to hc_app;',readonly=False)
        migration='begin;'
        for name in ['energy_tariff_snapshot','energy_tariff_p1_day','energy_tariff_cost_result']:
            migration+=(release/'payload/db'/f'{name}.sql').read_text()+'\n'
        migration+='grant select,insert on hc.energy_tariff_snapshot,hc.energy_tariff_cost_result to hc_app;grant select on hc.energy_tariff_p1_day to hc_app;commit;'
        engine.sql(migration,readonly=False)
        engine.sql((release/'p1-fixture.sql').read_text()+'\ngrant select on hc.utility_p1_sample_with_provenance to hc_app;',readonly=False)
        w.schema.validate(w.schema.state(engine),True);checks.append('exact_three_table_privilege_fingerprint')
        seed=json.loads((HERE.with_name('p1-day-collection-20261202')/'readonly-preview.json').read_text())['report']
        engine.sql(w.append_sql(seed,CONFIG['start'],CONFIG['seed_sha256'],CONFIG),readonly=False)
        command(['docker','run','-d','--name',BE,'--network','container:'+PG,'--user','1000','--memory','256m',
                 '-e','DATABASE_URL=postgresql://hc_app@127.0.0.1/postgres','--entrypoint','sleep',BACKEND_IMAGE,'600']);made.append(BE)
        # Use the topic constant from the actual module, rather than inventing
        # a configuration name for synthetic input.
        code=FIXTURE_CODE.replace("topic='hc/p1/esp-p1-1/telemetry'","topic=__import__('energy_tariff_p1').SOURCES['esp-p1-1']")
        command(['docker','exec','--user','1000',BE,'python','-B','-c',code])
        with tempfile.TemporaryDirectory(prefix='hc-p1-daily-state-') as name:
            state=Path(name)
            bootstrap=w.process(engine,CONFIG,state,datetime.fromisoformat('2026-12-02T12:00:00+00:00'))
            assert bootstrap['completed'][0]['sha256']==CONFIG['seed_sha256'] and not bootstrap['completed'][0]['inserted']
            assert rows(engine)==dict(count=1,role=False);checks.append('seed_reused_no_duplicate')
            engine.crash_after_commit=True
            try:w.process(engine,CONFIG,state,datetime.fromisoformat('2026-12-03T02:00:00+00:00'));raise AssertionError('fault_not_triggered')
            except w.Failure as error:assert str(error)=='simulated_lost_commit_response'
            pending=w.read(state/'pending.json');assert pending['report']['rows_examined']==2
            assert pending['report']['segments'] and rows(engine)==dict(count=2,role=False)
            # Late input after ambiguous commit must not create another variant.
            engine.sql("insert into hc.tariff_p1_fixture select md5('late')::uuid,received_at+interval '10seconds',source_time+interval '10seconds',source_timestamp,contract_version,invalid_fields,recording_mode,continuity_break,topic,adapter_key,provenance_version,origin,source_id,configuration_version,authentication,principal_id,channel_id,adapter_id,device_id,measurement_point,topology,origin_evidence,crc_validated,crc_evidence,data_path,retained,replayed,field_values from hc.tariff_p1_fixture order by received_at limit 1;",readonly=False)
            engine.calls=[]
            retry=w.process(engine,CONFIG,state,datetime.fromisoformat('2026-12-03T02:00:00+00:00'))
            assert retry['completed'][0]['sha256']==pending['sha256'] and not retry['completed'][0]['inserted']
            assert not any(action=='snapshot' for action,_ in engine.calls)
            assert rows(engine)==dict(count=2,role=False);checks.append('lost_commit_retry_preserves_original_pin_after_late_input')
            assert retry['completed'][0]['covered_seconds']==300 and retry['completed'][0]['partial']
            checks.append('real_p1_readonly_snapshot_partial_coverage')
            noop=w.process(engine,CONFIG,state,datetime.fromisoformat('2026-12-03T03:00:00+00:00'))
            assert noop['completed']==[];checks.append('repeated_tick_no_work')
            empty=w.process(engine,CONFIG,state,datetime.fromisoformat('2026-12-04T02:00:00+00:00'))
            assert empty['completed'][0]['rows']==0 and empty['completed'][0]['covered_seconds']==0 and empty['completed'][0]['partial']
            checks.append('empty_day_stored_as_unknown_partial')
            # A role collision stops the atomic append. The pending report is
            # retained and resumes after the fixture collision is removed.
            engine.sql('create role '+w.ROLE+' nologin;',readonly=False)
            before=rows(engine)['count']
            try:w.process(engine,CONFIG,state,datetime.fromisoformat('2026-12-05T02:00:00+00:00'));raise AssertionError('collision_accepted')
            except w.Failure:pass
            assert rows(engine)['count']==before and (state/'pending.json').exists()
            engine.sql('drop role '+w.ROLE+';',readonly=False)
            resumed=w.process(engine,CONFIG,state,datetime.fromisoformat('2026-12-05T02:00:00+00:00'))
            assert len(resumed['completed'])==1 and not (state/'pending.json').exists()
            checks.append('role_collision_atomic_stop_and_resume')
            # The deployed MAX_ROWS guard must fail rather than archive a
            # silently truncated day. Fixtures remain confined to this PG.
            engine.sql("insert into hc.tariff_p1_fixture(sample_id,received_at,topic) select md5(('limit-'||g)::text)::uuid,'2026-12-05T12:00:00Z'::timestamptz,(select topic from hc.tariff_p1_fixture limit 1) from generate_series(1,40001) g;",readonly=False)
            count=rows(engine)['count'];progress=w.read(state/'progress.json')
            try:w.process(engine,CONFIG,state,datetime.fromisoformat('2026-12-06T02:00:00+00:00'));raise AssertionError('row_limit_accepted')
            except w.Failure:pass
            assert rows(engine)['count']==count and w.read(state/'progress.json')==progress
            checks.append('actual_image_40001_row_limit_no_archive_or_cursor_advance')
            engine.sql("delete from hc.tariff_p1_fixture where received_at='2026-12-05T12:00:00Z'::timestamptz;",readonly=False)
            catchup=w.process(engine,CONFIG,state,datetime.fromisoformat('2026-12-20T02:00:00+00:00'))
            assert len(catchup['completed'])==7 and catchup['remaining_backlog']
            checks.append('seven_day_bounded_catchup_real_database')
            assert not rows(engine)['role']
            w.schema.validate(w.schema.state(engine),True);checks.append('schema_and_app_privileges_unchanged')
            return dict(ok=True,checks=checks,backend_image=BACKEND_IMAGE,postgres_image=PG_IMAGE,
                        final=rows(engine),production_changed=False,clock_injected_in_lab_only=True)
    finally:
        for container in reversed(made):command(['docker','rm','-f',container])


if __name__=='__main__':
    result=run();(HERE/'lab-result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
