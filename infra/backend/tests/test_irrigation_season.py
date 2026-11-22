import copy
import time
import unittest
from unittest.mock import patch
from irrigation_season import read_nano_season
from season_profile_service import SeasonProfileService
import test_irrigation_service as fixtures


def live_season(profile='winter'):
    return {'mqtt_connected':True,'connection_generation':1,'topics':{
        'esp_diag':{'json':{'boot_id':'gateway'}},
        'esp_nano_status':{'timestamp':time.time(),'retain':False,'connection_generation':1,'json':{
            'gateway_boot_id':'gateway','nano_boot_id':5,'request_session':2,'sample_request_session':2,
            'request_protocol':3,'request_session_ready':True,'state_valid':True,'online':True,'serial_healthy':True,
            'season':{'known':True,'profile':profile,'stored_profile':profile,'persistence_verified':True,
                      'age_sec':0,'generation':4,'operation':{}}}}}}


class SeasonTests(unittest.TestCase):
    def test_fresh_persisted_state_is_independent_of_hc_desired_profile(self):
        observed=read_nano_season(live_season())
        self.assertTrue(observed['verified']);self.assertEqual(observed['profile'],'winter')

    def test_stale_retained_old_boot_and_disconnected_values_never_confirm(self):
        for change in ('stale','retained','generation','boot','session','offline','source_age'):
            data=live_season();item=data['topics']['esp_nano_status'];status=item['json']
            if change=='stale':item['timestamp']-=80
            if change=='retained':item['retain']=True
            if change=='generation':item['connection_generation']=2
            if change=='boot':status['gateway_boot_id']='old'
            if change=='session':status['sample_request_session']=1
            if change=='offline':data['mqtt_connected']=False
            if change=='source_age':status['season']['age_sec']=80
            self.assertFalse(read_nano_season(data)['verified'],change)

    def test_runtime_winter_is_not_claimed_as_persisted_after_failed_save(self):
        data=live_season();data['topics']['esp_nano_status']['json']['season']['stored_profile']='summer'
        result=read_nano_season(data);self.assertTrue(result['known']);self.assertFalse(result['verified'])

    def test_request_requires_its_exact_confirmed_saved_state(self):
        data=live_season('summer')
        def publish(topic,payload):
            data['topics']['esp_nano_status']['json']['season']['operation']={
                'client_request_id':payload['request_id'],'phase':'confirmed','target':'SUMMER'}
            return True,'sent'
        service=fixtures.IrrigationServiceTest().service(mqtt_snapshot=lambda:data,publish_mqtt=publish)
        result=service.request_season('summer')
        self.assertTrue(result['ok']);self.assertEqual(result['stage'],'confirmed')

    def test_explicit_rejection_does_not_report_saved(self):
        data=live_season()
        def publish(topic,payload):
            data['topics']['cmd_ack']={'json':{'client_request_id':payload['request_id'],
                'stage':'rejected','message':'Nano season firmware required'}}
            return True,'sent'
        service=fixtures.IrrigationServiceTest().service(mqtt_snapshot=lambda:data,publish_mqtt=publish)
        result=service.request_season('summer');self.assertFalse(result['ok'])
        self.assertEqual(result['stage'],'rejected')

    def test_winter_disables_hc_before_device_and_failed_summer_never_enables_hc(self):
        for profile,accepted in [('winter',True),('winter',False),('summer',True),('summer',False)]:
            events=[]
            def execute(sql,args):events.append('db');return {'profile':args[0]}
            def device(target):events.append('device');return {'ok':accepted}
            service=SeasonProfileService(lambda *a:[],lambda *a:None,execute,lambda *a:None,
                                        lambda *a:None,apply_irrigation_profile=device)
            service._schema_ready=True
            result=service.activate('irrigation',profile)
            self.assertEqual(events,['db','device'] if profile=='winter' else (['device','db'] if accepted else ['device']))
            self.assertEqual(result['ok'],accepted)

    def test_winter_scheduler_and_solar_cannot_be_enabled_by_old_profile_settings(self):
        service=SeasonProfileService(lambda *a:[],lambda *a:{'profile':'winter',
            'settings':{'manual_watering':True,'scheduled_watering':True,'solar_pump_automation':True}},
            lambda *a:None,lambda *a:None,lambda *a:None)
        service._schema_ready=True
        self.assertTrue(service.capability_allowed('irrigation','manual_watering'))
        self.assertFalse(service.capability_allowed('irrigation','scheduled_watering'))
        self.assertFalse(service.capability_allowed('irrigation','solar_pump_automation'))

    def test_unknown_nano_season_blocks_scheduled_open_before_any_command(self):
        service=fixtures.IrrigationServiceTest().service()
        ok,_,details=service.publish_open_with_confirmation({'source':'scheduler','value':'open'})
        self.assertFalse(ok);self.assertEqual(details['blocked_by'],'nano_season');self.assertFalse(service.published)
