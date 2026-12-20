"""Restore the sealed parent and apply only explicit verified source payloads."""
import argparse,hashlib,importlib.util,json,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
PARENT=HERE.parent/'dev03-annual-replay-20261130'
def main():
 p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);a=p.parse_args()
 assert a.output.parent==Path('/tmp') and not a.output.exists() and not a.output.is_symlink()
 m=json.loads((HERE/'candidate-manifest.json').read_text())
 for name,key in [('candidate-manifest.json','parent_manifest_sha256'),('restore_candidate.py','parent_restore_sha256')]:assert hashlib.sha256((PARENT/name).read_bytes()).hexdigest()==m[key]
 spec=importlib.util.spec_from_file_location('parent_candidate',PARENT/'restore_candidate.py');parent=importlib.util.module_from_spec(spec);spec.loader.exec_module(parent);sys.argv=['parent','--output',str(a.output)];parent.main()
 for n in m['changed_files']:
  data=(HERE/'payload'/n).read_bytes();assert hashlib.sha256(data).hexdigest()==m['source_sha256'][n]
  dest=a.output/n;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
 for n,h in m['source_sha256'].items():assert hashlib.sha256((a.output/n).read_bytes()).hexdigest()==h,n
 print('Utility repair restored; all '+str(len(m['source_sha256']))+' source hashes verified.')
if __name__=='__main__':main()
