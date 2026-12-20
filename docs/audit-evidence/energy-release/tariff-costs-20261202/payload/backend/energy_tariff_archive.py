"""Append-only server-calculated cost archives with immutable daily input pins.

Only daily_artifacts can be archived; raw observations have no frozen snapshot.
No device commands, invoice claim, implicit tariff or latest-day selection.
"""
import json
from uuid import UUID, uuid4
from psycopg.types.json import Jsonb
from energy_tariff_model import _hash, _dt, _time
from energy_tariff_store import _transaction, _text, _int, TariffStoreError
from energy_tariff_annual import validate_manifest

ALGORITHM='p1-daily-net-cost-archive-v1'
FINGERPRINT_KEYS='schema mode request_sha256 snapshot_ref input_ref manifest estimate evidence can_issue_energy_commands'.split()


def preview_fingerprint(preview):
    # generated_at is response time, never an input or a pricing change.
    return _hash({key:preview[key] for key in FINGERPRINT_KEYS})


def uuid_text(value):
    if type(value) is not str:raise TariffStoreError('request_uuid_required')
    try:return str(UUID(value))
    except ValueError:raise TariffStoreError('request_uuid_required') from None


def _digest(value):
    if type(value) is not str or len(value)!=64 or any(c not in '0123456789abcdef' for c in value):
        raise TariffStoreError('archive_fingerprint_required')
    return value


def _record(row):
    doc=row['document']
    try:
        if set(doc)!=set('schema algorithm request preview fingerprint'.split()):raise ValueError()
        p=doc['preview'];ref=p['snapshot_ref'];manifest=validate_manifest(p['manifest'])
        if (doc['schema']!='hc.energy.cost.archive.v1' or doc['algorithm']!=ALGORITHM
            or _hash(doc)!=row['document_sha256'] or preview_fingerprint(p)!=doc['fingerprint']
            or p['mode']!='daily_artifacts' or p['persisted'] is not False
            or p['can_issue_energy_commands'] is not False or ref['contract_id']!=row['contract_id']
            or ref['revision']!=row['tariff_revision'] or p['input_ref']['source_revision']!=_hash(manifest)
            or doc['request']['mode']!='daily_artifacts'):
            raise ValueError()
    except (ValueError,TypeError,KeyError,AttributeError):
        raise TariffStoreError('stored_cost_archive_integrity_failed',500) from None
    return dict(schema='hc.energy.cost.archive.record.v1',contract_id=row['contract_id'],
        result_id=str(row['result_id']),request_id=str(row['request_id']),request_sha256=row['request_sha256'],
        document_sha256=row['document_sha256'],document=doc,actor=row['actor'],reason=row['reason'],
        created_at=row['created_at'].isoformat(),persisted=True,can_issue_energy_commands=False)


class CostArchives:
    def __init__(self,connection):self.connection=connection

    def find_request(self,contract_id,request_id,request_sha256):
        with _transaction(self.connection) as conn:
            with conn.cursor() as cur:
                cur.execute('set transaction read only')
                cur.execute("set local statement_timeout='3s'")
                cur.execute('select * from hc.energy_tariff_cost_result where contract_id=%s and request_id=%s',
                            (contract_id,request_id))
                row=cur.fetchone()
        if row is None:return None
        if row['request_sha256']!=request_sha256:raise TariffStoreError('archive_request_reused',409)
        return _record(row)

    def put(self,contract_id,request_id,request_sha256,document,*,actor,reason):
        # Called only by ArchiveService with freshly server-calculated evidence.
        contract_id=_text(contract_id,'contract_id');request_id=uuid_text(request_id)
        actor=_text(actor,'actor');reason=_text(reason,'reason',500);_digest(request_sha256)
        if len(json.dumps(document,ensure_ascii=False).encode())>2_000_000:raise TariffStoreError('archive_document_limit',413)
        document_sha256=_hash(document)
        with _transaction(self.connection) as conn:
            with conn.cursor() as cur:
                cur.execute('set transaction isolation level read committed')
                cur.execute("set local lock_timeout='1500ms'")
                cur.execute("set local statement_timeout='5s'")
                cur.execute("select pg_advisory_xact_lock(hashtextextended('hc.cost.archive:' || %s,0))",(contract_id+':'+request_id,))
                cur.execute('select * from hc.energy_tariff_cost_result where contract_id=%s and request_id=%s',(contract_id,request_id))
                row=cur.fetchone()
                if row is not None:
                    if row['request_sha256']!=request_sha256:raise TariffStoreError('archive_request_reused',409)
                else:
                    cur.execute('''insert into hc.energy_tariff_cost_result
                        (contract_id,result_id,request_id,tariff_revision,request_sha256,document_sha256,document,actor,reason)
                        values(%s,%s,%s,%s,%s,%s,%s,%s,%s) returning *''',
                        (contract_id,str(uuid4()),request_id,document['preview']['snapshot_ref']['revision'],
                         request_sha256,document_sha256,Jsonb(document),actor,reason))
                    row=cur.fetchone()
                return _record(row)

    def get(self,contract_id,result_id):
        contract_id=_text(contract_id,'contract_id');result_id=uuid_text(result_id)
        with _transaction(self.connection) as conn:
            with conn.cursor() as cur:
                cur.execute('set transaction read only');cur.execute("set local statement_timeout='3s'")
                cur.execute('select * from hc.energy_tariff_cost_result where contract_id=%s and result_id=%s',(contract_id,result_id))
                row=cur.fetchone()
        if row is None:raise TariffStoreError('cost_archive_not_found',404)
        return _record(row)

    def history(self,contract_id,*,limit=20,before=None):
        contract_id=_text(contract_id,'contract_id');_int(limit,1,100)
        stamp=key=None
        if before is not None:
            if type(before) is not dict or set(before)!=set(('created_at','result_id')):raise TariffStoreError('archive_cursor')
            try:stamp=_dt(_time(before['created_at']))
            except (ValueError,TypeError):raise TariffStoreError('archive_cursor') from None
            key=uuid_text(before['result_id'])
        with _transaction(self.connection) as conn:
            with conn.cursor() as cur:
                cur.execute('set transaction isolation level repeatable read read only')
                cur.execute("set local statement_timeout='3s'")
                cur.execute('''select result_id,created_at,document_sha256,actor,reason from hc.energy_tariff_cost_result where contract_id=%s
                    and (%s::timestamptz is null or (created_at,result_id)<(%s::timestamptz,%s::uuid))
                    order by created_at desc,result_id desc limit %s''',(contract_id,stamp,stamp,key,limit+1))
                rows=cur.fetchall()
        # History returns metadata only, not 100 multi-megabyte documents.
        records=[dict(result_id=str(r['result_id']),created_at=r['created_at'].isoformat(),
                      document_sha256=r['document_sha256'],actor=r['actor'],reason=r['reason']) for r in rows[:limit]]
        return dict(records=records,next_before={k:records[-1][k] for k in ('created_at','result_id')} if len(rows)>limit else None)


class ArchiveService:
    def __init__(self,cost_service,archives):self.cost_service=cost_service;self.archives=archives

    def save(self,contract_id,data,*,actor):
        if type(data) is not dict or set(data)!=set('preview_request expected_fingerprint request_id reason'.split()):
            raise TariffStoreError('request_fields')
        contract_id=_text(contract_id,'contract_id');actor=_text(actor,'actor');reason=_text(data['reason'],'reason',500)
        rid=uuid_text(data['request_id']);expected=_digest(data['expected_fingerprint'])
        request=data['preview_request']
        if type(request) is not dict or request.get('mode')!='daily_artifacts':raise TariffStoreError('archive_requires_pinned_daily_input',422)
        request_sha=_hash(dict(contract_id=contract_id,request=request,expected_fingerprint=expected,actor=actor,reason=reason))
        previous=self.archives.find_request(contract_id,rid,request_sha)
        if previous is not None:return previous
        preview=self.cost_service.preview(contract_id,request)
        actual=preview_fingerprint(preview)
        if actual!=expected:raise TariffStoreError('archive_preview_changed',409)
        doc=dict(schema='hc.energy.cost.archive.v1',algorithm=ALGORITHM,request=request,preview=preview,fingerprint=actual)
        return self.archives.put(contract_id,rid,request_sha,doc,actor=actor,reason=reason)

    def verify(self,contract_id,result_id):
        record=self.archives.get(contract_id,result_id);doc=record['document']
        # Explicit verification; a read never silently replaces the saved result.
        current=self.cost_service.preview(contract_id,doc['request'])
        return dict(schema='hc.energy.cost.archive.verification.v1',result_id=record['result_id'],
            document_sha256=record['document_sha256'],matches=preview_fingerprint(current)==doc['fingerprint'],
            archived_fingerprint=doc['fingerprint'],recomputed_fingerprint=preview_fingerprint(current),
            persisted=False,can_issue_energy_commands=False)
