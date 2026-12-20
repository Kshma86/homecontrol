"""Read-only snapshot. Earlier auth baseline drift is reported, never reset away."""
import datetime,hashlib,json,subprocess,urllib.request
from pathlib import Path
repo=Path('/srv/docker/homecontrol');work=Path('/tmp/hc-identity-lifecycle-work-20261201')
previous={'homecontrol-backend':'c60c32ae3acd70ef63d61f46b682f57cabe5697ee5ec0a5bf85960b18f683a86','homecontrol-frontend':'c25e0fa5fc968ef2a8fca74c8204d83425662c389876e0e64fbad60190bf32d0','homecontrol-ingest':'00baa96b7589cb9bf14073ad91290eee2dc48e6fc6ac1bafc746eabba820b261','homecontrol-ha-growatt-poller':'658a02387e882ebb11099e5242f157b019e32f6574d77d687fda02c0f9c74c7c'}
rows={}
for name,identity in previous.items():
 raw=subprocess.check_output(['docker','inspect','--format','{{json .Id}} {{json .Image}} {{json .State.Health.Status}} {{json .RestartCount}} {{json .State.StartedAt}}',name],text=True,timeout=10).split()
 actual,image,health,restarts,started=json.loads(raw[0]),json.loads(raw[1]),json.loads(raw[2]),int(raw[3]),json.loads(raw[4])
 assert health=='healthy' and restarts==0,(name,health,restarts)
 rows[name]={'id':actual,'image':image,'started_at':started,'healthy':True,'restart_count':restarts,'matches_previous_auth_baseline':actual==identity}
compose=hashlib.sha256((repo/'infra/docker-compose.yml').read_bytes()).hexdigest()
selection=json.loads((repo/'docs/audit-evidence/energy-development/dev02-04-20261129/source-selection.json').read_text())['files']
changed=[n for n,v in selection.items() if not (repo/n).is_file() or hashlib.sha256((repo/n).read_bytes()).hexdigest()!=v['sha256']]
assert not changed,changed
def get(path):
 with urllib.request.urlopen('http://127.0.0.1:5000'+path,timeout=15) as result:return json.load(result)
monitor=get('/api/power-wall/energy-monitor');strict={w:get('/api/power-wall/energy-balance?window='+w).get('state') for w in ('day','month','year')}
result={'ok':True,'scope':'current_read_only_snapshot_not_old_baseline_preservation','checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'runtime':rows,'runtime_matches_previous_auth_baseline':all(v['matches_previous_auth_baseline'] for v in rows.values()),'compose_sha256':compose,'compose_matches_previous_auth_baseline':compose=='1b4768c54835faf8aeba8c6bd1b93dc856734ed627049651074223d184ea6a4f','original_sources_unchanged':len(selection),'original_source_drift':changed,'estimated_monitor_state':monitor.get('state'),'estimated_monitor_available':monitor.get('available'),'physical_balance_verified':monitor.get('physical_balance_verified'),'strict_balance_states':strict,'production_changed_by_this_unit':False,'current_production_compatibility_verified':False,'source_rebase_required_before_ui_or_release':True,'documented_intervening_maintenance':['PROD-LOG-052','PROD-LOG-053','PROD-LOG-054','PROD-LOG-055']}
(work/'preservation.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
