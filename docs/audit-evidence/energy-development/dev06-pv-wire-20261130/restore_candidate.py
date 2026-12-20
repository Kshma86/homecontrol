"""Restore verified readiness parent, then this three-file HA Growatt finite JSON correction."""
import argparse,hashlib,importlib.util,json,subprocess,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
PARENT=HERE.parent/'dev06-report-fix-20261130'

def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
 m=json.loads((HERE/'candidate-manifest.json').read_text())
 for p,h in [(PARENT/'candidate-manifest.json',m['parent_manifest_sha256']),(PARENT/'restore_candidate.py',m['parent_restore_sha256']),(HERE/'changes.patch',m['patch_sha256'])]:
  if hashlib.sha256(p.read_bytes()).hexdigest()!=h:raise ValueError('Evidence mismatch: '+p.name)
 spec=importlib.util.spec_from_file_location('readiness_parent_restore',PARENT/'restore_candidate.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
 sys.argv=['parent_restore','--output',str(args.output)];module.main()
 subprocess.run(['patch','--batch','--forward','--directory',str(args.output),'-p1','-i',str(HERE/'changes.patch')],check=True)
 for name,h in m['source_sha256'].items():
  path=args.output/name
  if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest()!=h:raise ValueError('Restored mismatch: '+name)
 print('PV wire correction restored and verified: '+str(args.output))
if __name__=='__main__':main()
