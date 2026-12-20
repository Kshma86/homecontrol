"""Read-only verification of prior evidence, original sources and app containers."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

KIT=Path(__file__).resolve().parent;ROOT=KIT.parents[3]
p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);a=p.parse_args()
if a.output.exists():p.error('Use a new output file')
packages=['energy-development/consumer-profiles-20261201','energy-development/consumer-profiles-ui-20261201',
 'energy-release/consumer-profiles-recovery-20261201','energy-release/consumer-profiles-recovery-20261201-execution',
 'energy-development/consumer-constraints-20261202','energy-development/consumer-workflow-20261202','energy-development/consumer-integration-20261202']
counts={}
for name in packages:
    directory=ROOT/'docs/audit-evidence'/name;entries=(directory/'SHA256SUMS').read_text().splitlines()
    for entry in entries:
        digest,file=entry.split('  ',1)
        assert hashlib.sha256((directory/file).read_bytes()).hexdigest()==digest,(name,file)
    counts[name]=len(entries)
original=json.loads((ROOT/'docs/audit-evidence/energy-development/dev02-04-20261129/source-selection.json').read_text())
for name,value in original['files'].items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==value['sha256'],name
before=json.loads((KIT/'checks-image/result.json').read_text())['before']
rows=json.loads(subprocess.run(['docker','inspect',*before.keys()],capture_output=True,check=True).stdout)
after={row['Name']:{'Id':row['Id'],'Image':row['Image'],'RestartCount':row['RestartCount'],
    'StartedAt':row['State']['StartedAt']} for row in rows}
assert after==before
report={'ok':True,'previous_packages_verified':counts,'original_sources_verified':len(original['files']),
    'application_containers_unchanged':True,'containers':after,'production_changed':False}
a.output.write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({'ok':True,'previous_evidence_files':sum(counts.values()),'original_sources_verified':len(original['files'])}))
