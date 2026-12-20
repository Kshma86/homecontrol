"""Server-owned cost preview inputs and bounded daily-artifact catalogue.

No startup queries, background collection, default tariff/source, or device IO.
The HTTP adapter supplies the existing trusted operator boundary separately.
"""
from datetime import datetime,timezone
from energy_tariff_model import calculate,_hash,_time,_dt
from energy_tariff_store import _transaction
from energy_tariff_p1 import period as raw_period,SOURCES,MAX_ROWS,MAX_PERIOD_SECONDS
from energy_tariff_annual import make_manifest,validate_manifest,estimate_net_period,bucket,AnnualError
from energy_tariff_store import TariffStoreError,_text,_int


def fields(value,keys):
    if type(value) is not dict or set(value)!=set(keys.split()):raise TariffStoreError('request_fields')


def hash_value(value):
    if type(value) is not str or len(value)!=64 or any(c not in '0123456789abcdef' for c in value):
        raise TariffStoreError('tariff_sha256_required')
    return value


class DayCatalogue:
    def __init__(self,connection):self.connection=connection

    def list(self,request):
        fields(request,'source_id start end limit after')
        manifest=make_manifest(request['source_id'],request['start'],request['end'],{})
        _int(request['limit'],1,100)
        days=manifest['days'];first=days[0]['bucket_start'];stop=bucket(days[-1]['bucket_start'])[1]
        after=request['after'];after_day=after_hash=None
        if after is not None:
            fields(after,'bucket_start sha256');after_day=bucket(after['bucket_start'])[0]
            after_hash=hash_value(after['sha256'])
            if not _dt(first)<=_dt(after_day)<_dt(stop):raise TariffStoreError('catalogue_cursor_outside_period')
        with _transaction(self.connection) as conn:
            with conn.cursor() as cur:
                cur.execute('set transaction isolation level repeatable read read only')
                cur.execute("set local statement_timeout='3s'")
                cur.execute('''select source_id,bucket_start,artifact_sha256,created_at,
                    jsonb_array_length(document->'segments') as segments,
                    (document->>'rows_examined')::integer as rows_examined
                    from hc.energy_tariff_p1_day where source_id=%s and bucket_start>=%s and bucket_start<%s
                    and (%s::timestamptz is null or (bucket_start,artifact_sha256)>(%s::timestamptz,%s::text))
                    order by bucket_start,artifact_sha256 limit %s''',
                    (manifest['source_id'],_dt(first),_dt(stop),_dt(after_day) if after_day else None,
                     _dt(after_day) if after_day else None,after_hash,request['limit']+1))
                rows=cur.fetchall()
        selected=rows[:request['limit']]
        items=[dict(bucket_start=_time(r['bucket_start'].isoformat()),sha256=r['artifact_sha256'],
                    created_at=r['created_at'].isoformat(),segments=r['segments'],rows_examined=r['rows_examined']) for r in selected]
        return dict(schema='hc.energy.cost.days.v1',source_id=manifest['source_id'],start=manifest['start'],end=manifest['end'],
                    artifacts=items,next_after=dict(bucket_start=items[-1]['bucket_start'],sha256=items[-1]['sha256']) if len(rows)>request['limit'] else None,
                    selection_policy='explicit_hash_per_day',raw_p1_rows_read=0)


class CostService:
    def __init__(self,tariffs,raw_provider,day_store,*,clock=None):
        self.tariffs,self.raw_provider,self.day_store=tariffs,raw_provider,day_store
        self.clock=clock or (lambda:datetime.now(timezone.utc).isoformat())

    def preview(self,contract_id,request):
        contract_id=_text(contract_id,'contract_id')
        if type(request) is not dict:raise TariffStoreError('request_fields')
        mode=request.get('mode')
        keys='mode source_id start end tariff_revision tariff_sha256'
        if mode=='daily_artifacts':keys+=' daily_references'
        elif mode!='raw_p1':raise TariffStoreError('input_mode_required')
        fields(request,keys);_int(request['tariff_revision'],1,2147483647);hash_value(request['tariff_sha256'])
        if mode=='raw_p1':
            start,end=raw_period(request['source_id'],request['start'],request['end']);manifest=None
        else:
            manifest=make_manifest(request['source_id'],request['start'],request['end'],request['daily_references'])
            start,end=manifest['start'],manifest['end']
        record=self.tariffs.resolve(contract_id,start,end,revision=request['tariff_revision'],expected_sha256=request['tariff_sha256'])
        if mode=='raw_p1':
            data=self.raw_provider.snapshot(request['source_id'],start,end)
            result=calculate(record['document'],data['energy_input']);evidence=data['diagnostics']
            source_revision=data['energy_input']['source_revision']
        else:
            if record['document']['settlement_mode']!='net_period':
                raise AnnualError('long_period_gross_requires_tariff_aligned_evidence')
            reports=self.day_store.read(manifest)
            data=estimate_net_period(record['document'],manifest,reports)
            result=data['estimate'];evidence=data['diagnostics'];source_revision=data['manifest_sha256']
        if result['tariff_sha256']!=record['document_sha256']:raise TariffStoreError('calculation_snapshot_mismatch',500)
        canonical={**request,'start':start,'end':end}
        return dict(schema='hc.energy.cost.preview.v1',mode=mode,generated_at=_time(self.clock()),
                    request_sha256=_hash(canonical),persisted=False,
                    snapshot_ref=dict(contract_id=record['contract_id'],revision=record['revision'],document_sha256=record['document_sha256']),
                    input_ref=dict(source_id=request['source_id'],source_revision=source_revision),
                    manifest=manifest,estimate=result,evidence=evidence,can_issue_energy_commands=False)
