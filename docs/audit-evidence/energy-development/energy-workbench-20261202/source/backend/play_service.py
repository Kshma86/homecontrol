"""Named Christmas schedules with atomic socket reassignment; no publishing on save."""
import re
from datetime import datetime
from zoneinfo import ZoneInfo
from psycopg.types.json import Jsonb
from play_schedule import validate_schedule, next_transition
from psycopg.rows import dict_row
from deployment_policy import entity_blocked

CHANNELS = {'outdoor': 'Kinti füzér', 'second': 'Második füzér'}
PROTECTED_BINDINGS = ('combustion_extractor', 'combustion_indicator', 'climate_extra_fan_socket',
                      'ai_node_power_plug', 'marten_power_socket')

class PlayService:
    def __init__(self, db, power_wall):
        self.db, self.power = db, power_wall

    def protected_ids(self):
        result=set()
        if self.power.process_binding_payload:
            for key in PROTECTED_BINDINGS:
                binding=self.power.process_binding_payload(key) or {}
                selected=binding.get('selected_entity') or {}
                identity=binding.get('selected_entity_id') or binding.get('stored_entity_id') or selected.get('entity_id')
                if identity: result.add(int(identity))
        return result

    def payload(self):
        channels=self.db.fetch_all("""
          select c.*,coalesce(c.enabled and p.scheduler_enabled and p.scheduler_mode='window',false) as effective_enabled
          from hc.play_light_channel c left join hc.power_wall_policy p on p.entity_id=c.entity_id
          order by case c.slot when 'outdoor' then 0 else 1 end""")
        devices=self.power.state_payload().get('devices',[])
        protected=self.protected_ids()
        owner={c['entity_id']:c['slot'] for c in channels if c['entity_id'] is not None}
        candidates=[]
        for d in devices:
            if d.get('platform') not in ('zigbee','tuya'):continue
            owned=d['entity_id'] in owner
            reason=None
            if d['entity_id'] in protected or entity_blocked(d):
                reason='Másik automatika használja'
            elif d.get('always_on') or d.get('auto_climate') or (d.get('scheduler_enabled') and not owned):
                reason='Másik automatika használja'
            candidates.append({**d,'assigned_slot':owner.get(d['entity_id']),'unavailable_reason':reason})
        for c in channels:
            c['name']=CHANNELS[c['slot']]
            effective=c.pop('effective_enabled')
            c['enabled']=effective if c['entity_id'] else False
            until=c.get('manual_until')
            c['manual_active']=type(c.get('manual_value')) is bool and (until is None or datetime.now(ZoneInfo('Europe/Budapest')) < until)
            c['window_start']=c['window_start'].strftime('%H:%M')
            c['window_end']=c['window_end'].strftime('%H:%M')
        return {'ok':True,'channels':channels,'devices':candidates}

    @staticmethod
    def validate(slot,data):
        if not isinstance(data,dict):raise ValueError('Érvénytelen beállítások.')
        if slot not in CHANNELS:raise ValueError('Ismeretlen fényfüzér.')
        if type(data.get('enabled')) is not bool:raise ValueError('Az engedélyezés értéke hibás.')
        identity=data.get('entity_id')
        if identity is not None and (type(identity) is not int or identity<=0):
            raise ValueError('Érvénytelen konnektor.')
        if data['enabled'] and identity is None:raise ValueError('Először válassz konnektort.')
        if 'weekly_schedule' in data:
            schedule=validate_schedule(data['weekly_schedule'])
            if data['enabled'] and not any(row['enabled'] for row in schedule):
                raise ValueError('Engedélyezz legalább egy napot.')
            return identity
        for key in ('window_start','window_end'):
            if not isinstance(data.get(key),str) or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',data[key]):
                raise ValueError('Az időpontot ÓÓ:PP formában add meg.')
        if data['window_start']==data['window_end']:
            raise ValueError('A be- és kikapcsolási idő legyen különböző.')
        days=data.get('weekdays',list(range(7)))
        if (not isinstance(days,list) or not days or
            any(type(day) is not int or day not in range(7) for day in days) or
            len(set(days))!=len(days)):
            raise ValueError('Válassz legalább egy napot; minden nap csak egyszer szerepelhet.')
        return identity

    def save(self,slot,data):
        identity=self.validate(slot,data)
        schedule=validate_schedule(data['weekly_schedule']) if 'weekly_schedule' in data else [
            {'day':day,'enabled':day in data.get('weekdays',list(range(7))),
             'start':data['window_start'],'end':data['window_end']} for day in range(7)]
        weekdays=[row['day'] for row in schedule if row['enabled']] or list(range(7))
        # Retain the legacy columns for older clients; weekly_schedule is authoritative.
        data={**data,'window_start':schedule[0]['start'],'window_end':schedule[0]['end']}
        protected=self.protected_ids()
        # Shared with the existing scheduler: it cannot act on the old binding
        # between reading a row and committing the socket change.
        with self.power._scheduler_lock, self.db.conn(dict_row) as conn:
            conn.execute('select pg_advisory_xact_lock(764028)')
            channels=conn.execute('select * from hc.play_light_channel order by slot for update').fetchall()
            current=next((c for c in channels if c['slot']==slot),None)
            if not current:raise ValueError('A fényfüzér nincs beállítva.')
            old_id=current['entity_id']
            if identity is not None:
                if any(c['slot']!=slot and c['entity_id']==identity for c in channels):
                    raise ValueError('Ezt a konnektort már a másik fényfüzér használja.')
                device=conn.execute("""select e.id as entity_id,e.name as entity_name,e.topic_base,d.platform,d.ext_id
                  from hc.entity e join hc.device d on d.id=e.device_id
                  where e.id=%s and e.is_active and d.is_active and d.platform in ('zigbee','tuya')
                    and exists(select 1 from hc.entity_metric m where m.entity_id=e.id and m.metric_key in ('switch_state','state'))""",(identity,)).fetchone()
                if not device or entity_blocked(device):raise ValueError('Ez nem vezérelhető konnektor.')
                policy=conn.execute('select * from hc.power_wall_policy where entity_id=%s for update',(identity,)).fetchone() or {}
                if identity in protected or policy.get('always_on') or policy.get('auto_climate') or (policy.get('scheduler_enabled') and (identity!=old_id or policy.get('scheduler_mode')!='window')):
                    raise ValueError('Ezt a konnektort másik automatika használja.')
            if old_id and old_id!=identity:
                conn.execute("""update hc.power_wall_policy set scheduler_enabled=false,updated_at=now()
                   where entity_id=%s and scheduler_mode='window'""",(old_id,))
            if identity is not None:
                conn.execute("""insert into hc.power_wall_policy(entity_id,scheduler_enabled,scheduler_mode,scheduler_window_start,scheduler_window_end)
                  values(%s,%s,'window',%s,%s) on conflict(entity_id) do update set
                  scheduler_enabled=excluded.scheduler_enabled,scheduler_mode='window',
                  scheduler_window_start=excluded.scheduler_window_start,scheduler_window_end=excluded.scheduler_window_end,
                  updated_at=now()""",(identity,data['enabled'],data['window_start'],data['window_end']))
            for entity_id in set(filter(None,[old_id,identity])):
                conn.execute("""update hc.power_wall_schedule_session set status='cancelled',error='Christmas schedule updated',updated_at=now()
                   where entity_id=%s and status in ('planned','running')""",(entity_id,))
            conn.execute("""update hc.play_light_channel set entity_id=%s,enabled=%s,window_start=%s,window_end=%s,weekdays=%s,weekly_schedule=%s,manual_value=null,manual_until=null,updated_at=now()
                 where slot=%s""",(identity,data['enabled'],data['window_start'],data['window_end'],weekdays,Jsonb(schedule),slot))
        self.power.api_cache_delete_prefix('power_wall_state')
        return self.payload()

    def manual(self,slot,data,*,toggle=False):
        if slot not in CHANNELS or not isinstance(data,dict) or type(data.get('value')) is not bool:
            raise ValueError('Érvénytelen kézi kapcsolás.')
        protected=self.protected_ids()
        with self.power._scheduler_lock, self.db.conn(dict_row) as conn:
            conn.execute('select pg_advisory_xact_lock(764028)')
            channel=conn.execute('select * from hc.play_light_channel where slot=%s for update',(slot,)).fetchone()
            if not channel or not channel['entity_id']:
                raise ValueError('Először válassz és ments el egy konnektort.')
            identity=channel['entity_id']
            policy=conn.execute('select * from hc.power_wall_policy where entity_id=%s for update',(identity,)).fetchone() or {}
            device=self.power.command_entity(identity)
            if (not device or entity_blocked(device) or identity in protected or policy.get('always_on') or
                policy.get('auto_climate') or (policy.get('scheduler_enabled') and policy.get('scheduler_mode')!='window')):
                raise ValueError('Ez a konnektor most nem kapcsolható innen.')
            presence=conn.execute('select status from hc.entity_presence where entity_id=%s',(identity,)).fetchone()
            if not presence or presence['status']!='online':
                raise ValueError('A konnektor nem elérhető; a kapcsolás nem történt meg.')
            if toggle:
                state=conn.execute("""select v_bool from hc.entity_state
                    where entity_id=%s and key='switch_state'
                      and ts >= now() - interval '120 seconds'""",(identity,)).fetchone()
                if not state or type(state.get('v_bool')) is not bool:
                    raise ValueError('Nincs friss kapcsolóállapot; az átváltás nem történt meg.')
                data={'value':not state['v_bool']}
            now=datetime.now(ZoneInfo('Europe/Budapest'))
            active=channel['enabled'] and policy.get('scheduler_enabled') and policy.get('scheduler_mode')=='window'
            until=next_transition(channel['weekly_schedule'],now) if active else None
            conn.execute('update hc.play_light_channel set manual_value=%s,manual_until=%s where slot=%s',
                         (data['value'],until,slot))
            ok,message,_,_=self.power.publish_switch(device,data['value'],'homecontrol-play-manual')
            if not ok:
                raise RuntimeError('A kapcsolási parancs küldése sikertelen. Próbáld újra.')
            conn.execute("""update hc.power_wall_policy set last_action_at=now(),last_action=%s,last_error=null
                            where entity_id=%s""",('manual_on' if data['value'] else 'manual_off',identity))
        self.power.api_cache_delete_prefix('power_wall_state')
        return self.payload()


    def button_action(self,action):
        if action not in ('single','double','hold'):
            raise ValueError('Ismeretlen gombnyomás.')
        slots=('outdoor','second') if action=='hold' else ('outdoor',) if action=='single' else ('second',)
        results=[]
        # Reassignment and scheduler reads cannot interleave between slot lookup
        # and the domain's locked command. Unassigned slots never target anything.
        with self.power._scheduler_lock:
            for slot in slots:
                channel=self.db.fetch_one('select entity_id from hc.play_light_channel where slot=%s',(slot,))
                if not channel or channel['entity_id'] is None:
                    results.append({'slot':slot,'status':'unassigned'})
                    continue
                try:
                    self.manual(slot,{'value':False},toggle=action!='hold')
                except ValueError as exc:
                    results.append({'slot':slot,'status':'rejected','error':str(exc)})
                except Exception:
                    results.append({'slot':slot,'status':'failed','error':'A kapcsolási parancs küldése sikertelen.'})
                else:
                    results.append({'slot':slot,'status':'sent'})
        return {'ok':all(r['status'] in ('sent','unassigned') for r in results),'action':action,'channels':results}
