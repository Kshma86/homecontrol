"""Stage only verified candidate files; no production source/runtime fallback."""
import argparse,hashlib,json,shutil
from pathlib import Path

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--candidate',type=Path,required=True);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    root=Path(__file__).resolve().parent
    reference=json.loads((root/'source-reference.json').read_text())
    source=args.candidate.resolve();target=args.output
    if source.parent!=Path('/tmp') or target.parent.resolve()!=Path('/tmp') or target.exists() or target.is_symlink():
        raise ValueError('Use disposable candidate and new output directly under /tmp')
    for name,digest in reference['source_sha256'].items():
        p=source/name
        if p.is_symlink() or hashlib.sha256(p.read_bytes()).hexdigest()!=digest:raise ValueError('Candidate hash mismatch: '+name)
    target.mkdir()
    for name in reference['source_sha256']:
        dest=target/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source/name,dest)
    (target/'.hc-test-source.json').write_text(json.dumps(dict(policy_profile='deployed',source_sha256=reference['source_sha256'],production_changed=False),indent=2)+'\n')
    shutil.copyfile(root/'Dockerfile.backend',target/'Dockerfile')
    print(json.dumps(dict(source_files=len(reference['source_sha256']),output=str(target))))

if __name__=='__main__':main()
