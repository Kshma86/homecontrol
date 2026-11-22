"""Date-based manual registers; no extrapolation beyond observed readings."""
import calendar
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo


class UtilityError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def local_now():
    return datetime.now(ZoneInfo('Europe/Budapest'))


def local_today():
    return local_now().date()


def parse_date(value):
    try:
        return date.fromisoformat(str(value))
    except (ValueError, TypeError):
        raise UtilityError('Érvényes dátum szükséges (ÉÉÉÉ-HH-NN).') from None


def amount(value):
    try:
        number = Decimal(str(value).replace(',', '.'))
        if not number.is_finite() or number < 0 or number >= Decimal('10000000000000'):
            raise InvalidOperation
        if number != number.quantize(Decimal('.001')):
            raise InvalidOperation
        return number
    except (InvalidOperation, ValueError, TypeError):
        raise UtilityError('Az óraállás nemnegatív szám legyen, legfeljebb 3 tizedesjeggyel.') from None


def integer(body, key, minimum, maximum):
    value = body.get(key)
    try:
        parsed = int(str(value))
    except (ValueError, TypeError):
        raise UtilityError('Hibás beállítás: ' + key) from None
    if not minimum <= parsed <= maximum:
        raise UtilityError('Hibás beállítás: ' + key)
    return parsed


def text_field(body, key, maximum, required=False):
    value = body.get(key, '')
    if not isinstance(value, str) or len(value.strip()) > maximum or (required and not value.strip()):
        raise UtilityError('Hibás vagy hiányzó mező: ' + key)
    return value.strip()


def month_date(year, month, day):
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def next_month(day):
    return date(day.year + (day.month == 12), day.month % 12 + 1, 1)


def reminder(meter, readings, today, now=None):
    if not meter['reminder_enabled']:
        return {'due': False, 'next_on': None}
    due = month_date(today.year, today.month, meter['reminder_day'])
    before_gas_morning = (meter.get('kind') == 'gas' and due == today and now is not None
                          and now.astimezone(ZoneInfo('Europe/Budapest')).hour < 6)
    if due > today or before_gas_morning:
        previous = date(today.year, today.month, 1) - timedelta(days=1)
        due = month_date(previous.year, previous.month, meter['reminder_day'])
    latest = readings[-1]['read_on'] if readings else None
    if latest is None or latest < due:
        return {'due': True, 'next_on': due.isoformat()}
    following = next_month(due)
    return {'due': False, 'next_on': month_date(following.year, following.month, meter['reminder_day']).isoformat()}


def validate_sequence(readings, value_key='value', closing_key='previous_final_value'):
    previous = None
    for row in sorted(readings, key=lambda r: r['read_on']):
        if row.get(value_key) is None:
            if row['is_replacement']:
                previous = None
            continue
        if previous and previous['read_on'] == row['read_on']:
            raise UtilityError('Erre a napra már van leolvasás. A meglévőt szerkeszd.', 409)
        if row['is_replacement'] and previous is None and value_key == 'value':
            raise UtilityError('Óracseréhez előbb a régi mérő egy korábbi állását rögzítsd.')
        end = row.get(closing_key) if row['is_replacement'] else row[value_key]
        if previous and end is not None and end < previous[value_key]:
            register = '2.8.0' if value_key == 'export_value' else 'Óraállás'
            raise UtilityError(f'{register}: az óraállás csökkenne a leolvasások között. Ellenőrizd a dátumot és az értéket, vagy jelölj óracserét.')
        previous = row


def intervals_for(readings, value_key='value', closing_key='previous_final_value'):
    result = []
    previous = None
    for current in readings:
        if current.get(value_key) is None:
            if current['is_replacement']:
                previous = None
            continue
        end = current.get(closing_key) if current['is_replacement'] else current[value_key]
        if previous and end is not None:
            days = (current['read_on'] - previous['read_on']).days
            value = end - previous[value_key]
            result.append({'start': previous['read_on'], 'end': current['read_on'],
                           'days': days, 'value': value, 'daily_average': value / days})
        previous = current
    return result


def period_bounds(period, anchor, meter, readings, today):
    if period == 'month':
        start = anchor.replace(day=1)
        return start, next_month(start)
    if period == 'year':
        return date(anchor.year, 1, 1), date(anchor.year + 1, 1, 1)
    if period == 'billing':
        year = anchor.year
        start = month_date(year, meter['billing_month'], meter['billing_day'])
        if start > anchor:
            year -= 1
            start = month_date(year, meter['billing_month'], meter['billing_day'])
        return start, month_date(year + 1, meter['billing_month'], meter['billing_day'])
    if period == 'all':
        return (readings[0]['read_on'] if readings else today), today
    raise UtilityError('Ismeretlen időszak.')


def aggregate(intervals, start, end):
    total, covered, estimated = Decimal(0), 0, False
    for interval in intervals:
        left, right = max(start, interval['start']), min(end, interval['end'])
        if right <= left:
            continue
        days = (right - left).days
        total += interval['value'] * days / interval['days']
        covered += days
        estimated |= left != interval['start'] or right != interval['end']
    return {'value': float(total) if covered else None, 'covered_days': covered,
            'daily_average': float(total / covered) if covered else None, 'estimated': estimated}


def consumption_report(intervals, start, end, today):
    elapsed_end = min(end, today)
    summary = aggregate(intervals, start, end)
    summary['missing_days'] = max(0, (elapsed_end - start).days - summary['covered_days'])
    monthly = []
    cursor = start.replace(day=1)
    while cursor < min(end, today):
        following = next_month(cursor)
        monthly.append({'month': cursor.isoformat()[:7], **aggregate(intervals, max(start, cursor), min(end, following))})
        cursor = following
    return {'start': start.isoformat(), 'end': end.isoformat(), **summary, 'monthly': monthly}


def meter_report(meter, readings, period, anchor, today, now=None):
    intervals = intervals_for(readings)
    start, end = period_bounds(period, anchor, meter, readings, today)
    dual = meter.get('dual_register', False)
    exports = intervals_for(readings, 'export_value', 'previous_final_export_value') if dual else []
    def serialized_intervals(rows):
        return [{**r, 'start': r['start'].isoformat(), 'end': r['end'].isoformat(),
                 'value': float(r['value']), 'daily_average': float(r['daily_average'])} for r in rows]
    return {**meter, 'unit': 'kWh' if meter['kind'] == 'electricity' else 'm³',
            'readings': [{**r, 'read_on': r['read_on'].isoformat(), 'value': str(r['value']),
                          **{key: str(r[key]) if r.get(key) is not None else None for key in
                             ('previous_final_value', 'export_value', 'previous_final_export_value')}}
                         for r in readings],
            'intervals': serialized_intervals(intervals),
            'export_intervals': serialized_intervals(exports),
            'reminder': reminder(meter, [r for r in readings if not dual or r.get('export_value') is not None], today, now),
            'report': consumption_report(intervals, start, end, today),
            'export_report': consumption_report(exports, start, end, today) if dual else None}


class UtilityService:
    def __init__(self, connection, today=local_today, now=local_now):
        self.connection = connection
        self.today = today
        self.now = now

    def reminders(self):
        today = self.today()
        now = self.now()
        with self.connection() as conn, conn.cursor() as cur:
            cur.execute('''select m.*, max(r.read_on) filter (where not m.dual_register or r.export_value is not null) as latest_read_on from hc.utility_meter m
                left join hc.utility_reading r on r.meter_id=m.id
                where m.reminder_enabled group by m.id order by m.id''')
            rows = cur.fetchall()
        due = []
        for meter in rows:
            latest = meter.pop('latest_read_on')
            state = reminder(meter, [{'read_on': latest}] if latest else [], today, now)
            if state['due']:
                due.append({'id': meter['id'], 'name': meter['name'], **state})
        return {'ok': True, 'due': due}

    def snapshot(self, period='year', anchor=None):
        today = self.today()
        now = self.now()
        anchor = parse_date(anchor) if anchor else today
        if not 1901 <= anchor.year <= 9998:
            raise UtilityError('A választott év 1901 és 9998 közé essen.')
        with self.connection() as conn, conn.cursor() as cur:
            cur.execute('set transaction isolation level repeatable read read only')
            cur.execute('select * from hc.utility_meter order by id')
            meters = cur.fetchall()
            cur.execute('select * from hc.utility_reading order by meter_id, read_on')
            readings = cur.fetchall()
        return {'ok': True, 'today': today.isoformat(), 'meters': [
            meter_report(m, [r for r in readings if r['meter_id'] == m['id']], period, anchor, today, now)
            for m in meters]}

    def save_meter(self, body, meter_id=None):
        if not isinstance(body, dict):
            raise UtilityError('JSON objektum szükséges.')
        kind = body.get('kind')
        if kind not in ('electricity', 'gas'):
            raise UtilityError('Villany- vagy gázmérő választható.')
        enabled = body.get('reminder_enabled')
        if not isinstance(enabled, bool):
            raise UtilityError('Az emlékeztető beállítása hibás.')
        values = (text_field(body, 'name', 100, True), kind, text_field(body, 'register', 60),
                  text_field(body, 'serial', 100), integer(body, 'billing_month', 1, 12),
                  integer(body, 'billing_day', 1, 31), enabled, integer(body, 'reminder_day', 1, 31))
        # Validate month/day; February 29 is supported and clamped in non-leap years.
        try:
            date(2000, values[4], values[5])
        except ValueError:
            raise UtilityError('Az elszámolási év kezdőnapja nem létező dátum.') from None
        with self.connection() as conn, conn.cursor() as cur:
            current = self._lock_meter(cur, meter_id) if meter_id is not None else {}
            dual = body.get('dual_register', current.get('dual_register', False))
            if not isinstance(dual, bool) or (dual and kind != 'electricity'):
                raise UtilityError('A kétregiszteres rögzítés csak villanyórához választható.')
            if current.get('dual_register') and not dual:
                cur.execute('select id from hc.utility_reading where meter_id=%s and export_value is not null limit 1', (meter_id,))
                if cur.fetchone():
                    raise UtilityError('Mentett 2.8.0 állás után a kétregiszteres rögzítés nem kapcsolható ki.')
            if meter_id is None:
                cur.execute('''insert into hc.utility_meter
                    (name,kind,register,serial,billing_month,billing_day,reminder_enabled,reminder_day,dual_register)
                    values (%s,%s,%s,%s,%s,%s,%s,%s,%s) returning id''', (*values, dual))
            else:
                if current['kind'] != kind:
                    cur.execute('select id from hc.utility_reading where meter_id=%s limit 1', (meter_id,))
                    if cur.fetchone():
                        raise UtilityError('Leolvasás után a mérő típusa már nem változtatható.')
                cur.execute('''update hc.utility_meter set name=%s,kind=%s,register=%s,serial=%s,
                    billing_month=%s,billing_day=%s,reminder_enabled=%s,reminder_day=%s,dual_register=%s,updated_at=now()
                    where id=%s returning id''', (*values, dual, meter_id))
            return {'ok': True, 'id': cur.fetchone()['id']}

    @staticmethod
    def _lock_meter(cur, meter_id):
        cur.execute('select * from hc.utility_meter where id=%s for update', (meter_id,))
        meter = cur.fetchone()
        if not meter:
            raise UtilityError('A mérő nem található.', 404)
        return meter

    def save_reading(self, meter_id, body, reading_id=None):
        if not isinstance(body, dict):
            raise UtilityError('JSON objektum szükséges.')
        read_on = parse_date(body.get('read_on'))
        if read_on > self.today() or read_on.year < 1901:
            raise UtilityError('A leolvasás dátuma 1901-től a mai napig választható.')
        replacement = body.get('is_replacement', False)
        if not isinstance(replacement, bool):
            raise UtilityError('Az óracsere jelölése hibás.')
        row = {'id': reading_id, 'read_on': read_on, 'value': amount(body.get('value')),
               'note': text_field(body, 'note', 2000), 'is_replacement': replacement,
               'previous_final_value': amount(body.get('previous_final_value')) if replacement else None}
        with self.connection() as conn, conn.cursor() as cur:
            meter = self._lock_meter(cur, meter_id)
            dual = meter['dual_register']
            if not dual and any(body.get(key) not in (None, '') for key in ('export_value', 'previous_final_export_value')):
                raise UtilityError('2.8.0 állás csak kétregiszteres villanyórához adható meg.')
            row['export_value'] = amount(body.get('export_value')) if dual else None
            row['previous_final_export_value'] = amount(body.get('previous_final_export_value')) if dual and replacement else None
            cur.execute('select * from hc.utility_reading where meter_id=%s order by read_on', (meter_id,))
            readings = cur.fetchall()
            if reading_id is not None and not any(r['id'] == reading_id for r in readings):
                raise UtilityError('A leolvasás nem található.', 404)
            validate_sequence([r for r in readings if r['id'] != reading_id] + [row])
            validate_sequence([r for r in readings if r['id'] != reading_id] + [row], 'export_value', 'previous_final_export_value')
            values = (read_on, row['value'], row['note'], replacement, row['previous_final_value'], row['export_value'], row['previous_final_export_value'])
            if reading_id is None:
                cur.execute('''insert into hc.utility_reading
                    (read_on,value,note,is_replacement,previous_final_value,export_value,previous_final_export_value,meter_id)
                    values (%s,%s,%s,%s,%s,%s,%s,%s) returning id''', (*values, meter_id))
            else:
                cur.execute('''update hc.utility_reading set read_on=%s,value=%s,note=%s,
                    is_replacement=%s,previous_final_value=%s,export_value=%s,previous_final_export_value=%s,updated_at=now()
                    where id=%s and meter_id=%s returning id''', (*values, reading_id, meter_id))
            return {'ok': True, 'id': cur.fetchone()['id']}

    def delete_reading(self, meter_id, reading_id):
        with self.connection() as conn, conn.cursor() as cur:
            self._lock_meter(cur, meter_id)
            cur.execute('select * from hc.utility_reading where meter_id=%s order by read_on', (meter_id,))
            readings = cur.fetchall()
            if not any(r['id'] == reading_id for r in readings):
                raise UtilityError('A leolvasás nem található.', 404)
            validate_sequence([r for r in readings if r['id'] != reading_id])
            validate_sequence([r for r in readings if r['id'] != reading_id], 'export_value', 'previous_final_export_value')
            cur.execute('delete from hc.utility_reading where id=%s and meter_id=%s', (reading_id, meter_id))
        return {'ok': True}
