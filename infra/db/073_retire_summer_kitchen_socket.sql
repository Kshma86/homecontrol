-- Physically removed socket. Keep its identity and history for reference.
begin;

update hc.power_wall_policy p
set always_on = false, auto_climate = false, scheduler_enabled = false,
    auto_climate_on_at = null, updated_at = now()
from hc.entity e join hc.device d on d.id = e.device_id
where p.entity_id = e.id and d.platform = 'zigbee' and d.ext_id = '0xa4c1389dd07cff5f';

update hc.entity_metric em
set is_enabled = false
from hc.entity e join hc.device d on d.id = e.device_id
where em.entity_id = e.id and d.platform = 'zigbee' and d.ext_id = '0xa4c1389dd07cff5f';

update hc.entity e
set is_active = false
from hc.device d
where e.device_id = d.id and d.platform = 'zigbee' and d.ext_id = '0xa4c1389dd07cff5f';

update hc.device
set is_active = false, updated_at = now()
where platform = 'zigbee' and ext_id = '0xa4c1389dd07cff5f';

commit;
