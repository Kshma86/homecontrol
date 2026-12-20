"""HTTP/SQL browser lab. All switch publications update a disposable SQL fixture."""
import os,threading
from datetime import datetime,timedelta
from types import SimpleNamespace
from uuid import uuid4
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from flask import Flask,request,jsonify,send_from_directory
from db_runtime import DatabaseRuntime
from energy_consumer_context import ConsumerContextProvider
from energy_consumer_profiles import build_consumer_profiles
from energy_consumer_constraints import ConsumerConstraintDrafts
from energy_consumer_workflow import constraint_workflow
from energy_consumer_integration import shared_operator
from energy_workbench_api import workflow
from energy_workbench_store import WorkbenchStore
from energy_pilot import Pilot
from energy_daily_coverage import DailyCoverage
from energy_recommendation_observation import RecommendationObservation
from energy_forecast import project
from energy_outcome import ConsumptionEvidence
from energy_power_observation import PowerObservation
from test_energy_workbench import history,draft

app=Flask(__name__);clock=[datetime.fromisoformat('2026-12-05T17:00:00+00:00')]
now=lambda:clock[0]
owner=lambda:psycopg.connect(os.environ['LAB_OWNER_DSN'],row_factory=dict_row)
db=DatabaseRuntime(os.environ['LAB_DSN']);connection=lambda:db.conn(dict_row)
published=[]
import sys,copy
sys.path.insert(0,'/kit/tests')
from test_daily_coverage import record
from energy_tariff_model import _hash
with owner() as conn:
    for offset,mode in [(0,'partial'),(-1,'zero'),(-2,'ambiguous'),(-3,'invalid')]:
        item=record(3600,value='0' if mode=='zero' else '1');doc=item['document']
        for key in ('bucket_start','bucket_end','scan_start'):
            doc[key]=(datetime.fromisoformat(doc[key].replace('Z','+00:00'))+timedelta(days=offset)).isoformat().replace('+00:00','Z')
        for segment in doc['segments']:
            for key in ('start','end'):segment[key]=(datetime.fromisoformat(segment[key].replace('Z','+00:00'))+timedelta(days=offset)).isoformat().replace('+00:00','Z')
        for variant in range(2 if mode=='ambiguous' else 1):
            doc['rows_examined']=2+variant
            sha='f'*64 if mode=='invalid' else _hash(doc)
            conn.execute('insert into hc.energy_tariff_p1_day(source_id,bucket_start,artifact_sha256,document) values(%s,%s,%s,%s)',('esp-p1-1',doc['bucket_start'],sha,Jsonb(doc)))

def observe(entity,value,at):
    meta=dict(retained=False,recv_ts=at.timestamp(),topic_base='lab/zigbee/'+str(entity))
    with owner() as conn:
        conn.execute("insert into hc.entity_state(entity_id,key,ts,v_bool,meta) values(%s,'switch_state',%s,%s,%s) on conflict(entity_id,key) do update set ts=excluded.ts,v_bool=excluded.v_bool,meta=excluded.meta",(entity,at,value,Jsonb(meta)))
        conn.execute("insert into hc.measurement(entity_id,key,ts,v_bool,meta) values(%s,'switch_state',%s,%s,%s)",(entity,at,value,Jsonb(meta)))
for entity in (7,867):
    observe(entity,True,now()-timedelta(hours=2));observe(entity,False,now()-timedelta(hours=1));observe(entity,False,now())
provider=ConsumerContextProvider(connection,lambda key,**kwargs:dict(selected_entity_id=None,stored_entity_id=None),lambda row:False,clock=now)
drafts=ConsumerConstraintDrafts(connection);events=WorkbenchStore(connection)
observe(7,True,now())
doc=draft();doc['control']=dict(can_start=False,can_stop=False,interruptible=False,ack_timeout_seconds=None);doc['timing'].update(min_on_seconds=None,max_on_seconds=None,min_off_seconds=None,max_off_seconds=None);doc['timing'].update(earliest_start=now().isoformat(),deadline='2026-12-05T22:00:00+00:00')
drafts.save(7,0,doc,actor='synthetic-browser-operator',reason='Browser fixture',request_id=str(uuid4()))
def forecast():
    records=history()
    for row in records:
        hour=datetime.fromisoformat(row['start']).hour;surplus=18<=hour<21
        for key,value in dict(production=3 if surplus else 0,grid_import=0 if surplus else 1,grid_export=2 if surplus else 0).items():row[key]['kwh']=value
    for row in records:
        if datetime.fromisoformat(row['start']).hour==23:row['production']=None;row['household']=None
    return project(records,now=now().isoformat())
class Power:
    _scheduler_lock=threading.RLock()
    def command_entity(self,entity):return dict(entity_id=entity,platform='zigbee',entity_name='empty-pilot',topic_base='lab/zigbee/empty')
    def publish_switch(self,row,value,source):
        with owner() as conn:
            state=conn.execute('select document from hc.energy_workbench_pilot where entity_id=867').fetchone()['document']
        assert state['state'] in ('start_intent','stop_intent') and state['dispatch_recorded'] is True
        published.append(dict(entity_id=row['entity_id'],value=value));observe(row['entity_id'],value,now()+timedelta(seconds=1))
        return True,'laboratory only','lab-only',{}
power=Power();pilot=Pilot(db,lambda:power,provider,867,clock=now)
app.register_blueprint(constraint_workflow(drafts,provider,shared_operator,clock=lambda:now().isoformat()))
app.register_blueprint(workflow(drafts,provider,forecast,events,shared_operator,clock=lambda:now().isoformat(),pilot=pilot,
                                 outcome_evidence=ConsumptionEvidence(connection,lambda:now().isoformat()),daily_coverage=DailyCoverage(connection,clock=now),planning_only=True,recommendation_observation=RecommendationObservation(ConsumptionEvidence(connection,lambda:now().isoformat()),lambda:now().isoformat(),power_evidence=PowerObservation(connection,lambda:now().isoformat()))))
@app.get('/api/power-wall/consumer-profiles')
def inventory():
    with connection() as conn:
        conn.execute('set transaction read only')
        data=build_consumer_profiles(lambda sql,args:conn.execute(sql,args).fetchall(),lambda row:False)
    return jsonify(data)
@app.post('/__lab__/finish-observation')
def finish_observation():
    with owner() as conn:
        row=conn.execute("select document from hc.energy_workbench_event where entity_id=7 and kind='recommendation' order by revision desc limit 1").fetchone()['document']
        start=datetime.fromisoformat(row['recommended']['start']);end=datetime.fromisoformat(row['recommended']['end']);meta=dict(retained=False,topic_base='lab/zigbee/7')
        for key,points in [('energy_kwh',[(start,10),(end,10)]),('energy_calc_kwh',[(start+timedelta(seconds=60),20),(end-timedelta(seconds=60),20.03)])]:
            for stamp,value in points:conn.execute('insert into hc.measurement(entity_id,key,ts,v_num,meta) values(7,%s,%s,%s,%s)',(key,stamp,value,Jsonb(meta)))
        for seconds in range(30,1800,30):conn.execute('insert into hc.measurement(entity_id,key,ts,v_num,meta) values(7,%s,%s,%s,%s)',('power_w',start+timedelta(seconds=seconds),120,Jsonb(meta)))
        clock[0]=end+timedelta(seconds=60)
    return jsonify(ok=True,published=len(published))
@app.post('/__lab__/advance')
def advance_clock():
    with power._scheduler_lock:
        clock[0]+=timedelta(seconds=request.json['seconds'])
        for entity in (7,867):
            with owner() as conn:row=conn.execute("select v_bool from hc.entity_state where entity_id=%s and key='switch_state'",(entity,)).fetchone()
            observe(entity,row['v_bool'],now())
        pilot.tick();clock[0]+=timedelta(seconds=2);pilot.tick()
    return jsonify(ok=True,published=published)
@app.get('/__lab__/evidence-count')
def evidence_count():
    with connection() as conn:
        conn.execute('set transaction read only')
        return jsonify(rows=conn.execute('select count(*) as n from hc.energy_tariff_p1_day').fetchone()['n'],published=len(published),sessions=conn.execute("select count(*) as n from hc.energy_workbench_event where kind='session'").fetchone()['n'])
@app.get('/')
def index():return send_from_directory('/preview','index.html')
@app.get('/<path:name>')
def files(name):
    if name not in ('app.js','app.css'):return '',404
    return send_from_directory('/preview',name)
def background():
    import time
    while True:
        try:pilot.tick()
        except Exception as error:print(type(error).__name__,flush=True)
        time.sleep(.2)
# No worker/publisher thread in this calculation-only lab.

from energy_planning_api import workflow as planning_workflow
from energy_planning_store import JointPlanStore
from energy_tariff_store import TariffSnapshots
from energy_tariff_integration import install_tariff_integration
observation=RecommendationObservation(ConsumptionEvidence(connection,lambda:now().isoformat()),lambda:now().isoformat(),power_evidence=PowerObservation(connection,lambda:now().isoformat()))
app.register_blueprint(planning_workflow(drafts,provider,forecast,JointPlanStore(connection),TariffSnapshots(connection),observation,shared_operator,lambda:now().isoformat()))
install_tariff_integration(app,db=db,enabled=True,operator_mode='legacy_shared')
for identity in (7,867):
    previous=drafts.history(identity,limit=1)['revisions'];revision=previous[0]['revision'] if previous else 0
    task=copy.deepcopy(doc);task['power']=dict(basis='estimated',watts=1500,uncertainty_w=100)
    task['timing'].update(required_run_seconds=3600,earliest_start=now().isoformat(),deadline='2026-12-05T22:00:00+00:00')
    drafts.save(identity,revision,task,actor='synthetic-browser-operator',reason='Two-task fixture',request_id=str(uuid4()))
tariff=dict(schema='hc.energy.tariff.snapshot.v1',contract_id='lab',revision=1,currency='HUF',minor_units=2,rounding='half_up',settlement_mode='gross_interval',start='2026-12-05T00:00:00Z',end='2026-12-06T00:00:00Z',rates=[dict(rate_id='all',start='2026-12-05T00:00:00Z',end='2026-12-06T00:00:00Z',import_per_kwh='10',export_per_kwh='2')],fixed_charge=None,other_fees_complete=False)
TariffSnapshots(connection).save(0,tariff,actor='lab',reason='Synthetic configured prices only',request_id=str(uuid4()))
@app.post('/__lab__/complete-joint')
def complete_joint():
    with owner() as c:
        plans=c.execute('select document from hc.energy_joint_plan order by created_at desc limit 1').fetchone()['document']['simulation']
        periods={(r['entity_id'],r['start'],r['end']) for key in ('baseline','recommended') for r in plans[key]['runs']}
        # Avoid duplicate timestamp fixtures when the two periods overlap.
        points={}
        for entity,start,end in periods:
            left=datetime.fromisoformat(start);right=datetime.fromisoformat(end)
            for i in range(0,int((right-left).total_seconds())+1,300):points[(entity,left+timedelta(seconds=i))]=1200
        for (entity,at),watts in sorted(points.items()):
            c.execute("insert into hc.measurement(entity_id,key,ts,v_num,meta) values(%s,'power',%s,%s,%s)",(entity,at,watts,Jsonb(dict(retained=False,topic_base='lab/zigbee/'+str(entity)))))
        c.execute("update hc.entity_metric set metric_key='power' where entity_id in (7,867) and metric_key='power_w'")
        clock[0]=max(datetime.fromisoformat(end) for _,_,end in periods)+timedelta(seconds=10)
    return jsonify(ok=True)
@app.get('/__lab__/joint-count')
def joint_count():
    with connection() as c:
        c.execute('set transaction read only')
        return jsonify(plans=c.execute('select count(*) as n from hc.energy_joint_plan').fetchone()['n'],published=len(published),sessions=c.execute("select count(*) as n from hc.energy_workbench_event where kind='session'").fetchone()['n'])
