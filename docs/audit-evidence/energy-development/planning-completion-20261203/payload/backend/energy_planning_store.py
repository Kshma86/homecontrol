"""Immutable, idempotent archives for exactly two calculation-only tasks."""
from uuid import UUID
import json
from psycopg.types.json import Jsonb
from energy_consumer_simulation import fingerprint
from energy_workbench_store import Conflict


def checked(row):
    doc=row['document']
    if (fingerprint(doc)!=row['document_sha256'] or doc.get('schema')!='hc.energy.joint.plan.v1'
        or doc.get('model_version')!='joint-planning-completion-v1'
        or doc['simulation']['entity_ids']!=[row['entity_low'],row['entity_high']]
        or doc['simulation'].get('planning_only') is not True
        or doc['simulation'].get('can_issue_energy_commands') is not False):raise ValueError('joint_archive_integrity')
    return dict(plan_id=str(row['plan_id']),document=doc,document_sha256=row['document_sha256'],created_at=row['created_at'].isoformat())


class JointPlanStore:
    def __init__(self,connection):self.connection=connection
    def get(self,plan_id):
        identity=str(UUID(plan_id))
        with self.connection() as c:
            c.execute('set transaction read only');c.execute("set local statement_timeout='3s'")
            row=c.execute('select * from hc.energy_joint_plan where plan_id=%s',(identity,)).fetchone()
        if not row:raise ValueError('joint_plan_not_found')
        return checked(row)
    def replay(self,request_id,request,actor):
        
        if type(request_id) is not str or len(request_id)>36:raise ValueError('joint_request_uuid')
        identity=str(UUID(request_id))
        with self.connection() as c:
            c.execute('set transaction read only');c.execute("set local statement_timeout='3s'")
            row=c.execute('select * from hc.energy_joint_plan where plan_id=%s',(identity,)).fetchone()
        if row is None:return None
        if row['request_sha256']!=fingerprint(request) or row['actor']!=actor:raise Conflict('joint_request_id_reused')
        return checked(row)
    def append(self,request_id,request,document,actor):
        
        if type(request_id) is not str or len(request_id)>36:raise ValueError('joint_request_uuid')
        identity=str(UUID(request_id));ids=document['simulation']['entity_ids']
        if len(ids)!=2 or ids!=sorted(set(ids)) or any(type(i) is not int or i<=0 for i in ids):raise ValueError('joint_archive_entities')
        if type(actor) is not str or not 1<=len(actor)<=160:raise ValueError('joint_archive_actor')
        if len(json.dumps(document,ensure_ascii=False,allow_nan=False).encode())>900000:raise ValueError('joint_archive_size')
        with self.connection() as c:
            c.execute("set local lock_timeout='1500ms'");c.execute("set local statement_timeout='5s'")
            c.execute("select pg_advisory_xact_lock(hashtextextended('hc.energy.joint:'||%s,0))",(identity,))
            previous=c.execute('select * from hc.energy_joint_plan where plan_id=%s',(identity,)).fetchone()
            if previous:
                if previous['request_sha256']!=fingerprint(request) or previous['actor']!=actor:raise Conflict('joint_request_id_reused')
                return checked(previous)
            row=c.execute('insert into hc.energy_joint_plan(plan_id,entity_low,entity_high,document,document_sha256,request_sha256,actor) values(%s,%s,%s,%s,%s,%s,%s) returning *',(identity,*ids,Jsonb(document),fingerprint(document),fingerprint(request),actor)).fetchone()
        return checked(row)
    def history(self,ids,*,before=None,limit=10):
        if len(ids)!=2 or ids!=sorted(set(ids)) or any(type(i) is not int or i<=0 for i in ids):raise ValueError('joint_archive_entities')
        if type(limit) is not int or not 1<=limit<=20:raise ValueError('joint_archive_limit')
        cursor=None
        if before:
            pinned=self.get(before)
            if pinned['document']['simulation']['entity_ids']!=ids:raise ValueError('joint_archive_cursor_pair')
            cursor=(pinned['created_at'],pinned['plan_id'])
        with self.connection() as c:
            c.execute('set transaction read only');c.execute("set local statement_timeout='3s'")
            rows=c.execute('select * from hc.energy_joint_plan where entity_low=%s and entity_high=%s and (%s::timestamptz is null or (created_at,plan_id)<(%s::timestamptz,%s::uuid)) order by created_at desc,plan_id desc limit %s',(*ids,cursor[0] if cursor else None,cursor[0] if cursor else None,cursor[1] if cursor else None,limit+1)).fetchall()
        records=[checked(r) for r in rows[:limit]]
        return dict(plans=[dict(plan_id=r['plan_id'],document_sha256=r['document_sha256'],created_at=r['created_at'],simulation=r['document']['simulation']) for r in records],next_before=records[-1]['plan_id'] if len(rows)>limit else None)
