"""Full 8760-hour application replay, analytic invariants and new-cluster restore."""
import argparse,collections,hashlib,json,time
from datetime import datetime,timedelta,timezone
from pathlib import Path
import psycopg
from scale_case import DSN,OUT,TZ,RATES,make_config,seed,read,save,emit,fingerprints
from energy_site_aggregation import rebuild_site_rollups

def raw_identity(conn):
    h=hashlib.sha256();count=0
    with conn.cursor() as cur:
        with cur.copy("copy (select encode(sha256(convert_to((to_jsonb(t)-'rollup_version')::text,'UTF8')),'hex') from hc.energy_site_sample t order by sample_id) to stdout") as result:
            for block in result:h.update(bytes(block));count+=bytes(block).count(b'\n')
    return dict(rows=count,sha256=h.hexdigest())

def source(conn):
    conn.execute('create schema hc;create role hc_app login noinherit;create role hc_lab;grant usage on schema hc to hc_app,hc_lab')
    conn.execute("set timezone='UTC';set statement_timeout='180s';set work_mem='64MB'")
    for n in ('080_energy_site_ledger.sql','081_energy_site_hour_rollup.sql'):conn.execute(Path('/src/infra/db',n).read_text())
    year=datetime.now(timezone.utc).year+1;start=datetime(year,1,1,tzinfo=TZ).astimezone(timezone.utc)
    stop=datetime(year+1,1,1,tzinfo=TZ).astimezone(timezone.utc);hours=int((stop-start).total_seconds()//3600)
    assert hours==8760,'Selected non-leap annual profile required'
    config=make_config('lab-annual-actual-replay-r1',start);rows=seed(conn,config,start,hours,annual=True)
    assert rows==1059963,rows
    as_of=stop-timedelta(seconds=1)
    save('fixture.json',dict(configuration=config.document,as_of=as_of.isoformat(),full_hours=hours,raw_rows=rows,grid_cadence_seconds=60,pv_cadence_seconds=3600,derived_rows_seeded=0))
    conn.execute('analyze hc.energy_site_sample')
    before=raw_identity(conn);emit('raw_before_verified',rows=before['rows'])
    try:
        with conn.transaction(),conn.cursor() as cur:rebuild_site_rollups(cur,config,batch_size=1,max_rows=4)
    except ValueError as exc:assert 'budget exceeded' in str(exc)
    else:raise AssertionError('Expected bounded replay rollback')
    assert conn.execute('select count(*) from hc.energy_site_hour_rollup').fetchone()[0]==0
    assert conn.execute('select count(*) from hc.energy_site_counter_rollup').fetchone()[0]==0
    assert conn.execute('select count(*) from hc.energy_site_sample where rollup_version is not null').fetchone()[0]==0
    emit('row_budget_rollback_passed')
    class Profile:
        def __init__(self,cur):self.cur=cur;self.pages=0;self.stats=collections.defaultdict(lambda:dict(calls=0,seconds=0.0));self.progress=[]
        def __getattr__(self,n):return getattr(self.cur,n)
        def execute(self,sql,params=None):
            if time.monotonic()>deadline:raise TimeoutError('Annual replay lab exceeded 1800 seconds')
            if sql.startswith('select sample_id,received_at,sample'):
                self.pages+=1
                if self.pages%4==1:
                    event=dict(page=self.pages,rows_before_page=(self.pages-1)*5000,seconds=round(time.monotonic()-begin,3),sql=json.loads(json.dumps(self.stats)))
                    self.progress.append(event);emit('annual_replay_progress',**event)
                if self.pages in (1,101,201):
                    self.cur.execute('explain (analyze,buffers,format json) '+sql,params);save('page-plan-'+str(self.pages)+'.json',self.cur.fetchone()[0])
            category=('raw_page' if sql.startswith('select sample_id,') else 'counter_read' if sql.startswith('select cursor_state,') else 'counter_write' if sql.startswith('insert into hc.energy_site_counter') else 'hour_write' if sql.startswith('insert into hc.energy_site_hour') else 'marker' if sql.startswith('update hc.energy_site_sample') else 'other')
            t=time.monotonic()
            try:return self.cur.execute(sql,params)
            finally:self.stats[category]['calls']+=1;self.stats[category]['seconds']+=time.monotonic()-t
    begin=time.monotonic();deadline=begin+1800
    with conn.transaction(),conn.cursor() as cur:
        profile=Profile(cur);result=rebuild_site_rollups(profile,config,batch_size=5000,max_rows=1100000)
    elapsed=time.monotonic()-begin;assert result['processed_samples']==rows
    emit('annual_replay_completed',rows=rows,seconds=round(elapsed,3))
    assert raw_identity(conn)==before
    assert conn.execute('select count(*) from hc.energy_site_sample where rollup_version is distinct from 1').fetchone()[0]==0
    totals=conn.execute('select source_id,metric,count(*),sum(energy_kwh),sum(coverage_seconds),bool_or(mixed_context) from hc.energy_site_hour_rollup group by source_id,metric order by source_id,metric').fetchall()
    for source_id,metric,count,energy,coverage,mixed in totals:
        role=next(r for r,c in config.document['channels'].items() if c['source_id']==source_id and c['metric']==metric)
        assert count==hours and energy==RATES[role]*hours and coverage==hours*3600 and not mixed,(role,count,energy,coverage,mixed)
    states=conn.execute('select cursor_state,dirty from hc.energy_site_counter_rollup').fetchall();assert len(states)==3
    assert all(not dirty and all(s[k]==0 for k in ('unknown_origin','unknown_time','excluded_samples')) for s,dirty in states)
    conn.execute('analyze hc.energy_site_sample;analyze hc.energy_site_counter_rollup;analyze hc.energy_site_hour_rollup')
    conn.execute('set role hc_app')
    try:report=read(conn,config,as_of,'year',True)
    finally:conn.execute('reset role')
    assert report['house_kwh']==(hours-1)*2.5 and report['coverage_seconds']==(hours-1)*3600
    save('source-fingerprints.json',fingerprints(conn))
    sizes=conn.execute("select pg_database_size(current_database()),pg_total_relation_size('hc.energy_site_sample'),pg_total_relation_size('hc.energy_site_hour_rollup')").fetchone()
    summary=dict(ok=True,actual_application_replay=True,raw_rows=rows,full_replay_hours=hours,hour_rows=hours*3,raw_unchanged=True,raw_identity=before,replay_seconds=elapsed,sql=dict(profile.stats),progress=profile.progress,totals=totals,reader=report,year_reader_closed_hours=hours-1,year_reader_current_hour_excluded=True,database_bytes=sizes[0],raw_table_bytes=sizes[1],hour_table_bytes=sizes[2],row_budget_rollback=True,production_changed=False,synthetic_profile_only=True)
    save('annual-summary.json',summary);emit('annual_source_passed',rows=rows,replay_seconds=round(elapsed,3),year_reader_seconds=report['read_seconds'])

def restored(conn):
    conn.execute("set timezone='UTC';set statement_timeout='180s'")
    actual=fingerprints(conn);expected=json.loads((OUT/'source-fingerprints.json').read_text());assert actual==expected
    from energy_site_contract import SiteConfiguration
    fixture=json.loads((OUT/'fixture.json').read_text());config=SiteConfiguration.parse(fixture['configuration'])
    conn.execute('set role hc_app')
    try:report=read(conn,config,datetime.fromisoformat(fixture['as_of']),'year')
    finally:conn.execute('reset role')
    assert report['house_kwh']==21897.5
    assert not conn.execute("select has_table_privilege('hc_app','hc.energy_site_sample','UPDATE') or has_table_privilege('hc_app','hc.energy_site_sample','DELETE')").fetchone()[0]
    save('restore-summary.json',dict(ok=True,new_cluster_restore=True,all_four_table_hashes_grants_indexes_match=True,raw_append_only=True,reader=report,production_changed=False))

def main():
    p=argparse.ArgumentParser();p.add_argument('phase',choices=('source','restored'));a=p.parse_args()
    expected=json.loads(Path('/checks/source-checksums.json').read_text());baked=json.loads(Path('/src/.hc-test-source.json').read_text())['source_sha256'];assert baked==expected
    assert all(hashlib.sha256(Path('/src',n).read_bytes()).hexdigest()==h for n,h in expected.items())
    with psycopg.connect(DSN,autocommit=True) as conn:
        if a.phase=='source':source(conn)
        else:restored(conn)
if __name__=='__main__':main()
