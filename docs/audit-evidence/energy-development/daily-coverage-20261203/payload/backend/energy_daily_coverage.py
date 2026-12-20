"""Read-only status of immutable daily P1 evidence; no collection or billing."""
from datetime import datetime,timedelta,timezone
from decimal import Decimal
from energy_tariff_annual import assemble_period,make_manifest,bucket,AnnualError
from energy_tariff_annual_store import _record
from energy_tariff_p1 import SOURCES,instant

STATES=('complete','partial','empty','missing','awaiting_collection','ambiguous','invalid')


def summarize_record(row):
    saved=_record(row);report=saved['report'];start,end=report['bucket_start'],report['bucket_end']
    manifest=make_manifest(report['source_id'],start,end,{start:saved['artifact_sha256']})
    evidence=assemble_period(manifest,[report])['diagnostics'];covered=Decimal(evidence['covered_seconds'])
    if not covered.is_finite() or not 0<=covered<=86400:raise AnnualError('coverage_range')
    return dict(state='complete' if covered==86400 else 'partial' if covered else 'empty',
        artifact_sha256=saved['artifact_sha256'],saved_at=saved['created_at'],
        covered_seconds=evidence['covered_seconds'],coverage_ratio=float(covered/Decimal(86400)),
        known_import_kwh=evidence['known_import_kwh'] if covered else None,
        known_export_kwh=evidence['known_export_kwh'] if covered else None,
        rows_examined=report['rows_examined'],segments=len(report['segments']),issues=report['issues'],
        boundary_edges_excluded=evidence['boundary_edges_excluded'])


class DailyCoverage:
    def __init__(self,connection,clock=None):
        self.connection=connection;self.clock=clock or (lambda:datetime.now(timezone.utc))

    def __call__(self,*,source=None,days=7):
        source=next(iter(SOURCES)) if source is None else source
        if type(source) is not str or source not in SOURCES:raise ValueError('daily_source')
        if type(days) is not int or not 1<=days<=31:raise ValueError('daily_days')
        now=self.clock().astimezone(timezone.utc);end=now.replace(hour=0,minute=0,second=0,microsecond=0);start=end-timedelta(days=days)
        with self.connection() as conn:
            conn.execute('set transaction isolation level repeatable read read only')
            conn.execute("set local statement_timeout='3s'")
            counts=conn.execute('select bucket_start,count(*) as variants,\n              case when count(*)=1 then min(artifact_sha256) end as artifact_sha256\n              from hc.energy_tariff_p1_day where source_id=%s and bucket_start>=%s and bucket_start<%s\n              group by bucket_start order by bucket_start',(source,start,end)).fetchmany(days+1)
            if len(counts)>days:raise ValueError('daily_bucket_limit')
            known={}
            for row in counts:
                key=instant(row['bucket_start']);bucket(key)
                if key in known or not start<=datetime.fromisoformat(key.replace('Z','+00:00'))<end:raise ValueError('daily_bucket_shape')
                known[key]=row
            pins=[row for row in counts if row['variants']==1]
            records=[]
            if pins:
                records=conn.execute('select d.* from unnest(%s::timestamptz[],%s::text[]) as p(bucket_start,artifact_sha256)\n                  join hc.energy_tariff_p1_day d on d.source_id=%s and d.bucket_start=p.bucket_start\n                  and d.artifact_sha256=p.artifact_sha256 order by d.bucket_start',
                    ([row['bucket_start'] for row in pins],[row['artifact_sha256'] for row in pins],source)).fetchmany(days+1)
                if len(records)>days:raise ValueError('daily_record_limit')
        grouped={}
        for row in records:grouped.setdefault(instant(row['bucket_start']),[]).append(row)
        result=[];summary={key:0 for key in STATES}
        for index in range(days):
            beginning=start+timedelta(days=index);finish=beginning+timedelta(days=1);key=instant(beginning)
            count=known.get(key);variants=count['variants'] if count else 0
            item=dict(day=key[:10],start=key,end=instant(finish),variants=variants,artifact_sha256=None,
                saved_at=None,covered_seconds=None,coverage_ratio=None,known_import_kwh=None,known_export_kwh=None)
            if not count:item['state']='awaiting_collection' if now<finish+timedelta(hours=1) else 'missing'
            elif variants!=1:item['state']='ambiguous'
            elif len(grouped.get(key,[]))!=1:item['state']='invalid'
            else:
                try:
                    row=grouped[key][0]
                    if row['source_id']!=source or row['artifact_sha256']!=count['artifact_sha256']:raise AnnualError('record_identity')
                    item.update(summarize_record(row))
                except (ValueError,TypeError,KeyError,AttributeError):item['state']='invalid'
            summary[item['state']]+=1;result.append(item)
        return dict(schema='hc.energy.daily.coverage.v1',source_id=source,source_options=list(SOURCES),generated_at=instant(now),
            period=dict(start=instant(start),end=instant(end),days=days,timezone='UTC'),days=result,summary=summary,
            time_basis='receipt_observation_intervals',physical_time_verified=False,publisher_identity_verified=False,
            monetary_estimate=False,can_collect=False,can_issue_energy_commands=False)
