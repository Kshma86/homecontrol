"""Restore the verified integration parent, then the rollup contention fix."""
import argparse,hashlib,importlib.util,json,subprocess,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
PARENT=HERE.parent/'dev03-integration-20261130'

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    if args.output.parent!=Path('/tmp') or args.output.exists() or args.output.is_symlink():raise ValueError('Use a new direct child of /tmp')
    m=json.loads((HERE/'candidate-manifest.json').read_text())
    for path,expected in [(PARENT/'candidate-manifest.json',m['parent_manifest_sha256']),(PARENT/'restore_candidate.py',m['parent_restore_sha256']),(HERE/'changes.patch',m['patch_sha256'])]:
        if hashlib.sha256(path.read_bytes()).hexdigest()!=expected:raise ValueError('Evidence mismatch: '+path.name)
    spec=importlib.util.spec_from_file_location('integration_parent_restore',PARENT/'restore_candidate.py');parent=importlib.util.module_from_spec(spec);spec.loader.exec_module(parent)
    sys.argv=['parent_restore','--output',str(args.output)];parent.main()
    subprocess.run(['patch','--batch','--forward','--directory',str(args.output),'-p1','-i',str(HERE/'changes.patch')],check=True)
    for name,expected in m['source_sha256'].items():
        path=args.output/name
        if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest()!=expected:raise ValueError('Restored mismatch: '+name)
    print('Rollup contention candidate restored and verified: '+str(args.output))

if __name__=='__main__':main()
