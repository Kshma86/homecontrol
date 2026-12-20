begin;
set local lock_timeout='3s';
create table if not exists hc.play_light_channel (
  slot text primary key check(slot in ('outdoor','second')),
  entity_id bigint unique references hc.entity(id),
  enabled boolean not null default false,
  window_start time not null default '17:00',
  window_end time not null default '23:00',
  updated_at timestamptz not null default now(),
  check(window_start <> window_end),
  check(not enabled or entity_id is not null)
);
insert into hc.play_light_channel(slot,entity_id,enabled,window_start,window_end)
select 'outdoor', e.id,
       coalesce(p.scheduler_mode='window' and p.scheduler_enabled,false),
       case when p.scheduler_mode='window' then p.scheduler_window_start else '17:00'::time end,
       case when p.scheduler_mode='window' then p.scheduler_window_end else '23:00'::time end
from hc.entity e join hc.device d on d.id=e.device_id
left join hc.power_wall_policy p on p.entity_id=e.id
where e.id=4 and e.is_active and d.is_active and d.ext_id='0xa4c1383c15ca3e28'
on conflict(slot) do nothing;
insert into hc.play_light_channel(slot) values('outdoor'),('second') on conflict(slot) do nothing;
grant select,insert,update on hc.play_light_channel to hc_app;
commit;
