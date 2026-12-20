import copy, unittest
from datetime import time
from types import SimpleNamespace
from unittest.mock import Mock
from flask import Flask
from play_service import PlayService
from api_route_modules import register_energy_routes

class ChristmasPlayTest(unittest.TestCase):
    def test_validation_allows_unassigned_disabled_but_rejects_invalid_activation(self):
        valid={'entity_id':None,'enabled':False,'window_start':'18:00','window_end':'00:30'}
        self.assertIsNone(PlayService.validate('second',valid))
        for slot,data in [
            ('other',valid),('second',[]),('second',{**valid,'enabled':True}),
            ('second',{**valid,'entity_id':True}),('second',{**valid,'entity_id':'4'}),
            ('second',{**valid,'window_start':'25:00'}),('second',{**valid,'window_end':'18:00'})]:
            with self.subTest(data=data),self.assertRaises(ValueError):
                PlayService.validate(slot,data)

    def test_payload_keeps_channels_separate_and_marks_occupied_sockets(self):
        rows=[{'slot':'outdoor','entity_id':4,'enabled':True,'effective_enabled':True,
               'window_start':time(16),'window_end':time(20)},
              {'slot':'second','entity_id':None,'enabled':False,'effective_enabled':False,
               'window_start':time(17),'window_end':time(23)}]
        db=SimpleNamespace(fetch_all=lambda sql:copy.deepcopy(rows))
        power=SimpleNamespace(state_payload=lambda:{'devices':[
          {'entity_id':4,'platform':'zigbee','scheduler_enabled':True},
          {'entity_id':6,'platform':'zigbee','always_on':True},
          {'entity_id':7,'platform':'zigbee','auto_climate':True},
          {'entity_id':8,'platform':'zigbee'}]},
          process_binding_payload=lambda key:{'stored_entity_id':8} if key=='combustion_extractor' else {})
        result=PlayService(db,power).payload()
        self.assertEqual([c['name'] for c in result['channels']],['Kinti füzér','Második füzér'])
        self.assertTrue(result['channels'][0]['enabled'])
        self.assertIsNone(result['channels'][1]['entity_id'])
        self.assertEqual(result['channels'][0]['window_start'],'16:00')
        own=result['devices'][0]
        self.assertEqual(own['assigned_slot'],'outdoor');self.assertIsNone(own['unavailable_reason'])
        self.assertTrue(all(d['unavailable_reason'] for d in result['devices'][1:]))

    def test_routes_save_named_slot_and_report_validation_errors(self):
        service=Mock()
        service.payload.return_value={'ok':True,'channels':[],'devices':[]}
        def save(slot,data):
            PlayService.validate(slot,data)
            return {'ok':True,'channels':[],'devices':[]}
        service.save.side_effect=save
        app=Flask(__name__);invalidate=Mock()
        register_energy_routes(app,get_context_service=Mock(),get_power_wall_service=Mock(),
          get_play_service=lambda:service,invalidate_context_sections=invalidate,
          context_command_meta=Mock(),normalize_text=str,json_ready=lambda x:x)
        client=app.test_client()
        self.assertEqual(client.get('/api/play').status_code,200)
        body={'entity_id':None,'enabled':False,'window_start':'18:00','window_end':'00:30'}
        self.assertEqual(client.put('/api/play/second',json=body).status_code,200)
        service.save.assert_called_with('second',body);invalidate.assert_called_once_with('power_wall')
        self.assertEqual(client.put('/api/play/second',json={**body,'enabled':True}).status_code,400)
        self.assertEqual(client.put('/api/play/other',json=body).status_code,400)

    def test_weekday_validation_rejects_empty_invalid_and_duplicate_days(self):
        base={'entity_id':None,'enabled':False,'window_start':'18:00','window_end':'00:30'}
        for days in [None,[],[True],[False],[7],[-1],['1'],[0,0],[[0]],'123']:
            with self.subTest(days=days),self.assertRaises(ValueError):
                PlayService.validate('second',{**base,'weekdays':days})
        for days in [[0],[4,6],list(range(7))]:
            self.assertIsNone(PlayService.validate('second',{**base,'weekdays':days}))

    def test_weekly_body_and_manual_command_route(self):
        from play_schedule import validate_schedule
        schedule=[{'day':day,'enabled':True,'start':'17:00','end':'23:00'} for day in range(7)]
        body={'entity_id':4,'enabled':True,'weekly_schedule':schedule}
        self.assertEqual(PlayService.validate('outdoor',body),4)
        disabled=[{**row,'enabled':False} for row in schedule]
        with self.assertRaises(ValueError):PlayService.validate('outdoor',{**body,'weekly_schedule':disabled})
        self.assertEqual(PlayService.validate('outdoor',{**body,'enabled':False,'weekly_schedule':disabled}),4)
        service=Mock();service.manual.return_value={'ok':True,'channels':[]}
        app=Flask(__name__)
        register_energy_routes(app,get_context_service=Mock(),get_power_wall_service=Mock(),
          get_play_service=lambda:service,invalidate_context_sections=Mock(),
          context_command_meta=Mock(),normalize_text=str,json_ready=lambda x:x)
        client=app.test_client()
        self.assertEqual(client.post('/api/play/outdoor/command',json={'value':False}).status_code,200)
        service.manual.assert_called_once_with('outdoor',{'value':False})
        service.manual.side_effect=RuntimeError('Send failed')
        self.assertEqual(client.post('/api/play/outdoor/command',json={'value':True}).status_code,502)
        service.manual.side_effect=ValueError('Invalid')
        self.assertEqual(client.post('/api/play/other/command',json={'value':True}).status_code,400)
