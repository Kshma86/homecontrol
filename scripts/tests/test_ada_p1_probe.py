import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location('ada_p1_probe', Path(__file__).parents[1] / 'ada_p1_probe.py')
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)


def sample(**changes):
    return {**dict(active_import_energy_total='12345.678', active_export_energy_total='2345.001',
                   instantaneous_power_import='1.234', instantaneous_power_export='0.000'), **changes}


class AdaP1ProbeTests(unittest.TestCase):
    def test_units_precision_and_direction(self):
        result = probe.inspect_sample(sample())
        self.assertTrue(result['sample_valid'])
        self.assertEqual(result['metrics']['import_energy_kwh']['value'], '12345.678')
        self.assertEqual(result['metrics']['import_power_w']['value'], '1234.000')
        self.assertEqual(result['metrics']['net_grid_power_w']['value'], '1234.000')
        result = probe.inspect_sample(sample(instantaneous_power_import='0', instantaneous_power_export='2.5'))
        self.assertEqual(result['metrics']['net_grid_power_w']['value'], '-2500.0')

    def test_zero_is_valid_but_missing_export_is_unknown(self):
        self.assertTrue(probe.inspect_sample(sample(active_export_energy_total='0'))['sample_valid'])
        data = sample()
        del data['active_export_energy_total']
        result = probe.inspect_sample(data)
        self.assertFalse(result['sample_valid'])
        self.assertNotIn('export_energy_kwh', result['metrics'])

    def test_full_supported_precision_is_preserved(self):
        value = '12345678901234567890.123456789012'
        result = probe.inspect_sample(sample(active_import_energy_total=value,
                                            instantaneous_power_import=value))
        self.assertEqual(result['metrics']['import_energy_kwh']['value'], value)
        self.assertEqual(result['metrics']['import_power_w']['value'], '12345678901234567890123.456789012000')

    def test_bad_numbers_never_become_measurements(self):
        for value in (True, False, '-1', 'NaN', 'Infinity', '12,34', [], {}, '1 W', '1e9999'):
            with self.subTest(value=value):
                result = probe.inspect_sample(sample(instantaneous_power_import=value))
                self.assertFalse(result['sample_valid'])
                self.assertNotIn('net_grid_power_w', result['metrics'])

    def test_optional_phases_are_not_invented(self):
        result = probe.inspect_sample(sample(voltage_phase_l1='231.1', current_phase_l1='0'))
        self.assertEqual(result['metrics']['voltage_l1_v']['value'], '231.1')
        self.assertNotIn('voltage_l2_v', result['metrics'])

    def test_no_credentials_or_identity_echoed_no_freshness_claim(self):
        result = probe.inspect_sample(sample(password='secret-value', username='private-user',
                                            meter_serial_number='private-serial', timestamp='old-time',
                                            plugins={'password': 'nested-secret'}))
        output = json.dumps(result)
        for secret in ('secret-value', 'private-user', 'private-serial', 'nested-secret', 'old-time'):
            self.assertNotIn(secret, output)
        self.assertEqual(result['freshness'], 'unverified')
        self.assertEqual(result['meter_identity'], 'unverified')

    def test_bad_document_duplicate_keys_and_size(self):
        for raw in (b'[]', b'null', b'<html>error</html>', b'{"a":1,"a":2}', b'\xff', b' ' * (probe.MAX_BYTES + 1)):
            with self.subTest(raw=raw[:20]), self.assertRaises(ValueError):
                probe.decode_sample(raw)

    def test_json_numeric_values_and_exact_decimal(self):
        raw = json.dumps(sample()).replace('"1.234"', '1.234').encode()
        result = probe.inspect_sample(probe.decode_sample(raw))
        self.assertEqual(result['metrics']['import_power_w']['value'], '1234.000')

    def test_raw_is_private_and_never_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'raw.json'
            probe.save_raw(path, b'{}')
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                probe.save_raw(path, b'changed')
            self.assertEqual(path.read_bytes(), b'{}')

    def test_only_explicit_private_ipv4_is_contacted(self):
        for host in ('example.com', '127.0.0.1', '169.254.1.2', '8.8.8.8', '::1', '192.168.1.5/path'):
            with self.subTest(host=host), self.assertRaises(ValueError):
                probe.fetch_sample(host)

    def test_http_get_fixed_path_timeout_and_no_redirect(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        response = MagicMock()
        response.__enter__.return_value = SimpleNamespace(status=200, read=lambda size: b'{}')
        with patch.object(probe, 'build_opener') as opener:
            opener.return_value.open.return_value = response
            self.assertEqual(probe.fetch_sample('192.168.1.50'), b'{}')
            opener.return_value.open.assert_called_once_with('http://192.168.1.50:8989/json', timeout=5)
        self.assertIsNone(probe.NoRedirect().redirect_request(None, None, 302, '', {}, 'http://other'))


if __name__ == '__main__':
    unittest.main()
