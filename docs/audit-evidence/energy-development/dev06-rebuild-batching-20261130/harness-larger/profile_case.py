"""Synthetic weekly replay: per-category SQL wall time and exact output hashes."""
import collections,hashlib,json,time
from datetime import datetime,timezone
from pathlib import Path
import psycopg
from scale_case import DSN,OUT,TZ,make_config,seed,sample,save,read
from energy_site_storage import store_site_samples
from energy_site_aggregation import rebuild_site_rollups

def digest(conn,table,order,columns='t.*'):
    h=hashlib.sha256();count=0
    with conn.cursor() as cur:
        with cur.copy('copy (select row_to_json(s)::text from (select '+columns+' from hc.'+table+' t order by '+order+') s) to stdout') as output:
            for block in output:
                h.update(bytes(block));count+=bytes(block).count(b'\n')
    return dict(rows=count,sha256=h.hexdigest())

def main():
    checks=json.loads(Path('/checks/source-checksums.json').read_text())
    assert all(hashlib.sha256(Path('/src',n).read_bytes()).hexdigest()==h for n,h in checks.items())
    with psycopg.connect(DSN,autocommit=True) as conn:
        conn.execute('create schema hc;create role hc_app login noinherit;create role hc_lab;grant usage on schema hc to hc_app,hc_lab')
        conn.execute("set timezone='UTC';set statement_timeout='180s'")
        for n in ('080_energy_site_ledger.sql','081_energy_site_hour_rollup.sql'):conn.execute(Path('/src/infra/db',n).read_text())
        start=datetime(2028,1,1,tzinfo=TZ).astimezone(timezone.utc);config=make_config('lab-scale-replay-r2',start)
        rows=seed(conn,config,start,336)
        with conn.transaction(),conn.cursor() as cur:store_site_samples(cur,config,[sample(config,'grid_import',start,30,'0.008333333333333333333333333333')],aggregate=False)
        conn.execute('analyze hc.energy_site_sample')
        before=digest(conn,'energy_site_sample','sample_id','sample_id,sample')
        class Profile:
            def __init__(self,cur):self.cur=cur;self.page=0;self.stats=collections.defaultdict(lambda:dict(calls=0,seconds=0.0));self.slices=[]
            def __getattr__(self,n):return getattr(self.cur,n)
            def execute(self,sql,params=None):
                if sql.startswith('select sample_id,received_at,sample'):
                    self.page+=1
                    if self.page%5==1:
                        event=dict(page=self.page,seconds=round(time.monotonic()-begin,3),sql=json.loads(json.dumps(self.stats)))
                        self.slices.append(event);print(json.dumps(event),flush=True)
                category=('raw_page' if sql.startswith('select sample_id,') else 'counter_read' if sql.startswith('select cursor_state,') else 'counter_write' if sql.startswith('insert into hc.energy_site_counter') else 'hour_write' if sql.startswith('insert into hc.energy_site_hour') else 'marker' if sql.startswith('update hc.energy_site_sample') else 'other')
                t=time.monotonic()
                try:return self.cur.execute(sql,params)
                finally:self.stats[category]['calls']+=1;self.stats[category]['seconds']+=time.monotonic()-t
        begin=time.monotonic()
        with conn.transaction(),conn.cursor() as cur:
            profile=Profile(cur);result=rebuild_site_rollups(profile,config,batch_size=1000,max_rows=70000)
        seconds=time.monotonic()-begin
        after=digest(conn,'energy_site_sample','sample_id','sample_id,sample');assert before==after
        assert rows+1==result['processed_samples']==60484
        output=dict(ok=True,result=result,seconds=seconds,sql=dict(profile.stats),progress=profile.slices,raw_unchanged=True,raw=after,
                    counters=digest(conn,'energy_site_counter_rollup','revision,source_id,metric,algorithm_version'),hours=digest(conn,'energy_site_hour_rollup','revision,source_id,metric,algorithm_version,bucket_start'),production_changed=False,fixture_days=14)
        from datetime import timedelta
        report=read(conn,config,start+timedelta(days=14,hours=1),'year')
        assert report['house_kwh']==840
        output['native_year_reader']=report
        save('profile.json',output)
if __name__=='__main__':main()
