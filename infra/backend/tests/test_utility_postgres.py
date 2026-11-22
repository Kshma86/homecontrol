"""Integration contract: run only against a disposable PostgreSQL database."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from zoneinfo import ZoneInfo
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

URL = os.environ.get('UTILITY_TEST_DATABASE_URL')


@unittest.skipUnless(URL, 'requires disposable UTILITY_TEST_DATABASE_URL')
class UtilityPostgresTest(unittest.TestCase):
    def setUp(self):
        from flask import Flask
        from psycopg.rows import dict_row
        from db_runtime import DatabaseRuntime
        from runtime_utils import json_ready
        from utility_routes import register_utility_routes
        from utility_service import UtilityService
        self.db = DatabaseRuntime(URL)
        self.service = UtilityService(lambda: self.db.conn(dict_row), today=lambda: date(2026, 11, 10))
        app = Flask(__name__)
        app.testing = True
        register_utility_routes(app, get_service=lambda: self.service, json_ready=json_ready)
        self.client = app.test_client()
        self.meter = dict(name='Lab register', kind='electricity', register='Vételezés', serial='',
                          billing_month=8, billing_day=1, reminder_enabled=True, reminder_day=1)
        result = self.client.post('/api/utility/meters', json=self.meter)
        self.assertEqual(result.status_code, 201, result.json)
        self.id = result.json['id']
        self.path = f'/api/utility/meters/{self.id}/readings'

    def post(self, day, value, **extra):
        return self.client.post(self.path, json=dict(read_on=day, value=value, **extra))

    def snapshot(self, **query):
        result = self.client.get('/api/utility', query_string=query)
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(result.headers['Cache-Control'], 'no-store')
        return next(m for m in result.json['meters'] if m['id'] == self.id)

    def test_crud_reload_and_actual_serialized_api(self):
        first = self.post('2026-01-01', '100,125')
        self.assertEqual(first.status_code, 201, first.json)
        second = self.post('2026-02-01', '131.125')
        self.assertEqual(second.status_code, 201, second.json)
        state = self.snapshot(period='month', anchor='2026-01-12')
        self.assertEqual(state['unit'], 'kWh')
        self.assertEqual(state['report']['value'], 31)
        self.assertEqual(state['readings'][0]['value'], '100.125')
        revised = self.client.put(f"{self.path}/{second.json['id']}", json=dict(read_on='2026-02-01', value='162.125', note='Javítva'))
        self.assertEqual(revised.status_code, 200, revised.json)
        self.assertEqual(self.snapshot(period='all')['report']['value'], 62)
        self.assertEqual(self.client.delete(f"{self.path}/{second.json['id']}").status_code, 200)
        self.assertIsNone(self.snapshot()['report']['value'])

    def test_backfill_conflicts_roll_back_and_keep_original_reading(self):
        first = self.post('2026-01-01', 100).json
        self.post('2026-03-01', 200)
        self.assertEqual(self.post('2026-02-01', 201).status_code, 400)
        self.assertEqual(self.post('2026-01-01', 101).status_code, 409)
        self.assertEqual(self.post('2026-02-01', 150).status_code, 201)
        self.assertEqual(self.client.put(f"{self.path}/{first['id']}", json=dict(read_on='2026-01-01', value=160)).status_code, 400)
        self.assertEqual(self.snapshot()['readings'][0]['value'], '100.000')

    def test_replacement_and_delete_do_not_corrupt_history(self):
        self.post('2026-01-01', 100)
        replacement = self.post('2026-02-01', 5, is_replacement=True, previous_final_value=150)
        self.assertEqual(replacement.status_code, 201, replacement.json)
        self.post('2026-03-01', 25)
        self.assertEqual(self.snapshot(period='all')['report']['value'], 70)
        deleted = self.client.delete(f"{self.path}/{replacement.json['id']}")
        self.assertEqual(deleted.status_code, 400, deleted.json)
        self.assertEqual(len(self.snapshot()['readings']), 3)

    def test_invalid_bodies_and_cross_meter_updates(self):
        for body in ([], {}, {'read_on': '2026-11-11', 'value': 1}, {'read_on': '2026-01-01', 'value': 'NaN'},
                     {'read_on': '2026-01-01', 'value': True}, {'read_on': '2026-01-01', 'value': 1, 'is_replacement': 'false'}):
            with self.subTest(body=body):
                self.assertEqual(self.client.post(self.path, json=body).status_code, 400)
        reading_id = self.post('2026-01-01', 100).json['id']
        other = self.service.save_meter(self.meter)['id']
        self.assertEqual(self.client.delete(f'/api/utility/meters/{other}/readings/{reading_id}').status_code, 404)
        self.assertEqual(self.client.put(f'/api/utility/meters/{other}/readings/{reading_id}', json=dict(read_on='2026-01-01', value=1)).status_code, 404)
        self.assertEqual(self.client.get('/api/utility?period=invalid').status_code, 400)
        self.assertEqual(self.client.get('/api/utility?anchor=bad').status_code, 400)

    def test_meter_unit_immutable_after_reading_and_settings_persist(self):
        self.post('2026-01-01', 100)
        self.assertEqual(self.client.put(f'/api/utility/meters/{self.id}', json={**self.meter, 'kind': 'gas'}).status_code, 400)
        changed = {**self.meter, 'name': 'H tarifa', 'register': 'H', 'billing_month': 9, 'reminder_day': 31, 'reminder_enabled': False}
        self.assertEqual(self.client.put(f'/api/utility/meters/{self.id}', json=changed).status_code, 200)
        state = self.snapshot(period='billing')
        self.assertEqual(state['name'], 'H tarifa')
        self.assertEqual(state['report']['start'], '2026-09-01')
        self.assertFalse(state['reminder']['due'])
        bad = self.client.put(f'/api/utility/meters/{self.id}', json={**changed, 'billing_month': 4, 'billing_day': 31})
        self.assertEqual(bad.status_code, 400)

    def test_reminder_clears_only_when_current_cycle_is_read(self):
        self.assertIn(self.id, [m['id'] for m in self.client.get('/api/utility/reminders').json['due']])
        self.post('2026-10-31', 100)
        self.assertIn(self.id, [m['id'] for m in self.client.get('/api/utility/reminders').json['due']])
        self.post('2026-11-01', 100)
        self.assertNotIn(self.id, [m['id'] for m in self.client.get('/api/utility/reminders').json['due']])

    def test_gas_alert_clock_snapshot_and_persistent_saved_reading(self):
        settings = {**self.meter, 'kind': 'gas', 'reminder_day': 9}
        response = self.client.put(f'/api/utility/meters/{self.id}', json=settings)
        self.assertEqual(response.status_code, 200, response.json)
        self.post('2026-10-21', 100)
        self.service.today = lambda: date(2026, 11, 9)
        self.service.now = lambda: datetime(2026, 11, 9, 5, 59, tzinfo=ZoneInfo('Europe/Budapest'))
        self.assertNotIn(self.id, [m['id'] for m in self.client.get('/api/utility/reminders').json['due']])
        self.assertFalse(self.snapshot()['reminder']['due'])
        self.service.now = lambda: datetime(2026, 11, 9, 6, tzinfo=ZoneInfo('Europe/Budapest'))
        self.assertIn(self.id, [m['id'] for m in self.client.get('/api/utility/reminders').json['due']])
        self.assertTrue(self.snapshot()['reminder']['due'])
        self.service.today = lambda: date(2026, 11, 10)
        self.service.now = lambda: datetime(2026, 11, 10, 8, tzinfo=ZoneInfo('Europe/Budapest'))
        self.assertIn(self.id, [m['id'] for m in self.client.get('/api/utility/reminders').json['due']])
        self.assertEqual(self.post('2026-11-10', 110).status_code, 201)
        self.assertFalse(self.snapshot()['reminder']['due'])
        self.assertNotIn(self.id, [m['id'] for m in self.client.get('/api/utility/reminders').json['due']])

    def test_parallel_writes_validate_the_committed_neighbor(self):
        from utility_service import UtilityError
        self.post('2026-01-01', 100)
        def write(day, value):
            try:
                return self.service.save_reading(self.id, dict(read_on=day, value=value))['ok']
            except UtilityError:
                return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda args: write(*args), [('2026-02-01', 200), ('2026-03-01', 150)]))
        self.assertEqual(sum(results), 1)
        self.assertEqual(len(self.snapshot()['readings']), 2)

    def test_app_role_cannot_create_schema_or_delete_meters(self):
        import psycopg
        for sql in ('create table hc.utility_unexpected(id int)', 'delete from hc.utility_meter',
                    'delete from hc.utility_schema_version'):
            with self.subTest(sql=sql), self.assertRaises(psycopg.errors.InsufficientPrivilege):
                with self.db.conn() as conn:
                    conn.execute(sql)

    def make_dual(self):
        response = self.client.put(f'/api/utility/meters/{self.id}', json={**self.meter, 'dual_register': True})
        self.assertEqual(response.status_code, 200, response.json)

    def test_dual_registers_saved_and_corrected_as_one_reading(self):
        self.make_dual()
        first = self.post('2026-01-01', '100,125', export_value='300,25')
        self.assertEqual(first.status_code, 201, first.json)
        second = self.post('2026-02-01', '162.125', export_value='331.25')
        self.assertEqual(second.status_code, 201, second.json)
        state = self.snapshot(period='all')
        self.assertEqual(len(state['readings']), 2)
        self.assertEqual(state['readings'][0]['export_value'], '300.250')
        self.assertEqual(state['report']['value'], 62)
        self.assertEqual(state['export_report']['value'], 31)
        updated = self.client.put(f"{self.path}/{second.json['id']}", json=dict(read_on='2026-02-01', value='193.125', export_value='362.25'))
        self.assertEqual(updated.status_code, 200, updated.json)
        self.assertEqual(self.snapshot(period='all')['export_report']['value'], 62)

    def test_invalid_export_rolls_back_both_registers(self):
        self.make_dual()
        for exported in (None, '', '-1', 'NaN', True):
            result = self.post('2026-01-01', 100, export_value=exported)
            self.assertEqual(result.status_code, 400, result.json)
        self.assertEqual(self.snapshot()['readings'], [])
        self.post('2026-01-01', 100, export_value=300)
        self.assertEqual(self.post('2026-02-01', 200, export_value=299).status_code, 400)
        self.assertEqual(len(self.snapshot()['readings']), 1)
        self.assertEqual(self.post('2026-03-01', 300, export_value=500).status_code, 201)
        self.assertEqual(self.post('2026-02-01', 200, export_value=501).status_code, 400)
        self.assertEqual(len(self.snapshot()['readings']), 2)

    def test_dual_replacement_and_delete_validate_export_history(self):
        self.make_dual()
        self.post('2026-01-01', 100, export_value=300)
        replacement = self.post('2026-02-01', 5, export_value=0, is_replacement=True,
                                previous_final_value=150, previous_final_export_value=350)
        self.assertEqual(replacement.status_code, 201, replacement.json)
        self.post('2026-03-01', 200, export_value=20)
        self.assertEqual(self.snapshot(period='all')['export_report']['value'], 70)
        result = self.client.delete(f"{self.path}/{replacement.json['id']}")
        self.assertEqual(result.status_code, 400, result.json)
        self.assertIn('2.8.0', result.json['error'])
        self.assertEqual(len(self.snapshot()['readings']), 3)

    def test_legacy_history_keeps_missing_exports_unknown(self):
        self.post('2026-01-01', 100)
        self.make_dual()
        self.assertIsNone(self.snapshot()['readings'][0]['export_value'])
        self.post('2026-02-01', 200, export_value=300)
        state = self.snapshot(period='all')
        self.assertEqual(state['report']['value'], 100)
        self.assertIsNone(state['export_report']['value'])
        self.post('2026-03-01', 250, export_value=350)
        self.assertEqual(self.snapshot(period='all')['export_report']['value'], 50)

    def test_dual_settings_cannot_hide_saved_exports_or_apply_to_gas(self):
        self.make_dual()
        self.post('2026-01-01', 100, export_value=300)
        response = self.client.put(f'/api/utility/meters/{self.id}', json={**self.meter, 'dual_register': False})
        self.assertEqual(response.status_code, 400, response.json)
        self.assertEqual(self.client.post('/api/utility/meters', json={**self.meter, 'kind': 'gas', 'dual_register': True}).status_code, 400)

    def test_parallel_dual_writes_validate_both_registers(self):
        from utility_service import UtilityError
        self.make_dual()
        self.post('2026-01-01', 100, export_value=100)
        def write(args):
            day, imported, exported = args
            try:
                self.service.save_reading(self.id, dict(read_on=day, value=imported, export_value=exported))
                return True
            except UtilityError:
                return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(write, [('2026-02-01', 200, 300), ('2026-03-01', 300, 200)]))
        self.assertEqual(sum(results), 1)
        self.assertEqual(len(self.snapshot()['readings']), 2)


if __name__ == '__main__':
    unittest.main()
