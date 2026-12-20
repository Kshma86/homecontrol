"""Continuous one-day HC component replay. Inputs and evidence never cross to production."""
import copy
from datetime import datetime
import hashlib
import math
from types import SimpleNamespace
from hc_policy import _update_fan
from window_engine import Context as WindowContext

VARIANTS = ('baseline', 'immediate', 'higher_threshold')
PROFILES = tuple(v+'_'+kind for v in VARIANTS for kind in ('fan','climate'))
MAX_POINTS, MAX_OPENINGS, MAX_DECISIONS = 4096, 32, 1024

def device_for(profile):
    assert profile in PROFILES
    return 'sim-relay' if profile.endswith('_fan') else 'sim-climate'
def action_for(profile,desired):
    return dict(value=desired) if device_for(profile)=='sim-relay' else dict(power=desired,setpoint_c=22)
def state_for(profile,desired):
    return dict(switch=desired,power_w=60 if desired else 0) if device_for(profile)=='sim-relay' else action_for(profile,desired)
def child_id(run_id,profile):return hashlib.sha256((run_id+':daily:'+profile).encode()).hexdigest()[:32]
def request_id(run_id,sequence):return hashlib.sha256((run_id+':daily-decision:'+str(sequence)).encode()).hexdigest()[:32]
def stamp(point):return datetime.fromisoformat(point['sample']['measured_at']).timestamp()

class Context(WindowContext):
    def __init__(self,engine,variant):
        self.variant=variant
        super().__init__(engine,variant+'_climate',engine.configs[variant]['window'])
        self.policy.extractor=lambda:dict(fan_active=engine.power_known and engine.fans[variant].fan_active)
    def fetch_all(self,query):
        assert query.strip().startswith('select e.id,e.name,coalesce(')
        return [dict(id=i+1,label='Virtuális nyílászáró '+str(i+1),ext_id=channel,
                     extractor_air_role=role,contact=self.engine.contacts[channel])
                for i,(channel,role) in enumerate(self.engine.openings.items())]

class ReplayEngine:
    def __init__(self,snapshot):
        s=snapshot
        if (type(s['start']) is not int or type(s['end']) is not int or
            not 0<s['start']<s['end']<2147483647 or s['end']-s['start']>86400):
            raise ValueError('Choose an interval of at most 24 hours')
        if s['binding_verified'] is not True or s['primary_role_verified'] is not True:
            raise ValueError('Verified bindings required')
        openings=s['openings']
        if (type(openings) is not dict or not 1<=len(openings)<=MAX_OPENINGS or
            sum(role=='primary' for role in openings.values())!=1 or
            any(not isinstance(k,str) or not k.startswith('opening-') or role not in ('primary','secondary',None) for k,role in openings.items())):
            raise ValueError('Ambiguous or unsupported opening bindings')
        if not 1<=len(s['points'])<=MAX_POINTS or s['raw_rows']!=len(s['points']):raise ValueError('Input capacity or row-count mismatch')
        fan=s['config']['fan'];window=s['config']['window']
        if (set(fan)!={'fan_on_w','fan_off_w','fan_on_seconds','fan_off_seconds'} or
            any(type(v) not in (int,float) or not math.isfinite(v) for v in fan.values()) or
            not 0<=fan['fan_off_w']<fan['fan_on_w']<=80000 or
            any(type(fan[k]) is not int or not 0<=fan[k]<=3600 for k in ('fan_on_seconds','fan_off_seconds')) or
            set(window)!={'open_delay_seconds','close_delay_seconds'} or
            any(type(v) is not int or not 0<=v<=3600 for v in window.values())):raise ValueError('Invalid policy config')
        # Validate the entire sequence before synthetic commands can be emitted.
        previous=None;seeds=set();seen=set()
        for p in s['points']:
            sample=p['sample'];dt=datetime.fromisoformat(sample['measured_at']);at=dt.timestamp()
            kind=sample['metric'];channel=p['channel'];seed=p['seed']
            key=(at,kind,channel)
            if dt.tzinfo is None or previous is not None and key<=previous:raise ValueError('Unordered or duplicate input')
            if type(seed) is not bool or p['retained'] is not None and type(p['retained']) is not bool:raise ValueError('Invalid metadata')
            if kind=='power':
                if channel!='extractor' or type(sample['value']) not in (int,float) or not math.isfinite(sample['value']):raise ValueError('Invalid power')
            elif kind=='contact':
                if channel not in openings or type(sample['value']) is not int or sample['value'] not in (0,1):raise ValueError('Invalid contact')
            else:raise ValueError('Unknown metric')
            if seed:
                if at>=s['start'] or channel in seeds:raise ValueError('Invalid seed')
                seeds.add(channel)
            elif not s['start']<=at<s['end']:raise ValueError('Outside selected day')
            if any(type(sample.get(k)) is not str or len(sample[k])!=64 or any(c not in '0123456789abcdef' for c in sample[k]) for k in ('source_ref','archive_sha256')):raise ValueError('Invalid provenance')
            seen.add(channel);previous=key
        if 'extractor' not in seen:raise ValueError('Missing bound power series')
        self.snapshot=s;self.openings=dict(openings);self.contacts=dict.fromkeys(openings)
        self.configs={v:copy.deepcopy(s['config']) for v in VARIANTS}
        self.configs['immediate']['window']=dict(open_delay_seconds=0,close_delay_seconds=0)
        for k in ('fan_on_w','fan_off_w'):self.configs['higher_threshold']['fan'][k]*=1.25
        self.clock=float(s['start']);self.next_tick=s['start']+1
        self.index=0;self.started=self.closed=False
        self.power=self.power_stamp=None;self.power_trusted=self.power_known=False
        self.fans={v:SimpleNamespace(fan_active=False,fan_candidate_since=None) for v in VARIANTS}
        self.source_ref=None;self.source_refs=dict.fromkeys(('extractor',*openings))
        self.on_seconds=dict.fromkeys(PROFILES,0.0);self.transitions=dict.fromkeys(PROFILES,0)
        self.known_seconds=self.power_known_seconds=self.contact_known_seconds=0.0
        self.decisions=[];self.timeline=[];self.retained_points=self.unknown_metadata_points=0
        self.contexts={v:Context(self,v) for v in VARIANTS}
    def record(self,name,desired,reason):
        if len(self.decisions)>=MAX_DECISIONS or sum(r['profile']==name for r in self.decisions)>=240:raise ValueError('Decision capacity reached; no truncated result')
        variant,kind=name.rsplit('_',1)
        prev=self.fans[variant].fan_active if kind=='fan' else self.contexts[variant].state['power']=='on'
        if self.closed:reason='cleanup'
        if reason!='cleanup':self.transitions[name]+=int(prev!=desired)
        status=self.contexts[variant].policy.status() if kind=='climate' else None
        self.decisions.append(dict(sequence=len(self.decisions)+1,at=self.clock,profile=name,desired=desired,
            reason=reason,force=True,source_ref=self.source_ref,source_refs=dict(self.source_refs),
            blocked=status['blocked'] if status else None,primary_exempt=bool(status['exempt']) if status else False,
            simulated=True,physical_execution=False,control_eligible=False))
    def _time(self,at):
        dt=at-self.clock
        if dt<0:raise ValueError('Clock rewind')
        contact_known=all(v is not None for v in self.contacts.values())
        if contact_known:self.contact_known_seconds+=dt
        if self.power_known:self.power_known_seconds+=dt
        if contact_known and self.power_known:self.known_seconds+=dt
        for v in VARIANTS:
            if self.fans[v].fan_active:self.on_seconds[v+'_fan']+=dt
            if self.contexts[v].state['power']=='on':self.on_seconds[v+'_climate']+=dt
        self.clock=at
    def _tick(self):
        self.power_known=bool(self.power_trusted and self.power_stamp is not None and 0<=self.clock-self.power_stamp<=315)
        for v,fan in self.fans.items():
            prev=fan.fan_active
            if self.power_known:_update_fan(fan,self.power,self.configs[v]['fan'],self.clock)
            else:fan.fan_active=False;fan.fan_candidate_since=None
            desired=fan.fan_active
            if desired!=prev:
                fan.fan_active=prev;self.record(v+'_fan',desired,'hc_fan_hysteresis' if self.power_known else 'power_unknown_lab_guard');fan.fan_active=desired
        for context in self.contexts.values():context.policy.tick('virtual/climate')
    def _start(self):
        if not self.started:
            for c in self.contexts.values():c.policy.command('virtual/climate',dict(power='on',target_temperature=22))
            self.started=True
    def advance_to(self,at):
        if self.closed or at<self.clock or at>self.snapshot['end']:raise ValueError('Invalid checkpoint')
        # A checkpoint cannot skip an original input, including same-time batches.
        if self.index<len(self.snapshot['points']) and stamp(self.snapshot['points'][self.index])<at:raise ValueError('Checkpoint skipped input')
        self._start()
        while self.next_tick<at:
            self._time(self.next_tick);self._tick();self.next_tick+=1
        self._time(at)
    def step(self,point):
        before=len(self.decisions)
        if self.closed or self.index>=len(self.snapshot['points']) or point!=self.snapshot['points'][self.index]:raise ValueError('Unexpected event')
        at=stamp(point)
        if not point['seed']:
            # advance_to verifies against this still-pending event at exactly at.
            self.advance_to(at)
        value=point['sample']['value'];trusted=point['retained'] is False;channel=point['channel']
        if channel=='extractor':self.power=value;self.power_stamp=at;self.power_trusted=trusted and value>=0
        else:self.contacts[channel]=bool(value) if trusted else None
        self.source_ref=point['sample']['source_ref'];self.source_refs[channel]=self.source_ref
        self.retained_points+=int(point['retained'] is True);self.unknown_metadata_points+=int(point['retained'] is None)
        self.index+=1
        following=self.snapshot['points'][self.index] if self.index<len(self.snapshot['points']) else None
        # All seeds and simultaneous input changes are applied before evaluating policy.
        ready=(not following or not following['seed']) if point['seed'] else (not following or stamp(following)!=at)
        if ready:
            self._start();self._tick();self.next_tick=max(self.next_tick,math.floor(self.clock)+1)
        self.timeline.append(dict(at=at,seed=point['seed'],channel=channel,metric=point['sample']['metric'],value=value,trusted=trusted))
        return copy.deepcopy(self.decisions[before:])
    def finish(self):
        if self.closed or self.index!=len(self.snapshot['points']):raise ValueError('Incomplete replay')
        before=len(self.decisions);self.advance_to(self.snapshot['end']);self.closed=True
        for name in PROFILES:
            self.record(name,False,'cleanup');v,kind=name.rsplit('_',1)
            if kind=='fan':self.fans[v].fan_active=False
            else:self.contexts[v].state['power']='off'
        return copy.deepcopy(self.decisions[before:])
    def report(self):
        if not self.closed:raise ValueError('Incomplete replay')
        duration=self.snapshot['end']-self.snapshot['start']
        return dict(start=self.snapshot['start'],end=self.snapshot['end'],samples=self.index,raw_rows=self.snapshot['raw_rows'],
            opening_count=len(self.openings),openings=dict(self.openings),configs=copy.deepcopy(self.configs),
            known_seconds=round(self.known_seconds,3),unknown_seconds=round(duration-self.known_seconds,3),
            coverage_percent=round(100*self.known_seconds/duration,1),
            power_coverage_percent=round(100*self.power_known_seconds/duration,1),contact_coverage_percent=round(100*self.contact_known_seconds/duration,1),
            policies={n:dict(on_seconds=round(self.on_seconds[n],3),transitions=self.transitions[n],final_off=True) for n in PROFILES},
            timeline=copy.deepcopy(self.timeline),changes=[copy.deepcopy(r) for r in self.decisions if r['reason']!='cleanup'],
            retained_points=self.retained_points,unknown_metadata_points=self.unknown_metadata_points,
            binding_verified=True,primary_role_verified=True,generic_power_fallback_used=False,
            sampling='all-original-events-no-downsampling',clock='continuous-one-second-virtual-ticks',
            assumptions=dict(virtual_radio_online=True,synthetic_initial_climate_request='on at 22 C',restored_runtime_state_used=False,
                fan_stale_disables_exemption_after_seconds=315,full_safety_controller_used=False),
            simulated=True,physical_execution=False,control_eligible=False,measured_savings_verified=False)
