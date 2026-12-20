"""Read-only export-minus-import balances from cumulative meter registers."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo
from utility_service import period_bounds
from p1_contract import SUPPORTED_RECORDING_VERSIONS
from p1_provenance_contract import clock_lead_seconds
from p1_provenance_contract import usable_utility_row as usable_row, row_context, row_provenance, utility_summary as provenance_summary

ZONE = ZoneInfo('Europe/Budapest')
KEYS = ('active_import_energy_total', 'active_export_energy_total')
MAX_DAILY_ROWS = 100000
MAX_TREND_TAIL_ROWS = 2000
BOUNDARY_SECONDS = 60
# The recorder refreshes each energy register at least every 300 seconds.
# Allow one delivery interval; never give a held value a new measurement time.
ENERGY_HOLD_SECONDS = 360
# This identity survives the ingest's sanitized field_values contract, including
# samples already stored by firmware 0.9.2 on the ordinary telemetry topic.
SIMULATED_METER_SERIAL = 'SIMULATED-METER'
COLUMNS = '''provenance_version,origin,source_id,configuration_version,authentication,principal_id,channel_id,
    adapter_id,device_id,measurement_point,topology,origin_evidence,crc_validated,crc_evidence,data_path,retained,replayed,source_time,source_timestamp,received_at,contract_version,invalid_fields,recording_mode,continuity_break,topic,
    field_values ? 'active_import_energy_total' imported_stored,
    field_values ? 'active_export_energy_total' exported_stored,
    field_values->>'active_import_energy_total' imported,
    field_values->>'active_export_energy_total' exported,
    field_values->>'meter_serial_number' meter_serial,
    field_values->>'cosem_logical_device_name' logical_device'''
PAIRED = ("adapter_key='ada-1' and field_values ?& array['active_import_energy_total','active_export_energy_total']"
          f" and coalesce(field_values->>'meter_serial_number','') <> '{SIMULATED_METER_SERIAL}'")
REAL = ("adapter_key='ada-1'"
        f" and coalesce(field_values->>'meter_serial_number','') <> '{SIMULATED_METER_SERIAL}'")


def counter(value):
    if not isinstance(value, (str, Decimal)) or len(str(value)) > 48:
        return None
    try:
        number = Decimal(value)
        return number if number.is_finite() and 0 <= number < Decimal('10000000000000') else None
    except InvalidOperation:
        return None


def point(row):
    if row and not usable_row(row):
        return None
    if not row or row['contract_version'] not in SUPPORTED_RECORDING_VERSIONS or any(k in (row.get('invalid_fields') or ()) for k in KEYS):
        return None
    imported, exported = counter(row.get('imported')), counter(row.get('exported'))
    if imported is None or exported is None or not (row.get('meter_serial') or row.get('logical_device')):
        return None
    times = row.get('_counter_times', dict(imported=row['received_at'], exported=row['received_at']))
    return dict(at=max(times.values()), imported=imported, exported=exported,
                counter_times=times, estimated=len(set(times.values())) > 1 or (clock_lead_seconds(row) or 0) > 0,
                time_basis='receipt', clock_lead_seconds=clock_lead_seconds(row),
                identity=(row.get('meter_serial'), row.get('logical_device')), origin='p1',
                provenance=row_provenance(row), provenance_context=row_context(row))


def counter_rows(rows):
    """Reconstruct sparse registers, keeping explicit missing/invalid barriers.

    Only an omitted key in a thinned row may retain its previous value. A new
    source, identity, unknown contract or recorder discontinuity clears both.
    Full/checkpoint rows replace both, including explicit nulls. Reset evidence
    is kept even when the other register is missing at the time of the drop.
    """
    values, times, last_values = {}, {}, {}
    context = None
    result = []
    for row in rows:
        identity = (row.get('meter_serial'), row.get('logical_device'))
        if not usable_row(row) or not any(identity):
            values, times, last_values, context = {}, {}, {}, None
            if usable_row(row):
                result.append(dict(row, imported=None, exported=None, _integrity_error=False))
            continue
        current = (identity, row.get('topic'), row['contract_version'], row_context(row))
        if current != context or row.get('continuity_break'):
            values, times = {}, {}
        # Comparing real cumulative counters across reconnects is still valid;
        # comparing different meter identities is not.
        identity_changed = bool(context and identity != context[0])
        if identity_changed:
            last_values = {}
        context = current
        bad_version = row['contract_version'] not in SUPPORTED_RECORDING_VERSIONS
        reset = identity_changed
        for name, key in zip(('imported', 'exported'), KEYS):
            stored = row.get(name+'_stored', True) or row.get('recording_mode') != 'thinned'
            if stored:
                value = None if bad_version or key in (row.get('invalid_fields') or ()) else counter(row.get(name))
                if value is not None:
                    reset |= name in last_values and value < last_values[name]
                    last_values[name] = value
                values[name], times[name] = value, row['received_at']
            if name in times and (row['received_at']-times[name]).total_seconds() > ENERGY_HOLD_SECONDS:
                values[name] = None
        result.append(dict(row, **{name:values.get(name) for name in ('imported','exported')},
                           _counter_times=dict(times), _integrity_error=reset))
    return result


# Cumulative balances always use receipt time. The sign of source-clock skew
# changes the estimate label, not meter identity or counter continuity.
# Keep all source/configuration/authentication evidence in the stable context.
def same_meter(a, b):
    return (a['identity'] == b['identity'] and any(a['identity'])
            and a.get('provenance_context') == b.get('provenance_context'))


def increasing(a, b):
    return b['imported'] >= a['imported'] and b['exported'] >= a['exported']


def midnight(day):
    return datetime.combine(day, datetime.min.time(), ZONE).astimezone(timezone.utc)


def at_boundary(rows, target):
    """Only interpolate a short, observed interval around a clock boundary."""
    # Held registers are not simultaneous boundary observations. Interpolating
    # them would invent a midnight reading from different measurement times.
    valid = [p for row in rows if (p := point(row)) is not None and not p['estimated']]
    exact = next((p for p in valid if p['at'] == target), None)
    if exact:
        return dict(exact, estimated=False)
    before = [p for p in valid if p['at'] < target]
    after = [p for p in valid if p['at'] > target]
    if not before or not after:
        return None
    a, b = before[-1], after[0]
    seconds = (b['at'] - a['at']).total_seconds()
    if not 0 < seconds <= BOUNDARY_SECONDS or not same_meter(a,b) or not increasing(a,b):
        return None
    if any(row.get('continuity_break') or point(row) is None
           or any(k in (row.get('invalid_fields') or ()) for k in KEYS)
           or (row.get('meter_serial'),row.get('logical_device')) != a['identity']
           for row in rows if a['at'] < row['received_at'] <= b['at']):
        return None
    fraction = Decimal(str((target-a['at']).total_seconds())) / Decimal(str(seconds))
    return dict(at=target,identity=a['identity'],origin='p1_boundary',estimated=True,
                provenance=a.get('provenance'),provenance_context=a.get('provenance_context'),
                **{key:a[key]+(b[key]-a[key])*fraction for key in ('imported','exported')})


def manual_opening(readings, day):
    complete = [r for r in readings if counter(r.get('value')) is not None and counter(r.get('export_value')) is not None]
    def values(row):
        return dict(imported=counter(row['value']),exported=counter(row['export_value']))
    exact = next((r for r in complete if r['read_on']==day),None)
    if exact:
        return dict(at=midnight(day),origin='manual_exact',estimated=False,**values(exact))
    before, after = [r for r in complete if r['read_on']<day], [r for r in complete if r['read_on']>day]
    if not before or not after:
        return None
    a,b=before[-1],after[0]
    if any(r.get('is_replacement') and a['read_on']<r['read_on']<=b['read_on'] for r in readings):
        return None
    av,bv=values(a),values(b)
    if not increasing(av,bv):
        return None
    fraction=Decimal((day-a['read_on']).days)/Decimal((b['read_on']-a['read_on']).days)
    return dict(at=midnight(day),origin='manual_interpolated',estimated=True,
                bracket=[a['read_on'].isoformat(),b['read_on'].isoformat()],
                **{key:av[key]+(bv[key]-av[key])*fraction for key in ('imported','exported')})


def unknown(reason, *, integrity_error=False):
    return dict(import_kwh=None,export_kwh=None,balance_kwh=None,estimated=False,partial=False,reason=reason,integrity_error=integrity_error)


def difference(opening, closing, *, partial=False):
    if opening.get('provenance_context') is not None and closing.get('provenance_context') is not None and opening['provenance_context'] != closing['provenance_context']:
        return unknown('Az időszak forrás-/eredetbizonyítéka megváltozott; külön szakaszok ellenőrzése szükséges.', integrity_error=True)
    if not increasing(opening,closing):
        return unknown('A számláló csökkent; a mérőazonosságot vagy az óracserét ellenőrizni kell.')
    imported,exported=closing['imported']-opening['imported'],closing['exported']-opening['exported']
    value=lambda number:float(round(number,3))
    asynchronous = (opening.get('estimated',False) and opening['origin']=='p1') or closing.get('estimated',False)
    return dict(import_kwh=value(imported),export_kwh=value(exported),balance_kwh=value(exported-imported),
                estimated=opening.get('estimated',False) or closing.get('estimated',False),partial=partial,
                reason='A két óraállás eltérő időpontból származik; az egyenleg közelítő érték.' if asynchronous else None,
                observed_start=opening['at'].isoformat(),observed_end=closing['at'].isoformat(),
                opening_source=opening['origin'],opening_bracket=opening.get('bracket'),
                opening_import_kwh=value(opening['imported']),opening_export_kwh=value(opening['exported']),
                current_import_kwh=value(closing['imported']),current_export_kwh=value(closing['exported']),
                registers_asynchronous=asynchronous,
                data_quality=dict(opening=opening.get('provenance'), closing=closing.get('provenance'),
                                  scope='endpoint_evidence_only'),
                current_import_at=closing.get('counter_times',{}).get('imported',closing['at']).isoformat(),
                current_export_at=closing.get('counter_times',{}).get('exported',closing['at']).isoformat())


def daily_balance(rows, start, closing):
    if not closing or closing['at'] < start:
        return unknown('A mai napra még nincs érvényes P1-számlálópár.')
    relevant=[r for r in counter_rows(rows) if r['received_at']<=closing['at']]
    valid=[p for row in relevant if (p:=point(row)) is not None]
    today=[p for p in valid if min(p['counter_times'].values())>=start]
    if not today:
        return unknown('A mai napra még nincs érvényes P1-számlálópár.')
    opening=at_boundary(relevant,start)
    partial=opening is None
    if opening is None:
        opening=today[0]
    if opening['at'] == closing['at']:
        return unknown('A napi egyenleghez még legalább két külön időpontú számlálópár szükséges.')
    span=[p for p in valid if opening['at']<=p['at']<=closing['at']]
    if (any(not same_meter(p,closing) for p in span) or any(not increasing(a,b) for a,b in zip(span,span[1:]))
            or any(r.get('_integrity_error') for r in relevant if opening['at']<r['received_at']<=closing['at'])):
        return unknown('A mai adatokban mérőváltás vagy számláló-visszaesés látszik; nem számolható össze biztonságosan.',integrity_error=True)
    return difference(opening,closing,partial=partial)


def saldo_trends(rows, start, today, opening, closing, annual, daily):
    """Bounded day-end observations; never interpolate across missing days."""
    groups = {}
    for row in rows:
        groups.setdefault(row['day'], []).append(row)
    annual_points, daily_points = [], []
    previous = None
    for offset in range((today-start).days+1):
        day = start+timedelta(days=offset)
        samples = groups.get(day, [])
        reconstructed = counter_rows(samples) if len(samples) <= MAX_TREND_TAIL_ROWS else []
        end = closing if day == today else point(reconstructed[-1]) if reconstructed else None
        if end and end['at'].astimezone(ZONE).date() != day:
            end = None
        safe = bool(end and closing and same_meter(end, closing)
                    and not any(r.get('_integrity_error') for r in reconstructed))
        yearly = difference(opening, end) if safe and opening and annual['balance_kwh'] is not None else unknown('Nincs adat.')
        if day == today and end:
            yearly, change = annual, daily
        elif (safe and previous and same_meter(previous, end)
              and previous['at'] >= midnight(day)-timedelta(seconds=ENERGY_HOLD_SECONDS)
              and end['at'] >= midnight(day+timedelta(days=1))-timedelta(seconds=ENERGY_HOLD_SECONDS)):
            change = difference(previous, end)
            # Day-end samples need not coincide with midnight. Keep their actual
            # interval and label this as an approximate daily change.
            change['estimated'] = True
        else:
            change = unknown('Nincs két egymást követő napi záróállás.')
        def entry(value):
            return dict(date=day.isoformat(), at=end['at'].isoformat() if end else None,
                        **{key:value.get(key) for key in ('balance_kwh','estimated','partial','observed_start','observed_end','data_quality')})
        annual_points.append(entry(yearly))
        daily_points.append(entry(change))
        previous = end if safe else None
    return dict(annual=annual_points, daily=daily_points)


class ElectricitySaldoService:
    def __init__(self, connection, *, now=None):
        self.connection=connection
        self.now=now or (lambda:datetime.now(timezone.utc))

    def snapshot(self):
        now=self.now().astimezone(timezone.utc)
        today=now.astimezone(ZONE).date()
        day_start=midnight(today)
        with self.connection() as conn,conn.cursor() as cur:
            cur.execute('set transaction isolation level repeatable read read only')
            cur.execute("select * from hc.utility_meter where kind='electricity' and dual_register order by id")
            meters=cur.fetchall()
            if len(meters)!=1:
                return dict(ok=True,generated_at=now.isoformat(),available=False,
                            reason='A szaldóhoz egyértelműen azonosítható kétirányú villanyóra szükséges.')
            meter=meters[0]
            start,end=period_bounds('billing',today,meter,[],today)
            billing_start=midnight(start)
            cur.execute('select * from hc.utility_reading where meter_id=%s and read_on<=%s order by read_on',(meter['id'],today))
            readings=cur.fetchall()
            cur.execute(f'select {COLUMNS} from hc.utility_p1_sample_with_provenance where {REAL} and received_at<=%s order by received_at desc,sample_id desc limit 1',(now,))
            latest=cur.fetchone()
            if latest:
                cur.execute(f'select {COLUMNS} from hc.utility_p1_sample_with_provenance where {REAL} and received_at>=%s and received_at<=%s order by received_at,sample_id limit %s',
                            (latest['received_at']-timedelta(seconds=ENERGY_HOLD_SECONDS),now,MAX_DAILY_ROWS+1))
                tail=cur.fetchall()
                reconstructed=counter_rows(tail) if len(tail)<=MAX_DAILY_ROWS else []
                closing=point(reconstructed[-1]) if reconstructed and usable_row(tail[-1]) else None
            else:
                closing=None
            cur.execute(f'select {COLUMNS} from hc.utility_p1_sample_with_provenance where {REAL} and received_at>=%s and received_at<=%s order by received_at,sample_id limit %s',
                        (day_start-timedelta(seconds=ENERGY_HOLD_SECONDS),now,MAX_DAILY_ROWS+1))
            daily_rows=cur.fetchall()
            cur.execute(f'select {COLUMNS} from hc.utility_p1_sample_with_provenance where {PAIRED} and received_at>=%s and received_at<=%s order by received_at,sample_id limit 1',
                        (billing_start,now))
            first=cur.fetchone()
            cur.execute(f'select {COLUMNS} from hc.utility_p1_sample_with_provenance where {PAIRED} and received_at>=%s and received_at<=%s order by received_at,sample_id limit 200',
                        (billing_start-timedelta(seconds=BOUNDARY_SECONDS),min(now,billing_start+timedelta(seconds=BOUNDARY_SECONDS))))
            boundary_rows=cur.fetchall()
            # Two index seeks per day, followed by at most 360 seconds of rows.
            # Do not scan or transfer a year's full telemetry history.
            days = [start+timedelta(days=i) for i in range((today-start).days)]
            history_rows = []
            if days:
                cur.execute(f'''select bucket.day, tail.*
                    from unnest(%s::date[], %s::timestamptz[], %s::timestamptz[])
                        as bucket(day, start_at, end_at)
                    cross join lateral (
                        select received_at from hc.utility_p1_sample_with_provenance
                        where {REAL} and received_at>=bucket.start_at and received_at<bucket.end_at
                        order by received_at desc,sample_id desc limit 1
                    ) latest
                    cross join lateral (
                        select {COLUMNS} from hc.utility_p1_sample_with_provenance
                        where {REAL} and received_at>=greatest(bucket.start_at,latest.received_at-interval '360 seconds')
                            and received_at<=latest.received_at
                        order by received_at,sample_id limit %s
                    ) tail order by bucket.day, tail.received_at''',
                    (days, [midnight(d) for d in days], [midnight(d+timedelta(days=1)) for d in days], MAX_TREND_TAIL_ROWS+1))
                history_rows=cur.fetchall()
        annual=unknown('Az elszámolási fordulóhoz még nincs nyitó óraállás.')
        daily=daily_balance(daily_rows,day_start,closing) if len(daily_rows)<=MAX_DAILY_ROWS else unknown('A napi adatmennyiség meghaladja a feldolgozási korlátot.')
        opening=manual_opening(readings,start)
        if opening is None or opening['estimated']:
            opening=at_boundary(boundary_rows,billing_start) or opening
        mismatch=bool(closing and meter.get('serial') and meter['serial'].strip()!=closing['identity'][0])
        if not closing:
            annual=unknown('Az utolsó tárolt P1-számlálópár hiányzik vagy érvénytelen.')
        elif closing['at'] < billing_start:
            annual=unknown('Az új elszámolási időszakban még nem érkezett P1-számlálópár.')
        elif mismatch:
            annual=daily=unknown('A rögzített villanyóra gyári száma eltér a P1-mérőétől.')
        elif daily.get('integrity_error'):
            annual=unknown(daily['reason'])
        elif first and (first.get('meter_serial'),first.get('logical_device'))!=closing['identity']:
            annual=unknown('Az elszámolási időszak P1-adataiban eltérő mérőazonosítók vannak.')
        elif point(first) and not increasing(point(first),closing):
            annual=unknown('Az időszak P1-számlálói visszaestek; nem számolható megbízható éves szaldó.')
        elif any(r.get('is_replacement') and start<r['read_on']<=today for r in readings):
            annual=unknown('Az elszámolási időszakban óracsere volt; az éves egyenleg összefűzést igényel.')
        elif opening:
            latest_manual=next((r for r in reversed(readings) if counter(r.get('value')) is not None and counter(r.get('export_value')) is not None),None)
            if latest_manual and not increasing(dict(imported=counter(latest_manual['value']),exported=counter(latest_manual['export_value'])),closing):
                annual=unknown('A P1-állás kisebb a rögzített óraállásnál; ellenőrizni kell a mérőazonosságot.')
            else:
                annual=difference(opening,closing)
        trends=saldo_trends(history_rows,start,today,opening,None if mismatch else closing,annual,daily)
        return dict(ok=True,available=True,timezone='Europe/Budapest',generated_at=now.isoformat(),
                    meter_id=meter['id'],meter_name=meter['name'],billing_month=meter['billing_month'],billing_day=meter['billing_day'],
                    billing_start=start.isoformat(),billing_end=end.isoformat(),days_to_turnover=(end-today).days,
                    last_sample_at=closing['at'].isoformat() if closing else None,
                    daily=dict(start=day_start.isoformat(),**daily),annual=annual,trends=trends,
                    formula='export_minus_import',data_quality=dict(daily_samples=provenance_summary(daily_rows),
                        latest=row_provenance(latest) if latest else None,scope='queried_rows_and_endpoints_only'))


def register_electricity_saldo_routes(app, *, get_payload):
    from flask import jsonify,request
    @app.get('/api/utility/saldo')
    def electricity_saldo():
        try:
            response=jsonify(get_payload(request.args.get('refresh')=='1'))
            response.headers['Cache-Control']='no-store'
            return response
        except Exception:
            return jsonify(ok=False,error='A villamosenergia-szaldó most nem érhető el.'),503
