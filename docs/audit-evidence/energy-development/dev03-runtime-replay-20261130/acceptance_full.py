"""Real TCP HTTP and MQTT acceptance; synthetic data, no mocked app/services."""
import concurrent.futures,copy,json,time,urllib.request,urllib.error
from dataclasses import replace
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
import psycopg
from paho.mqtt.publish import single
from energy_site_storage import store_site_samples
from tests.test_energy_power import power_configuration,power_samples
from tests.test_energy_site import WIRE

ADMIN='postgresql://postgres@127.0.0.1:5432/hc_energy_e2e_test'
APP='postgresql://hc_app@127.0.0.1:5432/hc_energy_e2e_test'
PREFIX='/api/power-wall/'
checks=[];evidence={};http_count=0

def request(path,method='GET'):
    global http_count
    req=urllib.request.Request('http://127.0.0.1:5000'+path,method=method)
    try:r=urllib.request.urlopen(req,timeout=8)
    except urllib.error.HTTPError as exc:r=exc
    with r:
        raw=r.read();http_count+=1
        return r.status,json.loads(raw) if r.headers.get_content_type()=='application/json' else raw.decode(),dict(r.headers)

def api(name,query=''):
    status,body,headers=request(PREFIX+name+query)
    assert status==200,(name,status,body)
    assert headers.get('Cache-Control')=='no-store',(name,headers)
    return body

def until(callback,seconds=12,interval=.1):
    stop=time.monotonic()+seconds;last=None
    while time.monotonic()<stop:
        last=callback()
        if last:return last
        time.sleep(interval)
    raise AssertionError(('condition timed out',last))

def sql(query,params=()):
    with psycopg.connect(ADMIN,autocommit=True) as conn:return conn.execute(query,params).fetchall()

def publish(topic,payload):
    single(topic,json.dumps(payload) if isinstance(payload,dict) else payload,qos=1,hostname='127.0.0.1',port=1883)

def check(name,callback):
    before=http_count;start=time.monotonic();value=callback()
    checks.append(dict(name=name,ok=True,http_requests=http_count-before,duration_seconds=round(time.monotonic()-start,3)))
    if value is not None:evidence[name]=value

def probes():
    def live():
        try:return request('/health/live')[0]==200
        except OSError:return False
    until(live)
    status,body,_=request('/health/ready');assert status==503 and not body.get('ok') and (body.get('reason')=='starting' or body.get('bootstrap_ready') is False),body
    workers=request('/health/workers')[1]
    assert workers.get('starting') is True or workers.get('bootstrap_ready') is False,workers
    return dict(live=True,ready_before_bootstrap=False)

def bootstrap():
    assert api('energy-readiness')['state']=='unconfigured'
    until(lambda:request('/health/ready')[0]==200)
    status,body,_=request('/health/workers');assert status==200 and body['bootstrap_ready']
    assert body['missing_workers']==[] and body['stalled_or_dead_workers']==[]
    status,health,_=request('/health');assert status==200 and health['db_ok'] and health['mqtt_ok']
    return dict(workers=body,health=health)

def routes():
    for name in ('energy-power','energy-readiness','energy-balance'):
        assert api(name)['state']=='unconfigured'
        assert request(PREFIX+name,'POST')[0]==405
    assert request(PREFIX+'energy-balance?window=unbounded')[0]==400
    body=api('energy-readiness','?origin=measured&physical_acceptance_verified=true')
    assert body['state']=='unconfigured' and not body['summary']['physical_acceptance_verified']

config=None
def activate():
    global config
    # P1 physical timestamps have whole-second resolution; activation shares it.
    when=datetime.now(timezone.utc).replace(microsecond=0)+timedelta(seconds=2)
    config=power_configuration(revision='e2e-synthetic-r1',effective_from=when.isoformat())
    doc=config.document
    with psycopg.connect(ADMIN,autocommit=True) as conn:
        conn.execute('insert into hc.energy_site_revision(revision,configuration_sha256,boundary_id,effective_from,configuration) values(%s,%s,%s,%s,%s::jsonb)',(doc['revision'],config.digest,doc['boundary_id'],when,config.canonical))
    assert api('energy-readiness')['state']=='unconfigured'
    until(lambda:api('energy-readiness')['state']=='inspected')
    assert api('energy-power')['state']=='insufficient_evidence'
    return dict(configuration_sha256=config.digest,prospective_activation=True)

def p1():
    data=copy.deepcopy(WIRE['esp'])
    data['meter_time']=datetime.now(ZoneInfo('Europe/Budapest')).strftime('%y%m%d%H%M%S')+'W'
    publish(config.document['sources'][0]['topic'],data)
    until(lambda:sql('select count(*) from hc.utility_p1_provenance')[0][0]==1)
    rows=sql('select origin,authentication,principal_id from hc.utility_p1_provenance')
    assert rows==[('measured','unknown',None)],rows
    until(lambda:sql("select count(*) from hc.energy_site_sample where source_id='esp-p1-1'")[0][0]>=4)
    readiness=api('energy-readiness')
    streams=[s for s in readiness['streams'] if s['role']!='production']
    assert len(streams)==4 and all(s['input_eligible'] for s in streams),streams
    assert all(s['evidence']['origin']=='measured' and s['evidence']['authentication']=='unknown' for s in streams)
    return dict(provenance=rows,stream_count=len(streams),publisher_identity_promoted=False)

def growatt():
    data=copy.deepcopy(WIRE['growatt']);stamp=datetime.now(timezone.utc).isoformat()
    data['sample_time']=stamp
    for v in data['meta'].values():v.update(observed_at=stamp,last_updated=stamp,ha_state_age_seconds=0)
    data['meta']['output_power_w']['entity_id']='sensor.lab_power'
    publish('homecontrol/tele/growatt/cloud',data)
    until(lambda:sql("select count(*) from hc.energy_site_sample where source_id='lab-growatt'")[0][0]==2)
    rows=sql("select sample->>'origin',measured_at from hc.energy_site_sample where source_id='lab-growatt'")
    assert rows==[('unknown',None),('unknown',None)],rows
    body=api('energy-readiness');pv=[s for s in body['streams'] if s['role']=='production']
    assert len(pv)==2
    assert all(not s['input_eligible'] and 'unverified_origin' in s['blockers'] and 'physical_time_unverified' in s['blockers'] for s in pv),pv
    assert not body['summary']['physical_acceptance_verified'] and not body['summary']['release_verified']
    power=api('energy-power')
    assert power['balance']['house_w'] is None and power['balance']['grid_balance_w']==-1200,power
    assert power['balance']['house_reason']=='unverified_origin',power
    return dict(pv_streams=pv,power_balance=power['balance'],certified=False)

def history():
    # Let the real 30s balance cache expire; no application global is modified.
    body=until(lambda:(b if (b:=api('energy-balance'))['state']!='unconfigured' else None),seconds=35,interval=.5)
    assert body['state']=='insufficient_evidence' and body['house']['balance']['house_kwh'] is None,body
    outputs={}
    for period in ('month','year'):
        result=api('energy-balance','?window='+period)
        assert result['state']!='available',result
        assert result.get('house') is None or result['house']['balance']['house_kwh'] is None,result
        outputs[period]={'state':result['state'],'aggregation':result.get('aggregation')}
    return outputs

def simulation():
    data=copy.deepcopy(WIRE['esp']);data.update(source='simulator',crc_validated=False,simulated=True,data_origin='simulation')
    data['meter_time']=datetime.now(ZoneInfo('Europe/Budapest')).strftime('%y%m%d%H%M%S')+'W'
    publish(config.document['sources'][0]['topic'],data)
    until(lambda:sql("select count(*) from hc.utility_p1_provenance where origin='simulated'")[0][0]==1)
    body=api('energy-readiness');grid=[s for s in body['streams'] if s['role']!='production']
    assert all(s['evidence']['origin']=='simulated' and not s['input_eligible'] for s in grid),grid
    assert api('energy-power')['balance']['grid_balance_w'] is None
    return dict(origins=sql('select origin,count(*) from hc.utility_p1_provenance group by origin order by origin'),simulated_inputs_rejected=True)

def malformed():
    before=sql('select count(*) from hc.energy_site_sample')[0][0]
    publish(config.document['sources'][0]['topic'],'{broken-json')
    data=copy.deepcopy(WIRE['esp']);data.update(source='simulator',crc_validated=False,simulated=True,data_origin='simulation')
    data['meter_time']=datetime.now(ZoneInfo('Europe/Budapest')).strftime('%y%m%d%H%M%S')+'W'
    publish(config.document['sources'][0]['topic'],data)
    until(lambda:sql('select count(*) from hc.energy_site_sample')[0][0]>=before+4)
    assert sql('select count(*) from hc.energy_site_sample')[0][0]==before+4
    assert request('/health/ready')[0]==200

def good_power():
    stamp=datetime.now(timezone.utc)
    samples=[replace(v,measured_at=stamp,observed_at=stamp,received_at=stamp+timedelta(milliseconds=1)) for v in power_samples(config).values()]
    with psycopg.connect(APP,autocommit=True) as conn,conn.transaction(),conn.cursor() as cur:store_site_samples(cur,config,samples,aggregate=True)
    body=until(lambda:(b if (b:=api('energy-power'))['state']=='available' else None))
    assert body['balance']['house_w']==2800 and body['balance']['grid_balance_w']==-400,body
    diag=api('energy-readiness')
    assert diag['summary']['power_inputs_eligible'] and diag['summary']['common_physical_time']
    assert not diag['summary']['physical_acceptance_verified'] and not diag['summary']['release_verified']
    return dict(scope='synthetic normalized power via actual application-role writer, not real PV evidence',balance=body['balance'])

def bad_latest():
    stamp=datetime.now(timezone.utc)
    sample=replace(power_samples(config)['production'],origin='unknown',measured_at=None,observed_at=stamp,received_at=stamp)
    with psycopg.connect(APP,autocommit=True) as conn,conn.transaction(),conn.cursor() as cur:store_site_samples(cur,config,[sample],aggregate=True)
    body=until(lambda:(b if (b:=api('energy-power'))['state']=='insufficient_evidence' else None))
    assert body['balance']['house_w'] is None and body['balance']['house_reason']=='unverified_origin',body
    assert body['balance']['grid_balance_w']==-400
    assert api('energy-power','?origin=measured&topology=grid_pv_no_storage')['balance']['house_w'] is None
    return dict(balance=body['balance'],old_good_not_reused=True)

def concurrent_reads():
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results=list(pool.map(lambda n:api('energy-power' if n%2 else 'energy-readiness'),range(24)))
    assert len(results)==24 and all(r['ok'] for r in results)
    assert request('/health/ready')[0]==200
    return dict(requests=24,concurrency=8,scope='bounded smoke test, not capacity certification')

try:
    for name,callback in [('fresh_probes',probes),('bootstrap_and_workers',bootstrap),('read_only_http_contract',routes),('prospective_configuration',activate),('mqtt_p1_to_db_to_http',p1),('mqtt_ha_pv_remains_unknown',growatt),('raw_and_aggregate_http',history),('mqtt_simulation_provenance',simulation),('malformed_packet_recovery',malformed),('synthetic_positive_power',good_power),('bad_latest_no_fallback',bad_latest),('concurrent_http_reads',concurrent_reads)]:check(name,callback)
    print(json.dumps(dict(ok=True,checks=checks,check_count=len(checks),http_requests=http_count,evidence=evidence,production_changed=False)))
except Exception:
    print(json.dumps(dict(ok=False,checks=checks,http_requests=http_count,evidence=evidence,production_changed=False)))
    raise
