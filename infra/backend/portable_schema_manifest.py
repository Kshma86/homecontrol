"""Reviewed additive blank-install SQL and exact HC relation/ACL boundary."""

SCRIPTS = (
    ('062', '062_hc33_ingest_sample_identity.sql', '5c3e54df6dd64f0c71352e60df8bf605fa9e2c240356b187b8c868deb980f56f'),
    ('067', '067_irrigation_rain.sql', '87dd9794879cdad50b80b4ac5e8dcc8f542a651b6420790f907f748c8a13a0d2'),
    ('068', '068_utility_p1_recording.sql', '852cc7b6050204f0685f0ab8d95b33e87bc888073bf98798645c778283ca6dad'),
    ('071', '071_utility_p1_reader_units.sql', 'b2f361a0a2f61c01704f8c34fda535dfbe85a85fce1c1716b08d8610eb5f0995'),
    ('075', '075_power_wall_window.sql', '0862fe74bae337fcb19d22cd95be311f31d6987ea5127869f1c69a534aec0214'),
    ('079', '079_energy_p1_provenance.sql', 'c52f598dd94e92c761d3496d9e3d1282e76f099627f22e88b8c54048ea9d2b5d'),
    ('080', '080_energy_site_ledger.sql', '80bfe7fac26146480ce4fc6ac6a9b679be98e163768fb2dc4c25171abffd569d'),
    ('081', '081_energy_site_hour_rollup.sql', '3291a6f76da206246f376fff1178f58fe8755a861ade0f91fd58bbf9762efcb2'),
    ('product-utility-v1', '082_product_utility_blank.sql', '1efa46baddaa091164adc7896b912301ee1698bb7d1d92157e9b0ff372514370'),
    ('product-p1-config-v1', '083_product_p1_config_blank.sql', '85b22855060da6d7c9d50be1d58be251885d587263a7480bb65a616d41025099'),
    ('product-play-v1', '084_product_play_blank.sql', 'a2c37ad23295dcba5ff945c89f9464f618a55abaa5e30563019535229fe4fc2f'),
    ('product-radiator-v1', '085_product_radiator_blank.sql', 'aa490e84bb0dd2e0193e81c5049349cf60058c8145a2b6f392acfe0d08bfeed5'),
    ('product-energy-v1', '086_product_energy_blank.sql', '2755e1aa63307c5181f0571620fce6ebc3169042019278dfb72f91b3a3e4d224'),
    ('product-p1-view-v1', '087_product_p1_view_final.sql', 'c33e82a20775b5eb3d67ee900c9d1487078e1ba848a451ccde20c41472576f0d'),
)

# Each value is (relkind, hc_app privileges). hc_lab has SELECT only for tables/views.
RELATIONS = {
    'irrigation_rain_segment': ('r', frozenset({'SELECT', 'INSERT', 'UPDATE'})),
    'utility_p1_schema_version': ('r', frozenset({'SELECT'})),
    'utility_p1_field': ('r', frozenset({'SELECT'})),
    'utility_p1_sample': ('r', frozenset({'SELECT', 'INSERT'})),
    'utility_p1_provenance': ('r', frozenset({'SELECT', 'INSERT'})),
    'utility_p1_sample_with_provenance': ('v', frozenset({'SELECT'})),
    'energy_site_revision': ('r', frozenset({'SELECT'})),
    'energy_site_sample': ('r', frozenset({'SELECT', 'INSERT'})),
    'energy_site_counter_rollup': ('r', frozenset({'SELECT', 'INSERT', 'UPDATE'})),
    'energy_site_hour_rollup': ('r', frozenset({'SELECT', 'INSERT', 'UPDATE'})),
    'utility_meter': ('r', frozenset({'SELECT', 'INSERT', 'UPDATE'})),
    'utility_meter_id_seq': ('S', frozenset({'USAGE'})),
    'utility_reading': ('r', frozenset({'SELECT', 'INSERT', 'UPDATE', 'DELETE'})),
    'utility_reading_id_seq': ('S', frozenset({'USAGE'})),
    'utility_schema_version': ('r', frozenset({'SELECT'})),
    'utility_p1_recording_policy': ('r', frozenset({'SELECT'})),
    'utility_p1_source': ('r', frozenset({'SELECT'})),
    'play_light_channel': ('r', frozenset({'SELECT', 'INSERT', 'UPDATE'})),
    'radiator_monitor': ('r', frozenset({'SELECT'})),
    'radiator_monitor_event': ('r', frozenset({'SELECT', 'INSERT'})),
    'radiator_monitor_event_id_seq': ('S', frozenset({'USAGE'})),
    'radiator_manual_command': ('r', frozenset({'SELECT', 'INSERT', 'UPDATE'})),
    'energy_tariff_snapshot': ('r', frozenset({'SELECT', 'INSERT'})),
    'energy_tariff_p1_day': ('r', frozenset({'SELECT', 'INSERT'})),
    'energy_tariff_cost_result': ('r', frozenset({'SELECT', 'INSERT'})),
    'energy_consumer_constraint_revision': ('r', frozenset({'SELECT', 'INSERT'})),
    'energy_joint_plan': ('r', frozenset({'SELECT', 'INSERT'})),
    'energy_workbench_event': ('r', frozenset({'SELECT', 'INSERT'})),
    'energy_workbench_pilot': ('r', frozenset({'SELECT', 'INSERT', 'UPDATE'})),
}

# P1 runtime may change only these columns after explicit source/policy onboarding.
COLUMN_UPDATES = {
    'utility_p1_recording_policy': frozenset({'thinning_enabled', 'revision', 'updated_at'}),
    'utility_p1_source': frozenset({'source_id', 'revision', 'updated_at'}),
}
