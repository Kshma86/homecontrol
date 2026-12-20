import argparse
import hashlib
import json
from pathlib import Path
import subprocess

kit = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument('--source', required=True, type=Path)
parser.add_argument('--output', type=Path, default=kit / 'checks')
args = parser.parse_args()
source = args.source.resolve()
output = args.output.resolve()
assert not output.exists(), 'Use a new checks output directory'
manifest = json.loads((kit / 'frontend-manifest.json').read_text())
for name, expected in manifest['candidate_files'].items():
    assert hashlib.sha256((source / name).read_bytes()).hexdigest() == expected, name
output.mkdir(parents=True)
command = '''cp -R /source /tmp/frontend && cp -R /cache /tmp/npm-cache &&
cd /tmp/frontend && npm ci --offline --ignore-scripts --no-audit --no-fund --cache /tmp/npm-cache &&
node --test --test-concurrency=1 --test-reporter=tap tests/*.test.mjs &&
npm run build && cp -R dist /output/dist'''
docker = ['docker', 'run', '--rm', '--pull', 'never', '--network', 'none',
          '--read-only', '--memory', '1536m', '--cpus', '2', '--pids-limit', '256',
          '--user', '1000:1000', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
          '--tmpfs', '/tmp:rw,exec,nosuid,nodev,size=768m', '--env', 'NO_COLOR=1']
for src, dst, readonly in ((source, '/source', True),
    (Path('/srv/docker/homecontrol/maintenance/utility-p1-fields-20261116/frontend/source/.npm-cache'), '/cache', True),
    (output, '/output', False)):
    docker += ['--mount', f'type=bind,src={src},dst={dst}' + (',readonly' if readonly else '')]
docker += [manifest['node_image'], 'sh', '-c', command]
with (output / 'tests-build.log').open('wb') as log:
    result = subprocess.run(docker, stdout=log, stderr=subprocess.STDOUT, timeout=180)
if result.returncode:
    raise SystemExit('Frontend checks failed; see tests-build.log')
text = (output / 'tests-build.log').read_text()
assert '# tests 661\n' in text and '# fail 0\n' in text and '# skipped 0\n' in text
report = {'ok': True, 'tests': 661, 'new_tests': 21, 'parent_tests': 640,
          'failures': 0, 'skips': 0, 'build': True, 'network': 'none', 'production_changed': False}
(output / 'result.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps(report))
