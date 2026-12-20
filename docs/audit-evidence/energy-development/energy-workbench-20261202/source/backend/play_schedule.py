"""Weekly light windows. Weekdays identify the day the window starts."""
import re
from datetime import datetime, time, timedelta


def validate_schedule(schedule):
    if not isinstance(schedule, list) or len(schedule) != 7:
        raise ValueError('Mind a hét nap beállítása szükséges.')
    seen = set()
    for row in schedule:
        if not isinstance(row, dict):
            raise ValueError('Érvénytelen napi beállítás.')
        day = row.get('day')
        if type(day) is not int or day not in range(7) or day in seen:
            raise ValueError('Minden nap pontosan egyszer szerepeljen.')
        seen.add(day)
        if type(row.get('enabled')) is not bool:
            raise ValueError('A nap engedélyezése hibás.')
        for key in ('start', 'end'):
            if not isinstance(row.get(key), str) or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', row[key]):
                raise ValueError('Az időpontot ÓÓ:PP formában add meg.')
        if row['start'] == row['end']:
            raise ValueError('A be- és kikapcsolási idő legyen különböző.')
    return [{key: row[key] for key in ('day', 'enabled', 'start', 'end')}
            for row in sorted(schedule, key=lambda row: row['day'])]


def windows(schedule, now):
    by_day = {row['day']: row for row in schedule}
    result = []
    for offset in range(-1, 9):
        date = now.date() + timedelta(days=offset)
        row = by_day[date.weekday()]
        if not row['enabled']:
            continue
        start = datetime.combine(date, time.fromisoformat(row['start']), now.tzinfo)
        end = datetime.combine(date, time.fromisoformat(row['end']), now.tzinfo)
        if end <= start:
            end += timedelta(days=1)
        result.append((start, end))
    return result


def scheduled_on(schedule, now):
    return any(start <= now < end for start, end in windows(schedule, now))


def next_transition(schedule, now):
    # Merge overlapping/adjacent windows so a redundant event cannot cancel a
    # manual override while the scheduled state would stay unchanged.
    merged = []
    for start, end in sorted(windows(schedule, now)):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    # Only the next seven days are needed; avoid the artificial horizon edge.
    limit = now + timedelta(days=7)
    return min((stamp for span in merged for stamp in span if now < stamp <= limit), default=None)


def desired_state(row, now):
    until = row.get('manual_until')
    override = row.get('manual_value')
    if type(override) is bool and (until is None or now < until):
        return override
    return scheduled_on(row['weekly_schedule'], now)
