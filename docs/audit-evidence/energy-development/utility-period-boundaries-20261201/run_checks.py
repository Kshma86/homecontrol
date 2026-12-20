"""Repeat one finite acceptance profile in the unchanged deployed backend image."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

IMAGE = 'sha256:5ab83e44d943e8a55c86cb3a0623cc85b52c2bfbd18d0cf1ea4573c70efb73ca'
PROFILES = {
    'calendar': (['test_energy_monitor_periods'], 12),
    'billing': (['test_electricity_saldo', 'test_energy_history_service', 'test_utility_clock_skew'], 77),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('profile', choices=PROFILES)
    parser.add_argument('--source', type=Path, required=True)
    args = parser.parse_args()
    package = Path(__file__).resolve().parent
    manifest = json.loads((package / 'source-manifest.json').read_text())
    source = args.source.resolve()
    for name, digest in manifest['source_sha256'].items():
        path = source / name
        if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise SystemExit('source verification failed: ' + name)
    expected = {name: manifest['source_sha256']['infra/backend/'+name]
                for name in ['energy_monitor_service.py', 'energy_site_service.py', 'electricity_saldo_service.py']}
    names, count = PROFILES[args.profile]
    code = '''import hashlib,json,sys,unittest
from pathlib import Path
sys.path.insert(0,'/app')
import energy_monitor_service,energy_site_service,electricity_saldo_service
expected=EXPECTED
for name,digest in expected.items():assert hashlib.sha256(Path('/app',name).read_bytes()).hexdigest()==digest,name
sys.path[:0]=['/src/infra/backend/tests','/src/apps/hc_ingest'];sys.path.append('/src/infra/backend')
r=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromNames(NAMES))
summary=dict(ok=r.wasSuccessful() and not r.skipped and r.testsRun==COUNT,tests=r.testsRun,
             failures=len(r.failures),errors=len(r.errors),skipped=len(r.skipped),
             deployed_modules_hash_verified=len(expected),network='none',production_changed=False)
print(json.dumps(summary));raise SystemExit(not summary['ok'])
'''.replace('EXPECTED', repr(expected)).replace('NAMES', repr(names)).replace('COUNT', repr(count))
    command = ['docker', 'run', '--rm', '--pull', 'never', '--network', 'none', '--read-only',
               '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--cpus', '1',
               '--memory', '512m', '--pids-limit', '128', '--tmpfs', '/tmp:rw,nosuid,nodev,size=64m',
               '--mount', f'type=bind,src={source},dst=/src,readonly', '--entrypoint', 'python',
               IMAGE, '-B', '-c', code]
    result = subprocess.run(command, capture_output=True, timeout=120)
    output = Path(tempfile.mkdtemp(prefix='hc-utility-periods-'+args.profile+'-', dir='/tmp'))
    (output / 'tests.log').write_bytes(result.stdout + result.stderr)
    if result.returncode:
        print(result.stderr.decode()[-3500:])
        raise SystemExit(result.returncode)
    summary = json.loads(result.stdout.decode().splitlines()[-1])
    (output / 'summary.json').write_text(json.dumps(summary, indent=2)+'\n')
    print(json.dumps(dict(profile=args.profile, output=str(output), **summary)))


if __name__ == '__main__':
    main()
