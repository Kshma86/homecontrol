"""Local, read-only support snapshot. Export typed allowlisted data, never logs.

No credentials, configuration files, device names, network addresses, raw API
payloads, Docker environment/labels/mounts, or subprocess error text are exported.
This module grants no support access and sends nothing to another host.
"""
import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tarfile
import urllib.error
import urllib.request

SERVICES = (
    'homecontrol-frontend', 'homecontrol-backend', 'homecontrol-tuya-poller',
    'homecontrol-ingest', 'homecontrol-ha-growatt-poller', 'homecontrol-shelly-meter',
    'homecontrol-mqtt', 'homecontrol-xiaomi-x10', 'homecontrol-proxy',
    'homecontrol-gree-climate', 'homecontrol-ai-server', 'homecontrol-mdns',
    'zigbee2mqtt', 'homeassistant', 'homecontrol-pgbouncer', 'homecontrol-postgres',
)
UNITS = (
    'homecontrol-backup.timer', 'homecontrol-backup.service',
    'homecontrol-ai-weekly-backup.timer', 'homecontrol-ai-weekly-backup.service',
)
PROPERTIES = ('ActiveState', 'SubState', 'Result', 'ExecMainStatus',
              'LastTriggerUSec', 'NextElapseUSecRealtime')
ENUMS = {
    'container': {'created', 'restarting', 'running', 'removing', 'paused', 'exited', 'dead'},
    'health': {'starting', 'healthy', 'unhealthy'},
    'ActiveState': {'active', 'reloading', 'inactive', 'failed', 'activating', 'deactivating', 'maintenance'},
    'SubState': {'running', 'dead', 'exited', 'failed', 'waiting', 'elapsed', 'start', 'stop', 'auto-restart'},
    'Result': {'success', 'resources', 'timeout', 'exit-code', 'signal', 'core-dump', 'watchdog', 'start-limit-hit', 'oom-kill'},
    'state': {'queued', 'pending', 'running', 'success', 'succeeded', 'completed', 'failed', 'error', 'cancelled', 'skipped', 'unknown'},
    'mode': {'local', 'full', 'weekly', 'maintenance', 'check', 'offsite', 'local_archive', 'restic', 'restic_check'},
}


def choice(value, field):
    return value if type(value) is str and value in ENUMS[field] else None


def integer(value, maximum=2**31 - 1):
    return value if type(value) is int and 0 <= value <= maximum else None


def timestamp(value):
    if type(value) is not str or len(value) > 64:
        return None
    try:
        if re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,9})?(?:Z|[+-]\d\d:\d\d)', value):
            # Docker uses nanoseconds; Python 3.10 accepts microseconds.
            normalized = re.sub(r'(\.\d{6})\d+', r'\1', value.replace('Z', '+00:00'))
            parsed = datetime.fromisoformat(normalized)
        else:
            # systemd's explicit UTC rendering; never retain an unparsed string.
            parsed = datetime.strptime(value, '%a %Y-%m-%d %H:%M:%S UTC').replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).isoformat()
    except ValueError:
        return None


def digest(value):
    return value if type(value) is str and re.fullmatch(r'sha256:[a-f0-9]{64}', value) else None


def project_container(raw, service):
    if not isinstance(raw, list) or len(raw) != 6:
        raise ValueError('invalid structure')
    image, state, restarts, started, health, running = raw
    return dict(service=service, image=digest(image), state=choice(state, 'container'),
                restarts=integer(restarts), started_at=timestamp(started),
                health=choice(health, 'health'), running=running if type(running) is bool else None)


def project_unit(raw):
    values = dict(line.split('=', 1) for line in raw.splitlines() if '=' in line)
    result = {key: choice(values.get(key), key) for key in ('ActiveState', 'SubState', 'Result')}
    code = values.get('ExecMainStatus', '')
    result['ExecMainStatus'] = integer(int(code)) if re.fullmatch(r'\d{1,10}', code) else None
    for key in ('LastTriggerUSec', 'NextElapseUSecRealtime'):
        result[key] = timestamp(values.get(key))
    return result


def project_backup(raw):
    if type(raw) is not dict or type(raw.get('activity')) is not dict:
        raise ValueError('invalid structure')
    jobs = raw['activity'].get('jobs')
    if type(jobs) is not list:
        raise ValueError('invalid structure')
    result = []
    for job in jobs[:20]:
        if type(job) is not dict:
            continue
        row = {key: choice(job.get(key), key) for key in ('state', 'mode')}
        row.update({key: timestamp(job.get(key)) for key in ('created_at', 'started_at', 'finished_at')})
        row['exit_code'] = integer(job.get('exit_code'))
        # UUIDs, paths, errors, job labels and actor data are deliberately absent.
        result.append(row)
    return dict(jobs=result, jobs_truncated=len(jobs) > 20)


def run_command(args):
    env = {k: v for k, v in os.environ.items() if not k.startswith('DOCKER_')}
    env.update(LC_ALL='C', TZ='UTC')
    p = subprocess.run(args, capture_output=True, text=True, timeout=20, env=env)
    if p.returncode:
        raise RuntimeError('command failed')
    return p.stdout


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def get_local(path, body=False):
    if path not in ('/health', '/api/backup'):
        raise ValueError('unsupported endpoint')
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    try:
        with opener.open('http://127.0.0.1' + path, timeout=10) as response:
            status = response.status
            data = response.read(1024 * 1024 + 1) if body else b''
    except urllib.error.HTTPError as error:
        # No error body or redirect location is retained.
        if body:
            raise RuntimeError('endpoint unavailable') from None
        return dict(http_status=error.code)
    if len(data) > 1024 * 1024:
        raise ValueError('response too large')
    return json.loads(data) if body else dict(http_status=status)


def section(call):
    try:
        return dict(available=True, data=call())
    except Exception:
        # Errors can embed DSNs, command arguments, output and response content.
        return dict(available=False, reason='collection_failed')


def collect():
    template = ('[{{json .Image}},{{json .State.Status}},{{json .RestartCount}},'
                '{{json .State.StartedAt}},{{if .State.Health}}{{json .State.Health.Status}}'
                '{{else}}null{{end}},{{json .State.Running}}]')
    containers = {}
    for name in SERVICES:
        containers[name] = section(lambda name=name: project_container(json.loads(run_command([
            '/usr/bin/docker', '--host', 'unix:///var/run/docker.sock', 'inspect',
            '--format', template, name])), name))
    units = {}
    for name in UNITS:
        units[name] = section(lambda name=name: project_unit(run_command([
            '/usr/bin/systemctl', 'show', name, '--property=' + ','.join(PROPERTIES)])))
    # The installed frontend exposes /health, not backend /health/live or /ready.
    health = {'aggregate': section(lambda: get_local('/health'))}
    report = dict(schema='hc.support.snapshot.v1', collected_at=datetime.now(timezone.utc).isoformat(),
                  containers=containers, backup_units=units, health=health,
                  backup=section(lambda: project_backup(get_local('/api/backup', body=True))),
                  read_only=True, scheduled_backup_acceptance_inferred=False)
    report['collection_complete'] = all(item['available'] for group in (containers, units, health) for item in group.values()) and report['backup']['available']
    return report


def encode(value):
    return (json.dumps(value, indent=2, sort_keys=True) + '\n').encode()


def write_bundle(path, report):
    path = Path(path)
    parent = path.parent
    info = parent.stat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
        raise PermissionError('output directory must be owned and private (0700)')
    payload = encode(report)
    manifest = encode(dict(schema='hc.support.bundle.v1', files={
        'report.json': dict(bytes=len(payload), sha256=hashlib.sha256(payload).hexdigest())},
        collector_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        transport='local_file_only', contains_raw_logs=False, contains_configuration=False,
        support_access_granted=False))
    # Exclusive creation also rejects existing files and symlinks.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, 'wb') as out:
            with gzip.GzipFile(filename='', fileobj=out, mode='wb', mtime=0) as compressed:
                with tarfile.open(fileobj=compressed, mode='w') as archive:
                    for name, data in (('manifest.json', manifest), ('report.json', payload)):
                        member = tarfile.TarInfo(name)
                        member.size = len(data)
                        member.mode = 0o600
                        archive.addfile(member, io.BytesIO(data))
            out.flush()
            os.fsync(out.fileno())
    except BaseException:
        path.unlink()
        raise
    return dict(bundle_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                bytes=path.stat().st_size, collection_complete=report['collection_complete'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        result = write_bundle(args.output, collect())
    except Exception:
        print(json.dumps(dict(ok=False, reason='collection_or_output_failed')))
        return 1
    print(json.dumps(dict(ok=True, **result)))
    return 0 if result['collection_complete'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
