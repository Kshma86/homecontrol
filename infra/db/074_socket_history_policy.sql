begin;

-- The active Power Wall sockets, excluding contacts, lights and energy meters.
create temporary table socket_history_targets on commit drop as
select e.id as entity_id
from hc.entity e join hc.device d on d.id = e.device_id
where e.is_active and d.is_active and d.platform in ('zigbee', 'tuya')
  and exists (select 1 from hc.entity_metric em where em.entity_id = e.id
              and em.metric_key = 'switch_state' and em.is_enabled)
  and exists (select 1 from hc.entity_metric em where em.entity_id = e.id
              and em.metric_key in ('power', 'power_w') and em.is_enabled)
  and not exists (select 1 from hc.entity_metric em where em.entity_id = e.id
                  and em.metric_key in ('contact', 'occupancy', 'motion', 'presence', 'brightness', 'color', 'color_temp'));

-- Keep the latest readings and existing change/refresh thresholds, without
-- appending current/voltage samples to the historical measurement table.
update hc.entity_metric em
set store_mode = 'state'
from socket_history_targets t
where em.entity_id = t.entity_id and em.is_enabled
  and em.metric_key in ('current', 'current_a', 'mains_voltage_v', 'voltage_v');

-- The first observed relay state and every real transition are historical
-- events. Unchanged keepalives only refresh entity_state, not history.
update hc.entity_metric em
set deadband_num = null, max_interval_sec = null
from socket_history_targets t
where em.entity_id = t.entity_id and em.is_enabled and em.metric_key = 'switch_state';

commit;
