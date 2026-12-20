"""Pure configured-price electricity estimate. No IO, billing claim or commands.

One explicit settlement period and tariff snapshot per calculation. Interval
energy must already be derived by a quality-aware meter provider. Cumulative
registers, instantaneous power and meter tariff identifiers are not accepted.
"""
import hashlib
import json
import re
from datetime import datetime, timezone
from decimal import Decimal, localcontext, ROUND_HALF_UP, ROUND_HALF_EVEN


class TariffError(ValueError):
    """Malformed input; missing known data instead yields an incomplete result."""


def _fields(value, names):
    if type(value) is not dict or set(value) != set(names.split()):
        raise TariffError('unexpected_or_missing_fields')


def _text(value):
    if type(value) is not str or not value.strip() or len(value) > 160:
        raise TariffError('identifier_required')
    try:
        value.encode('utf-8')
    except UnicodeError:
        raise TariffError('invalid_text') from None
    return value


def _time(value):
    if type(value) is not str or len(value) > 40:
        raise TariffError('offset_timestamp_required')
    match = re.fullmatch(r'(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d{1,6}))?(Z|[+-]\d{2}:\d{2})', value)
    if match is None:
        raise TariffError('offset_timestamp_required')
    base, fraction, offset = match.groups()
    value = base + ('.' + fraction.ljust(6, '0') if fraction else '') + offset
    try:
        dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if dt.utcoffset() is None:
            raise ValueError()
        return dt.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')
    except (ValueError, OverflowError):
        raise TariffError('offset_timestamp_required') from None


def _range(value):
    start, end = _time(value['start']), _time(value['end'])
    # Compare datetime values, not ISO strings with variable fractional precision.
    if _dt(start) >= _dt(end):
        raise TariffError('positive_period_required')
    return start, end


def _dt(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def _decimal(value, *, signed=False, limit='1000000000000'):
    if value is None:
        return None
    if type(value) is not str or len(value) > 32 or not re.fullmatch(r'-?(0|[1-9][0-9]*)(\.[0-9]{1,9})?', value):
        raise TariffError('decimal_string_required')
    number = Decimal(value)
    if abs(number) > Decimal(limit) or (not signed and number < 0):
        raise TariffError('decimal_out_of_range')
    return _number(number)


def _number(number):
    if number == 0:
        return '0'
    rendered = format(number, 'f')
    return rendered.rstrip('0').rstrip('.') if '.' in rendered else rendered


def _hash(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def _ordered(rows, start, end):
    rows.sort(key=lambda r: _dt(r['start']))
    previous = _dt(start)
    for row in rows:
        a, b = _dt(row['start']), _dt(row['end'])
        if a < previous or b > _dt(end):
            raise TariffError('overlap_or_outside_settlement')
        previous = b


def validate_tariff(value):
    _fields(value, 'schema contract_id revision currency minor_units rounding settlement_mode start end rates fixed_charge other_fees_complete')
    if value['schema'] != 'hc.energy.tariff.snapshot.v1':
        raise TariffError('tariff_schema')
    if type(value['revision']) is not int or not 1 <= value['revision'] <= 2147483647:
        raise TariffError('revision_range')
    if type(value['currency']) is not str or not re.fullmatch('[A-Z]{3}', value['currency']):
        raise TariffError('currency_code')
    if type(value['minor_units']) is not int or not 0 <= value['minor_units'] <= 4:
        raise TariffError('minor_units_range')
    if value['rounding'] not in ('half_up', 'half_even'):
        raise TariffError('rounding_mode')
    if value['settlement_mode'] not in ('gross_interval', 'net_period'):
        raise TariffError('settlement_mode')
    if type(value['other_fees_complete']) is not bool:
        raise TariffError('fee_completeness_boolean')
    start, end = _range(value)
    if type(value['rates']) is not list or len(value['rates']) > 4096:
        raise TariffError('rates_limit')
    rates, ids = [], set()
    for rate in value['rates']:
        _fields(rate, 'rate_id start end import_per_kwh export_per_kwh')
        key = _text(rate['rate_id'])
        if key in ids:
            raise TariffError('duplicate_rate_id')
        ids.add(key)
        a, b = _range(rate)
        rates.append(dict(rate_id=key, start=a, end=b,
                          import_per_kwh=_decimal(rate['import_per_kwh'], signed=True, limit='1000000'),
                          export_per_kwh=_decimal(rate['export_per_kwh'], signed=True, limit='1000000')))
    _ordered(rates, start, end)
    return dict(schema=value['schema'], contract_id=_text(value['contract_id']), revision=value['revision'],
                currency=value['currency'], minor_units=value['minor_units'], rounding=value['rounding'],
                settlement_mode=value['settlement_mode'], start=start, end=end, rates=rates,
                fixed_charge=_decimal(value['fixed_charge']), other_fees_complete=value['other_fees_complete'])


def _energy(value, start, end):
    _fields(value, 'schema source_id source_revision intervals')
    if value['schema'] != 'hc.energy.tariff.input.v1':
        raise TariffError('energy_schema')
    if type(value['intervals']) is not list or len(value['intervals']) > 50000:
        raise TariffError('interval_limit')
    rows = []
    for row in value['intervals']:
        _fields(row, 'start end import_kwh export_kwh quality')
        if row['quality'] not in ('measured', 'estimated', 'unknown'):
            raise TariffError('energy_quality')
        a, b = _range(row)
        imported, exported = _decimal(row['import_kwh']), _decimal(row['export_kwh'])
        if row['quality'] == 'unknown' and (imported is not None or exported is not None):
            raise TariffError('unknown_quality_with_numeric_energy')
        rows.append(dict(start=a, end=b, import_kwh=imported, export_kwh=exported, quality=row['quality']))
    _ordered(rows, start, end)
    return dict(schema=value['schema'], source_id=_text(value['source_id']),
                source_revision=_text(value['source_revision']), intervals=rows)


def _covers(rows, start, end):
    cursor = start
    for row in rows:
        if row['start'] != cursor:
            return False
        cursor = row['end']
    return cursor == end


def calculate(tariff, energy):
    """Return reproducible estimate; never guess prices or split interval energy.

    gross_interval prices import/export separately. net_period nets the WHOLE
    declared period with one rate, then prices the residual. No tiering, monthly
    resets, per-register netting or mixed-price net allocation is implied.
    fixed_charge is an explicit amount for this WHOLE period (zero is known).
    """
    with localcontext() as context:
        context.prec = 60
        return _calculate(tariff, energy)


def _calculate(tariff, energy):
    tariff = validate_tariff(tariff)
    energy = _energy(energy, tariff['start'], tariff['end'])
    rows, rates = energy['intervals'], tariff['rates']
    reasons = set()
    if not _covers(rows, tariff['start'], tariff['end']):
        reasons.add('energy_period_incomplete')
    if any(r['import_kwh'] is None or r['export_kwh'] is None for r in rows):
        reasons.add('energy_values_missing')
    if not _covers(rates, tariff['start'], tariff['end']):
        reasons.add('tariff_period_incomplete')
    if any(r['import_per_kwh'] is None or r['export_per_kwh'] is None for r in rates):
        reasons.add('rate_values_missing')
    if tariff['fixed_charge'] is None:
        reasons.add('fixed_charge_unknown')
    if not tariff['other_fees_complete']:
        reasons.add('other_fees_unconfirmed')
    debit, credit = Decimal(0), Decimal(0)
    priced = 0
    if tariff['settlement_mode'] == 'net_period':
        if len(rates) != 1:
            reasons.add('net_multiple_rate_periods_unsupported')
        if not reasons - {'fixed_charge_unknown', 'other_fees_unconfirmed'}:
            delta = sum((Decimal(r['import_kwh']) - Decimal(r['export_kwh']) for r in rows), Decimal(0))
            debit = max(delta, Decimal(0)) * Decimal(rates[0]['import_per_kwh'])
            credit = max(-delta, Decimal(0)) * Decimal(rates[0]['export_per_kwh'])
            priced = len(rows)
    else:
        # Linear sweep: bounded by input length, rather than rates * intervals.
        index = 0
        for row in rows:
            while index < len(rates) and _dt(rates[index]['end']) <= _dt(row['start']):
                index += 1
            rate = rates[index] if index < len(rates) else None
            if rate is None or _dt(rate['start']) > _dt(row['start']) or _dt(rate['end']) < _dt(row['end']):
                reasons.add('interval_tariff_not_aligned')
                continue
            if any(row[k] is None for k in ('import_kwh', 'export_kwh')) or any(rate[k] is None for k in ('import_per_kwh', 'export_per_kwh')):
                continue
            debit += Decimal(row['import_kwh']) * Decimal(rate['import_per_kwh'])
            credit += Decimal(row['export_kwh']) * Decimal(rate['export_per_kwh'])
            priced += 1
    variable_complete = not (reasons - {'fixed_charge_unknown', 'other_fees_unconfirmed'})
    complete = not reasons
    quantum = Decimal(1).scaleb(-tariff['minor_units'])
    rounding = ROUND_HALF_UP if tariff['rounding'] == 'half_up' else ROUND_HALF_EVEN

    def money(value):
        rounded = value.quantize(quantum, rounding=rounding)
        return format(abs(rounded) if rounded == 0 else rounded, 'f')

    variable = debit - credit
    # Do not publish a misleading partial net-period subtotal.
    subtotal_known = tariff['settlement_mode'] == 'gross_interval' or variable_complete
    return dict(schema='hc.energy.tariff.estimate.v1', model_version='configured-electricity-v1',
                tariff_sha256=_hash(tariff), input_sha256=_hash(energy), contract_id=tariff['contract_id'],
                tariff_revision=tariff['revision'], source_id=energy['source_id'], source_revision=energy['source_revision'],
                period=dict(start=tariff['start'], end=tariff['end']), currency=tariff['currency'],
                settlement_mode=tariff['settlement_mode'], rounding=tariff['rounding'], minor_units=tariff['minor_units'],
                rounding_scope='aggregate_amounts_not_per_interval',
                unrounded=dict(import_cost=_number(debit) if variable_complete else None,
                    export_credit=_number(credit) if variable_complete else None,
                    variable_net_cost=_number(variable) if variable_complete else None,
                    fixed_charge=tariff['fixed_charge'],
                    model_total=_number(variable + Decimal(tariff['fixed_charge'])) if complete else None),
                is_estimate=True, supplier_invoice=False, complete_within_declared_model=complete,
                household_total_verified=False, energy_estimated=any(r['quality'] == 'estimated' for r in rows),
                missing=sorted(reasons), intervals=len(rows), priced_intervals=priced,
                import_cost=money(debit) if variable_complete else None,
                export_credit=money(credit) if variable_complete else None,
                variable_net_cost=money(variable) if variable_complete else None,
                known_interval_net_subtotal=money(variable) if subtotal_known and priced else None,
                fixed_charge=money(Decimal(tariff['fixed_charge'])) if tariff['fixed_charge'] is not None else None,
                model_total=money(variable + Decimal(tariff['fixed_charge'])) if complete else None)
