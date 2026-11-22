#!/usr/bin/env python3
"""Read-only device diagnostics and bounded, persistent SSD history. No control commands."""
import argparse
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import time
from zoneinfo import ZoneInfo

TZ = ZoneInfo('Europe/Budapest')
DEVICE = 'sda'
MOUNTS = ['/', '/srv/docker/homecontrol']
MAX_SNAPSHOT = 2 * 1024 * 1024


def number(value):
    return value if type(value) in (int, float) and math.isfinite(value) and value >= 0 else None


def smart_summary(payload, exit_code=0):
    attributes = {row.get('id'): row for row in payload.get('ata_smart_attributes', {}).get('table', [])}
    raw = lambda ident: number(attributes.get(ident, {}).get('raw', {}).get('value'))
    nvme = payload.get('nvme_smart_health_information_log') or {}
    error_log = payload.get('ata_smart_error_log') or {}
    ata_errors = next((number(error_log.get(key, {}).get('count')) for key in ('extended', 'summary')
                       if number(error_log.get(key, {}).get('count')) is not None), None)
    values = {'reallocated_sectors': raw(5), 'pending_sectors': raw(197),
              'uncorrectable_sectors': raw(198), 'interface_crc_errors': raw(199),
              'ata_error_log_entries': ata_errors,
              'nvme_media_errors': number(nvme.get('media_errors')),
              'nvme_critical_warning': number(nvme.get('critical_warning'))}
    temp = payload.get('temperature', {}).get('current')
    temp = temp if type(temp) in (int, float) and math.isfinite(temp) and -40 <= temp <= 150 else None
    passed = payload.get('smart_status', {}).get('passed')
    passed = passed if type(passed) is bool else None
    query_error = bool(exit_code & 7)
    failing = passed is False or bool(exit_code & 24)
    warning = any(value is not None and value > 0 for value in values.values()) or bool(exit_code & 224)
    state = 'failed' if failing else 'warning' if warning else 'unknown' if query_error or passed is None else 'passed'
    return {'available': not bool(exit_code & 3), 'state': state, 'passed': passed,
            'query_error': query_error, 'exit_status': exit_code, 'temperature_c': temp,
            'power_on_hours': number(payload.get('power_on_time', {}).get('hours')),
            'power_cycles': number(payload.get('power_cycle_count')), 'errors': values}


def read_smart():
    executable = os.environ.get('HC_SSD_SMARTCTL') or shutil.which('smartctl')
    if not executable:
        return {'available': False, 'state': 'unavailable', 'error': 'smartctl_missing', 'errors': {}}
    try:
        args = [executable, '-j', '-a']
        if os.environ.get('HC_SSD_DRIVEDB'):
            args += ['-B', os.environ['HC_SSD_DRIVEDB']]
        result = subprocess.run(args + ['/dev/' + DEVICE], capture_output=True, timeout=20)
        if len(result.stdout) > 1024 * 1024:
            raise ValueError('oversized response')
        payload = json.loads(result.stdout)
        return smart_summary(payload, result.returncode)
    except (subprocess.SubprocessError, OSError, ValueError, TypeError, AttributeError):
        return {'available': False, 'state': 'unavailable', 'error': 'smart_read_failed', 'errors': {}}


def filesystem_usage(path):
    stat = os.statvfs(path)
    total, free, available = (stat.f_blocks * stat.f_frsize, stat.f_bfree * stat.f_frsize,
                              stat.f_bavail * stat.f_frsize)
    used = total - free
    return {'path': path, 'total_bytes': total, 'used_bytes': used,
            'available_bytes': available, 'reserved_bytes': max(0, free - available),
            'used_percent': round(100 * used / (used + available), 2) if used + available else None}


def capture():
    block = Path('/sys/class/block') / DEVICE
    model = (block / 'device/model').read_text().strip()
    capacity = int((block / 'size').read_text()) * 512
    identity = ''
    for name in ('wwid', 'serial'):
        try:
            identity = (block / 'device' / name).read_text().strip()
            if identity:
                break
        except OSError:
            pass
    if not identity:
        raise RuntimeError('No stable disk identity; refusing to mix replacement-disk history')
    identity = hashlib.sha256((identity + model + str(capacity)).encode()).hexdigest()
    stats = (block / 'stat').read_text().split()
    smart = read_smart()
    return {'ts': time.time(), 'device_id': identity, 'device': '/dev/' + DEVICE,
            'model': model, 'capacity_bytes': capacity,
            'boot_id': Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
            'written_bytes': int(stats[6]) * 512, 'temperature_c': smart.get('temperature_c'),
            'smart': smart, 'filesystems': [filesystem_usage(path) for path in MOUNTS]}


def utc_stamp(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


def write_interval(previous, current):
    """Counts cover adjacent, same-boot/device observations only; never extrapolate."""
    if not previous or current['boot_id'] != previous['boot_id'] or current['device_id'] != previous['device_id']:
        return []
    start, end = previous['ts'], current['ts']
    delta = current['written_bytes'] - previous['written_bytes']
    if end <= start or delta < 0:
        return []
    segments = []
    cursor, assigned = start, 0
    while cursor < end:
        day = datetime.fromtimestamp(cursor, TZ).date()
        midnight = datetime.combine(day + timedelta(days=1), datetime.min.time(), TZ).timestamp()
        stop = min(end, midnight)
        count = round(delta * (stop - start) / (end - start)) - assigned
        assigned += count
        segments.append({'day': day.isoformat(), 'written_bytes': count,
                         'coverage_seconds': stop - cursor, 'estimated_split': start < midnight < end})
        cursor = stop
    if len(segments) > 1:
        for part in segments:
            part['estimated_split'] = True
    return segments


def snapshot(connection, current):
    # One predecessor is retained for intervals crossing the visible 30-day edge.
    since = current['ts'] - 32 * 86400
    records = [json.loads(row[0]) for row in connection.execute(
        'select sample from samples where ts >= ? order by ts', (since,))]
    daily = {}
    for previous, record in zip(records, records[1:]):
        if record['device_id'] != current['device_id']:
            continue
        for part in write_interval(previous, record):
            bucket = daily.setdefault(part['day'], {'written_bytes': 0, 'coverage_seconds': 0, 'estimated_split': False})
            bucket['written_bytes'] += part['written_bytes']
            bucket['coverage_seconds'] += part['coverage_seconds']
            bucket['estimated_split'] |= part['estimated_split']
    today = datetime.fromtimestamp(current['ts'], TZ).date()
    days = []
    for offset in range(29, -1, -1):
        day = today - timedelta(days=offset)
        start = datetime.combine(day, datetime.min.time(), TZ).timestamp()
        stop = min(current['ts'], datetime.combine(day + timedelta(days=1), datetime.min.time(), TZ).timestamp())
        item = daily.get(day.isoformat())
        days.append({'day': day.isoformat(), 'written_bytes': item['written_bytes'] if item else None,
                     'coverage_seconds': round(item['coverage_seconds']) if item else 0,
                     'partial': item is None or item['coverage_seconds'] < stop - start - 1,
                     'estimated': item['estimated_split'] if item else False})
    history = []
    for record in records:
        if record['device_id'] != current['device_id'] or record['ts'] < current['ts'] - 86400:
            continue
        fs = {item['path']: item for item in record['filesystems']}
        history.append({'ts': utc_stamp(record['ts']), 'temperature_c': record.get('temperature_c'),
                        'ata_error_log_entries': record['smart'].get('errors', {}).get('ata_error_log_entries'),
                        'hc_used_percent': fs.get(MOUNTS[1], {}).get('used_percent'),
                        'root_used_percent': fs.get('/', {}).get('used_percent')})
    return {'schema_version': 1, 'generated_at': utc_stamp(current['ts']), 'sample_interval_seconds': 300,
            'timezone': str(TZ), 'device': {k: current[k] for k in ('device', 'device_id', 'model', 'capacity_bytes')},
            'smart': current['smart'], 'temperature_c': current.get('temperature_c'),
            'filesystems': current['filesystems'], 'history_24h': history, 'writes_daily_30d': days,
            'writes_today': days[-1], 'write_source': 'linux_block_sectors_512',
            'write_scope': 'host writes to the whole SSD; excludes unknown intervals across reboot/counter reset',
            'first_sample_at': utc_stamp(next((r['ts'] for r in records if r['device_id'] == current['device_id']), current['ts']))}


def store_and_build(db_path, current):
    with sqlite3.connect(db_path, timeout=10) as connection:
        connection.execute('create table if not exists samples(ts real primary key, sample text not null)')
        last = connection.execute('select ts from samples order by ts desc limit 1').fetchone()
        if last and current['ts'] <= last[0]:
            raise RuntimeError('Clock did not advance; keeping the existing history')
        connection.execute('insert into samples values (?,?)', (current['ts'], json.dumps(current, allow_nan=False)))
        connection.execute('delete from samples where ts < ?', (current['ts'] - 33 * 86400,))
        result = snapshot(connection, current)
    return result


def atomic_snapshot(path, payload):
    raw = json.dumps(payload, ensure_ascii=False, allow_nan=False)
    if len(raw.encode()) > MAX_SNAPSHOT:
        raise RuntimeError('Snapshot exceeds size limit')
    fd, name = tempfile.mkstemp(prefix='.ssd-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            os.fchmod(stream.fileno(), 0o644)
            stream.write(raw + '\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state-dir', type=Path, default=Path('/var/lib/homecontrol/ssd-monitor'))
    parser.add_argument('--output', type=Path, default=Path('/srv/docker/homecontrol/infra/ssd-monitor/status.json'))
    args = parser.parse_args()
    args.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    args.output.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
    with (args.state_dir / 'collect.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        current = capture()
        result = store_and_build(args.state_dir / 'history.sqlite3', current)
        atomic_snapshot(args.output, result)
    print(json.dumps({'sample_at': result['generated_at'], 'smart': result['smart']['state'], 'history_samples': len(result['history_24h'])}))


if __name__ == '__main__':
    os.umask(0o077)
    main()
