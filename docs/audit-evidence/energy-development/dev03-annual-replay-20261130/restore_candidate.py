"""Restore the unchanged 860-file candidate through its verified parent chain."""
import argparse,hashlib,importlib.util,json,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
PARENT=HERE.parent/'dev03-runtime-replay-20261130'
def main():
 p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);a=p.parse_args()
 if a.output.parent!=Path('/tmp') or a.output.exists() or a.output.is_symlink():raise ValueError('New direct child of /tmp required')
 m=json.loads((HERE/'candidate-manifest.json').read_text())
 for name,key in [('candidate-manifest.json','parent_manifest_sha256'),('restore_candidate.py','parent_restore_sha256')]:
  assert hashlib.sha256((PARENT/name).read_bytes()).hexdigest()==m[key]
 spec=importlib.util.spec_from_file_location('replay_parent',PARENT/'restore_candidate.py');parent=importlib.util.module_from_spec(spec);spec.loader.exec_module(parent)
 sys.argv=['parent','--output',str(a.output)];parent.main()
 for n,h in m['source_sha256'].items():assert not (a.output/n).is_symlink() and hashlib.sha256((a.output/n).read_bytes()).hexdigest()==h,n
 print('Annual replay candidate restored and all 860 hashes verified: '+str(a.output))
if __name__=='__main__':main()
