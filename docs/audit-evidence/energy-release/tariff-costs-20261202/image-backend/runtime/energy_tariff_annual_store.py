"""Daily artifact collector/store. No background job, activation or app imports."""
import json
from datetime import timedelta
from psycopg.types.json import Jsonb
from energy_tariff_model import _dt,_hash
from energy_tariff_p1 import SOURCES,MAX_ROWS,instant
from energy_tariff_p1_provider import COLUMNS
from energy_tariff_store import _transaction
from energy_tariff_annual import build_day,validate_day,validate_manifest,bucket,AnnualError


def _record(row):
    report=validate_day(row['document'])
    if (report['source_id']!=row['source_id'] or report['bucket_start']!=instant(row['bucket_start'])
            or _hash(report)!=row['artifact_sha256']):raise AnnualError('stored_artifact_integrity_failed')
    return dict(report=report,artifact_sha256=row['artifact_sha256'],created_at=row['created_at'].isoformat())


class P1DayCollector:
    def __init__(self,connection):self.connection=connection

    def snapshot(self,source_id,bucket_start):
        start,end=bucket(bucket_start)
        if type(source_id) is not str or source_id not in SOURCES:raise AnnualError('source')
        scan_start=_dt(start)-timedelta(seconds=360)
        with _transaction(self.connection) as conn:
            with conn.cursor() as cur:
                cur.execute('set transaction isolation level repeatable read read only')
                cur.execute("set local statement_timeout='3s'")
                cur.execute(f'''select {COLUMNS} from hc.utility_p1_sample_with_provenance
                    where adapter_key='ada-1' and topic=%s and received_at>=%s and received_at<=%s
                    order by received_at,sample_id limit %s''',
                    (SOURCES[source_id],scan_start,_dt(end),MAX_ROWS+1))
                rows=cur.fetchall()
        if len(rows)>MAX_ROWS:raise AnnualError('day_row_limit')
        return build_day(rows,source_id,start)


class P1DayArtifacts:
    def __init__(self,connection):self.connection=connection

    def put(self,report):
        report=validate_day(report);digest=_hash(report)
        if len(json.dumps(report,ensure_ascii=False).encode())>250000:raise AnnualError('day_document_limit')
        with _transaction(self.connection) as conn:
            with conn.cursor() as cur:
                cur.execute('set transaction isolation level read committed')
                cur.execute("set local lock_timeout='1500ms'")
                cur.execute("set local statement_timeout='5s'")
                cur.execute('''insert into hc.energy_tariff_p1_day(source_id,bucket_start,artifact_sha256,document)
                    values(%s,%s,%s,%s) on conflict(source_id,bucket_start,artifact_sha256) do nothing''',
                    (report['source_id'],_dt(report['bucket_start']),digest,Jsonb(report)))
                cur.execute('''select * from hc.energy_tariff_p1_day
                    where source_id=%s and bucket_start=%s and artifact_sha256=%s''',
                    (report['source_id'],_dt(report['bucket_start']),digest))
                record=_record(cur.fetchone())
        return record

    def read(self,manifest):
        """At most 367 exact PRIMARY KEY lookups, no raw P1 history query.

        Missing pinned artifacts fail. Null day references are explicitly missing
        evidence and do not cause a latest/current artifact to be substituted.
        """
        manifest=validate_manifest(manifest)
        pins=[d for d in manifest['days'] if d['sha256'] is not None]
        if not pins:return []
        with _transaction(self.connection) as conn:
            with conn.cursor() as cur:
                cur.execute('set transaction isolation level repeatable read read only')
                cur.execute("set local statement_timeout='3s'")
                cur.execute('''select d.* from unnest(%s::timestamptz[],%s::text[]) as p(bucket_start,artifact_sha256)
                    join hc.energy_tariff_p1_day d on d.source_id=%s and d.bucket_start=p.bucket_start
                    and d.artifact_sha256=p.artifact_sha256 order by d.bucket_start''',
                    ([_dt(d['bucket_start']) for d in pins],[d['sha256'] for d in pins],manifest['source_id']))
                records=[_record(row) for row in cur.fetchall()]
        if len(records)!=len(pins):raise AnnualError('pinned_day_missing')
        return [r['report'] for r in records]
