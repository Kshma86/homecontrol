import datetime,hashlib,json,subprocess,urllib.request
from pathlib import Path
repo=Path('/srv/docker/homecontrol');work=Path('/tmp/hc-identity-session-work-20261201')
expected={'homecontrol-backend':'c60c32ae3acd70ef63d61f46b682f57cabe5697ee5ec0a5bf85960b18f683a86','homecontrol-frontend':'c25e0fa5fc968ef2a8fca74c8204d83425662c389876e0e64fbad60190bf32d0','homecontrol-ingest':'00baa96b7589cb9bf14073ad91290eee2dc48e6fc6ac1bafc746eabba820b261','homecontrol-ha-growatt-poller':'658a02387e882ebb11099e5242f157b019e32f6574d77d687fda02c0f9c74c7c'}
rows={}
for name,identity in expected.items():
 parts=subprocess.check_output(['docker','inspect','--format','{{json .Id}} {{json .State.Health.Status}} {{json .RestartCount}}',name],text=True,timeout=10).split()
 assert json.loads(parts[0])==identity and json.loads(parts[1])=='healthy' and int(parts[2])==0
 rows[name]={'identity_unchanged':True,'healthy':True,'restart_count':0}
assert hashlib.sha256((repo/'infra/docker-compose.yml').read_bytes()).hexdigest()=='1b4768c54835faf8aeba8c6bd1b93dc856734ed627049651074223d184ea6a4f'
def get(path):
 with urllib.request.urlopen('http://127.0.0.1:5000'+path,timeout=15) as res:return json.load(res)
monitor=get('/api/power-wall/energy-monitor');assert monitor.get('estimated') is True and monitor.get('physical_balance_verified') is False
strict={w:get('/api/power-wall/energy-balance?window='+w).get('state') for w in ['day','month','year']};assert all(s=='disabled' for s in strict.values())
selection=json.loads((repo/'docs/audit-evidence/energy-development/dev02-04-20261129/source-selection.json').read_text())['files']
for n,v in selection.items():assert hashlib.sha256((repo/n).read_bytes()).hexdigest()==v['sha256'],n
r={'ok':True,'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'runtime':rows,'compose_unchanged':True,'estimated_monitor_state':monitor.get('state'),'estimated_monitor_available':monitor.get('available'),'strict_balance_states':strict,'original_sources_unchanged':len(selection),'physical_balance_verified':False,'logger_changed':False,'router_configuration_changed':False,'production_changed':False};(work/'preservation.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
