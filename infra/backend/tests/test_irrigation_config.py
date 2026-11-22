import unittest
from irrigation_config import NANO_PARAMETERS, validate_nano_value
import test_irrigation_service as fixtures


class NanoConfigTests(unittest.TestCase):
    def test_all_existing_parameter_limits(self):
        self.assertEqual(len(NANO_PARAMETERS),26)
        for key,(kind,minimum,maximum) in NANO_PARAMETERS.items():
            for value in (str(minimum),str(maximum)):
                self.assertEqual(validate_nano_value(key,value),value)
            for value in (minimum-1,maximum+1):
                with self.assertRaises(ValueError):validate_nano_value(key,value)

    def test_invalid_values_never_publish(self):
        for key,value in [('unknown','1'),('pump_min_off_ms','1000.1'),('pump_min_off_ms','-1000'),
                          ('supply_offset_v','nan'),('current_zero_v','inf'),('current_zero_v',True),
                          ('current_zero_v',None),('current_zero_v','4,74'),('current_zero_v','1'*16)]:
            service=fixtures.IrrigationServiceTest().service()
            payload,status=service.nano_config({'key':key,'value':value})
            self.assertEqual(status,400,(key,value));self.assertFalse(service.published)

    def test_set_has_unique_correlation_and_reports_transport_only(self):
        service=fixtures.IrrigationServiceTest().service()
        first,status=service.nano_config({'key':'current_zero_v','value':' 4.74 '})
        second,_=service.nano_config({'key':'current_zero_v','value':'4.74'})
        self.assertEqual(status,200);self.assertEqual(first['stage'],'sent')
        self.assertNotEqual(first['request_id'],second['request_id'])
        self.assertEqual(service.published[0][1],{'cmd':'nano_set','key':'current_zero_v','value':'4.74','request_id':first['request_id']})
        self.assertNotIn('saved',first)

    def test_config_actions_get_correlated_without_claiming_acceptance_or_save(self):
        service=fixtures.IrrigationServiceTest().service();ids=[]
        for name in ('nano_get','nano_save','nano_load','nano_defaults'):
            result,status=service.command({'name':name});self.assertEqual(status,200)
            self.assertEqual(result['stage'],'sent');ids.append(result['request_id'])
            self.assertEqual(service.published[-1][1]['request_id'],result['request_id'])
            self.assertNotIn('accepted',result)
        self.assertEqual(len(set(ids)),4)

    def test_failed_publish_never_returns_a_saved_result(self):
        service=fixtures.IrrigationServiceTest().service(publish_mqtt=lambda *args:(False,'fixture transport failure'))
        result,status=service.command({'name':'nano_save'})
        self.assertEqual(status,502);self.assertEqual(result['stage'],'publish_failed')
