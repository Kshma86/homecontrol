"""Historical-clock replay of the exact HC hysteresis component, for virtual relays only."""
import copy
from datetime import datetime
import hashlib
import math
from types import SimpleNamespace

from hc_policy import _update_fan

PROFILES = ('baseline', 'higher_threshold')
MAX_POINTS = 120
MAX_GAP = 315


def number(value):
    return type(value) in (float, int) and math.isfinite(value)


def validate_request(start, end):
    if type(start) is not int or type(end) is not int or not 0 < start < end < 2147483647 or end - start > 21600:
        raise ValueError('Choose a window of at most six hours')


def validate_config(value):
    keys = ('fan_on_w', 'fan_off_w', 'fan_on_seconds', 'fan_off_seconds')
    if type(value) is not dict or set(value) != set(keys) or not all(number(value[k]) for k in keys):
        raise ValueError('Invalid policy configuration')
    if not 0 <= value['fan_off_w'] < value['fan_on_w'] <= 100000:
        raise ValueError('Invalid hysteresis thresholds')
    if any(type(value[k]) is not int or not 0 <= value[k] <= 3600 for k in keys[2:]):
        raise ValueError('Invalid confirmation delay')


class ReplayEngine:
    """Evaluate at actual retained sample timestamps; no invented intermediate samples."""
    def __init__(self, snapshot):
        validate_request(snapshot['start'], snapshot['end'])
        validate_config(snapshot['config'])
        if not 2 <= len(snapshot['points']) <= MAX_POINTS:
            raise ValueError('At least two real samples are required')
        self.snapshot = snapshot
        self.configs = {name: dict(snapshot['config']) for name in PROFILES}
        for key in ('fan_on_w', 'fan_off_w'):
            self.configs['higher_threshold'][key] *= 1.25
        self.models = {name: SimpleNamespace(fan_active=False, fan_candidate_since=None) for name in PROFILES}
        self.last = snapshot['start']
        self.last_sample = None
        self.last_source = None
        self.valid = False
        self.index = 0
        self.closed = False
        self.on_seconds = dict.fromkeys(PROFILES, 0.0)
        self.known_seconds = 0.0
        self.transitions = dict.fromkeys(PROFILES, 0)
        self.timeline = []
        self.retained_points = 0
        self.unknown_metadata_points = 0
        self.decisions = []

    def _decision(self, at, name, desired, reason, source_ref, *, force=False):
        previous = self.models[name].fan_active
        self.models[name].fan_active = desired
        self.transitions[name] += int(previous != desired)
        value = dict(sequence=len(self.decisions) + 1, at=at, profile=name, desired=desired,
                     reason=reason, source_ref=source_ref, force=force,
                     simulated=True, physical_execution=False, control_eligible=False)
        self.decisions.append(value)
        return value

    def _advance(self, at, source_ref):
        events = []
        until = min(at, self.last_sample + MAX_GAP) if self.last_sample is not None else self.last
        duration = max(0, until - self.last) if self.valid else 0
        self.known_seconds += duration
        for name in PROFILES:
            if self.models[name].fan_active:
                self.on_seconds[name] += duration
        if self.valid and self.last_sample is not None and at - self.last_sample > MAX_GAP:
            for name in PROFILES:
                events.append(self._decision(self.last_sample + MAX_GAP, name, False, 'gap', self.last_source))
                self.models[name].fan_candidate_since = None
            self.valid = False
        self.last = at
        return events

    def step(self, point):
        if self.closed or self.index >= len(self.snapshot['points']) or point != self.snapshot['points'][self.index]:
            raise ValueError('Unexpected or repeated replay sample')
        sample = point['sample']
        stamp = datetime.fromisoformat(sample['measured_at'])
        at = stamp.timestamp()
        if stamp.tzinfo is None or not self.snapshot['start'] <= at < self.snapshot['end']:
            raise ValueError('Sample outside selected window')
        if self.last_sample is not None and at <= self.last_sample:
            raise ValueError('Samples must be strictly ordered')
        if sample['metric'] != 'power_w' or not number(sample['value']):
            raise ValueError('Only finite power_w samples are supported')
        events = self._advance(at, sample['source_ref'])
        valid = sample['value'] >= 0 and point['retained'] is not True
        self.retained_points += int(point['retained'] is True)
        self.unknown_metadata_points += int(point['retained'] is None)
        for name in PROFILES:
            model = self.models[name]
            previous = model.fan_active
            if valid:
                _update_fan(model, sample['value'], self.configs[name], at - self.snapshot['start'])
                desired = model.fan_active
                reason = 'hc_on' if desired and not previous else 'hc_off' if previous and not desired else 'confirming' if model.fan_candidate_since is not None else 'hold'
                model.fan_active = previous
            else:
                desired, reason = False, 'invalid_input'
                model.fan_candidate_since = None
            events.append(self._decision(at, name, desired, reason, sample['source_ref']))
        self.valid, self.last_sample = valid, at
        self.last_source = sample['source_ref']
        self.index += 1
        self.timeline.append(dict(at=at, power_w=sample['value'], valid=valid,
                                  baseline=self.models['baseline'].fan_active if valid else None,
                                  higher_threshold=self.models['higher_threshold'].fan_active if valid else None))
        return events

    def finish(self):
        if self.closed or self.index != len(self.snapshot['points']):
            raise ValueError('Incomplete replay')
        reference = self.snapshot['points'][-1]['sample']['source_ref']
        events = self._advance(self.snapshot['end'], reference)
        for name in PROFILES:
            # Cleanup is explicit and is excluded from historical transition statistics.
            previous = self.models[name].fan_active
            value = self._decision(self.snapshot['end'], name, False, 'cleanup', reference, force=True)
            self.transitions[name] -= int(previous)
            events.append(value)
        self.closed = True
        return events

    def report(self):
        if not self.closed:
            raise ValueError('Replay has not finished')
        duration = self.snapshot['end'] - self.snapshot['start']
        return dict(start=self.snapshot['start'], end=self.snapshot['end'], samples=self.index,
                    raw_rows=self.snapshot['raw_rows'], sampling='last-real-sample-per-time-bucket',
                    known_seconds=round(self.known_seconds, 3), unknown_seconds=round(duration - self.known_seconds, 3),
                    coverage_percent=round(100 * self.known_seconds / duration, 1),
                    retained_points=self.retained_points, unknown_metadata_points=self.unknown_metadata_points,
                    policies={name: dict(on_seconds=round(self.on_seconds[name], 3),
                                         model_energy_wh=round(60 * self.on_seconds[name] / 3600, 4),
                                         transitions=self.transitions[name], final_off=True)
                              for name in PROFILES},
                    timeline=copy.deepcopy(self.timeline), configs=copy.deepcopy(self.configs),
                    method_sha256=self.snapshot['method_sha256'],
                    comparison='same historical input, baseline versus 25-percent-higher thresholds',
                    evaluation_clock='original-sample-times', decision_scope='HC power hysteresis component',
                    simulated=True, physical_execution=False, control_eligible=False,
                    measured_savings_verified=False)


def child_id(run_id, profile):
    return hashlib.sha256((run_id + ':' + profile).encode()).hexdigest()[:32]


def request_id(run_id, sequence):
    return hashlib.sha256((run_id + ':decision:' + str(sequence)).encode()).hexdigest()[:32]
