"""Disposable PostgreSQL integration checks, never production DSNs."""
import os,json,copy
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
import psycopg
from psycopg.rows import dict_row
from energy_planning_store import JointPlanStore,checked
from energy_workbench_store import Conflict
from energy_consumer_simulation import fingerprint
from db_runtime import DatabaseRuntime
owner=lambda:psycopg.connect(os.environ['LAB_OWNER_DSN'],row_factory=dict_row)
db=DatabaseRuntime(os.environ['LAB_DSN']);store=JointPlanStore(lambda:db.conn(dict_row))
with owner() as c:
 row=c.execute('select * from hc.energy_joint_plan limit 1').fetchone();assert row
 base=checked(row);before=c.execute("select count(*) as n from hc.energy_workbench_event where kind='session'").fetchone()['n']
for statement in ('update hc.energy_joint_plan set actor=actor','delete from hc.energy_joint_plan','truncate hc.energy_joint_plan'):
 try:
  with db.conn() as c:c.execute(statement)
  raise AssertionError('runtime mutation allowed')
 except psycopg.errors.InsufficientPrivilege:pass
 try:
  with owner() as c:c.execute(statement)
  raise AssertionError('owner mutation allowed')
 except psycopg.errors.ObjectNotInPrerequisiteState:pass
bad=copy.deepcopy(row);bad['document']['simulation']['recommended']['load_kwh']=99
try:checked(bad);raise AssertionError('tamper accepted')
except ValueError:pass
identity=str(uuid4());request=dict(test='concurrent_idempotent_archive')
with ThreadPoolExecutor(max_workers=6) as pool:
 results=list(pool.map(lambda _:store.append(identity,request,base['document'],'lab'),range(12)))
assert len({r['plan_id'] for r in results})==1
try:store.append(identity,dict(test='changed_request'),base['document'],'lab');raise AssertionError('request reused')
except Conflict:pass
page=store.history(base['document']['simulation']['entity_ids'],limit=1);assert page['next_before'];second=store.history(base['document']['simulation']['entity_ids'],limit=1,before=page['next_before']);assert len(second['plans'])==1 and second['plans'][0]['plan_id']!=page['plans'][0]['plan_id']
with owner() as c:
 count=c.execute('select count(*) as n from hc.energy_joint_plan').fetchone()['n'];assert count==2
 assert c.execute("select count(*) as n from hc.energy_workbench_event where kind='session'").fetchone()['n']==before==0
 assert c.execute("select has_table_privilege('hc_app','hc.energy_joint_plan','SELECT') and has_table_privilege('hc_app','hc.energy_joint_plan','INSERT') as ok").fetchone()['ok']
print(json.dumps(dict(ok=True,plans=count,concurrent_retries=12,unique_concurrent_rows=1,request_reuse_rejected=True,keyset_pagination=True,tamper_detected=True,runtime_and_owner_mutation_blocked=True,sessions=0)))
