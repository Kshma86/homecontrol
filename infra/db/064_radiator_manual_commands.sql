-- Explicit manual commands only. The automatic monitor remains non-actuating.
begin;
set local lock_timeout='5s';
set local statement_timeout='30s';
select pg_advisory_xact_lock(721950064);
create table if not exists hc.radiator_manual_command (
  id uuid primary key,
  monitor_id integer not null references hc.radiator_monitor(id) check(monitor_id=1),
  entity_id bigint not null references hc.entity(id),
  topic text not null check(topic='zigbee/0xa4c1385b77eef48c/set'),
  payload jsonb not null check(jsonb_typeof(payload)='object'),
  status text not null default 'pending' check(status in ('pending','published','unconfirmed','observed','superseded')),
  created_at timestamptz not null default clock_timestamp(),
  published_at timestamptz,
  publish_ok boolean,
  observed_at timestamptz
);
create index if not exists ix_radiator_manual_created on hc.radiator_manual_command(created_at desc,id desc);
revoke all on hc.radiator_manual_command from public,hc_app,hc_lab;
grant select,insert,update on hc.radiator_manual_command to hc_app;
grant select on hc.radiator_manual_command to hc_lab;
commit;
