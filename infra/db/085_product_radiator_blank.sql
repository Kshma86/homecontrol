-- Final 063–064 radiator tables without the original kitchen device and contact seeds.
-- Registration remains an explicit, reviewed installation step; no monitor is enabled here.
create table hc.radiator_monitor (
  id integer primary key check(id=1),
  thermostat_entity_id bigint not null references hc.entity(id),
  window_entity_id bigint not null references hc.entity(id),
  target_temperature double precision not null default 20 check(target_temperature=20),
  monitor_only boolean not null default true check(monitor_only),
  created_at timestamptz not null default now()
);
create table hc.radiator_monitor_event (
  id bigserial primary key,
  monitor_id integer not null references hc.radiator_monitor(id),
  ts timestamptz not null default now(),
  state text not null check(state in ('normal','window_blocked','unknown')),
  payload jsonb not null check(payload ? 'command_sent' and payload->'command_sent'='false'::jsonb)
);
create index ix_radiator_monitor_event_ts on hc.radiator_monitor_event(monitor_id,id desc);
create table hc.radiator_manual_command (
  id uuid primary key,
  monitor_id integer not null references hc.radiator_monitor(id) check(monitor_id=1),
  entity_id bigint not null references hc.entity(id),
  topic text not null check(length(topic) between 1 and 160),
  payload jsonb not null check(jsonb_typeof(payload)='object'),
  status text not null default 'pending' check(status in ('pending','published','unconfirmed','observed','superseded')),
  created_at timestamptz not null default clock_timestamp(),
  published_at timestamptz,
  publish_ok boolean,
  observed_at timestamptz
);
create index ix_radiator_manual_created on hc.radiator_manual_command(created_at desc,id desc);
revoke all on hc.radiator_monitor,hc.radiator_monitor_event,hc.radiator_manual_command from public,hc_app,hc_lab;
revoke all on sequence hc.radiator_monitor_event_id_seq from public,hc_app,hc_lab;
grant select on hc.radiator_monitor,hc.radiator_monitor_event to hc_app,hc_lab;
grant insert on hc.radiator_monitor_event to hc_app;
grant usage on sequence hc.radiator_monitor_event_id_seq to hc_app;
grant select,insert,update on hc.radiator_manual_command to hc_app;
grant select on hc.radiator_manual_command to hc_lab;
