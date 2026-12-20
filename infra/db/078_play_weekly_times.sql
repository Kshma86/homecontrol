begin;
set local lock_timeout='3s';
alter table hc.play_light_channel
  add column if not exists weekly_schedule jsonb,
  add column if not exists manual_value boolean,
  add column if not exists manual_until timestamptz;
update hc.play_light_channel c set weekly_schedule=(
  select jsonb_agg(jsonb_build_object('day',day,'enabled',day=any(c.weekdays),
    'start',to_char(c.window_start,'HH24:MI'),'end',to_char(c.window_end,'HH24:MI')) order by day)
  from generate_series(0,6) as day
) where weekly_schedule is null;
alter table hc.play_light_channel alter column weekly_schedule set not null;
commit;
