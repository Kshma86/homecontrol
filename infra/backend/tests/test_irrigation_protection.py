import unittest
from test_irrigation_control import live_mode
from test_irrigation_season import live_season
from irrigation_protection import read_nano_protection
import test_irrigation_service as fixtures


def live_protection(hot=False):
    data = live_mode('manual', 'manual')
    data['topics']['esp_nano_status']['json']['protection'] = {
        'supported': True, 'known': True, 'pump_overheat': hot,
        'temperature_warning': 0, 'temperature_age_ms': 1500,
        'valve_fault_code': 205, 'valve_drive': 0, 'age_sec': 2}
    return data


class ProtectionTests(unittest.TestCase):
    def test_separate_faults_and_source_age(self):
        value = read_nano_protection(live_protection(True))
        self.assertTrue(value['known']); self.assertTrue(value['pump_overheat'])
        self.assertEqual(value['valve_fault_code'], 205)
        self.assertAlmostEqual(value['temperature_age_sec'], 3.5, delta=.1)

    def test_old_missing_malformed_and_other_epoch_guard_remain_unknown(self):
        mutations = [lambda x: x.update(mqtt_connected=False),
            lambda x: x['topics']['esp_nano_status'].update(retain=True),
            lambda x: x.update(connection_generation=999),
            lambda x: x['topics']['esp_nano_status']['json'].update(sample_request_session=999),
            lambda x: x['topics']['esp_nano_status']['json'].update(gateway_boot_id='old')]
        for field,value in [('age_sec',71),('age_sec',-1),('age_sec',True),('known',False),
                ('pump_overheat',0),('temperature_warning',True),('temperature_warning',3),
                ('valve_fault_code',77),('valve_fault_code',True),('valve_drive',4)]:
            mutations.append(lambda x,f=field,v=value:x['topics']['esp_nano_status']['json']['protection'].update({f:v}))
        for mutate in mutations:
            live = live_protection(); mutate(live)
            result = read_nano_protection(live)
            self.assertFalse(result['known']); self.assertIsNone(result['pump_overheat'])

    def test_proven_hot_blocks_manual_on_before_publish(self):
        service=fixtures.IrrigationServiceTest().service(mqtt_snapshot=lambda:live_protection(True))
        result,status=service.command({'name':'pump_on'})
        self.assertEqual(status,423); self.assertEqual(result['blocked_by'],'pump_overheat')
        self.assertFalse(service.published)

    def test_warning_only_and_independent_valve_fault_allow_manual_request(self):
        for warning in (0,1,2):
            live=live_protection(); live['topics']['esp_nano_status']['json']['protection']['temperature_warning']=warning
            service=fixtures.IrrigationServiceTest().service(mqtt_snapshot=lambda:live)
            result,status=service.command({'name':'pump_on'})
            self.assertEqual(status,200); self.assertTrue(result['ok'])

    def test_protection_settings_use_correlated_runtime_set_and_bad_values_do_not_publish(self):
        for key,value in [('pump_temp_limit_c','70'),('valve_current_limit_ma','800'),('pump_temp_protection','0')]:
            service=fixtures.IrrigationServiceTest().service()
            result,status=service.nano_config({'key':key,'value':value})
            self.assertEqual(status,200); self.assertEqual(service.published[-1][1]['request_id'],result['request_id'])
            self.assertNotIn('saved',result)
        for key,value in [('pump_temp_limit_c','111'),('valve_current_limit_ma','49'),('pump_temp_protection','2')]:
            service=fixtures.IrrigationServiceTest().service()
            self.assertEqual(service.nano_config({'key':key,'value':value})[1],400)
            self.assertFalse(service.published)
