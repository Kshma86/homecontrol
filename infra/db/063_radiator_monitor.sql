-- Explicit, additive monitor-only registration. No MQTT or device settings.
begin;
set local lock_timeout='5s';
set local statement_timeout='30s';
select pg_advisory_xact_lock(721950063);
create temporary table radiator_metric_seed(key text,value_type hc.value_type_t,unit text,store_mode text) on commit drop;
insert into radiator_metric_seed values
  ('battery','num','%','state'),
  ('child_lock','text',null,'state'),
  ('closing_steps','num',null,'state'),
  ('external_temperature_input','num','°C','state'),
  ('fault_status','text',null,'both'),
  ('frost_protection_temperature','num','°C','state'),
  ('heat_percentage_hour','num','%','state'),
  ('heating_valve_position','num','%','state'),
  ('idle_steps','num',null,'state'),
  ('idle_valve_position','num','%','state'),
  ('linkquality','num',null,'state'),
  ('local_temperature','num','°C','both'),
  ('local_temperature_calibration','num','°C','state'),
  ('low_battery_valve_state','text',null,'state'),
  ('motor_travel_calibration_status','text',null,'state'),
  ('occupied_heating_setpoint','num','°C','both'),
  ('open_window','text',null,'state'),
  ('open_window_detected','bool',null,'both'),
  ('running_state','text',null,'both'),
  ('schedule_active_group','text',null,'state'),
  ('schedule_group_to_edit','text',null,'state'),
  ('screen_direction','text',null,'state'),
  ('smart_temperature_control','text',null,'state'),
  ('system_mode','text',null,'both'),
  ('temperature_accuracy','num','°C','state'),
  ('temperature_sensor_select','text',null,'state'),
  ('temporary_mode_duration','num','min','state'),
  ('temporary_mode_mode','text',null,'state'),
  ('temporary_mode_target_temperature','num','°C','state'),
  ('update','json',null,'state'),
  ('valve_closing_limit_voltage','num','mV','state'),
  ('valve_motor_running_voltage','num','mV','state'),
  ('valve_opening_limit_voltage','num','mV','state'),
  ('valve_travel_calibration','text',null,'state'),
  ('remote_temperature_linkage','text',null,'state'),
  ('remote_setpoint_temperature','num','°C','state'),
  ('weekly_schedule_monday','text',null,'state'),
  ('weekly_schedule_tuesday','text',null,'state'),
  ('weekly_schedule_wednesday','text',null,'state'),
  ('weekly_schedule_thursday','text',null,'state'),
  ('weekly_schedule_friday','text',null,'state'),
  ('weekly_schedule_saturday','text',null,'state'),
  ('weekly_schedule_sunday','text',null,'state');
do $$ begin
  if exists(select 1 from radiator_metric_seed s join hc.metric m on m.key=s.key where m.value_type<>s.value_type) then
    raise exception 'Radiator metric type conflicts with an existing metric; review required';
  end if;
end $$;
insert into hc.metric(key,value_type,unit,description,enforce_validation,is_active)
select key,value_type,unit,'Radiator monitor telemetry',false,true from radiator_metric_seed
on conflict(key) do nothing;
insert into hc.device(platform,ext_id,name,location,model,manufacturer,is_active)
values('zigbee','0xa4c1385b77eef48c','Konyhai radiátortermosztát','Konyha','TRV-ZBT','SONOFF',true)
on conflict(platform,ext_id) do nothing;
insert into hc.entity(device_id,name,topic_base,is_active)
select d.id,'Konyhai radiátortermosztát','zigbee/0xa4c1385b77eef48c',true from hc.device d
where d.platform='zigbee' and d.ext_id='0xa4c1385b77eef48c'
and not exists(select 1 from hc.entity e where e.device_id=d.id);
do $$ begin
  if (select count(*) from hc.entity e join hc.device d on d.id=e.device_id
      where d.platform='zigbee' and d.ext_id='0xa4c1385b77eef48c' and d.is_active and e.is_active
      and e.topic_base='zigbee/0xa4c1385b77eef48c') <> 1 then
    raise exception 'Exactly one active radiator entity with the expected topic is required';
  end if;
end $$;
insert into hc.entity_metric(entity_id,metric_key,store_mode,deadband_num,min_interval_sec,max_interval_sec,is_enabled)
select e.id,s.key,s.store_mode,null,0,0,true from radiator_metric_seed s cross join hc.entity e
where e.topic_base='zigbee/0xa4c1385b77eef48c'
on conflict(entity_id,metric_key) do nothing;
create table if not exists hc.radiator_monitor (
  id integer primary key check(id=1),
  thermostat_entity_id bigint not null references hc.entity(id),
  window_entity_id bigint not null references hc.entity(id),
  target_temperature double precision not null default 20 check(target_temperature=20),
  monitor_only boolean not null default true check(monitor_only),
  created_at timestamptz not null default now()
);
create table if not exists hc.radiator_monitor_event (
  id bigserial primary key,
  monitor_id integer not null references hc.radiator_monitor(id),
  ts timestamptz not null default now(),
  state text not null check(state in ('normal','window_blocked','unknown')),
  payload jsonb not null check(payload ? 'command_sent' and payload->'command_sent'='false'::jsonb)
);
create index if not exists ix_radiator_monitor_event_ts on hc.radiator_monitor_event(monitor_id,id desc);
do $$ begin
  if (select count(*) from hc.entity e join hc.device d on d.id=e.device_id
      where d.ext_id='0xa4c138e8978f6832' and d.platform='zigbee' and d.is_active and e.is_active
      and exists(select 1 from hc.entity_metric em where em.entity_id=e.id and em.metric_key='contact' and em.is_enabled)) <> 1 then
    raise exception 'Exactly one active kitchen window contact is required';
  end if;
end $$;
insert into hc.radiator_monitor(id,thermostat_entity_id,window_entity_id)
select 1,e.id,w.id from hc.entity e cross join hc.entity w
join hc.device wd on wd.id=w.device_id
where e.topic_base='zigbee/0xa4c1385b77eef48c' and wd.ext_id='0xa4c138e8978f6832' and wd.platform='zigbee'
on conflict(id) do nothing;
revoke all on hc.radiator_monitor,hc.radiator_monitor_event from public;
revoke all on sequence hc.radiator_monitor_event_id_seq from public;
grant select on hc.radiator_monitor,hc.radiator_monitor_event to hc_app,hc_lab;
grant insert on hc.radiator_monitor_event to hc_app;
grant usage on sequence hc.radiator_monitor_event_id_seq to hc_app;
commit;
