"""Explicit, bounded completed-UTC-day collection. No scheduler or startup job.

Plan is pure; applying requires the exact plan hash. Each day is committed
independently, immutable variants are retained; a failure stops with progress.
"""
from datetime import datetime, timezone, timedelta
from energy_tariff_model import _dt, _time, _hash
from energy_tariff_annual import bucket, AnnualError
from energy_tariff_p1 import SOURCES

MAX_DAYS=31


class DayCollection:
    def __init__(self,collector,artifacts,*,clock=None):
        self.collector=collector;self.artifacts=artifacts
        self.clock=clock or (lambda:datetime.now(timezone.utc).isoformat())

    def plan(self,source_id,start,end):
        if type(source_id) is not str or source_id not in SOURCES:raise AnnualError('source')
        start=bucket(start)[0];end=bucket(end)[0]
        a,b=_dt(start),_dt(end)
        days=(b-a).days
        if not 1<=days<=MAX_DAYS:raise AnnualError('collection_period_limit')
        now=_dt(_time(self.clock()));today=now.replace(hour=0,minute=0,second=0,microsecond=0)
        if b>today:raise AnnualError('collection_requires_completed_utc_days')
        plan=dict(schema='hc.energy.p1.collection.plan.v1',algorithm='completed-utc-day-collection-v1',
            source_id=source_id,start=start,end=end,
            days=[_time((a+timedelta(days=i)).isoformat()) for i in range(days)],
            max_days=MAX_DAYS,append_only=True,can_issue_energy_commands=False)
        return dict(plan=plan,plan_sha256=_hash(plan),production_changed=False)

    def apply(self,source_id,start,end,expected_plan_sha256):
        planned=self.plan(source_id,start,end)
        if type(expected_plan_sha256) is not str or expected_plan_sha256!=planned['plan_sha256']:
            raise AnnualError('collection_plan_mismatch')
        done=[]
        for day in planned['plan']['days']:
            try:
                report=self.collector.snapshot(source_id,day)
                stored=self.artifacts.put(report)
                done.append(dict(bucket_start=day,sha256=stored['artifact_sha256'],rows_examined=report['rows_examined']))
            except Exception:
                # No DSN, raw exception or unsupported all-or-nothing claim.
                return dict(ok=False,schema='hc.energy.p1.collection.execution.v1',
                    plan_sha256=planned['plan_sha256'],completed=done,failed_day=day,
                    error='day_collection_failed',retry_safe=True,can_issue_energy_commands=False)
        return dict(ok=True,schema='hc.energy.p1.collection.execution.v1',
            plan_sha256=planned['plan_sha256'],completed=done,retry_safe=True,can_issue_energy_commands=False)
