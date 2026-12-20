"""Explicitly armed EMPTY-socket pilot, never general appliance approval.

Shares Play's scheduler/advisory locks. Intents commit before dispatch. No
command retry on ambiguous delivery; state feedback is labelled observation,
not a device-correlated acknowledgement. Existing manual changes win.
"""
import copy
from datetime import datetime,timedelta,timezone
from uuid import uuid4,UUID
from psycopg.types.json import Jsonb
from psycopg.rows import dict_row
from energy_consumer_simulation import fingerprint,instant
from energy_manager import new_session,advance,fresh
from energy_optimizer import window_allows

TERMINAL={'completed','blocked','cancelled','unknown','manual_takeover'}


class Pilot:
    def __init__(self,db,get_power,context_provider,entity_id,clock=None):
        self.db=db;self.get_power=get_power;self.context_provider=context_provider;self.entity=entity_id
        self.clock=clock or (lambda:datetime.now(timezone.utc))

    def _channel(self,conn,lock=False):
        suffix=' for update' if lock else ''
        row=conn.execute("select slot,entity_id,enabled,window_start::text,window_end::text,manual_value,manual_until::text from hc.play_light_channel where slot='second'"+suffix).fetchone()
        if not row or row['entity_id']!=self.entity or row['enabled']:raise ValueError('pilot_binding_or_enabled_schedule_changed')
        return dict(row)

    def _context(self,channel,*,require_fresh=True):
        ctx=copy.deepcopy(self.context_provider(self.entity));profile=ctx.get('profile') or {}
        if (profile.get('platform')!='zigbee' or profile.get('switch_command_supported') is not True
                or profile.get('kind')!='switch_candidate'
                or set(profile.get('existing_automation',[]))-{'play:second'}):raise ValueError('pilot_domain_conflict')
        policy=profile['existing_policy']
        if policy.get('min_on_minutes') is None or policy.get('max_on_minutes') is None or not policy['min_on_minutes']<=15<=policy['max_on_minutes']:
            raise ValueError('pilot_duration_conflicts_with_domain')
        profile['existing_automation']=[]
        # A manual value not installed by this pilot always takes precedence.
        obs=ctx.get('observation') or {}
        if require_fresh and not fresh(obs,self.clock().isoformat()):raise ValueError('pilot_fresh_state_required')
        return ctx

    def status(self):
        with self.db.conn(dict_row) as conn:
            conn.execute('set transaction read only');channel=self._channel(conn)
            row=conn.execute('select document from hc.energy_workbench_pilot where entity_id=%s',(self.entity,)).fetchone()
        return dict(entity_id=self.entity,channel=channel,channel_sha256=fingerprint(channel),
                    session=row['document'] if row else None,empty_socket_only=True,run_seconds=900,
                    confirmation_basis='post_command_state_observation_not_device_correlated_ack')

    def _persist(self,conn,document,actor):
        conn.execute("select pg_advisory_xact_lock(hashtextextended('hc.energy.workbench:'||%s::text,0))",(self.entity,))
        revision=conn.execute('select coalesce(max(revision),0) as n from hc.energy_workbench_event where entity_id=%s',(self.entity,)).fetchone()['n']
        conn.execute('insert into hc.energy_workbench_event(entity_id,revision,base_revision,kind,document,document_sha256,actor,request_id) values(%s,%s,%s,\'session\',%s,%s,%s,%s)',
                     (self.entity,revision+1,revision,Jsonb(document),fingerprint(document),actor,str(uuid4())))
        conn.execute('insert into hc.energy_workbench_pilot(entity_id,document) values(%s,%s) on conflict(entity_id) do update set document=excluded.document',
                     (self.entity,Jsonb(document)))

    def arm(self,*,channel_sha256,acknowledge_empty_socket,request_id,actor):
        if acknowledge_empty_socket is not True:raise ValueError('empty_socket_acknowledgement_required')
        key=str(UUID(request_id));power=self.get_power()
        with power._scheduler_lock,self.db.conn(dict_row) as conn:
            conn.execute("set local lock_timeout='1500ms'");conn.execute("set local statement_timeout='5s'")
            conn.execute('select pg_advisory_xact_lock(764028)')
            now=self.clock()
            channel=self._channel(conn,True)
            old=conn.execute('select document from hc.energy_workbench_pilot where entity_id=%s for update',(self.entity,)).fetchone()
            input_sha=fingerprint(dict(channel_sha256=channel_sha256,acknowledge_empty_socket=True))
            if old and old['document'].get('request_id')==key:
                if old['document'].get('arm_input_sha256')!=input_sha:raise ValueError('pilot_request_id_reused')
                return old['document']
            if old and old['document']['state'] not in TERMINAL:raise ValueError('pilot_already_active')
            if fingerprint(channel)!=channel_sha256:raise ValueError('pilot_channel_changed')
            if channel['manual_value'] is True:raise ValueError('pilot_manual_on_must_not_be_overridden')
            ctx=self._context(channel)
            if ctx['observation']['is_on']:raise ValueError('pilot_requires_initial_off')
            policy=ctx['profile']['existing_policy']
            if not window_allows(now,now+timedelta(seconds=900),policy):raise ValueError('pilot_outside_reviewed_window')
            plan=dict(status='ready',recommendation_sha256=fingerprint(dict(entity=self.entity,request=key)),
                      draft_sha256=fingerprint(policy),context_sha256=fingerprint(ctx),forecast_sha256='empty_socket_switch_test',
                      recommended=dict(start=now.isoformat(),end=(now+timedelta(seconds=900)).isoformat()))
            session=new_session(plan,self.entity,mode='live',now=now.isoformat())
            session.update(request_id=key,arm_input_sha256=input_sha,empty_socket_only=True,original_channel=copy.deepcopy(channel),actor=actor,
                           confirmation_basis='post_command_state_observation',physical_execution_verified=False)
            # Explicit arm is the sole action that releases the existing manual
            # OFF. The regular worker can never clear a user's manual override.
            conn.execute("update hc.play_light_channel set manual_value=null,manual_until=null where slot='second'")
            channel['manual_value']=None;channel['manual_until']=None
            session['owned_channel_sha256']=fingerprint(channel)
            self._persist(conn,session,actor)
        return session

    def tick(self):
        power=self.get_power()
        with power._scheduler_lock:
            now=self.clock()
            with self.db.conn(dict_row) as conn:
                conn.execute("set local lock_timeout='1500ms'");conn.execute("set local statement_timeout='5s'")
                conn.execute('select pg_advisory_xact_lock(764028)')
                row=conn.execute('select document from hc.energy_workbench_pilot where entity_id=%s for update',(self.entity,)).fetchone()
                if not row or row['document']['state'] in TERMINAL:return
                session=row['document']
                try:channel=self._channel(conn,True)
                except ValueError:
                    self._persist(conn,dict(session,state='manual_takeover',reason='binding_or_schedule_changed'),session['actor'])
                    return
                if fingerprint(channel)!=session['owned_channel_sha256']:
                    result=dict(session,state='manual_takeover',reason='channel_modified_no_automatic_off')
                else:
                    try:ctx=self._context(channel,require_fresh=session['state']!='running')
                    except ValueError:
                        result=dict(session,state='unknown',reason='domain_or_state_unavailable_no_command')
                    else:
                        result=advance(session,ctx,now=now.isoformat(),approved=True,
                            profile_sha256=fingerprint(ctx['profile']['existing_policy']),domain_ok=True,
                            forecast_valid=True,command_observation=dict(dispatched=session.get('publish_returned_success') is True))
                command=result.get('command_intent')
                # Persist only state transitions, not every worker heartbeat.
                if result['state']==session['state'] and not command:return
                if command:
                    result['dispatch_recorded']=True
                    result['publish_returned_success']=False
                self._persist(conn,result,session['actor'])
                if result['state']=='completed':
                    original=session['original_channel']
                    conn.execute("update hc.play_light_channel set manual_value=%s,manual_until=%s::timestamptz where slot='second'",
                                 (original['manual_value'],original['manual_until']))
            if command:
                # Intent is already committed. Hold both ownership locks while
                # rechecking immediately before the single dispatch attempt.
                with self.db.conn(dict_row) as conn:
                    conn.execute('select pg_advisory_xact_lock(764028)')
                    current=self._channel(conn,True)
                    if fingerprint(current)!=result['owned_channel_sha256']:return
                    self._context(current)
                    device=power.command_entity(self.entity)
                    if not device:raise ValueError('pilot_command_entity_missing')
                    ok,message,topic,payload=power.publish_switch(device,command['value'],'homecontrol-energy-empty-pilot')
                    if not ok:raise ValueError('pilot_dispatch_outcome_unknown_no_retry')
                    self._persist(conn,dict(result,publish_returned_success=True),session['actor'])

