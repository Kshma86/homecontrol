import copy
import unittest
from irrigation_rain_contract import validate_rain_payload
from irrigation_rain import read_rain, rain_history
import test_irrigation_service as fixtures


def sample(enabled=True):
    return dict(measurement_protocol=1,gateway_boot_id='12345678',segment_id='1234567812345678',sample_id=1,uptime_ms=1000,sample_age_ms=0,stale_after_ms=40000,gpio=25,
        raw_count=7,accepted_count=4,filtered_count=3,calibration_nm_per_tip=356500,debounce_ms=300,enabled=enabled,overflow=False,valid=enabled,state='measuring' if enabled else 'disabled',
        amount_mm=1.426 if enabled else None,settings_persisted=True,counter_scope='segment_ram',restart_gap_possible=True)


def live(raw=None):
    return dict(mqtt_connected=True,connection_generation=1,topics={'esp_diag':{'json':{'boot_id':'12345678'}},'rain':{'json':sample() if raw is None else raw,'timestamp':1000,'retain':False,'connection_generation':1}})


class RainTests(unittest.TestCase):
    def test_disabled_is_known_but_not_zero_rain(self):
        value=read_rain(live(sample(False)),1000)
        self.assertTrue(value['known']);self.assertFalse(value['valid']);self.assertIsNone(value['amount_mm'])

    def test_exact_zero_is_valid_only_with_enabled_fresh_measurement(self):
        p=sample();p.update(raw_count=0,accepted_count=0,filtered_count=0,amount_mm=0)
        value=read_rain(live(p),1000);self.assertTrue(value['valid']);self.assertEqual(value['amount_mm'],0)

    def test_invalid_fields_conversion_and_types_reject_whole_sample(self):
        for key,value in [('measurement_protocol',True),('sample_id',0),('gateway_boot_id','old'),('segment_id','bad'),('gpio',27),('raw_count',3),('filtered_count',2),
                ('accepted_count',True),('calibration_nm_per_tip',0),('debounce_ms',49),('enabled',1),('amount_mm',float('nan')),('amount_mm',1.5),('counter_scope','unknown')]:
            p=sample();p[key]=value
            with self.assertRaises(ValueError,msg=key):validate_rain_payload(p)

    def test_stale_retained_prior_connection_or_boot_never_becomes_live(self):
        for mutation in [lambda x:x.update(mqtt_connected=False),lambda x:x.update(connection_generation=2),lambda x:x['topics']['rain'].update(retain=True),
                lambda x:x['topics']['rain'].update(timestamp=900),lambda x:x['topics']['rain'].update(timestamp=1001),lambda x:x['topics']['esp_diag']['json'].update(boot_id='00000000')]:
            data=live();mutation(data);value=read_rain(data,1000);self.assertFalse(value['known']);self.assertIsNone(value['amount_mm'])

    def test_commands_are_correlated_transport_only_and_bad_settings_do_not_publish(self):
        service=fixtures.IrrigationServiceTest().service()
        for name in ['rain_get','rain_new_segment','rain_config']:
            data=dict(name=name,enabled=False,debounce_ms=300,calibration_nm_per_tip=356500)
            result,status=service.command(data);self.assertEqual(status,200);self.assertEqual(result['stage'],'sent');self.assertNotIn('saved',result)
            self.assertEqual(service.published[-1][1]['request_id'],result['request_id'])
        self.assertEqual([p[0] for p in service.published],['cmd/system','cmd/system','cmd/config'])
        for field,value in [('enabled',1),('debounce_ms',49),('debounce_ms',300.1),('calibration_nm_per_tip',2000001)]:
            service=fixtures.IrrigationServiceTest().service();data=dict(name='rain_config',enabled=False,debounce_ms=300,calibration_nm_per_tip=356500);data[field]=value
            self.assertEqual(service.command(data)[1],400);self.assertFalse(service.published)

    def test_history_is_observed_segment_total_not_a_complete_daily_total(self):
        rows=[dict(enabled=True,observed_mm=1.426,total_observed_mm=1.426,measured_segment_count=1),dict(enabled=False,observed_mm=0)]
        value=rain_history(lambda sql:rows);self.assertEqual(value['total_observed_mm'],1.426);self.assertFalse(value['complete_lifetime_total']);self.assertTrue(value['restart_gap_possible'])
