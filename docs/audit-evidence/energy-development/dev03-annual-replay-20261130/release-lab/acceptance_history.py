"""Actual HTTP readers, MQTT busy fallback and transactional operator replay."""
import concurrent.futures,copy,hashlib,json,time,urllib.request,urllib.error
from datetime import datetime,timedelta,timezone
from decimal import Decimal
from zoneinfo import ZoneInfo
import psycopg
from paho.mqtt.publish import single
from energy_site_contract import SiteConfiguration
from energy_site_storage import store_site_samples
from energy_site_aggregation import rebuild_site_rollups,AGGREGATION_LOCK
from energy_sample_contract import EnergySample
from tests.test_energy_site import WIRE,point
ADMIN='postgresql://postgres@127.0.0.1:5432/hc_energy_e2e_test';APP='postgresql://hc_app@127.0.0.1:5432/hc_energy_e2e_test'
checks=[];evidence={};http_count=0

def request(path):
    global http_count
    try:r=urllib.request.urlopen('http://127.0.0.1:5000'+path,timeout=8)
    except urllib.error.HTTPError as exc:r=exc
    with r:
        http_count+=1;return r.status,json.load(r),dict(r.headers)
def api(window):
    status,body,headers=request('/api/power-wall/energy-balance?window='+window)
    assert status==200 and headers['Cache-Control']=='no-store',(status,body,headers)
    return body
def until(fn,seconds=40):
    stop=time.monotonic()+seconds
    while time.monotonic()<stop:
        try:result=fn()
        except OSError:result=False
        if result:return result
        time.sleep(.25)
    raise AssertionError('Condition timed out')
def sql(query,params=()):
    with psycopg.connect(ADMIN,autocommit=True) as conn:return conn.execute(query,params).fetchall()
def check(name,callback):
    begin=time.monotonic();before=http_count;value=callback()
    checks.append(dict(name=name,ok=True,http_requests=http_count-before,seconds=round(time.monotonic()-begin,3)))
    if value is not None:evidence[name]=value

def ready():
    until(lambda:request('/health/ready')[0]==200)
    status,body,_=request('/health/workers');assert status==200 and body['bootstrap_ready'] and not body['missing_workers'] and not body['stalled_or_dead_workers'],body
    return body
config=SiteConfiguration.parse(sql('select configuration from hc.energy_site_revision')[0][0])
start=datetime.fromisoformat(config.document['effective_from'].replace('Z','+00:00'))

def pending():
    for window in ('month','year'):
        result=api(window);assert result['state']=='aggregate_incomplete' and result['house']['balance']['house_kwh'] is None,result
    assert sql('select count(*) from hc.energy_site_hour_rollup')[0][0]==0

def mqtt_busy():
    before=sql('select count(*) from hc.energy_site_sample')[0][0]
    data=copy.deepcopy(WIRE['esp']);data['meter_time']=datetime.now(ZoneInfo('Europe/Budapest')).strftime('%y%m%d%H%M%S')+'W'
    begin=time.monotonic()
    with psycopg.connect(ADMIN) as holder:
        holder.execute('select pg_advisory_xact_lock(%s)',(AGGREGATION_LOCK,))
        single(config.document['sources'][0]['topic'],json.dumps(data),qos=1,hostname='127.0.0.1',port=1883)
        until(lambda:sql('select count(*) from hc.energy_site_sample')[0][0]>=before+4,seconds=8)
        assert sql('select count(*) from hc.energy_site_hour_rollup')[0][0]==0
        assert sql('select count(*) from hc.utility_p1_provenance')[0][0]==1
        assert api('year')['state']=='aggregate_incomplete'
    return dict(raw_append_seconds=round(time.monotonic()-begin,3),mqtt_while_operator_lock=True,parent_and_sidecar_committed=True)

def replay():
    with psycopg.connect(ADMIN,autocommit=True) as conn,conn.transaction(),conn.cursor() as cur:
        result=rebuild_site_rollups(cur,config,batch_size=7,max_rows=1000)
        # A distinct HTTP/DB process cannot see uncommitted hours/cursors.
        assert api('year')['state']=='aggregate_incomplete'
    assert result['processed_samples']==365,result
    return result

def available():
    result=until(lambda:(b if (b:=api('year'))['state']=='available' else None))
    outputs={}
    for window in ('day','month','year'):
        body=api(window)
        assert body['state']=='available',body
        assert body['house']['balance']['house_kwh']==5,body
        assert body['grid']['balance']['grid_balance_kwh']==-1,body
        assert body['house']['coverage_seconds']==7200,body
        assert body['house']['balance']['self_consumption_ratio']==.75 and body['house']['balance']['self_sufficiency_ratio']==.6,body
        outputs[window]=dict(state=body['state'],house_kwh=5,coverage_seconds=7200)
    assert sql('select count(*) from hc.energy_site_hour_rollup')[0][0]==6
    diag=request('/api/power-wall/energy-readiness')[1]
    assert not diag['summary']['physical_acceptance_verified'] and not diag['summary']['release_verified']
    return outputs

def snapshot():
    return [sql('select row_to_json(t)::text from hc.'+table+' t order by 1') for table in ('energy_site_sample','energy_site_counter_rollup','energy_site_hour_rollup')]
def budget_rollback():
    before=snapshot()
    try:
        with psycopg.connect(ADMIN,autocommit=True) as conn,conn.transaction(),conn.cursor() as cur:rebuild_site_rollups(cur,config,batch_size=1,max_rows=4)
    except ValueError as exc:assert 'budget exceeded' in str(exc)
    else:raise AssertionError('Budget must abort')
    assert snapshot()==before
    return dict(all_raw_marker_counter_hour_rows_preserved=True)

def late_pending():
    value=str(Decimal(30)/Decimal(3600))
    raw=EnergySample(**point('grid_import',30,value,configuration_version=config.document['revision'],measured_at=start+timedelta(seconds=30),received_at=start+timedelta(seconds=31)))
    with psycopg.connect(ADMIN) as holder:
        holder.execute('select pg_advisory_xact_lock(%s)',(AGGREGATION_LOCK,))
        with psycopg.connect(APP,autocommit=True) as conn,conn.transaction(),conn.cursor() as cur:store_site_samples(cur,config,[raw],aggregate=True)
    result=until(lambda:(b if (b:=api('year'))['state']=='aggregate_incomplete' else None))
    assert result['house']['balance']['house_kwh'] is None,result
    return dict(late_raw_is_not_hidden_by_old_rollups=True)

def recover():
    with psycopg.connect(ADMIN,autocommit=True) as conn,conn.transaction(),conn.cursor() as cur:result=rebuild_site_rollups(cur,config,batch_size=11,max_rows=1000)
    assert result['processed_samples']==366,result
    return available()

def concurrent_reads():
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:rows=list(pool.map(lambda n:api('month' if n%2 else 'year'),range(24)))
    assert all(r['state']=='available' and r['house']['balance']['house_kwh']==5 for r in rows)
    return dict(requests=24,concurrency=8,scope='bounded smoke')
try:
    for name,fn in [('bootstrap_and_workers',ready),('pending_http_hides_missing_rollups',pending),('mqtt_during_operator_lock',mqtt_busy),('replay_atomic_http_visibility',replay),('closed_hours_positive_http',available),('row_budget_rollback',budget_rollback),('late_pending_http',late_pending),('replay_recovery_http',recover),('concurrent_positive_http',concurrent_reads)]:check(name,fn)
    print(json.dumps(dict(ok=True,checks=checks,check_count=len(checks),http_requests=http_count,evidence=evidence,synthetic_historical_restore_fixture=True,production_changed=False)))
except Exception:
    print(json.dumps(dict(ok=False,checks=checks,http_requests=http_count,evidence=evidence,production_changed=False)));raise
