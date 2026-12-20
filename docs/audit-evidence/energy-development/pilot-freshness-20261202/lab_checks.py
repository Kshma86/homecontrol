"""Runs INSIDE the disposable backend; publishers are explicit SQL test doubles."""
import copy
from datetime import datetime,timedelta,timezone
import json
import os
import threading
from types import SimpleNamespace
from uuid import uuid4
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from flask import Flask
from db_runtime import DatabaseRuntime
from energy_consumer_context import ConsumerContextProvider
from energy_consumer_constraints import ConsumerConstraintDrafts
from energy_consumer_profiles import build_consumer_profiles
from energy_consumer_integration import shared_operator
from energy_workbench_store import WorkbenchStore,Conflict
from energy_workbench_api import workflow
from energy_pilot import Pilot
from energy_forecast import project
from energy_shadow_runner import ShadowRunner
from energy_outcome import ConsumptionEvidence
from test_energy_workbench import history,draft

owner=lambda:psycopg.connect(os.environ['LAB_OWNER_DSN'],row_factory=dict_row)
db=DatabaseRuntime(os.environ['LAB_DSN']);connection=lambda:db.conn(dict_row)
clock=[datetime.fromisoformat('2026-12-05T08:10:00+00:00')]
now=lambda:clock[0]
checks=[];published=[]


def observe(entity,value,at):
    meta=dict(retained=False,recv_ts=at.timestamp(),topic_base='lab/zigbee/'+str(entity))
    with owner() as conn:
        conn.execute("insert into hc.entity_state(entity_id,key,ts,v_bool,meta) values(%s,'switch_state',%s,%s,%s) on conflict(entity_id,key) do update set ts=excluded.ts,v_bool=excluded.v_bool,meta=excluded.meta",(entity,at,value,Jsonb(meta)))
        conn.execute("insert into hc.measurement(entity_id,key,ts,v_bool,meta) values(%s,'switch_state',%s,%s,%s)",(entity,at,value,Jsonb(meta)))


provider=ConsumerContextProvider(connection,lambda key,**kwargs:dict(selected_entity_id=None,stored_entity_id=None),lambda row:False,clock=now)
store=WorkbenchStore(connection);drafts=ConsumerConstraintDrafts(connection)
for entity in (7,867):
    observe(entity,True,now()-timedelta(hours=2));observe(entity,False,now()-timedelta(hours=1));observe(entity,False,now())
doc=draft();saved=drafts.save(7,0,doc,actor='synthetic-operator',reason='Laboratory input',request_id=str(uuid4()))
app=Flask(__name__)
forecast=lambda:project(history(),now=now().isoformat())


class Power:
    _scheduler_lock=threading.RLock()
    fail_publish=False
    def command_entity(self,entity):return dict(entity_id=entity,platform='zigbee',entity_name='empty-pilot',topic_base='lab/zigbee/empty')
    def publish_switch(self,row,value,source):
        with owner() as conn:
            intent=conn.execute('select document from hc.energy_workbench_pilot where entity_id=867').fetchone()['document']
        assert intent['state'] in ('start_intent','stop_intent') and intent['dispatch_recorded'] is True
        published.append((row['entity_id'],value,source))
        if self.fail_publish:raise RuntimeError('Synthetic uncertain broker outcome')
        observe(row['entity_id'],value,now()+timedelta(seconds=1))
        return True,'laboratory acknowledgement','lab-only',{}


power=Power();pilot=Pilot(db,lambda:power,provider,867,clock=now)
app.register_blueprint(workflow(drafts,provider,forecast,store,shared_operator,clock=lambda:now().isoformat(),pilot=pilot))
client=app.test_client();headers={'Origin':'http://localhost','X-HC-Constraint-Editor':'1'}
def post(path,body,expected=200,**kwargs):
    response=client.post(path,json=body,headers=kwargs.get('headers',headers))
    assert response.status_code==expected,(response.status_code,response.get_json())
    return response.get_json()

assert client.get('/api/energy-workbench/capabilities').get_json()['live_manager_enabled'] is True
assert client.get('/api/energy-workbench/forecast').get_json()['forecast']['estimated'] is True
read=client.get('/api/energy-workbench/consumers/7').get_json();assert read['context']['profile']['entity_id']==7
fc=forecast();policy=read['readiness']['policy_sha256']
body=dict(revision=1,forecast_sha256=fc['forecast_sha256'],reviewed_policy_sha256=policy)
post('/api/energy-workbench/consumers/7/simulate',body,403,headers={'Origin':'http://evil.example','X-HC-Constraint-Editor':'1'})
post('/api/energy-workbench/consumers/7/simulate',dict(body,profile={'entity_id':867}),400)
result=post('/api/energy-workbench/consumers/7/simulate',body)['simulation'];assert result['status']=='ready'
checks.append('actual_context_draft_forecast_http_simulation_and_origin_boundary')
archive=dict(body,expected_event_revision=0,request_id=str(uuid4()),recommendation_sha256=result['recommendation_sha256'])
a=post('/api/energy-workbench/consumers/7/recommendations',archive)['event'];assert a['revision']==1
clock[0]+=timedelta(seconds=2);observe(7,False,now())
b=post('/api/energy-workbench/consumers/7/recommendations',archive)['event'];assert a==b
post('/api/energy-workbench/consumers/7/recommendations',dict(archive,recommendation_sha256='0'*64),409)
checks.append('recommendation_exact_archive_idempotency_after_context_refresh')
create=dict(recommendation_sha256=result['recommendation_sha256'],expected_event_revision=1,request_id=str(uuid4()))
s=post('/api/energy-workbench/consumers/7/sessions',create)['event'];assert s['document']['mode']=='shadow'
tick=post('/api/energy-workbench/consumers/7/tick',dict(expected_event_revision=2,request_id=str(uuid4())))['event']
assert tick['document']['state']=='planned' and not published
outcome=dict(recommendation_sha256=result['recommendation_sha256'],expected_event_revision=3,request_id=str(uuid4()),note='Synthetic observation, not verified savings')
o=post('/api/energy-workbench/consumers/7/outcomes',outcome)['event'];assert o['document']['actual_savings_huf'] is None
assert store.history(7)[0]['revision']==4
checks.append('shadow_session_and_outcome_stream_without_savings_claim')
for sql in ('delete from hc.energy_workbench_event','update hc.energy_workbench_event set actor=actor','truncate hc.energy_workbench_event'):
    try:
        with connection() as conn:conn.execute(sql)
        raise AssertionError('immutable_stream_mutated')
    except psycopg.Error:pass
checks.append('runtime_append_only_stream_privileges_and_trigger')
runner=ShadowRunner(connection,drafts,provider,forecast,store,clock=lambda:now().isoformat())
clock[0]=datetime.fromisoformat(result['recommended']['start']);observe(7,False,now());runner.tick()
assert next(r['document'] for r in store.history(7) if r['kind']=='session')['state']=='shadow_running'
clock[0]=datetime.fromisoformat(result['recommended']['end']);observe(7,False,now());runner.tick()
assert next(r['document'] for r in store.history(7) if r['kind']=='session')['state']=='completed'
assert not published;checks.append('supervised_shadow_runner_starts_and_completes_without_commands')
with owner() as conn:
    for stamp,value in [('2026-12-05T10:00:00Z',10),('2026-12-05T10:30:00Z',10.5),('2026-12-05T11:00:00Z',11)]:
        conn.execute("insert into hc.measurement(entity_id,key,ts,v_num,meta) values(7,'energy_kwh',%s,%s,%s)",(stamp,value,Jsonb(dict(retained=False,topic_base='lab/meter/7'))))
evidence=ConsumptionEvidence(connection,lambda:now().isoformat())(7,'2026-12-05T10:00:00Z','2026-12-05T11:00:00Z')
assert evidence['known_energy_kwh']==1 and evidence['covered_seconds']==3600 and not evidence['causal_savings_verified']
checks.append('actual_readonly_counter_outcome_query_without_causal_savings')

# Controlled time, same actual provider/schema/controller. No real MQTT client.
clock[0]=datetime.fromisoformat('2026-12-05T17:00:00+00:00');observe(867,False,now())
status=pilot.status()
post('/api/energy-workbench/pilot/arm',dict(channel_sha256=status['channel_sha256'],acknowledge_empty_socket=False,request_id=str(uuid4())),400)
assert not published
with owner() as conn:conn.execute("update hc.play_light_channel set manual_value=true where slot='second'")
held=pilot.status()
post('/api/energy-workbench/pilot/arm',dict(channel_sha256=held['channel_sha256'],acknowledge_empty_socket=True,request_id=str(uuid4())),400)
assert not published
with owner() as conn:conn.execute("update hc.play_light_channel set manual_value=false where slot='second'")
checks.append('manual_on_never_released_by_empty_pilot_arm')
arm=dict(channel_sha256=status['channel_sha256'],acknowledge_empty_socket=True,request_id=str(uuid4()))
armed=post('/api/energy-workbench/pilot/arm',arm)['session'];assert armed['state']=='planned'
assert post('/api/energy-workbench/pilot/arm',arm)['session']==armed
pilot.tick();assert published[-1][1] is True
clock[0]+=timedelta(seconds=2);pilot.tick();assert pilot.status()['session']['state']=='running'
clock[0]=datetime.fromisoformat(armed['end']);observe(867,True,now());pilot.tick();assert published[-1][1] is False
clock[0]+=timedelta(seconds=2);pilot.tick();done=pilot.status();assert done['session']['state']=='completed'
assert done['channel']['manual_value'] is False
assert len(published)==2;checks.append('explicit_empty_socket_arm_durable_intent_on_ack_off_ack_restore_manual_off')

# Regression: minute-spaced reports must not terminate a confirmed run.
clock[0]+=timedelta(minutes=1);observe(867,False,now());status=pilot.status()
cadence=pilot.arm(channel_sha256=status['channel_sha256'],acknowledge_empty_socket=True,request_id=str(uuid4()),actor='synthetic-operator')
pilot.tick();clock[0]+=timedelta(seconds=2);pilot.tick()
assert pilot.status()['session']['state']=='running'
started=datetime.fromisoformat(cadence['start']);end=datetime.fromisoformat(cadence['end'])
for elapsed in range(5,900,5):
 clock[0]=started+timedelta(seconds=elapsed)
 if elapsed%60==0:observe(867,True,now())
 before=len(published);pilot.tick()
 assert pilot.status()['session']['state']=='running' and len(published)==before
clock[0]=end;before=len(published);pilot.tick()
assert len(published)==before and pilot.status()['session']['state']=='running'
clock[0]=end+timedelta(seconds=20);observe(867,True,now());pilot.tick()
assert published[-1][1] is False and pilot.status()['session']['state']=='stop_intent'
clock[0]+=timedelta(seconds=2);pilot.tick()
assert pilot.status()['session']['state']=='completed' and pilot.status()['channel']['manual_value'] is False
checks.append('minute_spaced_reports_wait_without_commands_then_fresh_stop_within_30s_grace')

clock[0]+=timedelta(minutes=21);observe(867,False,now());status=pilot.status()
pilot.arm(channel_sha256=status['channel_sha256'],acknowledge_empty_socket=True,request_id=str(uuid4()),actor='synthetic-operator')
power.fail_publish=True
try:pilot.tick();raise AssertionError('fault_not_triggered')
except RuntimeError:pass
count=len(published);clock[0]+=timedelta(seconds=31);observe(867,False,now());pilot.tick()
assert pilot.status()['session']['state']=='unknown';pilot.tick();assert len(published)==count
checks.append('uncertain_publish_no_automatic_command_retry')

power.fail_publish=False;clock[0]+=timedelta(minutes=21);observe(867,False,now());status=pilot.status()
pilot.arm(channel_sha256=status['channel_sha256'],acknowledge_empty_socket=True,request_id=str(uuid4()),actor='synthetic-operator')
pilot.tick();clock[0]+=timedelta(seconds=2);pilot.tick()
with owner() as conn:conn.execute("update hc.play_light_channel set manual_value=true where slot='second'")
count=len(published);pilot.tick();assert pilot.status()['session']['state']=='manual_takeover' and len(published)==count
checks.append('play_manual_override_preempts_pilot_without_forced_off')

with connection() as conn:
    conn.execute('set transaction read only')
    count=conn.execute('select count(*) as n from hc.energy_workbench_event').fetchone()['n']
print(json.dumps(dict(ok=True,checks=checks,events=count,published_commands=len(published),
                     publisher='synthetic_SQL_state_driver_no_MQTT',production_changed=False)))
