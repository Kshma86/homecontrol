"""Strict common-period balance. No runtime imports, I/O or topology inference."""
import math
from datetime import datetime

SCHEMA = 'hc.energy.balance.v1'
ROLES = ('production', 'grid_import', 'grid_export')


def numeric(value):
    return type(value) in (int, float) and math.isfinite(value)


def energy_balance(data):
    """Only complete same-boundary measured kWh intervals can form a balance.

    The allocation may be estimated (e.g. counter differences across hours),
    but unknown/simulated input origin is never promoted to measured origin.
    The independent P1 exchange balance does not require a PV-only topology.
    """
    data = data if isinstance(data, dict) else {}
    result = dict(schema=SCHEMA, house_kwh=None, self_consumption_kwh=None,
                  self_consumption_ratio=None, self_sufficiency_ratio=None,
                  grid_balance_kwh=None, house_reason=None, ratio_reason=None,
                  grid_reason=None, complete=False)
    start, end = data.get('start'), data.get('end')
    contract_error = ('invalid_contract' if data.get('schema') != SCHEMA else
                      'incompatible_unit' if data.get('unit') != 'kWh' else
                      'invalid_period' if not numeric(start) or not numeric(end) or end <= start else None)
    channels = data.get('channels') if isinstance(data.get('channels'), dict) else {}

    def error(roles):
        if contract_error:
            return contract_error
        for role in roles:
            row = channels.get(role)
            if not isinstance(row, dict) or not numeric(row.get('value')) or row['value'] < 0:
                return 'missing_input'
            if row.get('unit') != 'kWh':
                return 'incompatible_unit'
            if not numeric(row.get('start')) or not numeric(row.get('end')) or row.get('start') != start or row.get('end') != end:
                return 'unaligned_period'
            seconds = row.get('covered_seconds')
            if not numeric(seconds) or abs(seconds - (end-start)) > 0.000001:
                return 'incomplete_coverage'
            if row.get('origin') != 'measured':
                return 'unverified_origin'
            if row.get('time_basis') != 'physical':
                return 'unverified_time'
            for key in ('boundary_id', 'configuration_version'):
                if not isinstance(data.get(key), str) or not data[key].strip() or data[key] in ('unknown', 'unconfigured'):
                    return 'unconfigured_boundary'
                if row.get(key) != data[key]:
                    return 'context_mismatch'
        return None

    result['grid_reason'] = error(ROLES[1:])
    if result['grid_reason'] is None:
        grid = channels['grid_export']['value'] - channels['grid_import']['value']
        if math.isfinite(grid):
            result['grid_balance_kwh'] = grid
        else:
            result['grid_reason'] = 'invalid_result'
    reason = error(ROLES)
    if reason is None and data.get('topology') != 'grid_pv_no_storage':
        reason = 'storage_unsupported' if data.get('topology') == 'storage' else 'unknown_topology'
    result['house_reason'] = reason
    if reason is not None:
        result['ratio_reason'] = reason
        return result
    pv, imported, exported = (channels[role]['value'] for role in ROLES)
    house, own = pv + imported - exported, pv - exported
    if not math.isfinite(house) or house < 0:
        result.update(house_reason='contradictory_balance', ratio_reason='contradictory_balance')
        return result
    result.update(house_kwh=house, complete=True)
    if not math.isfinite(own) or own < 0 or own > house:
        result['ratio_reason'] = 'contradictory_self_consumption'
        return result
    result['self_consumption_kwh'] = own
    result['self_consumption_ratio'] = own/pv if pv > 0 else None
    result['self_sufficiency_ratio'] = own/house if house > 0 else None
    if pv == 0 or house == 0:
        result['ratio_reason'] = 'zero_denominator'
    return result


def _epoch(value):
    try:
        stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return stamp.timestamp() if stamp.tzinfo is not None else None
    except (ValueError, TypeError, AttributeError, OverflowError):
        return None


def history_balance_input(payload):
    """Conservative projection; scalar rounded coverage never proves overlap.

    Every elapsed bucket must have its exact entire duration on every channel.
    No partial-interval rescaling, implicit multi-inverter sum, or new evidence.
    Current readers have no configured common boundary/PV provenance, so they
    deliberately remain unavailable for household totals until that is wired.
    """
    start, end = _epoch(payload.get('start')), _epoch(payload.get('observed_until'))
    context = payload.get('balance_context') or {}
    result = dict(schema=SCHEMA, unit='kWh', start=start, end=end,
                  topology=context.get('topology', 'unknown'),
                  boundary_id=context.get('boundary_id'),
                  configuration_version=context.get('configuration_version'), channels={})
    hours = [_epoch(h) for h in payload.get('hours', [])]
    ends = [_epoch(h) for h in payload.get('hour_ends', [])]
    for role in ROLES:
        items = [s for s in payload.get('series', []) if s.get('role') == role]
        row = dict(value=None, unit='kWh', start=start, end=end, covered_seconds=0, origin='unknown')
        result['channels'][role] = row
        if len(items) != 1 or not numeric(start) or not numeric(end) or end <= start:
            continue
        series = items[0]
        evidence = series.get('balance_evidence') or {}
        row.update(origin=evidence.get('origin', 'unknown'), time_basis=evidence.get('time_basis', 'unknown'), boundary_id=evidence.get('boundary_id'),
                   configuration_version=evidence.get('configuration_version'))
        values, coverage = series.get('values_kwh', []), series.get('coverage_seconds', [])
        total, seconds, cursor, valid = 0, 0, start, bool(hours) and len(hours) == len(ends)
        for index, left in enumerate(hours):
            if not numeric(left):
                valid = False
                break
            if left >= end:
                continue  # Current empty/future slots are outside the observed period.
            right = ends[index] if index < len(ends) else None
            v = values[index] if index < len(values) else None
            c = coverage[index] if index < len(coverage) else None
            if (not numeric(right) or left != cursor or right > end or right <= left
                    or not numeric(v) or v < 0 or not numeric(c) or abs(c-(right-left)) > 0.000001):
                valid = False
                break
            total, seconds, cursor = total+v, seconds+c, right
        if valid and cursor == end and math.isfinite(total):
            row.update(value=total, covered_seconds=seconds)
    return result
