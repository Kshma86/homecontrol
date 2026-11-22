import copy
import time
import unittest
from unittest.mock import patch
from irrigation_control import read_nano_control
from test_irrigation_season import live_season
import test_irrigation_service as fixtures


def live_mode(mode='auto',owner='esp'):
    data=live_season()
    data['topics']['esp_nano_status']['json']['control']={
        'supported':True,'known':True,'selected_mode':mode,'stored_mode':mode,
        'persistence_verified':True,'generation':4,'owner':owner,'age_sec':0,'operation':{}}
    return data


class ControlTests(unittest.TestCase):
    def test_auto_authority_and_manual_are_separate_from_season(self):
        for mode,owner in [('auto','esp'),('auto','fallback'),('auto','connecting'),('manual','manual')]:
            value=read_nano_control(live_mode(mode,owner))
            self.assertTrue(value['verified']);self.assertEqual(value['selected_mode'],mode)
            self.assertEqual(value['owner'],owner)

    def test_missing_retained_stale_wrong_epoch_or_contradictory_mode_never_confirms(self):
        for key in ['receipt','age','retained','connection','gateway','session','mqtt','storage','owner','generation']:
            data=live_mode();item=data['topics']['esp_nano_status'];s=item['json'];c=s['control']
            if key=='receipt':item['timestamp']-=41
            if key=='age':c['age_sec']=71
            if key=='retained':item['retain']=True
            if key=='connection':item['connection_generation']=2
            if key=='gateway':s['gateway_boot_id']='old'
            if key=='session':s['sample_request_session']=1
            if key=='mqtt':data['mqtt_connected']=False
            if key=='storage':c['stored_mode']='manual'
            if key=='owner':c['owner']='manual'
            if key=='generation':c['generation']=0
            self.assertFalse(read_nano_control(data)['verified'],key)

    def test_mode_command_succeeds_only_for_exact_saved_readback_even_in_winter(self):
        data=live_mode('manual','manual')
        def publish(topic,payload):
            self.assertEqual(topic,'cmd/mode')
            data['topics']['esp_nano_status']['json']['control']['operation']={
                'client_request_id':payload['request_id'],'target':'manual','phase':'confirmed'}
            return True,'sent'
        service=fixtures.IrrigationServiceTest().service(mqtt_snapshot=lambda:data,publish_mqtt=publish,
                                                       capability_allowed=lambda key:False)
        result,status=service.command({'name':'mode_manual'})
        self.assertTrue(result['ok']);self.assertEqual(status,200)

    def test_ack_only_and_other_operation_cannot_claim_saved_mode(self):
        for match in [False,True]:
            data=live_mode('manual','manual')
            def publish(topic,payload):
                data['topics']['esp_nano_status']['json']['control']['operation']={
                    'client_request_id':payload['request_id'] if match else 'other','target':'manual','phase':'accepted_waiting_state'}
                return True,'sent'
            service=fixtures.IrrigationServiceTest().service(mqtt_snapshot=lambda:data,publish_mqtt=publish)
            with patch('irrigation_service.time.monotonic',side_effect=[0,0,21]),patch('irrigation_service.time.sleep'):
                self.assertFalse(service.request_mode('manual')['ok'])

    def test_rejected_and_publish_failed_never_succeed(self):
        data=live_mode()
        def publish(topic,payload):
            data['topics']['cmd_ack']={'json':{'client_request_id':payload['request_id'],'stage':'rejected','message':'EEPROM_VERIFY_FAILED'}}
            return True,'sent'
        service=fixtures.IrrigationServiceTest().service(mqtt_snapshot=lambda:data,publish_mqtt=publish)
        self.assertEqual(service.request_mode('manual')['stage'],'rejected')
        service.publish_mqtt=lambda *args:(False,'offline')
        self.assertEqual(service.request_mode('auto')['stage'],'publish_failed')

    def test_pump_on_requires_fresh_saved_manual_and_off_remains_universal(self):
        for mode,owner,allowed in [('auto','esp',False),('manual','manual',True)]:
            service=fixtures.IrrigationServiceTest().service(mqtt_snapshot=lambda:live_mode(mode,owner))
            result,status=service.command({'name':'pump_on'})
            self.assertEqual(result['ok'],allowed)
            if not allowed:self.assertFalse(service.published)
        service=fixtures.IrrigationServiceTest().service()
        result,status=service.command({'name':'pump_off'})
        self.assertTrue(result['ok']);self.assertEqual(service.published[0][0],'cmd/pump')

    def test_legacy_solar_batch_cannot_publish_on_or_record_physical_success(self):
        service=fixtures.IrrigationServiceTest().service()
        self.assertFalse(service.start_solar_pump_batch({'next_batch_minutes':5})[0])
        self.assertFalse(service.published)
