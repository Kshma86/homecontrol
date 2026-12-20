"""Exact HC window interlock methods with private virtual state and virtual time."""
import copy
from datetime import datetime
import hashlib
import json
import math
import threading
from types import FunctionType, SimpleNamespace

import hc_window_policy

PROFILES = ('baseline', 'immediate')


def validate_request(start, end):
    if type(start) is not int or type(end) is not int or not 0 < start < end < 2147483647 or end-start > 21600:
        raise ValueError('Choose a window of at most six hours')


class Context:
    def __init__(self, engine, name, config):
        self.engine, self.name = engine, name
        self.config = dict(config, desired={}, suspended=False)
        self.state = dict(power='off', target_temperature=22)
        namespace = dict(vars(hc_window_policy), time=SimpleNamespace(monotonic=lambda: engine.clock))
        methods = {key: FunctionType(getattr(hc_window_policy.ClimateWindowGuard, key).__code__, namespace,
                                    argdefs=getattr(hc_window_policy.ClimateWindowGuard, key).__defaults__)
                   for key in ('__init__', 'status', 'command', 'tick')}
        policy_type = type('IsolatedWindowGuard', (), methods)
        self.policy = policy_type(self.fetch_all, lambda *args: None, self.execute, self.publish,
                                  lambda: dict(self.state), lambda: dict(fan_active=False),
                                  lambda key: dict(radio_online=True), lambda power: self.state.update(power=power))
        self.policy.config = lambda: copy.deepcopy(self.config)

    def fetch_all(self, query):
        assert query.strip().startswith('select e.id,e.name,coalesce(')
        return [dict(id=1, label='Virtuális ablak', ext_id='virtual-window', extractor_air_role=None,
                     contact=self.engine.contact)]

    def execute(self, query, args=()):
        if query == 'update hc.climate_window_guard set desired=%s::jsonb,suspended=true where id=1 returning id':
            self.config.update(desired=json.loads(args[0]), suspended=True)
        elif query == 'update hc.climate_window_guard set desired=%s::jsonb,suspended=%s where id=1 returning id':
            self.config.update(desired=json.loads(args[0]), suspended=args[1])
        elif query == 'update hc.climate_window_guard set suspended=false where id=1 returning id':
            self.config['suspended'] = False
        else:
            raise ValueError('Unknown in-memory policy effect')
        return dict(id=1)

    def publish(self, topic, payload, qos=0, retain=False):
        assert topic == 'virtual/climate' and qos == 0 and retain is False
        assert payload.get('power') in ('on', 'off') and set(payload) <= {'power', 'target_temperature'}
        assert payload.get('target_temperature', 22) == 22
        desired = payload['power'] == 'on'
        self.engine.record(self.name, desired, 'hc_window_interlock')
        self.state.update(payload)
        return True, 'virtual model only'


class ReplayEngine:
    def __init__(self, snapshot):
        validate_request(snapshot['start'], snapshot['end'])
        cfg = snapshot['config']
        if set(cfg) != {'open_delay_seconds', 'close_delay_seconds'} or any(type(v) is not int or not 0 <= v <= 3600 for v in cfg.values()):
            raise ValueError('Invalid delay configuration')
        if not 1 <= len(snapshot['points']) <= 120:
            raise ValueError('Choose an interval with at most 120 real events, including its initial event')
        self.snapshot = snapshot
        self.clock = float(snapshot['start'])
        self.next_tick = snapshot['start'] + 1
        self.contact, self.source_ref = None, None
        self.index, self.started, self.closed = 0, False, False
        self.last_sample = None
        self.on_seconds = dict.fromkeys(PROFILES, 0.0)
        self.transitions = dict.fromkeys(PROFILES, 0)
        self.known_seconds = 0.0
        self.retained_points = self.unknown_metadata_points = 0
        self.decisions, self.timeline = [], []
        self.configs = dict(baseline=dict(cfg), immediate=dict(open_delay_seconds=0, close_delay_seconds=0))
        self.contexts = {name: Context(self, name, self.configs[name]) for name in PROFILES}

    def record(self, name, desired, reason):
        previous = self.contexts[name].state['power'] == 'on'
        if reason != 'cleanup':
            self.transitions[name] += int(previous != desired)
        row = dict(sequence=len(self.decisions)+1, at=self.clock, profile=name, desired=desired,
                   reason=reason, source_ref=self.source_ref, force=True,
                   simulated=True, physical_execution=False, control_eligible=False)
        self.decisions.append(row)

    def _time(self, at):
        duration = at-self.clock
        assert duration >= 0
        if self.contact is not None:
            self.known_seconds += duration
        for name, context in self.contexts.items():
            if context.state['power'] == 'on':
                self.on_seconds[name] += duration
        self.clock = at

    def _tick(self):
        for context in self.contexts.values():
            context.policy.tick('virtual/climate')

    def _start(self):
        if not self.started:
            for context in self.contexts.values():
                context.policy.command('virtual/climate', dict(power='on', target_temperature=22))
            self.started = True

    def _advance(self, at):
        self._start()
        while self.next_tick < at:
            self._time(self.next_tick);self._tick();self.next_tick += 1
        self._time(at)

    def step(self, point):
        before = len(self.decisions)
        if self.closed or self.index >= len(self.snapshot['points']) or point != self.snapshot['points'][self.index]:
            raise ValueError('Unexpected or repeated contact event')
        sample = point['sample'];stamp = datetime.fromisoformat(sample['measured_at']);at = stamp.timestamp()
        seed = point.get('seed') is True
        if stamp.tzinfo is None or sample['metric'] != 'contact' or type(sample['value']) is not int or sample['value'] not in (0, 1):
            raise ValueError('Invalid contact event')
        if self.last_sample is not None and at <= self.last_sample:
            raise ValueError('Contact events must be ordered')
        if seed:
            if self.index != 0 or at > self.snapshot['start']:
                raise ValueError('Invalid initial contact event')
        elif not self.snapshot['start'] <= at < self.snapshot['end']:
            raise ValueError('Contact event outside window')
        if not seed:
            self._advance(at)
        self.contact = bool(sample['value']) if point['retained'] is False else None
        self.source_ref = sample['source_ref']
        self.retained_points += int(point['retained'] is True)
        self.unknown_metadata_points += int(point['retained'] is None)
        self._start();self._tick()
        self.next_tick = max(self.next_tick, math.floor(self.clock)+1)
        self.timeline.append(dict(at=at, seed=seed, contact=self.contact,
            baseline=self.contexts['baseline'].state['power']=='on', immediate=self.contexts['immediate'].state['power']=='on'))
        self.last_sample = at;self.index += 1
        return copy.deepcopy(self.decisions[before:])

    def finish(self):
        if self.closed or self.index != len(self.snapshot['points']):
            raise ValueError('Incomplete contact replay')
        before = len(self.decisions)
        self._advance(self.snapshot['end'])
        for name, context in self.contexts.items():
            self.record(name, False, 'cleanup');context.state['power'] = 'off'
        self.closed = True
        return copy.deepcopy(self.decisions[before:])

    def report(self):
        if not self.closed:
            raise ValueError('Incomplete contact replay')
        duration = self.snapshot['end']-self.snapshot['start']
        return dict(start=self.snapshot['start'], end=self.snapshot['end'], samples=self.index,
            raw_rows=self.snapshot['raw_rows'], known_seconds=round(self.known_seconds, 3),
            unknown_seconds=round(duration-self.known_seconds, 3), coverage_percent=round(100*self.known_seconds/duration, 1),
            policies={name:dict(on_seconds=round(self.on_seconds[name], 3), transitions=self.transitions[name], final_off=True) for name in PROFILES},
            timeline=copy.deepcopy(self.timeline), changes=[copy.deepcopy(r) for r in self.decisions if r['reason']!='cleanup'],
            retained_points=self.retained_points, unknown_metadata_points=self.unknown_metadata_points,
            configs=copy.deepcopy(self.configs), sampling='all-real-contact-events-no-downsampling',
            evaluation_clock='original-event-times-and-virtual-one-second-ticks',
            assumptions=dict(virtual_radio_online=True, virtual_extractor_off=True, one_selected_opening=True,
                             synthetic_initial_climate_request='on at 22 C', restored_runtime_state_used=False),
            simulated=True, physical_execution=False, control_eligible=False, measured_savings_verified=False)


def child_id(run_id, profile):
    return hashlib.sha256((run_id+':window:'+profile).encode()).hexdigest()[:32]


def request_id(run_id, sequence):
    return hashlib.sha256((run_id+':window-decision:'+str(sequence)).encode()).hexdigest()[:32]
