"""Read the host collector's fixed, public metrics snapshot; never access block devices."""
from datetime import datetime, timezone
import json
from pathlib import Path

SSD_STATUS_PATH = Path('/srv/docker/homecontrol/infra/ssd-monitor/status.json')
MAX_BYTES = 2 * 1024 * 1024


def ssd_snapshot(path=None, now=None):
    empty = {'available': False, 'fresh': False, 'history_24h': [], 'writes_daily_30d': []}
    try:
        with (path or SSD_STATUS_PATH).open('rb') as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError('oversized')
        def invalid(value):
            raise ValueError('nonfinite')
        data = json.loads(raw, parse_constant=invalid)
        if (data.get('schema_version') != 1 or not isinstance(data.get('device'), dict)
                or not isinstance(data.get('smart'), dict)
                or any(not isinstance(data.get(key), list) for key in ('filesystems', 'history_24h', 'writes_daily_30d'))):
            raise ValueError('schema')
        stamp = datetime.fromisoformat(data['generated_at'])
        if stamp.tzinfo is None:
            raise ValueError('timestamp')
        age = ((now or datetime.now(timezone.utc)) - stamp).total_seconds()
        if age < -30:
            raise ValueError('future timestamp')
        return {**data, 'available': True, 'fresh': age <= 900, 'age_seconds': max(0, round(age)),
                'error': None if age <= 900 else 'collector_stale'}
    except FileNotFoundError:
        return {**empty, 'error': 'collector_not_installed'}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return {**empty, 'error': 'collector_snapshot_invalid'}
