"""Build two narrow immutable overlays, without changing production containers."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

KIT = Path(__file__).resolve().parent
ROOT = KIT.parents[3]
DEV = ROOT / 'docs/audit-evidence/energy-development'

def command(args): return subprocess.check_output(list(map(str, args)), stderr=subprocess.PIPE)
def inspect(name): return json.loads(command(['docker', 'inspect', name]))[0]
def digest(data): return hashlib.sha256(data).hexdigest()
def save(name, value): (KIT / name).write_text(json.dumps(value, indent=2) + '\n')

for name in ('consumer-profiles-20261201', 'consumer-profiles-ui-20261201'):
    folder = DEV / name
    for line in (folder / 'SHA256SUMS').read_text().splitlines():
        expected, relative = line.split('  ', 1)
        assert digest((folder / relative).read_bytes()) == expected, relative
assert json.loads((DEV / 'consumer-profiles-ui-20261201/checks-final/result.json').read_text())['tests'] == 602
assert json.loads((DEV / 'consumer-profiles-ui-20261201/browser-accepted/browser-result.json').read_text())['ok']
raw = (ROOT / 'infra/docker-compose.yml').read_bytes()
assert digest(raw) == '09e41cf3836d3e28b8592143dc8e6cb68a476b507d8cd77824f9a48e4cdbce33', 'Compose drift'
model = json.loads(raw)
services = {}
for role in ('backend', 'frontend'):
    current = inspect('homecontrol-' + role)
    assert current['State']['Health']['Status'] == 'healthy'
    directory = KIT / ('image-' + role)
    directory.mkdir(exist_ok=True)
    if role == 'backend':
        for path in (DEV / 'consumer-profiles-20261201/payload/backend').glob('*.py'):
            shutil.copy2(path, directory / path.name)
        text = f"FROM {current['Image']}\nCOPY *.py /app/\n"
    else:
        shutil.copytree(DEV / 'consumer-profiles-ui-20261201/checks-final/dist', directory / 'dist')
        text = f"FROM {current['Image']}\nRUN rm -rf /usr/share/nginx/html/*\nCOPY dist/ /usr/share/nginx/html/\n"
    (directory / 'Dockerfile').write_text(text)
    tag = 'homecontrol-' + role + ':consumer-profiles-20261201'
    with (KIT / ('build-' + role + '.log')).open('wb') as log:
        subprocess.run(['docker', 'build', '--pull=false', '--network', 'none', '-t', tag, str(directory)],
                       stdout=log, stderr=subprocess.STDOUT, check=True,
                       env={**os.environ, 'DOCKER_BUILDKIT': '0'}, timeout=120)
    candidate, baseline = inspect(tag), inspect(current['Image'])
    assert candidate['Config'] == baseline['Config'], 'Image config changed'
    layers = baseline['RootFS']['Layers']
    assert candidate['RootFS']['Layers'][:len(layers)] == layers, 'Baseline layers changed'
    services[role] = dict(role=role, container='homecontrol-' + role,
        baseline_container_id=current['Id'], previous_ref=model['services'][role]['image'],
        previous_image_id=current['Image'], candidate_image_id=candidate['Id'])

def source_hashes(image):
    code = '''import hashlib,json,pathlib,ast
p=pathlib.Path('/app');files=sorted(p.rglob('*.py'))
for f in files:ast.parse(f.read_text())
files += [p/n for n in ('energy_monitor_config.json','deployment_policy.json') if (p/n).is_file()]
print(json.dumps({str(f.relative_to(p)):hashlib.sha256(f.read_bytes()).hexdigest() for f in files}))'''
    return json.loads(command(['docker', 'run', '--rm', '--pull', 'never', '--network', 'none',
        '--read-only', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
        '--entrypoint', 'python', image, '-B', '-c', code]))

before = source_hashes(services['backend']['previous_image_id'])
after = source_hashes(services['backend']['candidate_image_id'])
assert {n for n in after if before.get(n) != after[n]} == {
    'energy_consumer_profiles.py', 'power_wall_service.py', 'api_route_modules.py'}
assert not (before.keys() - after.keys())
promoted = raw
for role, item in services.items():
    old = ('"image": "' + item['previous_ref'] + '"').encode()
    assert promoted.count(old) == 1, 'Ambiguous image reference'
    promoted = promoted.replace(old, ('"image": "' + item['candidate_image_id'] + '"').encode(), 1)
expected = json.loads(raw)
for role, item in services.items(): expected['services'][role]['image'] = item['candidate_image_id']
assert json.loads(promoted) == expected
ingest = inspect('homecontrol-ingest')
others = {}
for name in command(['docker', 'ps', '--format', '{{.Names}}']).decode().splitlines():
    if name in ('homecontrol-backend', 'homecontrol-frontend'): continue
    c = inspect(name)
    others[name] = dict(Id=c['Id'], Image=c['Image'], RestartCount=c['RestartCount'], StartedAt=c['State']['StartedAt'])
m = dict(release='consumer-profiles-20261201', compose_file=str(ROOT / 'infra/docker-compose.yml'),
    compose_sha256=digest(raw), promoted_compose_sha256=digest(promoted), services=services,
    disabled_flags=['ENERGY_SITE_ENABLED','ENERGY_SITE_POWER_ENABLED','ENERGY_SITE_AGGREGATION_ENABLED','ENERGY_SITE_STORAGE_ENABLED'],
    ingest_container_id=ingest['Id'], ingest_image_id=ingest['Image'],
    previous_backend_sources=before, backend_sources=after,
    frontend_index_sha256=digest((KIT / 'image-frontend/dist/index.html').read_bytes()),
    unrelated_containers=others, database_migration=False, site_activation=False,
    planned_backend_interruption_seconds=120)
save('release-manifest.json', m)
print(json.dumps({'ok': True, 'images': {r: v['candidate_image_id'] for r, v in services.items()},
                  'backend_source_files': len(after), 'production_changed': False}))
