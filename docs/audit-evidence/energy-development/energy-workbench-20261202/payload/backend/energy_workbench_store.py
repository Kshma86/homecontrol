"""Append-only per-consumer recommendation/session/outcome stream."""
from uuid import UUID
from psycopg.types.json import Jsonb
from energy_consumer_simulation import fingerprint


class Conflict(ValueError):pass


class WorkbenchStore:
    def __init__(self,connection):self.connection=connection

    def replay(self,entity_id,request_id,kind,revision,input_sha256):
        key=str(UUID(request_id))
        with self.connection() as conn:
            conn.execute('set transaction read only')
            row=conn.execute('select * from hc.energy_workbench_event where entity_id=%s and request_id=%s',(entity_id,key)).fetchone()
        if not row:return None
        if (row['kind']!=kind or row['base_revision']!=revision or fingerprint(row['document'])!=row['document_sha256']
                or row['document'].get('operation_input_sha256')!=input_sha256):raise Conflict('request_id_reused')
        return dict(revision=row['revision'],kind=kind,document=row['document'],document_sha256=row['document_sha256'])

    def history(self,entity_id,limit=20):
        if type(entity_id) is not int or entity_id<=0:raise ValueError('entity_id_required')
        if type(limit) is not int or not 1<=limit<=100:raise ValueError('history_limit')
        with self.connection() as conn:
            conn.execute('set transaction read only')
            conn.execute("set local statement_timeout='3s'")
            rows=conn.execute('select revision,kind,document,document_sha256,created_at from hc.energy_workbench_event where entity_id=%s order by revision desc limit %s',(entity_id,limit)).fetchall()
        for row in rows:
            if fingerprint(row['document'])!=row['document_sha256']:raise ValueError('stored_event_integrity')
        return [dict(row,created_at=row['created_at'].isoformat()) for row in rows]

    def append(self,entity_id,revision,kind,document,*,actor,request_id):
        if type(entity_id) is not int or entity_id<=0 or type(revision) is not int or revision<0:raise ValueError('invalid_revision')
        if kind not in ('recommendation','session','outcome'):raise ValueError('invalid_event_kind')
        if type(actor) is not str or not actor.strip() or len(actor)>160:raise ValueError('actor_required')
        key=str(UUID(request_id));sha=fingerprint(document)
        with self.connection() as conn:
            conn.execute("set local lock_timeout='1500ms'")
            conn.execute("set local statement_timeout='5s'")
            conn.execute("select pg_advisory_xact_lock(hashtextextended('hc.energy.workbench:'||%s::text,0))",(entity_id,))
            previous=conn.execute('select * from hc.energy_workbench_event where entity_id=%s and request_id=%s',(entity_id,key)).fetchone()
            if previous:
                if previous['document_sha256']!=sha or previous['kind']!=kind or previous['base_revision']!=revision:raise Conflict('request_id_reused')
                return dict(revision=previous['revision'],kind=kind,document=previous['document'],document_sha256=sha)
            latest=conn.execute('select coalesce(max(revision),0) as revision from hc.energy_workbench_event where entity_id=%s',(entity_id,)).fetchone()['revision']
            if latest!=revision:raise Conflict('revision_conflict')
            conn.execute('insert into hc.energy_workbench_event(entity_id,revision,base_revision,kind,document,document_sha256,actor,request_id) values(%s,%s,%s,%s,%s,%s,%s,%s)',
                         (entity_id,revision+1,revision,kind,Jsonb(document),sha,actor,key))
        return dict(revision=revision+1,kind=kind,document=document,document_sha256=sha)
