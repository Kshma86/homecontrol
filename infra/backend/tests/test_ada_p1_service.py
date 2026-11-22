from decimal import Decimal
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ada_p1_service import AdaP1Service, register_ada_p1_routes, rows_from_payload


class AdaP1Tests(unittest.TestCase):
    def test_receipt_keeps_source_units_and_all_three_voltages(self):
        payload = dict(voltage_phase_l1='231.1', voltage_phase_l2='229.0', voltage_phase_l3='0',
                       instantaneous_power_import='1.234', active_export_energy_total='0',
                       power_factor_l1='-0.95', active_import_energy_tariff_4='12.345',
                       reactive_energy_qiii='0.001', timestamp='old-source-time')
        rows = {row['key']: row for row in rows_from_payload(payload)}
        self.assertEqual([rows[f'voltage_phase_l{p}']['value'] for p in (1, 2, 3)], ['231.1', '229.0', '0'])
        self.assertEqual(rows['instantaneous_power_import']['unit'], 'kW')
        self.assertEqual(rows['instantaneous_power_import']['value'], '1.234')
        self.assertEqual(rows['power_factor_l1']['value'], '-0.95')
        self.assertEqual(rows['active_import_energy_tariff_4']['obis'], '1.8.4')
        self.assertEqual(rows['reactive_energy_qiii']['obis'], '7.8.0')


    def test_missing_invalid_and_zero_are_distinct(self):
        for value in (True, {}, [], 'NaN', 'Infinity'):
            rows = {r['key']: r for r in rows_from_payload({'voltage_phase_l1': value})}
            self.assertEqual(rows['voltage_phase_l1']['status'], 'invalid')
            self.assertIsNone(rows['voltage_phase_l1']['value'])
            self.assertEqual(rows['voltage_phase_l2']['status'], 'missing')
        row = rows_from_payload({'voltage_phase_l1': 0})[0]
        self.assertEqual((row['value'], row['status']), ('0', 'received'))


    def test_credentials_and_unknown_nested_fields_are_not_exposed(self):
        rows = rows_from_payload(dict(voltage_phase_l1='230', password='secret', username='account',
                                      plugins={'secret': 'plugin-secret'}, unknown_field='unknown-secret',
                                      quarter_hour={'password': 'nested-secret', 'import': {'token': 'nested-token'}}))
        output = str(rows)
        for secret in ('secret', 'account', 'plugin-secret', 'unknown-secret', 'nested-secret', 'nested-token'):
            self.assertNotIn(secret, output)

    def test_live_firmware_extensions_keep_limits_and_nested_units(self):
        payload = dict(voltage_phase_l1='238.200', current_limit_l1='160.000', limiter_threshold='90.000',
                       local_ip='192.0.2.137', os_version='V1-2.4.5', license_valid=True,
                       rules_global_enabled=False, current_stock_price='not available',
                       quarter_hour={'from': '2026-11-16T10:45:00+0100', 'elapsed_seconds': 450,
                                     'valid': False, 'invalid_reason': 'not enough samples',
                                     'import': {'energy_kwh': Decimal('0.0350'), 'average_power_kw': Decimal('0.280'),
                                                'projected_power_kw': 0, 'valid': False}})
        rows = {r['key']: r for r in rows_from_payload(payload)}
        self.assertEqual((rows['current_limit_l1']['value'], rows['current_limit_l1']['unit']), ('160.000', 'A'))
        self.assertEqual(rows['limiter_threshold']['unit'], '')
        self.assertEqual(rows['quarter_hour.import.energy_kwh']['value'], '0.0350')
        self.assertEqual(rows['quarter_hour.import.energy_kwh']['unit'], 'kWh')
        self.assertEqual(rows['quarter_hour.import.projected_power_kw']['value'], '0')
        self.assertEqual(rows['quarter_hour.valid']['value'], 'false')
        self.assertEqual(rows['quarter_hour.valid']['value_type'], 'boolean')
        self.assertEqual(rows['rules_global_enabled']['status'], 'received')
        self.assertEqual(rows['rules_global_enabled']['value'], 'false')
        self.assertEqual(rows['os_version']['value'], 'V1-2.4.5')

    def test_malformed_quarter_hour_and_boolean_are_not_interpreted_as_zero(self):
        rows = {r['key']: r for r in rows_from_payload({'voltage_phase_l1': '230', 'quarter_hour': [], 'license_valid': 'false'})}
        self.assertEqual(rows['quarter_hour.import.energy_kwh']['status'], 'missing')
        self.assertEqual(rows['license_valid']['status'], 'invalid')
        rows = {r['key']: r for r in rows_from_payload({'voltage_phase_l1': '230', 'quarter_hour': {'import': {'energy_kwh': True}}})}
        self.assertEqual(rows['quarter_hour.import.energy_kwh']['status'], 'invalid')


    def test_source_units_and_precision_remain_unchanged(self):
        rows = rows_from_payload({'voltage_phase_l1': Decimal('230.123456789012')})
        self.assertEqual(rows[0]['value'], '230.123456789012')
        self.assertFalse(any(r['key'] == 'net_grid_power_w' for r in rows))


    def test_empty_or_error_response_is_not_a_measurement(self):
        for payload in ([], {}, {'error': 'bad'}, {'timestamp': 'now'}, {'os_version': 'V1-2.4.5'}, {'license_valid': True}):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                rows_from_payload(payload)


    def test_route_is_read_only_and_uncached(self):
        from flask import Flask
        app = Flask(__name__)
        register_ada_p1_routes(app, AdaP1Service(topic=''))
        client = app.test_client()
        response = client.get('/api/utility/p1')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['status'], 'unconfigured')
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertEqual(client.post('/api/utility/p1', json={}).status_code, 405)

