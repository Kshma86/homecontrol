"""Proposed per-rule authorization requirements, not an installed policy engine."""
import csv,json
from collections import Counter
from pathlib import Path
WORK=Path('/tmp/hc-identity-plan-20261201')
r=json.loads((WORK/'routes-final.json').read_text());entries=[]
def classify(row,method):
 p=row['path'];unsafe=method not in ('GET','HEAD','OPTIONS');scope='installation';note='';fresh=False
 if p=='/health/live' or p=='/':return dict(action=None,resource='public_minimal',audience='public',fresh_auth=False,note='Minimal liveness/root only; no data or command access.')
 if p.startswith('/static/') or p=='/admin':return dict(action=None,resource='backend_legacy',audience='deny_or_existing_410',fresh_auth=False,note='Backend static overlap must be disabled/resolved; frontend login assets are separately served by Nginx.')
 if p.startswith('/health'):return dict(action='health.inspect',resource='infrastructure',audience='internal_probe',fresh_auth=False,note='Explicit infrastructure path; not a user/owner bypass and not trusted from forwarded headers.')
 action='system.read'
 if p.startswith('/api/admin/'):
  if '/restart' in p:action='host.restart';fresh=True
  elif p=='/api/admin/shutdown':action='host.shutdown' if unsafe else 'host.read';fresh=unsafe
  elif '/host-jobs/' in p:action='host.read';scope='job_owner_and_installation'
  elif '/radiator-monitor/command' in p:action='device.control';scope='device_from_binding'
  elif '/season-profiles/' in p and unsafe:action='automation.configure';scope='domain_from_server_validation'
  elif unsafe:action='system.configure';fresh=True
 elif p.startswith('/api/debug/network'):
  action='network.credentials.write' if '/credentials/' in p else 'network.refresh' if '/retry/' in p else 'network.read';fresh='/credentials/' in p
 elif p.startswith('/api/debug/'):action='diagnostics.read';note='Logs require redaction and allowlisted container resolution.'
 elif p.startswith('/api/sql-lab/'):
  action='sql.query' if p.endswith('/query') else 'sql.inspect';note='SQL POST/query is read-only DB work but remains privileged data access; DB role/timeout/limits stay mandatory.'
 elif p.startswith('/api/backup'):
  action='backup.restore' if '/restore' in p else 'backup.configure' if '/settings' in p else 'backup.read' if not unsafe or p.endswith('/status') else 'backup.create';fresh=action in ('backup.restore','backup.configure');note='Backup-name resolver, release restrictions, staging-only restore and operation ownership remain separate checks.'
 elif p.startswith('/api/utility'):
  action='utility.configure' if unsafe and '/p1/' in p else 'utility.readings.write' if unsafe and '/readings' in p else 'utility.configure' if unsafe else 'utility.read';scope='meter_from_database' if '<int:meter_id>' in p else 'installation'
 elif p.startswith('/api/context'):
  action='context.invalidate' if unsafe else 'context.read';note='Resolve/project authorized sections and event payloads after shared cache; whole context requires installation grant.'
 elif p.startswith('/api/mower'):
  scope='device_from_binding'
  if '/notes' in p:
   action='notes.write' if unsafe else 'notes.read';scope='owned_or_explicitly_shared_note';note='Resolve note ownership/legacy household visibility on server, not from supplied scope.'
  elif '/operator/login' in p or '/operator/logout' in p or p.endswith('/operator'):
   action='auth.legacy';note='Retire/adapt legacy mower login; it cannot grant common application authority.'
  elif '/firmware' in p:action='firmware.update' if unsafe else 'firmware.read';fresh=unsafe;note='Existing native release/hash/session/staging/interlocks remain required.'
  elif '/parameters' in p or '/motor-test' in p:
   action='mower.configure' if unsafe or p.endswith('/reconcile') else 'mower.read';fresh=action=='mower.configure'
   if p.endswith('/reconcile'):note='GET can reconcile durable operation state; not classified as ordinary viewing.'
  elif row['transport']=='websocket':action='mower.control';fresh=True;note='Authorize handshake and every control message; expiry/revocation closes relay and stops control.'
  elif unsafe:action='mower.control';fresh=True
  else:action='mower.read'
 elif p.startswith('/api/irrigation'):
  scope='device_or_zone_from_database'
  action='automation.configure' if unsafe and any(s in p for s in ('config','schedules','nano-config')) else 'irrigation.control' if unsafe and any(s in p for s in ('command','manual/','evaluate')) else 'integration.refresh' if unsafe else 'irrigation.read'
  if '/statistics' in p:scope='installation'
 elif p.startswith('/api/climate'):
  scope='device_from_payload_or_binding' if unsafe else 'installation';action='climate.control' if unsafe and p.endswith('/command') else 'automation.configure' if unsafe else 'climate.read'
 elif p.startswith('/api/combustion-safety'):
  action='safety.configure' if unsafe and p.endswith('/config') else 'safety.acknowledge' if unsafe and p.endswith('/acknowledge') else 'device.control' if unsafe else 'safety.read';fresh=action=='safety.configure';note='Independent hardware/domain protections and automatic safety stops stay authoritative.'
 elif p.startswith('/api/xiaomi-x10'):
  scope='device_from_binding';action='robot.control' if unsafe else 'robot.read'
 elif p.startswith('/api/power-wall') or p.startswith('/api/tuya') or p.startswith('/api/solar'):
  action='device.control' if p.endswith('/command') else 'automation.configure' if unsafe and any(s in p for s in ('policy','scheduler')) else 'device.configure' if unsafe else 'energy.read';scope='entity_from_database' if unsafe else 'installation'
 elif p.startswith('/api/process-bindings'):action='integration.configure' if unsafe else 'integration.read';fresh=unsafe
 elif p.startswith('/api/scheduler') or p.startswith('/api/v2/simulate'):action='automation.simulate' if '/simulate/' in p else 'automation.configure' if unsafe else 'automation.read'
 elif p.startswith('/api/ai/'):
  action='host.restart' if '/restart' in p or '/node/wake' in p else 'device.control' if '/node/command' in p else 'ai.configure' if unsafe and '/chat' not in p else 'ai.use' if p.endswith('/chat') else 'ai.read';fresh=action in ('host.restart','ai.configure');note='Restricted release policy still applies; AI receives only actor-authorized context.'
 elif p.startswith('/api/page-usage'):action='usage.write' if unsafe else 'usage.read';note='Derive actor from session; event payload cannot impersonate another user.'
 elif p.startswith('/api/notes'):action='notes.write' if unsafe else 'notes.read';scope='owned_or_explicitly_shared_note'
 elif p.startswith('/api/play'):action='device.control' if p.endswith('/command') else 'device.configure' if unsafe else 'device.read';scope='slot_entity_from_database'
 return dict(action=action,resource=scope,audience='authenticated_scoped',fresh_auth=fresh,note=note or 'Server-resolved resource; action grant never bypasses domain or deployment guards.')
for row in r['routes']:
 for method in row['methods']:
  item=dict(path=row['path'],method=method,transport=row['transport'],source=row['source'],line=row['line'],**classify(row,method))
  item['additional_dispatch_or_projection_review_required']=('<action>' in row['path'] or row['path'].startswith('/api/context') or (row['path'].endswith('/command') and method=='POST'))
  entries.append(item)
result={'schema':'hc.identity.proposed_route_requirements.v1','enforced':False,'default':'deny_unknown_route_action_or_resource','classification':'design_proposal_requires_domain_resolvers_and_integration_acceptance','entries':entries,'summary':{'rules':len(entries),'by_audience':dict(Counter(x['audience'] for x in entries)),'by_action':dict(Counter(x['action'] for x in entries if x['action']))},'production_changed':False}
(WORK/'route-requirements.json').write_text(json.dumps(result,indent=2)+'\n')
with (WORK/'route-requirements.csv').open('w',newline='') as stream:
 writer=csv.DictWriter(stream,fieldnames=['method','path','transport','action','resource','audience','fresh_auth','source','line','note','additional_dispatch_or_projection_review_required']);writer.writeheader();writer.writerows(entries)
print(json.dumps(result['summary']))
