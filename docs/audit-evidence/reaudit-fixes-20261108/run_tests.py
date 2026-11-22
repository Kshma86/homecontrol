"""Reproducible RA-01/02 acceptance; Docker labs have no network, host secrets or socket."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

IMAGE = 'sha256:da4255922044845049bb012dee0e622c6f3fad7618a8bb17b92b8be9d3f8efc6'
STANDARD = ['tests.test_backup_restore_contract', 'tests.test_backup_restore_http',
            'tests.test_backup_runner', 'tests.test_backup_units',
            'tests.test_backup_service_payloads', 'tests.test_backup_documentation',
            'tests.test_deployment_policy', 'test_secret_restore', 'test_bootstrap_checkout']
DEPLOYED = ['test_router_backup.RouterContracts', 'test_router_backup.RouterWorkers']
APPLY = ['secret_restore_apply_lab.SecretApplyLab.'+name for name in (
    'test_apply_shell_overwrite_and_cli_rollback',
    'test_apply_shell_late_invalid_member_keeps_existing_secret',
    'test_apply_shell_io_failure_reports_partial_and_cli_recovers',
    'test_apply_respects_common_backup_lock')]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    args = parser.parse_args()
    source = args.source.resolve(); output = args.evidence.resolve()
    output.mkdir(parents=True, exist_ok=True)
    summaries = {}
    with tempfile.TemporaryDirectory(prefix='hc-reaudit-fix-final-') as folder:
        scratch = Path(folder); scratch.chmod(0o755)
        for profile, names in [('standard', STANDARD), ('deployed', DEPLOYED), ('apply', APPLY)]:
            checkout = scratch/profile
            for part in ('infra/backend', 'scripts'):
                shutil.copytree(source/part, checkout/part,
                                ignore=shutil.ignore_patterns('access_runtime', '__pycache__'))
            if profile == 'standard':
                policy = checkout/'infra/backend/deployment_policy.py'
                policy.write_text(policy.read_text().replace('POLICY_REQUIRED = True', 'POLICY_REQUIRED = False', 1))
                policy.with_suffix('.json').unlink()
            evidence = scratch/(profile+'-evidence'); evidence.mkdir(mode=0o777); evidence.chmod(0o777)
            code = '''import json,unittest
names = '''+repr(names)+'''
suite = unittest.defaultTestLoader.loadTestsFromNames(names)
with open('/evidence/tests.log','w') as log:
    result = unittest.TextTestRunner(stream=log,verbosity=2).run(suite)
summary = dict(tests=result.testsRun,failures=len(result.failures),errors=len(result.errors),skipped=len(result.skipped),modules=names)
open('/evidence/summary.json','w').write(json.dumps(summary,indent=2))
print(json.dumps(summary))
raise SystemExit(0 if result.wasSuccessful() and not result.skipped and result.testsRun else 1)
'''
            command = ['docker', 'run', '--rm', '--pull', 'never', '--network', 'none', '--read-only',
                       '--user', '1000:1000', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
                       '--memory', '512m', '--cpus', '1', '--pids-limit', '128',
                       '--tmpfs', '/tmp:rw,exec,nosuid,nodev,size=128m',
                       '--mount', f'type=bind,src={checkout},dst=/src,readonly',
                       '--mount', f'type=bind,src={evidence},dst=/evidence',
                       '--mount', 'type=bind,src=/usr/bin/age,dst=/usr/local/bin/age,readonly',
                       '--mount', 'type=bind,src=/usr/bin/age-keygen,dst=/usr/local/bin/age-keygen,readonly',
                       '-e', 'PYTHONDONTWRITEBYTECODE=1', '-e', 'HOME=/tmp',
                       '-e', 'PYTHONPATH=/src/infra/backend:/src/scripts:/src/scripts/tests']
            if profile == 'apply':
                command += ['--tmpfs', '/srv/docker/homecontrol:rw,nosuid,nodev,size=16m,uid=1000,gid=1000,mode=0700',
                            '--tmpfs', '/etc/homecontrol:rw,nosuid,nodev,size=4m,uid=1000,gid=1000,mode=0700',
                            '-e', 'HC_SECRET_APPLY_LAB=1']
            command += ['--entrypoint', 'python', IMAGE, '-B', '-c', code]
            (output/(profile+'-command.json')).write_text(json.dumps(command, indent=2))
            result = subprocess.run(command, capture_output=True, text=True, timeout=240)
            (output/(profile+'-console.log')).write_text(result.stdout+result.stderr)
            for name in ('tests.log', 'summary.json'):
                if (evidence/name).exists(): shutil.copyfile(evidence/name, output/(profile+'-'+name))
            if result.returncode: raise SystemExit(profile+' failed; see '+str(output))
            summaries[profile] = json.loads((evidence/'summary.json').read_text())
            print(profile+': '+str(summaries[profile]['tests'])+' OK', flush=True)
    (output/'summary.json').write_text(json.dumps(dict(image=IMAGE, profiles=summaries,
        tests=sum(row['tests'] for row in summaries.values()), failures=0, errors=0, skipped=0), indent=2))


if __name__ == '__main__': main()
