import copy
import unittest
from unittest.mock import patch
from irrigation_solar import read_solar, read_nano_pump
import test_irrigation_service as fixtures


def solar_live(now=1000):
    def item(data):
        return dict(json=data, timestamp=now-1, retain=False, connection_generation=3)
    common=dict(state_valid=True,gateway_boot_id='esp1',nano_boot_id=14,sample_request_session=1)
    return dict(mqtt_connected=True,connection_generation=3,topics={
        'esp_diag':item(dict(boot_id='esp1')),
        'esp_nano_status':item(dict(common,online=True,last_status_sec_ago=0,request_protocol=3,
                                  request_session_ready=True,request_session=1,pump=0,low=1,high=0,voltage_12v=12.5)),
        'pump_metrics':item(dict(common,last_tele_sec_ago=0,pump=0,current_a=1.23,voltage_12v=12.5)),
        'solar':item(dict(measurement_protocol=1,gateway_boot_id='esp1',valid=True,state='valid',sample_id=1,
                          sample_age_sec=1,stale_after_ms=35000,charge_current=0,pv_current=0,
                          pv_voltage=18,battery_voltage=13,controller_temp=25,auto_policy='pending'))})


class SolarTests(unittest.TestCase):
    def test_zero_current_is_valid_and_independent_of_nano(self):
        data=solar_live();data['topics']['esp_nano_status']['json']['online']=False
        result=read_solar(data,1000)
        self.assertTrue(result['valid']);self.assertEqual(result['charge_current'],0)
        self.assertFalse(read_nano_pump(data,1000)['known'])

    def test_invalid_receipt_epoch_metadata_or_source_never_displays_measurement(self):
        for change in ['retained','receipt','source','boot','connection','mqtt','invalid','missing','nan','bool','protocol','future']:
            data=solar_live();item=data['topics']['solar'];raw=item['json']
            if change=='retained':item['retain']=True
            if change=='receipt':item['timestamp']-=41
            if change=='source':raw['sample_age_sec']=36
            if change=='boot':raw['gateway_boot_id']='old'
            if change=='connection':item['connection_generation']=2
            if change=='mqtt':data['mqtt_connected']=False
            if change=='invalid':raw.update(valid=False,state='read_error')
            if change=='missing':del raw['controller_temp']
            if change=='nan':raw['pv_current']=float('nan')
            if change=='bool':raw['charge_current']=True
            if change=='protocol':raw['measurement_protocol']=True
            if change=='future':item['timestamp']=1001
            result=read_solar(data,1000)
            self.assertFalse(result['valid'],change);self.assertIsNone(result.get('battery_voltage'),change)

    def test_republication_never_rejuvenates_source_and_recovery_is_separate(self):
        data=solar_live();raw=data['topics']['solar']['json'];raw['sample_age_sec']=35
        self.assertFalse(read_solar(data,1000)['valid'])
        data['topics']['solar']['timestamp']=1000;raw['sample_age_sec']=36
        self.assertFalse(read_solar(data,1000)['valid'])
        raw.update(sample_id=2,sample_age_sec=1)
        self.assertTrue(read_solar(data,1000)['valid'])

    def test_solar_cannot_supply_nano_age_or_battery_or_pump_state(self):
        data=solar_live();data['topics']['esp_nano_status']['timestamp']-=41
        self.assertTrue(read_solar(data,1000)['valid'])
        pump=read_nano_pump(data,1000)
        self.assertFalse(pump['known']);self.assertIsNone(pump['voltage_12v']);self.assertIsNone(pump['pump_running'])
        data=solar_live();data['topics']['solar']['json'].update(valid=False,state='read_error')
        self.assertTrue(read_nano_pump(data,1000)['known']);self.assertFalse(read_solar(data,1000)['valid'])

    def test_current_and_pump_ages_belong_to_their_own_stream(self):
        data=solar_live();data['topics']['pump_metrics']['json']['last_tele_sec_ago']=20
        data['topics']['esp_nano_status']['json']['pump']=1
        result=read_nano_pump(data,1000)
        self.assertTrue(result['pump_running']);self.assertEqual(result['age_sec'],1)
        self.assertEqual(result['current_age_sec'],21);self.assertEqual(result['current_timestamp'],979)
        data['topics']['pump_metrics']['json']['sample_request_session']=99
        self.assertIsNone(read_nano_pump(data,1000)['current_a'])

    def test_data_stage_does_not_write_settings_publish_commands_or_run_legacy_batches(self):
        data=solar_live()
        service=fixtures.IrrigationServiceTest().service(mqtt_snapshot=lambda:data)
        service.solar_pump_completed_minutes_today=lambda:0
        service.fetch_solar_pump_config=lambda:{'enabled':True}
        service.active_solar_pump_run=lambda:None
        with patch('irrigation_solar.time.time',return_value=1000):
            decision=service.evaluate_solar_pump_scheduler()
        self.assertEqual(decision['state'],'measurement_only');self.assertFalse(decision['can_start'])
        self.assertFalse(decision['solar_rule_enabled']);self.assertEqual(decision['owner'],'esp')
        self.assertEqual(service.update_solar_pump_config({'enabled':True})[1],409)
        self.assertFalse(service.start_solar_pump_batch(decision)[0])
        self.assertFalse(service.stop_solar_pump_batch(1,'legacy')[0]);service.solar_pump_scheduler_tick()
        self.assertEqual(service.published,[])
