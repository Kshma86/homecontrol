-- Final 076–078 Play schema. Both optional channels start unbound and disabled.
create table hc.play_light_channel (
  slot text primary key check(slot in ('outdoor','second')),
  entity_id bigint unique references hc.entity(id),
  enabled boolean not null default false,
  window_start time not null default '17:00',
  window_end time not null default '23:00',
  updated_at timestamptz not null default now(),
  weekdays integer[] not null default array[0,1,2,3,4,5,6]
    check (cardinality(weekdays) between 1 and 7
      and array_ndims(weekdays)=1
      and array_position(weekdays,null) is null
      and weekdays <@ array[0,1,2,3,4,5,6]),
  weekly_schedule jsonb not null,
  manual_value boolean,
  manual_until timestamptz,
  check(window_start <> window_end),
  check(not enabled or entity_id is not null)
);
insert into hc.play_light_channel(slot,weekly_schedule)
select slot,
  (select jsonb_agg(jsonb_build_object('day',day,'enabled',true,'start','17:00','end','23:00') order by day)
     from generate_series(0,6) as day)
from (values ('outdoor'),('second')) as slots(slot);
revoke all on hc.play_light_channel from public,hc_app,hc_lab;
grant select,insert,update on hc.play_light_channel to hc_app;
grant select on hc.play_light_channel to hc_lab;
