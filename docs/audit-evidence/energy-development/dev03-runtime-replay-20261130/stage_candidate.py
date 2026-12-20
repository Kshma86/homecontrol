"""Stage exactly the manifest files for an offline baked candidate image."""
import argparse,hashlib,json,shutil
from pathlib import Path
HERE=Path(__file__).resolve().parent
p=argparse.ArgumentParser();p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--role',choices=('backend','ingest'),required=True);a=p.parse_args()
source=a.source.resolve();target=a.output
assert source.parent==Path('/tmp') and not a.source.is_symlink()
assert target.parent.resolve()==Path('/tmp') and not target.exists() and not target.is_symlink()
checks=json.loads((HERE/'source-reference.json').read_text())['source_sha256']
for n,h in checks.items():assert not (source/n).is_symlink() and hashlib.sha256((source/n).read_bytes()).hexdigest()==h,n
target.mkdir()
for n in checks:
 q=target/n;q.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source/n,q)
(target/'.hc-test-source.json').write_text(json.dumps({'policy_profile':'deployed','source_sha256':checks,'production_changed':False},indent=2))
shutil.copyfile(HERE/('Dockerfile.'+a.role),target/'Dockerfile')
print(json.dumps({'source_files':len(checks),'role':a.role,'context':str(target)}))
