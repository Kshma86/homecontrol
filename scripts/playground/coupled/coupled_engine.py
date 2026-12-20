"""Bound extractor power -> HC fan hysteresis -> primary-air window exemption -> climates."""
import copy
from datetime import datetime
import hashlib
import math
from types import SimpleNamespace

from hc_policy import _update_fan
from window_engine import Context as WindowContext, validate_request

CLIMATES = ('coordinated', 'window_only')
PROFILES = ('extractor', *CLIMATES)


def device_for(profile):
    assert profile in PROFILES
    return 'sim-relay' if profile == 'extractor' else 'sim-climate'


def action_for(profile, desired):
    return dict(value=desired) if profile == 'extractor' else dict(power=desired, setpoint_c=22)


def state_for(profile, desired):
    return dict(switch=desired,power_w=60 if desired else 0) if profile == 'extractor' else action_for(profile,desired)


class Context(WindowContext):
    def __init__(self, engine, name, config):
        super().__init__(engine,name,config)
        self.policy.extractor = lambda: dict(fan_active=name=='coordinated' and engine.power_known and engine.fan.fan_active)

    def fetch_all(self, query):
        assert query.strip().startswith('select e.id,e.name,coalesce(')
        return [dict(id=1,label='Elsődleges virtuális levegőbevezető',ext_id='virtual-window',
                     extractor_air_role='primary',contact=self.engine.contact)]


class ReplayEngine:
    def __init__(self,snapshot):
        validate_request(snapshot['start'],snapshot['end'])
        if not 1<=len(snapshot['points'])<=120:
            raise ValueError('Choose an interval with at most 120 real events, including initial events')
        if snapshot['binding_verified'] is not True or snapshot['primary_role_verified'] is not True:
            raise ValueError('Bound inputs required')
        fan=snapshot['config']['fan'];window=snapshot['config']['window']
        if set(fan)!={'fan_on_w','fan_off_w','fan_on_seconds','fan_off_seconds'} or not all(type(v) in (float,int) and math.isfinite(v) for v in fan.values()):
            raise ValueError('Invalid fan configuration')
        if not 0<=fan['fan_off_w']<fan['fan_on_w']<=100000 or any(type(fan[k]) is not int or not 0<=fan[k]<=3600 for k in ('fan_on_seconds','fan_off_seconds')):
            raise ValueError('Invalid fan delays')
        if set(window)!={'open_delay_seconds','close_delay_seconds'} or any(type(v) is not int or not 0<=v<=3600 for v in window.values()):
            raise ValueError('Invalid window configuration')
        self.snapshot=snapshot;self.clock=float(snapshot['start']);self.next_tick=snapshot['start']+1
        self.contact=None;self.power=None;self.power_stamp=None;self.power_trusted=False;self.power_known=False
        self.source_ref=None;self.source_refs=dict(power=None,contact=None)
        self.fan=SimpleNamespace(fan_active=False,fan_candidate_since=None)
        self.index=0;self.started=False;self.closed=False;self.last_order=None;self.seeds=set()
        self.on_seconds=dict.fromkeys(PROFILES,0.0);self.transitions=dict.fromkeys(PROFILES,0)
        self.power_known_seconds=self.contact_known_seconds=self.joint_known_seconds=0.0
        self.decisions=[];self.timeline=[];self.retained_points=self.unknown_metadata_points=0
        self.contexts={name:Context(self,name,window) for name in CLIMATES}

    def record(self,name,desired,reason):
        if len(self.decisions)>=240:
            raise ValueError('Too many transitions; choose a shorter interval')
        previous=self.fan.fan_active if name=='extractor' else self.contexts[name].state['power']=='on'
        if reason!='cleanup':self.transitions[name]+=int(previous!=desired)
        if name in CLIMATES:
            status=self.contexts[name].policy.status()
            reason='primary_air_exemption' if status['exempt'] else 'window_unknown' if self.contact is None else 'window_closed' if self.contact else 'window_open'
            note=dict(blocked=status['blocked'],primary_exempt=bool(status['exempt']),
                      open_remaining_seconds=status['open_remaining_seconds'],close_remaining_seconds=status['close_remaining_seconds'])
        else:note={}
        if reason=='cleanup' or name in CLIMATES and self.closed:reason='cleanup'
        self.decisions.append(dict(sequence=len(self.decisions)+1,at=self.clock,profile=name,desired=desired,
            reason=reason,source_ref=self.source_ref,source_refs=dict(self.source_refs),force=True,
            contact=self.contact,power_known=self.power_known,fan_active=self.fan.fan_active,
            **note,simulated=True,physical_execution=False,control_eligible=False))

    def _time(self,at):
        duration=at-self.clock;assert duration>=0
        if self.power_known:self.power_known_seconds+=duration
        if self.contact is not None:self.contact_known_seconds+=duration
        if self.power_known and self.contact is not None:self.joint_known_seconds+=duration
        if self.fan.fan_active:self.on_seconds['extractor']+=duration
        for name,c in self.contexts.items():
            if c.state['power']=='on':self.on_seconds[name]+=duration
        self.clock=at

    def _tick(self):
        known=(self.power_trusted and self.power_stamp is not None and 0<=self.clock-self.power_stamp<=315)
        self.power_known=known
        previous=self.fan.fan_active
        if known:_update_fan(self.fan,self.power,self.snapshot['config']['fan'],self.clock)
        else:self.fan.fan_active=False;self.fan.fan_candidate_since=None
        desired=self.fan.fan_active
        if desired!=previous:
            self.fan.fan_active=previous;self.record('extractor',desired,'hc_fan_hysteresis' if known else 'power_unknown_lab_guard');self.fan.fan_active=desired
        for c in self.contexts.values():c.policy.tick('virtual/climate')

    def _start(self):
        if not self.started:
            # Fan state starts OFF; no historical device intent is restored.
            for c in self.contexts.values():c.policy.command('virtual/climate',dict(power='on',target_temperature=22))
            self.started=True

    def _advance(self,at):
        self._start()
        while self.next_tick<at:
            self._time(self.next_tick);self._tick();self.next_tick+=1
        self._time(at)

    def step(self,point):
        before=len(self.decisions)
        if self.closed or self.index>=len(self.snapshot['points']) or point!=self.snapshot['points'][self.index]:raise ValueError('Unexpected event')
        sample=point['sample'];stamp=datetime.fromisoformat(sample['measured_at']);at=stamp.timestamp();kind=sample['metric']
        if stamp.tzinfo is None or kind not in ('power','contact'):raise ValueError('Invalid event')
        order=(at,kind)
        if self.last_order is not None and order<=self.last_order:raise ValueError('Events must be ordered')
        seed=point['seed'] is True
        if seed:
            if kind in self.seeds or at>=self.snapshot['start'] or self.started:raise ValueError('Invalid initial event')
            self.seeds.add(kind)
        elif not self.snapshot['start']<=at<self.snapshot['end']:raise ValueError('Outside selected window')
        if type(sample['value']) not in (int,float) or not math.isfinite(sample['value']):raise ValueError('Invalid numeric input')
        if kind=='contact' and (type(sample['value']) is not int or sample['value'] not in (0,1)):raise ValueError('Invalid contact')
        if not seed:self._advance(at)
        trusted=point['retained'] is False
        if kind=='contact':self.contact=bool(sample['value']) if trusted else None
        else:self.power=sample['value'];self.power_stamp=at;self.power_trusted=trusted and self.power>=0
        self.source_ref=sample['source_ref'];self.source_refs[kind]=self.source_ref
        self.retained_points+=int(point['retained'] is True);self.unknown_metadata_points+=int(point['retained'] is None)
        self.index+=1;self.last_order=order
        # All original seed events are loaded before the synthetic initial request.
        next_seed=self.index<len(self.snapshot['points']) and self.snapshot['points'][self.index]['seed'] is True
        if not next_seed:
            self._start();self._tick();self.next_tick=max(self.next_tick,math.floor(self.clock)+1)
        self.timeline.append(dict(at=at,seed=seed,metric=kind,value=sample['value'],trusted=trusted,
            contact=self.contact,power_known=self.power_known,fan_active=self.fan.fan_active,
            coordinated=self.contexts['coordinated'].state['power']=='on',window_only=self.contexts['window_only'].state['power']=='on'))
        return copy.deepcopy(self.decisions[before:])

    def finish(self):
        if self.closed or self.index!=len(self.snapshot['points']):raise ValueError('Incomplete replay')
        before=len(self.decisions);self._advance(self.snapshot['end']);self.closed=True
        for name in PROFILES:
            self.record(name,False,'cleanup')
            if name=='extractor':self.fan.fan_active=False
            else:self.contexts[name].state['power']='off'
        return copy.deepcopy(self.decisions[before:])

    def report(self):
        if not self.closed:raise ValueError('Incomplete replay')
        duration=self.snapshot['end']-self.snapshot['start']
        return dict(start=self.snapshot['start'],end=self.snapshot['end'],samples=self.index,
            power_samples=sum(p['sample']['metric']=='power' for p in self.snapshot['points']),
            contact_events=sum(p['sample']['metric']=='contact' for p in self.snapshot['points']),
            raw_rows=self.snapshot['raw_rows'],known_seconds=round(self.joint_known_seconds,3),unknown_seconds=round(duration-self.joint_known_seconds,3),
            coverage_percent=round(100*self.joint_known_seconds/duration,1),
            power_coverage_percent=round(100*self.power_known_seconds/duration,1),contact_coverage_percent=round(100*self.contact_known_seconds/duration,1),
            policies={n:dict(on_seconds=round(self.on_seconds[n],3),transitions=self.transitions[n],final_off=True) for n in PROFILES},
            timeline=copy.deepcopy(self.timeline),changes=[copy.deepcopy(r) for r in self.decisions if r['reason']!='cleanup'],
            retained_points=self.retained_points,unknown_metadata_points=self.unknown_metadata_points,config=copy.deepcopy(self.snapshot['config']),
            binding_verified=True,primary_role_verified=True,generic_power_fallback_used=False,
            assumptions=dict(virtual_radio_online=True,one_selected_primary_opening=True,synthetic_initial_climate_request='on at 22 C',
                             fan_stale_disables_exemption_after_seconds=315,full_safety_controller_used=False),
            simulated=True,physical_execution=False,control_eligible=False,measured_savings_verified=False)


def child_id(run_id,profile):return hashlib.sha256((run_id+':coupled:'+profile).encode()).hexdigest()[:32]
def request_id(run_id,sequence):return hashlib.sha256((run_id+':coupled-decision:'+str(sequence)).encode()).hexdigest()[:32]
