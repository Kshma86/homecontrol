"""Read-only export-minus-import balances from cumulative meter registers."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo
from utility_service import period_bounds

ZONE = ZoneInfo('Europe/Budapest')
KEYS = ('active_import_energy_total', 'active_export_energy_total')
MAX_DAILY_ROWS = 100000
BOUNDARY_SECONDS = 60
COLUMNS = '''received_at,contract_version,invalid_fields,
    field_values->>'active_import_energy_total' imported,
    field_values->>'active_export_energy_total' exported,
    field_values->>'meter_serial_number' meter_serial,
    field_values->>'cosem_logical_device_name' logical_device'''
PAIRED = "adapter_key='ada-1' and field_values ?& array['active_import_energy_total','active_export_energy_total']"


def counter(value):
    if not isinstance(value, (str, Decimal)) or len(str(value)) > 48:
        return None
    try:
        number = Decimal(value)
        return number if number.is_finite() and 0 <= number < Decimal('10000000000000') else None
    except InvalidOperation:
        return None


def point(row):
    if not row or row['contract_version'] != 1 or any(k in (row.get('invalid_fields') or ()) for k in KEYS):
        return None
    imported, exported = counter(row.get('imported')), counter(row.get('exported'))
    if imported is None or exported is None or not (row.get('meter_serial') or row.get('logical_device')):
        return None
    return dict(at=row['received_at'], imported=imported, exported=exported,
                identity=(row.get('meter_serial'), row.get('logical_device')), origin='p1')


def same_meter(a, b):
    return a['identity'] == b['identity'] and any(a['identity'])


def increasing(a, b):
    return b['imported'] >= a['imported'] and b['exported'] >= a['exported']


def midnight(day):
    return datetime.combine(day, datetime.min.time(), ZONE).astimezone(timezone.utc)


def at_boundary(rows, target):
    """Only interpolate a short, observed interval around a clock boundary."""
    valid = [p for row in rows if (p := point(row)) is not None]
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
    fraction = Decimal(str((target-a['at']).total_seconds())) / Decimal(str(seconds))
    return dict(at=target,identity=a['identity'],origin='p1_boundary',estimated=True,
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
    if not increasing(opening,closing):
        return unknown('A számláló csökkent; a mérőazonosságot vagy az óracserét ellenőrizni kell.')
    imported,exported=closing['imported']-opening['imported'],closing['exported']-opening['exported']
    value=lambda number:float(round(number,3))
    return dict(import_kwh=value(imported),export_kwh=value(exported),balance_kwh=value(exported-imported),
                estimated=opening.get('estimated',False),partial=partial,reason=None,
                observed_start=opening['at'].isoformat(),observed_end=closing['at'].isoformat(),
                opening_source=opening['origin'],opening_bracket=opening.get('bracket'),
                opening_import_kwh=value(opening['imported']),opening_export_kwh=value(opening['exported']),
                current_import_kwh=value(closing['imported']),current_export_kwh=value(closing['exported']))


def daily_balance(rows, start, closing):
    if not closing or closing['at'] < start:
        return unknown('A mai napra még nincs érvényes P1-számlálópár.')
    relevant=[r for r in rows if r['received_at']<=closing['at']]
    valid=[p for row in relevant if (p:=point(row)) is not None]
    today=[p for p in valid if p['at']>=start]
    if not today:
        return unknown('A mai napra még nincs érvényes P1-számlálópár.')
    opening=at_boundary(relevant,start)
    partial=opening is None
    if opening is None:
        opening=today[0]
    if opening['at'] == closing['at']:
        return unknown('A napi egyenleghez még legalább két külön időpontú számlálópár szükséges.')
    span=[p for p in valid if opening['at']<=p['at']<=closing['at']]
    if any(not same_meter(p,closing) for p in span) or any(not increasing(a,b) for a,b in zip(span,span[1:])):
        return unknown('A mai adatokban mérőváltás vagy számláló-visszaesés látszik; nem számolható össze biztonságosan.',integrity_error=True)
    return difference(opening,closing,partial=partial)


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
            cur.execute(f'select {COLUMNS} from hc.utility_p1_sample where {PAIRED} and received_at<=%s order by received_at desc,sample_id desc limit 1',(now,))
            latest=cur.fetchone()
            closing=point(latest)
            cur.execute(f'select {COLUMNS} from hc.utility_p1_sample where {PAIRED} and received_at>=%s and received_at<=%s order by received_at,sample_id limit %s',
                        (day_start-timedelta(seconds=BOUNDARY_SECONDS),now,MAX_DAILY_ROWS+1))
            daily_rows=cur.fetchall()
            cur.execute(f'select {COLUMNS} from hc.utility_p1_sample where {PAIRED} and received_at>=%s and received_at<=%s order by received_at,sample_id limit 1',
                        (billing_start,now))
            first=cur.fetchone()
            cur.execute(f'select {COLUMNS} from hc.utility_p1_sample where {PAIRED} and received_at>=%s and received_at<=%s order by received_at,sample_id limit 200',
                        (billing_start-timedelta(seconds=BOUNDARY_SECONDS),min(now,billing_start+timedelta(seconds=BOUNDARY_SECONDS))))
            boundary_rows=cur.fetchall()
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
        return dict(ok=True,available=True,timezone='Europe/Budapest',generated_at=now.isoformat(),
                    meter_id=meter['id'],meter_name=meter['name'],billing_month=meter['billing_month'],billing_day=meter['billing_day'],
                    billing_start=start.isoformat(),billing_end=end.isoformat(),days_to_turnover=(end-today).days,
                    last_sample_at=closing['at'].isoformat() if closing else None,
                    daily=dict(start=day_start.isoformat(),**daily),annual=annual,
                    formula='export_minus_import')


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
