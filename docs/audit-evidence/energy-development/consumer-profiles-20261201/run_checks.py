"""Run the payload against the recorded production image without a network."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import argparse

kit = Path(__file__).resolve().parent
manifest = json.loads((kit / 'source-manifest.json').read_text())
parser = argparse.ArgumentParser()
parser.add_argument('--project-root', type=Path)
project_root = parser.parse_args().project_root
if project_root is None:
    if len(kit.parents) < 4:
        parser.error('--project-root is required outside the repository')
    project_root = kit.parents[3]
root = project_root.resolve()
for name, expected in manifest['files'].items():
    assert hashlib.sha256((kit / name).read_bytes()).hexdigest() == expected, name
for name, expected in manifest['parent_files'].items():
    assert hashlib.sha256((root / name).read_bytes()).hexdigest() == expected, name
for name, expected in manifest['test_inputs'].items():
    assert hashlib.sha256((root / name).read_bytes()).hexdigest() == expected, name
code = '''import sys,unittest,shutil,pathlib,json
target=pathlib.Path('/tmp/candidate');target.mkdir()
for source in pathlib.Path('/payload').glob('*.py'):shutil.copy2(source,target/source.name)
tests=target/'tests';tests.mkdir()
for folder in ('/payload/tests','/parent-tests','/regressions'):
 for source in pathlib.Path(folder).glob('*.py'):shutil.copy2(source,tests/source.name)
sys.path[:0]=[str(target),str(tests)]
suite=unittest.TestLoader().loadTestsFromNames(['test_energy_consumer_profiles','test_meter_history',
 'test_power_wall_service','test_energy_history_service','test_api_route_modules'])
r=unittest.TextTestRunner(verbosity=2).run(suite)
print(json.dumps({'tests':r.testsRun,'failures':len(r.failures),'errors':len(r.errors),'skips':len(r.skipped)}))
sys.exit(not(r.wasSuccessful() and r.testsRun==62 and not r.skipped))
'''
with tempfile.TemporaryDirectory(prefix='hc-consumer-profile-regressions-') as scratch:
    import shutil
    Path(scratch).chmod(0o755)
    for name in ('test_power_wall_service.py', 'test_energy_history_service.py', 'test_api_route_modules.py'):
        shutil.copy2(root / 'infra/backend/tests' / name, Path(scratch) / name)
    args = ['docker', 'run', '--rm', '--pull', 'never', '--network', 'none',
            '--read-only', '--memory', '512m', '--cpus', '1', '--pids-limit', '128',
            '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
            '--tmpfs', '/tmp:rw,nosuid,nodev,size=128m', '--env', 'PYTHONDONTWRITEBYTECODE=1']
    for source, target in ((kit / 'payload/backend', '/payload'),
                           (root / 'maintenance/boiler-play-chart-20261201/tests', '/parent-tests'),
                           (Path(scratch), '/regressions')):
        args += ['--mount', f'type=bind,src={source},dst={target},readonly']
    args += ['--entrypoint', 'python', manifest['baseline_backend_image'], '-B', '-c', code]
    result = subprocess.run(args, capture_output=True, timeout=90)
(kit / 'tests.log').write_bytes(result.stdout + result.stderr)
if result.returncode:
    raise SystemExit('Consumer profile checks failed; see tests.log')
report = json.loads(result.stdout.decode().splitlines()[-1])
report.update(new_tests=13, existing_regressions=49, network='none', production_changed=False)
(kit / 'test-result.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps(report))
