from pathlib import Path
import json
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ada_p1_service import AdaP1Service, LIVE_KEYS

TOPIC = 'homecontrol/tele/p1/ada-1/dsmr/test'


class AdaP1HistoryTests(unittest.TestCase):
    def setUp(self):
        self.wall, self.mono = 1794840000, 100
        self.service = self.make_service()

    def make_service(self):
        service = AdaP1Service(topic=TOPIC, clock=lambda: self.wall, monotonic=lambda: self.mono)
        service._on_connect(Mock(), None, {}, 0)
        return service

    def receive(self, payload=None, *, retain=False, topic=TOPIC):
        payload = {'instantaneous_power_import': '1.234', 'current_phase_l1': '0.000'} if payload is None else payload
        self.service._on_message(None, None, SimpleNamespace(topic=topic, payload=json.dumps(payload).encode(), retain=retain))

    def history(self, **kwargs):
        return self.service.snapshot(**kwargs)['live_history']

    def test_every_live_message_is_collected_without_a_browser_or_http_poll(self):
        for _ in range(3):
            self.receive()
            self.wall += 5
            self.mono += 5
        history = self.history()
        self.assertTrue(history['reset'])
        self.assertEqual([p['sequence'] for p in history['samples']], [1, 2, 3])
        self.assertEqual([p['values']['instantaneous_power_import'] for p in history['samples']], ['1.234'] * 3)
        self.assertEqual(len({p['received_at'] for p in history['samples']}), 3)

    def test_delta_cursor_is_per_reader_and_repeated_reads_do_not_consume_points(self):
        self.receive()
        first = self.history()
        self.receive()
        self.receive()
        delta = self.history(after=1, epoch=first['epoch'])
        self.assertFalse(delta['reset'])
        self.assertEqual([p['sequence'] for p in delta['samples']], [2, 3])
        self.assertEqual(self.history(after=1, epoch=first['epoch']), delta)
        self.assertEqual(len(self.history()['samples']), 3)
        self.assertEqual(self.history(after=3, epoch=first['epoch'])['samples'], [])

    def test_epoch_change_and_ahead_cursor_force_a_complete_replacement(self):
        self.receive()
        self.assertTrue(self.history(after=1, epoch='0' * 32)['reset'])
        self.assertEqual(len(self.history(after=99, epoch=self.history()['epoch'])['samples']), 1)
        previous_epoch = self.history()['epoch']
        self.service = self.make_service()
        restarted = self.history(after=1, epoch=previous_epoch)
        self.assertNotEqual(restarted['epoch'], previous_epoch)
        self.assertTrue(restarted['reset'])
        self.assertEqual(restarted['samples'], [])

    def test_expiry_uses_monotonic_time_even_if_the_wall_clock_moves_back(self):
        self.receive()
        self.wall -= 10000
        self.mono += 901
        self.assertEqual(self.history()['samples'], [])
        self.assertEqual(len(self.service.live_samples), 0)

    def test_size_limit_and_cursor_that_missed_evicted_points_force_reset(self):
        with patch('ada_p1_service.LIVE_MAX_SAMPLES', 4):
            self.service = self.make_service()
            for _ in range(6):
                self.receive()
            history = self.history(after=1, epoch=self.service.observation_epoch)
            self.assertTrue(history['reset'])
            self.assertEqual([p['sequence'] for p in history['samples']], [3, 4, 5, 6])
            self.assertEqual(len(self.service.live_samples), 4)
            self.assertFalse(self.history(after=2, epoch=history['epoch'])['reset'])

    def test_retained_messages_are_never_live_history(self):
        self.receive(retain=True)
        self.assertEqual(self.history()['samples'], [])
        self.receive()
        self.service._on_disconnect(None, None, 1)
        self.service._on_connect(Mock(), None, {}, 0)
        self.receive(retain=True)
        self.assertEqual(len(self.history()['samples']), 1)
        self.receive()
        self.assertEqual([p['sequence'] for p in self.history()['samples']], [1, 2])

    def test_unknown_topics_status_objects_and_invalid_json_do_not_add_points(self):
        self.receive()
        self.receive(topic=TOPIC + '/other')
        self.receive({'os_version': 'ignored'})
        self.service._on_message(None, None, SimpleNamespace(topic=TOPIC, payload=b'{"bad":', retain=False))
        self.assertEqual(len(self.history()['samples']), 1)
        self.assertEqual(self.history()['after'], 1)

    def test_values_are_sanitized_and_cannot_mutate_shared_memory(self):
        self.receive({'current_phase_l1': '0.000', 'voltage_phase_l1': 'NaN',
                      'password': 'private', 'username': 'private', 'other': {'token': 'private'}})
        history = self.history()
        self.assertNotIn('private', str(history))
        self.assertEqual(set(history['samples'][0]['values']), LIVE_KEYS)
        self.assertEqual(history['samples'][0]['values']['current_phase_l1'], '0.000')
        self.assertIsNone(history['samples'][0]['values']['voltage_phase_l1'])
        history['samples'][0]['values']['current_phase_l1'] = 'changed'
        self.assertEqual(self.history()['samples'][0]['values']['current_phase_l1'], '0.000')

    def test_equal_receipt_times_still_have_distinct_sequence_numbers(self):
        self.receive()
        self.receive()
        points = self.history()['samples']
        self.assertEqual(points[0]['received_at'], points[1]['received_at'])
        self.assertNotEqual(points[0]['sequence'], points[1]['sequence'])

    def test_http_contract_validates_cursor_and_stays_read_only_and_uncached(self):
        from flask import Flask
        from ada_p1_service import register_ada_p1_routes
        app = Flask(__name__)
        register_ada_p1_routes(app, self.service)
        client = app.test_client()
        self.receive()
        full = client.get('/api/utility/p1').json['live_history']
        response = client.get(f"/api/utility/p1?after=1&epoch={full['epoch']}")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json['live_history']['reset'])
        self.assertEqual(response.json['live_history']['samples'], [])
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        for query in ('after=', 'after=-1', 'after=1.5', 'after=9007199254740992', 'after=abc', 'epoch=bad'):
            response = client.get('/api/utility/p1?' + query)
            self.assertEqual(response.status_code, 400, query)
            self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertEqual(client.post('/api/utility/p1').status_code, 405)
