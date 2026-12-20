"""Bounded read-only historical forecast input, no remote calls or app startup."""
from datetime import datetime,timedelta,timezone
import threading
import time
from energy_history_service import EnergyHistoryService,COUNTER_GAP
from energy_forecast import project,number


class ForecastProvider:
    def __init__(self,connection,clock=None):
        self.connection=connection;self.clock=clock or (lambda:datetime.now(timezone.utc))
        self.lock=threading.Lock();self.cached=None;self.until=0

    def __call__(self):
        with self.lock:
            if self.cached and time.monotonic()<self.until:return self.cached
            now=self.clock();records=[]
            with self.connection() as conn:
                conn.execute('set transaction isolation level repeatable read read only')
                conn.execute("set local statement_timeout='3s'")
                def fetch(sql,params=()):
                    # Historical full hours need a saved right-hand anchor.
                    # Never read past the real observation clock; existing gap,
                    # reset and provenance rules still decide admissible pairs.
                    if 'from hc.measurement' in sql:
                        params=(*params[:-1],min(now,bucket_end+timedelta(seconds=COUNTER_GAP)))
                    elif 'from hc.utility_p1_sample_with_provenance' in sql:
                        params=(*params[:-1],min(now,bucket_end+timedelta(seconds=360)))
                    with conn.cursor() as cursor:
                        cursor.execute(sql,params);rows=cursor.fetchmany(40001)
                    if len(rows)>40000:raise ValueError('forecast_history_row_limit')
                    # Individual loads are intentionally not summed to pretend
                    # whole-house demand. Only the single configured PV and P1
                    # grid enter this forecast input.
                    if 'select e.id entity_id' in sql:rows=[row for row in rows if row['role']=='production']
                    return rows
                anchor=now.astimezone(timezone.utc).replace(minute=0,second=0,microsecond=0)
                for age in range(3):
                    bucket_end=anchor-timedelta(days=age)
                    cutoff=bucket_end-timedelta(microseconds=1)
                    payload=EnergyHistoryService(fetch,now=lambda cutoff=cutoff:cutoff).build()
                    sources={key:[s for s in payload['series'] if s['role']==key] for key in ('grid_import','grid_export','production')}
                    for index,start in enumerate(payload['hours']):
                        beginning=datetime.fromisoformat(start);row=dict(start=start,end=(beginning+timedelta(hours=1)).isoformat())
                        for key,series in sources.items():
                            row[key]=(dict(kwh=series[0]['values_kwh'][index],coverage=series[0]['coverage'][index])
                                      if len(series)==1 else None)
                        channels=[row[key] for key in ('grid_import','grid_export','production')]
                        row['household']=None
                        if all(item is not None and number(item['kwh']) and number(item['coverage']) for item in channels):
                            imp,exp,pv=channels;house=imp['kwh']-exp['kwh']+pv['kwh']
                            if house>=0:row['household']=dict(kwh=house,coverage=min(item['coverage'] for item in channels))
                        records.append(row)
            result=project(records,now=now.isoformat())
            result['history_window']=dict(start=(anchor-timedelta(hours=72)).isoformat(),end=anchor.isoformat(),hours=72,basis='last_completed_utc_hours')
            self.cached=result;self.until=time.monotonic()+300
            return result
