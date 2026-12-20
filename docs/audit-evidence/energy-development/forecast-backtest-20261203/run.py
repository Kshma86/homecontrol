"""Read-only host launcher. Uses a separate interpreter, never imports app.py."""
import base64
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
RELEASE = ROOT/'docs/audit-evidence/energy-release/recommendation-observation-20261203'


def run(args, **options):
    result = subprocess.run(args, capture_output=True, timeout=70, **options)
    if result.returncode:
        raise RuntimeError('readonly_subprocess_failed')
    return result.stdout


def snapshot(names):
    raw = json.loads(run(['docker', 'inspect', *names]))
    return {r['Name'].lstrip('/'): dict(id=r['Id'], image=r['Image'],
        started_at=r['State']['StartedAt'], restarts=r['RestartCount'],
        status=r['State']['Status'], health=r['State'].get('Health', {}).get('Status')) for r in raw}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=HERE)
    args = parser.parse_args()
    destination = args.output.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    if (destination/'live-report.json').exists() or (destination/'dataset.json').exists():
        raise ValueError('evidence_already_exists_choose_new_directory')
    # This task is strictly tied to the verified currently deployed model.
    for line in (RELEASE/'SHA256SUMS').read_text().splitlines():
        expected, name = line.split('  ', 1)
        if hashlib.sha256((RELEASE/name).read_bytes()).hexdigest() != expected:
            raise ValueError('sealed_release_changed')
    manifest = json.loads((RELEASE/'release-manifest.json').read_text())
    names = [s['container'] for s in manifest['services'].values()]+list(manifest['unrelated_containers'])
    before = snapshot(names)
    expected_image = manifest['services']['backend']['candidate_image_id']
    if before['homecontrol-backend']['image'] != expected_image:
        raise ValueError('unexpected_runtime_model')
    compose_before = hashlib.sha256(Path(manifest['compose_file']).read_bytes()).hexdigest()
    modules = {name:base64.b64encode((HERE/(name+'.py')).read_bytes()).decode()
               for name in ('backtest', 'collect_readonly')}
    program = '''import base64,json,sys,types
sys.path.insert(0,'/app')
for name,payload in MODULES.items():
    module=types.ModuleType(name);module.__file__='/audit-backtest/'+name+'.py';sys.modules[name]=module
    exec(compile(base64.b64decode(payload),module.__file__,'exec'),module.__dict__)
try:
    result=sys.modules['collect_readonly'].collect(SOURCES)
    print(json.dumps(result,allow_nan=False))
except Exception as error:
    print(json.dumps(dict(ok=False,error_type=type(error).__name__,error='readonly_backtest_failed')))
    sys.exit(1)
'''.replace('MODULES', repr(modules)).replace('SOURCES', repr(manifest['backend_sources']))
    output = run(['docker', 'exec', '-i', 'homecontrol-backend', 'python', '-B', '-'], input=program.encode())
    result = json.loads(output)
    if result.get('ok') is not True:
        raise ValueError('readonly_report_failed')
    after = snapshot(names)
    compose_after = hashlib.sha256(Path(manifest['compose_file']).read_bytes()).hexdigest()
    if before != after or compose_before != compose_after:
        raise ValueError('runtime_changed_during_readonly_check')
    result['preservation'] = dict(containers_unchanged=True, containers=after,
        compose_unchanged=True, compose_sha256=compose_after, production_changed=False,
        code_executed_in_separate_process_memory=True, application_modules_modified=False)
    (destination/'live-report.json').write_text(json.dumps(result, indent=2, allow_nan=False)+'\n')
    (destination/'dataset.json').write_text(json.dumps(result['dataset'], indent=2, allow_nan=False)+'\n')
    print(json.dumps(dict(ok=True, channels={key:dict(status=value['status'],
        **value['statistics']) for key,value in result['report']['channels'].items()},
        production_changed=False), allow_nan=False))


if __name__ == '__main__':
    main()
