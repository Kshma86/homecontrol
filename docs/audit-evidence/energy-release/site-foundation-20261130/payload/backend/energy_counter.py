"""Serializable counter cursor shared by raw readers and incremental rollups."""
from datetime import datetime
from decimal import Decimal, localcontext
import hashlib
import json
from uuid import NAMESPACE_URL, uuid5

from energy_sample_contract import EnergySample, Origin, Quality, continuity_issues, utc


def empty_counter_state():
    return dict(previous=None, high_water=None, run_token=None,
                excluded_samples=0, unknown_origin=0, unknown_time=0)


def advance_counter(raw, config, role, state=None, *, sample_id=None, now=None):
    state = dict(state or empty_counter_state())
    doc = config.document
    channel = doc['channels'][role]
    if not isinstance(raw, dict) or raw.get('source_id') != channel['source_id'] or raw.get('metric') != channel['metric']:
        return state, None
    source = next(s for s in doc['sources'] if s['source_id'] == channel['source_id'])
    max_gap = 60 if source['adapter'] in ('esp', 'ada') else 7200
    def reject():
        state.update(previous=None, run_token=None, excluded_samples=state['excluded_samples']+1)
        return state, None
    try:
        sample = EnergySample(**raw)
    except (ValueError, TypeError, ArithmeticError, OverflowError):
        return reject()
    state['unknown_origin'] += int(sample.origin == Origin.UNKNOWN)
    state['unknown_time'] += int(sample.measured_at is None)
    high_water = utc(state['high_water']) if state['high_water'] else None
    valid = (sample.configuration_version == doc['revision'] and sample.topology == doc['topology']
        and sample.device_id == source['device_id'] and sample.measurement_point == source['measurement_point']
        and sample.kind == 'energy_counter' and sample.unit == 'kWh'
        and sample.direction == {'production':'generation','grid_import':'import','grid_export':'export'}[role]
        and sample.origin == Origin.MEASURED and sample.value is not None
        and not sample.retained and not sample.replayed and sample.crc_validated is not False
        and sample.measured_at is not None and utc(doc['effective_from']) <= sample.measured_at
        and sample.received_at <= (utc(now) if now else sample.received_at)
        and sample.quality(now=sample.received_at,max_age_seconds=1e40) == Quality.FRESH
        and (high_water is None or sample.measured_at > high_water))
    if not valid:
        return reject()
    previous = EnergySample(**state['previous']) if state['previous'] else None
    identity = str(sample_id) if sample_id is not None else hashlib.sha256(
        json.dumps(sample.as_dict(),sort_keys=True,separators=(',',':')).encode()).hexdigest()
    token = str(uuid5(NAMESPACE_URL,'hc.energy.counter.run.v1\0'+identity))
    edge = None
    if previous is not None and not continuity_issues(previous,sample):
        duration = (sample.measured_at-previous.measured_at).total_seconds()
        receipt_gap = (sample.received_at-previous.received_at).total_seconds()
        if 0 < duration <= max_gap and 0 <= receipt_gap <= max_gap:
            token = state['run_token']
            with localcontext() as context:
                context.prec = 60
                change = sample.value-previous.value
            edge = dict(left=previous.measured_at,right=sample.measured_at,delta=change,
                        token=token,received_at=sample.received_at)
    state.update(previous=sample.as_dict(),high_water=sample.measured_at.isoformat(),run_token=token)
    return state, edge


def edge_interval(edge, start, end):
    left, right = max(edge['left'],start), min(edge['right'],end)
    if left >= right:
        return None
    with localcontext() as context:
        context.prec = 60
        rate = edge['delta']/Decimal(str((edge['right']-edge['left']).total_seconds()))
    return left.timestamp(),right.timestamp(),rate
