import copy
import unittest
from unittest.mock import patch
from irrigation_solar_policy import validate_settings,settings_crc,read_solar_policy
from test_irrigation_solar import solar_live
import test_irrigation_service as fixtures

DEFAULTS=dict(enabled=False,cycle_enabled=True,max_charge_current_ma=1000,min_pv_voltage_mv=15000,start_battery_voltage_mv=12200,stop_battery_voltage_mv=11800,max_solar_age_s=180,run_limit_s=1800,cooldown_s=600,start_confirm_s=20)
def policy_live():
    data=solar_live()
    raw=data['topics']['solar']['json']
    raw.update(automatic_pump_permit=True,permission_reason='disabled',policy=dict(policy_protocol=1,settings=DEFAULTS.copy(),settings_crc=settings_crc(DEFAULTS),settings_persisted=True,permission=True,nano_state_known=True,reason='disabled',last_request_id='abc',run_elapsed_s=0,cooldown_remaining_s=0,qualify_remaining_s=0,decision_age_ms=0,effective_max_solar_age_ms=35000))
    return data
class SolarPolicyTests(unittest.TestCase):
    def test_zero_and_strict_types_and_range_contract(self):
        for key,value in [('enabled',1),('cycle_enabled','false'),('max_charge_current_ma',True),('run_limit_s',0),('start_confirm_s',301),('stop_battery_voltage_mv',12200),('max_solar_age_s',float('nan'))]:
            with self.assertRaises(ValueError):validate_settings(dict(DEFAULTS,**{key:value}))
        self.assertEqual(validate_settings(dict(DEFAULTS,max_charge_current_ma=0,start_confirm_s=0))['max_charge_current_ma'],0)
    def test_fresh_contract_does_not_require_available_solar_measurement(self):
        data=policy_live();data['topics']['solar']['json'].update(valid=False,state='read_error')
        self.assertTrue(read_solar_policy(data,1000)['known'])
    def test_reject_stale_retained_old_boot_bad_crc_wrong_types_and_epoch(self):
        for change in ['old_boot','diag_old','retained','generation','disconnect','age','decision_age','crc','bool','protocol','divergent','reason','identifier','settings']:
            data=policy_live();item=data['topics']['solar'];raw=item['json'];p=raw['policy']
            if change=='old_boot':raw['gateway_boot_id']='old'
            if change=='diag_old':data['topics']['esp_diag']['timestamp']-=41
            if change=='retained':item['retain']=True
            if change=='generation':item['connection_generation']=1
            if change=='disconnect':data['mqtt_connected']=False
            if change=='age':item['timestamp']-=41
            if change=='decision_age':p['decision_age_ms']=40000
            if change=='crc':p['settings_crc']+=1
            if change=='bool':p['permission']=1
            if change=='protocol':p['policy_protocol']=True
            if change=='divergent':raw['automatic_pump_permit']=False
            if change=='reason':p['reason']='bad'
            if change=='identifier':p['last_request_id']='x'*40
            if change=='settings':p['settings']['enabled']=True
            self.assertFalse(read_solar_policy(data,1000)['known'],change)
    def test_put_only_publishes_settings_no_mode_or_pump_command_and_no_db_write(self):
        data=policy_live()
        def write(*a,**k):raise AssertionError('must not write DB')
        service=fixtures.IrrigationServiceTest().service(mqtt_snapshot=lambda:data,execute_one=write,execute_sql=write)
        with patch('irrigation_solar_policy.time.time',return_value=1000):
            result,status=service.update_solar_pump_config(dict(DEFAULTS,enabled=True))
        self.assertEqual(status,200);self.assertEqual(result['stage'],'sent')
        topic,payload=service.published[-1];self.assertEqual(topic,'cmd/config');self.assertEqual(payload['cmd'],'solar_policy_set')
        self.assertEqual(payload['request_id'],result['request_id']);self.assertEqual(payload['enabled'],True)
        with patch('irrigation_solar_policy.time.time',return_value=1000):
            self.assertEqual(service.update_solar_pump_config(dict(DEFAULTS,run_limit_s=0))[1],400)
        data['mqtt_connected']=False
        self.assertEqual(service.update_solar_pump_config(DEFAULTS)[1],409)
        self.assertEqual(len(service.published),1)
    def test_get_and_observation_never_run_legacy_batch_or_push_on_tick(self):
        data=policy_live();service=fixtures.IrrigationServiceTest().service(mqtt_snapshot=lambda:data)
        service.solar_pump_completed_minutes_today=lambda:0;service.fetch_solar_pump_config=lambda:{'enabled':True};service.active_solar_pump_run=lambda:None
        with patch('irrigation_solar_policy.time.time',return_value=1000):
            decision=service.evaluate_solar_pump_scheduler()
        self.assertFalse(decision['can_start']);self.assertFalse(decision['solar_rule_enabled']);self.assertTrue(decision['policy']['known'])
        service.solar_pump_scheduler_tick();self.assertEqual(service.published,[])
        result,status=service.command({'name':'solar_policy_get'})
        self.assertEqual(status,200);self.assertEqual(service.published[-1][1],dict(cmd='solar_policy_get',request_id=result['request_id']))
