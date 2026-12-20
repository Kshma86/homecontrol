begin;
set local lock_timeout='3s';
alter table hc.play_light_channel
  add column if not exists weekdays integer[] not null default array[0,1,2,3,4,5,6]
  check (cardinality(weekdays) between 1 and 7
    and array_ndims(weekdays)=1
    and array_position(weekdays,null) is null
    and weekdays <@ array[0,1,2,3,4,5,6]);
commit;
