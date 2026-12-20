"""Bounded, read-only recovery state evidence. Never returns raw state payloads."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat

MAX_FILE = 65536
MAX_ENTRIES = 10000
MAX_TOTAL = 16*1024*1024
SURFACES = {
    'scoped_ai': ('backups/ai-control/ai-power-state.json', 'ai'),
    'legacy_ai': ('backups/ai-power-state.json', 'ai'),
    'backup_state': ('backups/backup-state.json', 'job'),
    'ai_backup_state': ('backups/ai-backup-state.json', 'guard'),
    'backup_requests': ('backups/requests', 'requests'),
    'backup_runs': ('backups/runs', 'jobs'),
    'host_jobs': ('hostops/jobs', 'jobs'),
}
ACTIVE = {'queued', 'running', 'starting', 'requested'}
TERMINAL = {'completed', 'failed'}


class ObservationError(ValueError):
    pass


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def decode(raw):
    if len(raw) > MAX_FILE:
        raise ObservationError('state_size_limit')
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ObservationError('duplicate_state_key')
            result[key] = value
        return result
    try:
        result = json.loads(raw, object_pairs_hook=unique)
    except (ValueError, UnicodeError):
        raise ObservationError('invalid_state_json') from None
    if type(result) is not dict:
        raise ObservationError('state_object_required')
    return result


def inspect_state(value, kind):
    """Only a fixed vocabulary leaves the collector; no error strings or IDs."""
    if kind == 'guard':
        state = value.get('state')
        if type(state) is not str or state not in {'idle', 'running', 'failed'}:
            return dict(state='unknown', pending=True, historical_failure=False, review=True)
        return dict(state=state, pending=state=='running', historical_failure=state=='failed', review=state!='idle')
    if type(value.get('version')) is not int or value['version'] != 1:
        raise ObservationError('unknown_state_version')
    if kind == 'ai':
        if 'intent' not in value or type(value.get('backup', {})) is not dict:
            raise ObservationError('invalid_ai_state')
        active = value.get('backup', {}).get('active', False)
        if type(active) is not bool:
            raise ObservationError('invalid_ai_backup_flag')
        pending = value['intent'] is not None or active
        return dict(state='pending_intent' if pending else 'no_pending_intent', pending=pending, historical_failure=False, review=pending)
    if kind == 'requests':
        # A request file can be drained even when its state label says completed.
        return dict(state='queued_request_file', pending=True, historical_failure=False, review=True)
    state = value.get('state')
    known = type(state) is str and (state in ACTIVE or state in TERMINAL or state == 'uncertain')
    if not known:
        state = 'unknown'
    failed = state == 'failed'
    return dict(state=state, pending=state not in TERMINAL, historical_failure=failed, review=state!='completed')


def summarize(records, kind, *, observed, absent=False):
    if not observed:
        return dict(observed=False, reason='not_collected', files=None, pending_files=None, historical_failure_files=None, requires_review=None)
    if len(records) > MAX_ENTRIES or sum(len(raw) for _, raw in records) > MAX_TOTAL:
        raise ObservationError('state_collection_limit')
    states = Counter()
    rows = []
    for name, raw in records:
        row = inspect_state(decode(raw), kind)
        row.update(name_sha256=digest(name.encode()), content_sha256=digest(raw), canonical_json_sha256=digest(encoded(decode(raw))))
        states[row['state']] += 1
        rows.append(row)
    rows.sort(key=lambda r: r['name_sha256'])
    return dict(observed=True, absent=absent, files=len(rows), states=dict(sorted(states.items())),
                pending_files=sum(r['pending'] for r in rows), historical_failure_files=sum(r['historical_failure'] for r in rows),
                requires_review=sum(r['review'] for r in rows),
                content_set_sha256=digest(encoded(sorted((r['name_sha256'], r['content_sha256']) for r in rows))),
                canonical_json_set_sha256=digest(encoded(sorted((r['name_sha256'], r['canonical_json_sha256']) for r in rows))),
                records=rows)


def _directory(root, relative):
    """All path components opened relative to FDs, with symlinks rejected."""
    parts = PurePosixPath(relative).parts
    if PurePosixPath(relative).is_absolute() or '..' in parts:
        raise ObservationError('unsafe_state_path')
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for part in parts:
            next_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd); fd = next_fd
        return fd
    except BaseException:
        os.close(fd)
        raise


def _read(fd, name):
    child = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    with os.fdopen(child, 'rb') as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_nlink!=1 or before.st_size>MAX_FILE:
            raise ObservationError('state_regular_single_link_required')
        raw = stream.read(MAX_FILE+1)
        stream.seek(0); again = stream.read(MAX_FILE+1)
        after = os.fstat(stream.fileno())
    stable = lambda v: (v.st_dev, v.st_ino, v.st_size, v.st_mtime_ns, v.st_ctime_ns)
    current = os.stat(name, dir_fd=fd, follow_symlinks=False)
    if raw!=again or stable(before)!=stable(after) or stable(after)!=stable(current):
        raise ObservationError('state_changed_during_read')
    decode(raw)
    return raw


def collect_surface(root, relative, kind):
    many = kind in ('requests', 'jobs')
    path = PurePosixPath(relative)
    try:
        fd = _directory(root, str(path) if many else str(path.parent))
    except FileNotFoundError:
        return summarize([], kind, observed=True, absent=True)
    try:
        if many:
            all_names = sorted(os.listdir(fd))
            locks = [n for n in all_names if str(path)=='backups/runs' and re.fullmatch(r'\.[0-9a-f]{32}\.lock', n)]
            for name in locks:
                child = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
                try:
                    meta = os.fstat(child)
                    if not stat.S_ISREG(meta.st_mode) or meta.st_nlink!=1 or meta.st_size!=0:
                        raise ObservationError('unexpected_run_lock_payload')
                finally:
                    os.close(child)
            names = [n for n in all_names if n not in locks]
            if len(all_names)>MAX_ENTRIES or any(not re.fullmatch(r'[A-Za-z0-9_-]{1,128}\.json', n) for n in names):
                raise ObservationError('unknown_or_excessive_journal_entry')
        else:
            try: os.stat(path.name, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                return summarize([], kind, observed=True, absent=True)
            names = [path.name]
        records = [(name, _read(fd, name)) for name in names]
        if many and sorted(os.listdir(fd))!=all_names:
            raise ObservationError('journal_set_changed')
        # Double-pass detects replacement even when names and individual sizes stay equal.
        if any(_read(fd, name)!=raw for name, raw in records):
            raise ObservationError('journal_content_changed')
        result = summarize(records, kind, observed=True)
        if many:
            result['auxiliary_lock_files'] = len(locks)
            result['lock_liveness_claimed'] = False
        return result
    finally:
        os.close(fd)


def collect_source(root):
    for relative in ('backups', 'hostops/jobs'):
        fd = _directory(root, relative)
        os.close(fd)
    rows = {name: collect_surface(root, path, kind) for name, (path, kind) in SURFACES.items()}
    return dict(schema='hc.recovery.state.source.v1', observed_at=datetime.now(timezone.utc).isoformat(), surfaces=rows,
                cross_surface_atomic=False, source_files_modified=False, payloads_exported=False,
                automatic_replay_allowed=False, physical_takeover_ready=False)


def archive_inventory(stream, expected_root, *, host_jobs_relative):
    """Scan a backup in one pass. Missing archived state is never current absence."""
    import tarfile
    paths = {name: (host_jobs_relative if name=='host_jobs' else path, kind) for name, (path, kind) in SURFACES.items()}
    records = {name: [] for name in paths}
    seen = set()
    directories = set()
    manifest = None
    engine = None
    total = 0
    with tarfile.open(fileobj=stream, mode='r|gz') as archive:
        for member in archive:
            raw_path = PurePosixPath(member.name)
            if raw_path.is_absolute() or '..' in raw_path.parts or not raw_path.parts or raw_path.parts[0]!=expected_root:
                raise ObservationError('archive_root_or_path')
            rel = PurePosixPath(*raw_path.parts[1:]).as_posix()
            if rel=='backup_manifest.json':
                if manifest is not None or not member.isfile() or member.size>MAX_FILE:
                    raise ObservationError('archive_manifest_contract')
                manifest = decode(archive.extractfile(member).read(MAX_FILE+1))
            if rel=='runtime-configs/metadata.json':
                if engine is not None or not member.isfile() or member.size>MAX_FILE:
                    raise ObservationError('archive_runtime_metadata_contract')
                value = decode(archive.extractfile(member).read(MAX_FILE+1))
                engine = value.get('source_engine')
                if type(engine) is not str or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', engine):
                    raise ObservationError('archive_source_engine_contract')
            for name, (path, kind) in paths.items():
                many = kind in ('requests', 'jobs')
                if rel==path and member.isdir() and many:
                    directories.add(name)
                    continue
                if not (rel==path and not many or many and rel.startswith(path+'/')):
                    continue
                if not member.isfile() or member.size>MAX_FILE or rel in seen:
                    raise ObservationError('archive_state_entry_contract')
                filename = PurePosixPath(rel).name
                if many and (PurePosixPath(rel).parent.as_posix()!=path or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}\.json', filename)):
                    raise ObservationError('archive_nested_or_unknown_journal')
                seen.add(rel)
                raw = archive.extractfile(member).read(MAX_FILE+1); total += len(raw)
                if total>MAX_TOTAL:
                    raise ObservationError('archive_state_total_limit')
                records[name].append((filename, raw))
                if len(records[name])>MAX_ENTRIES:
                    raise ObservationError('archive_journal_count_limit')
    if manifest is None or type(manifest.get('coverage')) is not dict:
        raise ObservationError('archive_manifest_missing')
    if any(type(k) is not str or not re.fullmatch(r'include_[a-z0-9_]{1,40}', k) or type(v) is not bool for k, v in manifest['coverage'].items()):
        raise ObservationError('archive_coverage_contract')
    rows = {name: summarize(records[name], kind, observed=bool(records[name]) or name in directories)
            for name, (_, kind) in paths.items()}
    return dict(schema='hc.recovery.state.archive.v1', surfaces=rows, declared_coverage=manifest['coverage'], source_engine=engine,
                state_modified=False, payloads_exported=False, automatic_replay_allowed=False)


def compare(source, archive):
    rows = []
    for name in SURFACES:
        live, saved = source['surfaces'][name], archive['surfaces'][name]
        comparable = live['observed'] and saved['observed']
        rows.append(dict(surface=name, source_observed=live['observed'], source_files=live['files'],
                         source_pending=live['pending_files'], source_failures=live['historical_failure_files'],
                         source_requires_review=live['requires_review'], archive_observed=saved['observed'],
                         archive_files=saved['files'], archive_requires_review=saved['requires_review'],
                         contents_equal=live['content_set_sha256']==saved['content_set_sha256'] if comparable else None,
                         canonical_json_equal=live['canonical_json_set_sha256']==saved['canonical_json_set_sha256'] if comparable else None,
                         disposition='preserve_read_only_no_replay'))
    return dict(schema='hc.recovery.state.comparison.v1', surfaces=rows,
                source_unknown=sum(not r['source_observed'] for r in rows),
                archive_unknown=sum(not r['archive_observed'] for r in rows),
                full_restore_verified=False, automatic_start_allowed=False, physical_takeover_ready=False,
                historical_work_acknowledged=False, historical_work_deleted=False, historical_work_replayed=False,
                cross_time_snapshot_merge_performed=False)
