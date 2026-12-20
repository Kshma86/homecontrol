import datetime,hashlib,json,re,subprocess,sys,urllib.request
from pathlib import Path
repo=Path('/srv/docker/homecontrol');release=repo/'docs/audit-evidence/energy-release/growatt-json-guard-20261130';out=release.parent/'growatt-json-guard-20261130-execution'
sys.path.insert(0,str(release));import deploy,preflight
m=json.loads((release/'release-manifest.json').read_text());receipt=json.loads((out/'deployment-receipt.json').read_text());engine=deploy.Engine()
assert receipt['ok'] and receipt['phase']=='deployed_initial_checks_passed' and receipt['full_preflight']['release_ready']
container=engine.inspect();assert container['Image']==m['candidate_image_id']
source_hash=hashlib.sha256(engine.file('/app/ha_growatt_poller.py',131072)).hexdigest();assert source_hash==m['candidate_source_sha256']
health=json.loads(engine.file('/tmp/hc_worker_health.json',16384));preflight.fresh_health(health,__import__('time').time())
logs=subprocess.check_output(['docker','logs','--timestamps','--since',container['State']['StartedAt'],deploy.SERVICE],stderr=subprocess.STDOUT,timeout=30).decode()
publishes=[];errors=[]
for line in logs.splitlines():
 match=re.search(r'^(\S+) .*\[MQTT\] published (\d+)/(\d+) Growatt states$',line)
 if match:publishes.append(dict(logged_at=match[1],published=int(match[2]),configured=int(match[3])))
 match=re.search(r'\[HA\] snapshot fetch error: ([A-Za-z][A-Za-z0-9_]*)$',line)
 if match:errors.append(match[1])
with urllib.request.urlopen('http://127.0.0.1:5000/api/solar/state',timeout=15) as response:api=json.load(response)
state_ts={str(k):v.get('ts') for k,v in api.get('state',{}).items() if isinstance(v,dict)}
measurement_ts={r.get('key'):r.get('last_ts') for r in api.get('recent_measurements',[])}
parse=lambda value:datetime.datetime.fromisoformat(re.sub(r'(\.\d{6})\d+(?=Z|[+-]\d{2}:\d{2}$)',r'\1',value).replace('Z','+00:00')).astimezone(datetime.timezone.utc)
latest=max((parse(v) for v in state_ts.values() if isinstance(v,str)),default=None)
last_publish=parse(publishes[-1]['logged_at']) if publishes else None
received_after_start=bool(latest and latest>=parse(container['State']['StartedAt']))
follows_latest=bool(latest and last_publish and latest>=last_publish-datetime.timedelta(seconds=2))
report=dict(schema='hc.growatt.long-observation.v1',checked_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),target=deploy.public_container(container),source_sha256=source_hash,worker_health={k:v for k,v in health.items() if k in ('written_at','live','ready','last_cycle_age_sec','last_success_age_sec')},publish_cycle_count=len(publishes),first_publish=publishes[0] if publishes else None,last_publish=publishes[-1] if publishes else None,observed_span_seconds=(parse(publishes[-1]['logged_at'])-parse(publishes[0]['logged_at'])).total_seconds() if len(publishes)>1 else 0,maximum_publish_gap_seconds=max(((parse(b['logged_at'])-parse(a['logged_at'])).total_seconds() for a,b in zip(publishes,publishes[1:])),default=0),zero_publish_cycles=sum(p['published']==0 for p in publishes),publish_count_range=[min((p['published'] for p in publishes),default=0),max((p['published'] for p in publishes),default=0)],fetch_error_types=sorted(set(errors)),fetch_error_count=len(errors),traceback_seen='Traceback (most recent call last)' in logs,api_ok=api.get('ok') is True,latest_state_ts=latest.isoformat() if latest else None,received_after_start=received_after_start,api_follows_latest_publish=follows_latest,production_changed_by_this_observer=False,physical_pv_measurement_time_verified=False,stdout_and_stderr_examined=True)
report['longer_observation_passed']=bool(report['observed_span_seconds']>=18*3600 and not errors and not report['traceback_seen'] and report['zero_publish_cycles']==0 and report['maximum_publish_gap_seconds']<180 and report['api_ok'] and follows_latest and container['RestartCount']==0 and container['State'].get('Health',{}).get('Status')=='healthy')
Path('/tmp/hc-estimated-balance-acceptance-20261201/growatt-runtime.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
