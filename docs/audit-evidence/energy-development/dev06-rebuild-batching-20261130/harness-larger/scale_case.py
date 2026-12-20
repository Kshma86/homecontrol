"""Synthetic scale fixture, actual bounded rebuild, reads and restore checks."""
import argparse,copy,hashlib,json,os,time
from datetime import datetime,timedelta,timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlparse
from uuid import NAMESPACE_URL,uuid5
from zoneinfo import ZoneInfo
import psycopg
from psycopg.rows import dict_row
from energy_sample_contract import EnergySample
from energy_site_contract import SiteConfiguration
from energy_site_storage import store_site_samples
from energy_site_aggregation import rebuild_site_rollups
from energy_site_service import EnergySiteService
from tests.test_energy_site import FIXTURE,point

OUT=Path('/out');TZ=ZoneInfo('Europe/Budapest');RATES={'production':Decimal(2),'grid_import':Decimal(1),'grid_export':Decimal('.5')}
DSN=os.environ['SITE_SCALE_TEST_DSN'];parsed=urlparse(DSN)
if parsed.hostname!='127.0.0.1' or parsed.path!='/hc_energy_site_scale_test' or parsed.query or parsed.fragment:raise ValueError('Disposable scale DB only')

def emit(event,**values):
    row={'event':event,**values};print(json.dumps(row),flush=True)
    with (OUT/'milestones.jsonl').open('a') as f:f.write(json.dumps(row)+'\n')

def save(name,value):(OUT/name).write_text(json.dumps(value,indent=2,default=str)+'\n')

def make_config(revision,start):
    doc=copy.deepcopy(FIXTURE);doc.update(revision=revision,effective_from=start.isoformat())
    return SiteConfiguration.parse(doc)

def sample(config,role,start,seconds,value):
    return EnergySample(**point(role,seconds,str(value),configuration_version=config.document['revision'],
        measured_at=start+timedelta(seconds=seconds),received_at=start+timedelta(seconds=seconds+1)))

def seed(conn,config,start,hours,annual=False):
    doc=config.document
    conn.execute('insert into hc.energy_site_revision(revision,configuration_sha256,boundary_id,effective_from,configuration) values(%s,%s,%s,%s,%s::jsonb)',
        (doc['revision'],config.digest,doc['boundary_id'],start,config.canonical))
    rows=0;begin=time.monotonic()
    for role,rate in RATES.items():
        cadence=3600 if annual and role=='production' else 60
        points=hours*3600//cadence+1;channel=doc['channels'][role];template=sample(config,role,start,0,0).as_dict()
        sql='''with moments as (select i,%s::timestamptz+(i*%s::bigint)*interval '1 second' as at from generate_series(0,%s) i)
          insert into hc.energy_site_sample(sample_id,revision,configuration_sha256,boundary_id,source_id,metric,received_at,measured_at,sample)
          select md5(%s||':'||i::text)::uuid,%s,%s,%s,%s,%s,at+interval '1 second',at,
          %s::jsonb||jsonb_build_object('value',(i*%s::numeric*%s::numeric/3600)::text,
          'measured_at',to_char(at at time zone 'UTC','YYYY-MM-DD"T"HH24:MI:SS"Z"'),
          'received_at',to_char((at+interval '1 second') at time zone 'UTC','YYYY-MM-DD"T"HH24:MI:SS"Z"')) from moments'''
        conn.execute(sql,(start,cadence,points-1,config.digest+role,doc['revision'],config.digest,doc['boundary_id'],channel['source_id'],channel['metric'],json.dumps(template),cadence,rate))
        rows+=points;emit('seed_channel',revision=doc['revision'],role=role,rows=points,seconds=round(time.monotonic()-begin,3))
    return rows

def seed_annual_reference(conn,config,start,hours):
    """Analytical fixture; deliberately NOT a million-row application rebuild."""
    doc=config.document;conn.execute('update hc.energy_site_sample set rollup_version=1 where revision=%s',(doc['revision'],))
    for role,rate in RATES.items():
        c=doc['channels'][role]
        rows=conn.execute('select sample_id,received_at,sample from hc.energy_site_sample where revision=%s and source_id=%s and metric=%s order by received_at,sample_id limit 1',
            (doc['revision'],c['source_id'],c['metric'])).fetchone()
        first_id=str(rows[0]);token=str(uuid5(NAMESPACE_URL,'hc.energy.counter.run.v1\0'+first_id))
        last=conn.execute('select sample_id,received_at,sample from hc.energy_site_sample where revision=%s and source_id=%s and metric=%s order by received_at desc,sample_id desc limit 1',
            (doc['revision'],c['source_id'],c['metric'])).fetchone();s=EnergySample(**last[2])
        state=dict(previous=s.as_dict(),high_water=s.measured_at.isoformat(),run_token=token,excluded_samples=0,unknown_origin=0,unknown_time=0)
        conn.execute('''insert into hc.energy_site_counter_rollup(revision,configuration_sha256,boundary_id,source_id,metric,algorithm_version,cursor_state,last_received_at,last_sample_id,dirty)
          values(%s,%s,%s,%s,%s,1,%s::jsonb,%s,%s,false)''',(doc['revision'],config.digest,doc['boundary_id'],c['source_id'],c['metric'],json.dumps(state),last[1],last[0]))
        cadence=3600 if role=='production' else 60
        conn.execute('''insert into hc.energy_site_hour_rollup(revision,configuration_sha256,boundary_id,source_id,metric,algorithm_version,bucket_start,
          energy_kwh,coverage_seconds,first_at,last_at,run_token,mixed_context,edge_count,last_received_at)
          select %s,%s,%s,%s,%s,1,b,%s,3600,b,b+interval '1 hour',%s::uuid,false,%s,b+interval '1 hour 1 second'
          from generate_series(%s::timestamptz,%s::timestamptz,interval '1 hour') b''',
          (doc['revision'],config.digest,doc['boundary_id'],c['source_id'],c['metric'],rate,token,3600//cadence,start,start+timedelta(hours=hours-1)))

def read(conn,config,now,window,explain=False):
    plans=[];queries=[];captured=[]
    emit('read_start',revision=config.document['revision'],window=window)
    def fetch(sql,params):
        with conn.cursor(row_factory=dict_row) as cur:
            begin=time.monotonic();cur.execute(sql,params);rows=cur.fetchall();queries.append({'returned_rows':len(rows),'seconds':round(time.monotonic()-begin,3),'sql_sha256':hashlib.sha256(sql.encode()).hexdigest()})
            captured.append((sql,params))
            return rows
    start=time.monotonic();result=EnergySiteService(fetch,enabled=True,aggregation_enabled=True,now=lambda:now).build(window=window)
    seconds=time.monotonic()-start
    assert result['state']=='available',result['state']
    assert result['house']['balance']['house_kwh'] is not None
    assert result['house']['balance']['self_consumption_ratio']==.75
    assert result['house']['balance']['self_sufficiency_ratio']==.6
    assert abs(result['house']['balance']['house_kwh']-result['house']['coverage_seconds']/3600*2.5)<1e-8
    record={'window':window,'read_seconds':round(seconds,3),'state':result['state'],'coverage_seconds':result['house']['coverage_seconds'],'partial':result['house']['partial'],
        'house_kwh':result['house']['balance']['house_kwh'],'grid_balance_kwh':result['grid']['balance']['grid_balance_kwh'],'queries':queries,'physical_fixture_only':True}
    if window in ('month','year'):
        assert result['aggregation']['current_hour_included'] is False
        assert queries[-1]['returned_rows']<=30000
    save(config.document['revision']+'-'+window+'-read.json',record);emit('read_passed',record=record)
    if explain:
        with conn.cursor(row_factory=dict_row) as cur:
            for sql,params in captured:
                cur.execute('explain (analyze,buffers,format json) '+sql,params);plans.append(cur.fetchone()['QUERY PLAN'])
        save(config.document['revision']+'-'+window+'-plans.json',plans)
    assert seconds<15,'Synthetic selected read exceeded the existing 15 second GET timeout'
    return record

def fingerprints(conn):
    tables={'energy_site_revision':'revision','energy_site_sample':'sample_id','energy_site_counter_rollup':'revision,source_id,metric,algorithm_version','energy_site_hour_rollup':'revision,source_id,metric,algorithm_version,bucket_start'}
    result={}
    for table,order in tables.items():
        start=time.monotonic();h=hashlib.sha256();count=0
        with conn.cursor() as cur:
            with cur.copy("copy (select encode(sha256(convert_to(row_to_json(t)::text,'UTF8')),'hex') from hc."+table+' t order by '+order+') to stdout') as output:
                for block in output:
                    raw=bytes(block);h.update(raw);count+=raw.count(b'\n')
        result[table]={'rows':count,'ordered_row_sha256_stream_sha256':h.hexdigest()}
        emit('fingerprint',table=table,rows=count,seconds=round(time.monotonic()-start,3))
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("select table_name,grantee,privilege_type,is_grantable from information_schema.role_table_grants where table_schema='hc' and grantee in ('hc_app','hc_lab') order by table_name,grantee,privilege_type")
        result['grants']=cur.fetchall()
        cur.execute("select indexname,indexdef from pg_indexes where schemaname='hc' order by indexname");result['indexes']=cur.fetchall()
    return result

def source(conn):
    conn.execute('create schema hc;create role hc_app login noinherit;create role hc_lab;grant usage on schema hc to hc_app,hc_lab')
    conn.execute("set timezone='UTC';set statement_timeout='180s';set work_mem='64MB'")
    conn.execute(Path('/src/infra/db/080_energy_site_ledger.sql').read_text())
    year=datetime.now(timezone.utc).year+1
    annual_start=datetime(year,1,1,tzinfo=TZ).astimezone(timezone.utc);annual_now=datetime(year,12,31,23,59,59,tzinfo=TZ).astimezone(timezone.utc)
    stop=annual_now.replace(minute=0,second=0,microsecond=0);hours=int((stop-annual_start).total_seconds()//3600)
    annual=make_config('lab-scale-annual-r1',annual_start)
    week_start=datetime(year+1,1,1,tzinfo=TZ).astimezone(timezone.utc);weekly=make_config('lab-scale-replay-r2',week_start)
    total=seed(conn,annual,annual_start,hours,True)+seed(conn,weekly,week_start,168)
    save('fixture.json',{'annual':annual.document,'weekly':weekly.document,'annual_now':annual_now.isoformat(),'annual_hours':hours,'weekly_now':(week_start+timedelta(days=7,hours=1)).isoformat(),'raw_rows_before_concurrent_append':total,'annual_rollups_are_analytical_fixture':True})
    migration=Path('/src/infra/db/081_energy_site_hour_rollup.sql').read_text()
    with psycopg.connect(DSN) as holder:
        holder.execute('lock table hc.energy_site_sample in row exclusive mode')
        begin=time.monotonic()
        try:conn.execute(migration)
        except psycopg.errors.LockNotAvailable:conn.execute('rollback')
        else:raise AssertionError('Expected migration to honor its 5 second lock timeout')
        lock_seconds=time.monotonic()-begin
        assert conn.execute("select to_regclass('hc.energy_site_hour_rollup') is null").fetchone()[0]
        assert not conn.execute("select exists(select 1 from information_schema.columns where table_schema='hc' and table_name='energy_site_sample' and column_name='rollup_version')").fetchone()[0]
    begin=time.monotonic();conn.execute(migration);migration_seconds=time.monotonic()-begin
    emit('migration',rows=total,blocked_seconds=round(lock_seconds,3),unblocked_seconds=round(migration_seconds,3))
    seed_annual_reference(conn,annual,annual_start,hours)
    conn.execute('analyze hc.energy_site_sample;analyze hc.energy_site_hour_rollup;analyze hc.energy_site_counter_rollup')
    annual_reads=[read(conn,annual,annual_now,window,True) for window in ('day','month','year')]
    save('annual-reads.json',annual_reads);emit('annual_reads_passed',reads=annual_reads)
    with psycopg.connect(DSN) as holder:
        holder.execute('select pg_advisory_xact_lock(721950081)')
        with psycopg.connect(DSN) as writer:
            writer.execute("set local role hc_app;set local statement_timeout='1s'")
            begin=time.monotonic()
            with writer.cursor() as cur:store_site_samples(cur,weekly,[sample(weekly,'grid_import',week_start,30,Decimal(30)/Decimal(3600))],aggregate=True)
            fallback_seconds=time.monotonic()-begin
    assert conn.execute('select count(*) from hc.energy_site_sample where revision=%s and rollup_version is null',(weekly.document['revision'],)).fetchone()[0]==30244
    with conn.cursor(row_factory=dict_row) as cur:
        def fetch(sql,params):cur.execute(sql,params);return cur.fetchall()
        pending=EnergySiteService(fetch,enabled=True,aggregation_enabled=True,now=lambda:week_start+timedelta(days=7,hours=1)).build(window='year')
    assert pending['state']=='aggregate_incomplete' and pending['house']['balance']['house_kwh'] is None
    begin=time.monotonic()
    try:
        with conn.transaction(),conn.cursor() as cur:rebuild_site_rollups(cur,weekly,batch_size=1000,max_rows=1000)
    except ValueError:pass
    else:raise AssertionError('Rebuild budget must be enforced')
    assert conn.execute('select count(*) from hc.energy_site_hour_rollup where revision=%s',(weekly.document['revision'],)).fetchone()[0]==0
    emit('bounded_rebuild_rollback_passed',seconds=round(time.monotonic()-begin,3))
    deadline=time.monotonic()+240;begin=time.monotonic()
    class ProgressCursor:
        def __init__(self,cur):self.cur=cur;self.pages=0
        def __getattr__(self,name):return getattr(self.cur,name)
        def execute(self,sql,params=None):
            if time.monotonic()>deadline:raise TimeoutError('Bounded lab replay deadline exceeded')
            if sql.startswith('select sample_id,received_at,sample'):
                self.pages+=1
                if self.pages%5==1:emit('rebuild_progress',page=self.pages,seconds=round(time.monotonic()-begin,3))
            return self.cur.execute(sql,params)
    with conn.transaction(),conn.cursor() as cur:replay=rebuild_site_rollups(ProgressCursor(cur),weekly,batch_size=1000,max_rows=40000)
    replay_seconds=time.monotonic()-begin;assert replay['processed_samples']==30244
    emit('rebuild_passed',result=replay,seconds=round(replay_seconds,3))
    weekly_read=read(conn,weekly,week_start+timedelta(days=7,hours=1),'year',True);assert weekly_read['house_kwh']==420
    assert conn.execute('select count(*) from hc.energy_site_sample where rollup_version is null').fetchone()[0]==0
    begin=time.monotonic();conn.execute(migration);reapply_seconds=time.monotonic()-begin
    conn.execute('analyze hc.energy_site_sample;analyze hc.energy_site_hour_rollup;analyze hc.energy_site_counter_rollup')
    sizes=conn.execute("select pg_total_relation_size('hc.energy_site_sample'),pg_total_relation_size('hc.energy_site_hour_rollup'),pg_database_size(current_database())").fetchone()
    save('source-fingerprints.json',fingerprints(conn))
    result={'ok':True,'raw_rows':total+1,'annual_reference_hours':hours,'annual_reference_rollup_rows':hours*3,'actual_rebuild_rows':30244,'actual_rebuild_seconds':round(replay_seconds,3),
        'actual_rebuild_house_kwh':weekly_read['house_kwh'],'migration_lock_timeout_seconds':round(lock_seconds,3),'migration_apply_seconds':round(migration_seconds,3),'migration_reapply_seconds':round(reapply_seconds,3),
        'busy_raw_append_seconds':round(fallback_seconds,4),'source_table_bytes':sizes[0],'hour_table_bytes':sizes[1],'database_bytes':sizes[2],'annual_reads':annual_reads,'weekly_read':weekly_read,
        'million_row_application_rebuild_performed':False,'production_changed':False}
    save('source-summary.json',result);emit('source_complete',summary=result)

def restored(conn):
    conn.execute("set timezone='UTC';set statement_timeout='180s'")
    expected=json.loads((OUT/'source-fingerprints.json').read_text());actual=fingerprints(conn);assert actual==expected,'Restored row hashes, grants or indexes differ'
    fixture=json.loads((OUT/'fixture.json').read_text());annual=SiteConfiguration.parse(fixture['annual']);weekly=SiteConfiguration.parse(fixture['weekly'])
    reports=[]
    for config,now in [(annual,fixture['annual_now']),(weekly,fixture['weekly_now'])]:
        conn.execute('set role hc_app')
        try:reports.append(read(conn,config,datetime.fromisoformat(now),'year'))
        finally:conn.execute('reset role')
    for table in ('energy_site_sample','energy_site_revision'):
        assert not conn.execute('select has_table_privilege(%s,%s,%s)',('hc_app','hc.'+table,'UPDATE')).fetchone()[0]
        assert not conn.execute('select has_table_privilege(%s,%s,%s)',('hc_app','hc.'+table,'DELETE')).fetchone()[0]
    result={'ok':True,'all_row_hashes_match':True,'grants_match':True,'indexes_match':True,'hc_app_readers':reports,'source_append_only':True,'new_cluster_restore':True,'production_changed':False}
    save('restore-summary.json',result);emit('restore_verification_passed',summary=result)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('phase',choices=('source','restored'));args=parser.parse_args()
    expected=json.loads(Path('/checks/source-checksums.json').read_text())
    assert all(hashlib.sha256(Path('/src',n).read_bytes()).hexdigest()==h for n,h in expected.items())
    with psycopg.connect(DSN,autocommit=True) as conn:
        if args.phase=='source':source(conn)
        else:restored(conn)

if __name__=='__main__':main()
