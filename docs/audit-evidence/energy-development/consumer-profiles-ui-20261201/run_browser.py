import argparse
import json
from pathlib import Path
import subprocess

kit = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument('--output', type=Path, default=kit / 'browser-output-final')
args = parser.parse_args()
output = args.output.resolve()
assert not output.exists(), 'Use a new browser output directory'
assert (kit / 'checks-final/dist/index.html').is_file(), 'Run the final frontend build first'
assert (kit / 'inventory-snapshot.json').is_file(), 'Capture the read-only inventory first'
output.mkdir(parents=True)
command = ['docker', 'run', '--rm', '--pull', 'never', '--network', 'host', '--read-only',
           '--memory', '1g', '--cpus', '2', '--pids-limit', '256', '--user', '1000:1000',
           '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
           '--tmpfs', '/tmp:rw,exec,nosuid,nodev,size=256m',
           '--mount', f'type=bind,src={kit},dst=/kit,readonly',
           '--mount', f'type=bind,src={output},dst=/output', '--entrypoint', 'node',
           'sha256:17403932fb05e99a328edbed8000a1ed42ba716a5444fa25d8b48af12332ad25', '/kit/browser.cjs']
with (output / 'browser.log').open('wb') as log:
    result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, timeout=150)
if result.returncode:
    raise SystemExit('Browser preview failed; see browser.log and browser-result.json')
report = json.loads((output / 'browser-result.json').read_text())
assert report['ok'] and len(report['viewports']) == 2
print(json.dumps({'ok': True, 'viewports': [v['viewport']['width'] for v in report['viewports']],
                  'profile_api_injection': True, 'production_changed': False}))
