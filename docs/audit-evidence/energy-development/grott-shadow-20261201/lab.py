"""Repeat the offline image tests and synthetic CLI, without production mounts."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile


def run(command):
    result = subprocess.run(command, capture_output=True, text=True, timeout=90)
    if result.returncode:
        raise RuntimeError(result.stdout[-1500:] + result.stderr[-3500:])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', help='Existing locally built lab image; no pull')
    parser.add_argument('--upstream', type=Path, help='Optional pinned normalized upstream files')
    args = parser.parse_args()
    package = Path(__file__).resolve().parent
    image = args.image or (package / 'shadow-image.id').read_text().strip()
    base = ['docker', 'run', '--rm', '--pull', 'never', '--network', 'none', '--read-only',
            '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--memory', '256m',
            '--pids-limit', '64', '--cpus', '1', '--tmpfs', '/tmp:rw,nosuid,nodev,size=64m']
    code = ('import sys,unittest;sys.path[:0]=["/shadow","/shadow/tests"];'
            'r=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.discover("/shadow/tests"));'
            'assert r.testsRun==31 and not r.skipped;raise SystemExit(not r.wasSuccessful())')
    tests = run(base + ['--entrypoint', 'python', image, '-B', '-c', code])
    print(tests.stderr, end='')
    with tempfile.TemporaryDirectory(prefix='hc-grott-offline-', dir='/tmp') as tmp:
        output = Path(tmp)
        output.chmod(0o777)  # Only synthetic, fictional lab records enter this directory.
        run(base + ['--mount', f'type=bind,src={package}/synthetic-input,dst=/input,readonly',
                    '--mount', f'type=bind,src={output},dst=/output', image,
                    '--config', '/input/config.json', '--capture', '/input/fixture.pcap',
                    '--reference', '/input/reference.jsonl', '--output', '/output/result.json'])
        result = json.loads((output / 'result.json').read_text())
        assert result['inspection_ok'] and result['decoded_records'] == 3
        assert result['comparison']['matched_pairs'] == 3 and result['comparison']['failed_pairs'] == 0
        assert result['cutover_allowed'] is False and result['physical_balance_verified'] is False
    differential = None
    if args.upstream:
        import hashlib
        lock = json.loads((package / 'upstream-lock.json').read_text())
        for name, digest in lock['files'].items():
            assert hashlib.sha256((args.upstream / name).read_bytes()).hexdigest() == digest
        differential = json.loads(run(base + ['--mount', f'type=bind,src={args.upstream.resolve()},dst=/upstream,readonly',
                 '--mount', f'type=bind,src={package}/upstream_differential.py,dst=/test_differential.py,readonly',
                 '--entrypoint', 'python', image, '-B', '/test_differential.py']).stdout)
    print(json.dumps(dict(ok=True, unit_tests=31, synthetic_cli_pairs=3, differential=differential,
                          real_logger_compatibility_verified=False, cutover_allowed=False,
                          production_changed=False)))


if __name__ == '__main__':
    main()
