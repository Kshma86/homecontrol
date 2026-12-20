begin;

insert into hc.metric (key, value_type, unit, min_num, max_num, description, enforce_validation, is_active)
values ('probe_temperature', 'num', 'C', -40, 125, 'External temperature probe (Ice bath water)', true, true)
on conflict (key) do update set is_active = true;

with device_row as (
  insert into hc.device (platform, ext_id, name, location, model, manufacturer, is_active)
  values ('zigbee', '0xa4c138dc6d03898b', 'Ice bath', 'Ice bath', 'Excellux', 'NTCHT03', true)
  on conflict (platform, ext_id) do update set
    name = excluded.name, location = excluded.location, is_active = true, updated_at = now()
  returning id
), entity_row as (
  insert into hc.entity (device_id, name, topic_base, is_active)
  select id, 'Ice bath', 'zigbee/0xa4c138dc6d03898b', true from device_row
  on conflict (device_id, name) do update set topic_base = excluded.topic_base, is_active = true
  returning id
), policy_row as (
  insert into hc.temperature_sensor_policy (entity_id, is_outdoor)
  select id, true from entity_row
  on conflict (entity_id) do update set is_outdoor = true, updated_at = now()
)
insert into hc.entity_metric (entity_id, metric_key, store_mode, deadband_num, min_interval_sec, max_interval_sec, is_enabled)
select e.id, v.key, v.mode, v.deadband, v.min_interval, v.max_interval, true
from entity_row e cross join (values
  ('temperature', 'both', 0.1::double precision, 30, 600),
  ('probe_temperature', 'both', 0.1::double precision, 30, 600),
  ('humidity', 'both', 1::double precision, 30, 600),
  ('battery', 'both', 1::double precision, 300, 21600),
  ('linkquality', 'state', 1::double precision, 60, 600)
) as v(key, mode, deadband, min_interval, max_interval)
on conflict (entity_id, metric_key) do update set
  store_mode = excluded.store_mode, deadband_num = excluded.deadband_num,
  min_interval_sec = excluded.min_interval_sec, max_interval_sec = excluded.max_interval_sec,
  is_enabled = true;

commit;
