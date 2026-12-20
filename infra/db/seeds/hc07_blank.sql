-- HC-07: explicit, journalled defaults for a new, empty household.
-- No devices, entities, metrics, topics, schedules, or integrations are created.
insert into hc.irrigation_pilot_config
  (id, mode, soil_moisture_enabled, soil_sensor_topic_base)
values (1, 'navigator', false, '');

insert into hc.irrigation_solar_pump_config (id, enabled)
values (1, false);

-- HC-07 readiness accepts only execute modes. With zero jobs and zero climate
-- rules, this mode has nothing to execute until the owner configures a schedule.
insert into hc.scheduler_config (id, mode, updated_by, notes)
values (1, 'v2_execute_all', 'blank-install', 'No schedules installed');

insert into hc.domain_season_profile (domain, profile, settings) values
  ('irrigation', 'summer', '{"control_enabled":false,"manual_watering":false,"scheduled_watering":false,"solar_pump_automation":false,"maintenance_controls":false,"measurements_logging":true}'::jsonb),
  ('irrigation', 'winter', '{"control_enabled":false,"manual_watering":false,"scheduled_watering":false,"solar_pump_automation":false,"maintenance_controls":false,"measurements_logging":true}'::jsonb),
  ('climate', 'summer', '{"control_enabled":false}'::jsonb),
  ('climate', 'winter', '{"control_enabled":false}'::jsonb);

insert into hc.domain_season_active (domain, profile) values
  ('irrigation', 'winter'), ('climate', 'winter');
