#!/usr/bin/env python3
"""Strict archive/snapshot selection shared by the restore entry points."""
import argparse
import copy
from contextlib import nullcontext
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import sys
import tarfile
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'infra/backend'))
from backup_protocol import atomic_json, sha256, verify_archive
from backup_restore import archive_index, canonical
import backup_restore

CANONICAL = '/srv/docker/homecontrol'


def snapshot(rows, requested='latest'):
    candidates = [row for row in rows if 'homecontrol' in (row.get('tags') or [])
                  and isinstance(row.get('id'), str) and len(row['id']) == 64
                  and all(c in '0123456789abcdef' for c in row['id'])]
    if requested != 'latest':
        candidates = [row for row in candidates if row['id'].startswith(requested)]
        if len(candidates) != 1: raise ValueError('Snapshot ID is missing or ambiguous in homecontrol tag')
    if not candidates: raise ValueError('No homecontrol snapshot')
    return max(candidates, key=lambda row: row.get('time', ''))['id']


def latest_archive(directory):
    root = Path(directory)
    candidates = [p for p in root.glob('homecontrol_*.tar.gz') if p.is_file() and not p.is_symlink()]
    if not candidates: raise ValueError('Restored snapshot contains no HomeControl archive')
    return max(candidates, key=lambda p: (p.stat().st_mtime_ns, p.name))


def prepare_database(archive_path, work_root):
    archive_path = Path(archive_path)
    with tarfile.open(archive_path, 'r:gz') as archive:
        index, _ = archive_index(archive)
        checked = verify_archive(archive_path)
        dumps = [(name, member) for name, member in index.items()
                 if name.startswith('postgres/') and name.endswith('.dump') and member.isfile()]
        if len(dumps) != 1: raise ValueError('Selected verified archive must contain exactly one PostgreSQL dump')
        name, member = dumps[0]
        if not member.size: raise ValueError('Empty database dump')
        Path(work_root).mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix='selected-archive-', dir=work_root))
        stage.chmod(0o700)
        dump = stage/'database.dump'
        try:
            with archive.extractfile(member) as source, dump.open('xb') as target:
                shutil.copyfileobj(source, target)
                target.flush(); os.fsync(target.fileno())
            dump.chmod(0o600)
            result = dict(version=1, archive=str(archive_path.absolute()), archive_sha256=checked['sha256'],
                          member=name, dump=str(dump), dump_sha256=sha256(dump))
            atomic_json(stage/'selection.json', result, 0o600)
            return result
        except Exception:
            shutil.rmtree(stage)
            raise


def _secret_members(archive):
    result = []; names = set()
    for member in archive.getmembers():
        if member.name in ('.', './') and member.isdir(): continue
        name = canonical(member.name)
        if name in names: raise ValueError('Duplicate secret member')
        names.add(name)
        if not (member.isdir() or member.isfile()): raise ValueError('Secret bundle contains a link or special file')
        allowed = (name in ('SECRETS_BUNDLE_CONTENTS.txt','SECRETS_BUNDLE_METADATA.txt')
                   or name.startswith('srv/docker/homecontrol/') or name.startswith('etc/homecontrol/'))
        if member.isdir():
            allowed = allowed or any(prefix.startswith(name+'/') for prefix in ('srv/docker/homecontrol','etc/homecontrol')) or name in ('srv/docker/homecontrol','etc/homecontrol')
        if not allowed: raise ValueError('Secret bundle path outside the canonical allowlist')
        result.append((name, member))
    if not any(name=='SECRETS_BUNDLE_CONTENTS.txt' and member.isfile() for name,member in result):
        raise ValueError('Secret contents manifest missing')
    files = {name for name, member in result if member.isfile()}
    if any(str(parent) in files for name, _ in result for parent in PurePosixPath(name).parents):
        raise ValueError('Secret member beneath a file')
    return result


def _secret_targets(target, apply):
    target = Path('/'+os.path.abspath(target).lstrip('/'))
    if apply and target != Path('/'): raise ValueError('Secret apply root must be /')
    if not apply and target == Path('/'): raise ValueError('Staging root must not be /')
    return {name: target/name for name in ('srv', 'etc', 'SECRETS_BUNDLE_CONTENTS.txt',
                                          'SECRETS_BUNDLE_METADATA.txt')}


def secrets(archive_path, target, apply=False, recovery_root=None):
    targets = _secret_targets(target, apply)
    target = Path('/'+os.path.abspath(target).lstrip('/'))
    recovery_root = Path(recovery_root) if recovery_root else (
        Path(CANONICAL)/'restore_staging/secret-recovery' if apply else target.parent/'secret-recovery')
    with tarfile.open(archive_path, 'r:gz') as archive:
        members = _secret_members(archive)  # validate entire bundle before any write
        selected = []
        for name, member in members:
            if apply and name.startswith('SECRETS_BUNDLE_'): continue
            out = backup_restore.destination(name, targets)
            recovery_path = Path(os.path.abspath(recovery_root))
            if out == recovery_path or recovery_path in out.parents or (member.isfile() and out in recovery_path.parents):
                raise ValueError('Secret destination overlaps recovery storage')
            before = backup_restore._info(out)
            if before and (before['type'] == 'dir') != member.isdir():
                raise ValueError('Secret destination type collision: '+name)
            # Keep existing host directory metadata, including /etc and /srv.
            if not (member.isdir() and before): selected.append((name, member))
        if not selected: raise ValueError('Secret bundle contains no restorable members')
        recovery_root.mkdir(parents=True, exist_ok=True, mode=0o700)
        # Normalize into the shared restore format in a private temporary area.
        # All content is read before the journalled destination write phase.
        with tempfile.TemporaryDirectory(prefix='secret-input-', dir=recovery_root) as work:
            normalized = Path(work)/'validated.tar.gz'
            with tarfile.open(normalized, 'w:gz') as output:
                for name, member in selected:
                    checked = copy.copy(member)
                    checked.name = 'secrets/'+name
                    checked.pax_headers = {}
                    checked.mode = 0o700 if member.isdir() else 0o600
                    with archive.extractfile(member) if member.isfile() else nullcontext() as source:
                        output.addfile(checked, source)
            result = backup_restore.restore(normalized, [name for name, _ in selected],
                                            'in_place', 'RESTORE', targets,
                                            recovery_root, Path(CANONICAL)/'backups' if apply else recovery_root/'locks',
                                            directory_mode=0o700)
    return {**result, 'validated_files': sum(member.isfile() for _,member in members),
            'journal': str(recovery_root/result['run_id']/'journal.json'),
            'secret_target': str(target)}


def recover_secrets(run_id, target, recovery_root, apply=False):
    return backup_restore.recover(run_id, recovery_root, _secret_targets(target, apply),
                                  Path(CANONICAL)/'backups' if apply else Path(recovery_root)/'locks', 'ROLLBACK')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    p=sub.add_parser('snapshot');p.add_argument('json_file');p.add_argument('--requested', default='latest')
    p=sub.add_parser('latest');p.add_argument('directory')
    p=sub.add_parser('verify');p.add_argument('archive')
    p=sub.add_parser('database');p.add_argument('archive');p.add_argument('work_root');p.add_argument('selection_file')
    p=sub.add_parser('secrets');p.add_argument('archive');p.add_argument('target');p.add_argument('--apply',action='store_true');p.add_argument('--recovery-root')
    p=sub.add_parser('secrets-recover');p.add_argument('run_id');p.add_argument('target');p.add_argument('--recovery-root', required=True);p.add_argument('--apply',action='store_true');p.add_argument('--confirm', choices=['ROLLBACK'], required=True)
    args=parser.parse_args()
    if args.command=='snapshot': print(snapshot(json.loads(Path(args.json_file).read_text()), args.requested))
    elif args.command=='latest': print(latest_archive(args.directory))
    elif args.command=='verify':
        with tarfile.open(args.archive,'r:gz') as archive: archive_index(archive)
        print(json.dumps(verify_archive(args.archive)))
    elif args.command=='database': atomic_json(args.selection_file,prepare_database(args.archive,args.work_root),0o600)
    elif args.command in ('secrets', 'secrets-recover'):
        result = (secrets(args.archive, args.target, args.apply, args.recovery_root)
                  if args.command == 'secrets' else
                  recover_secrets(args.run_id, args.target, args.recovery_root, args.apply))
        print(json.dumps(result))
        if not result['ok']: raise SystemExit(2)


if __name__=='__main__':
    try: main()
    except (OSError,ValueError,tarfile.TarError) as exc:
        raise SystemExit('Restore validation failed: '+str(exc))
