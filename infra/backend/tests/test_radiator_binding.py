import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import radiator_binding as m

IDENTITY = '6e6c11f5-19b0-4ba1-bb3f-a642eef2a114'
CHECKSUM = 'a' * 64
DOCUMENT = dict(schema=m.SCHEMA, installation_id=IDENTITY, installation_profile_sha256=CHECKSUM,
                thermostat={'topic_base': 'zigbee/0x1111111111111111'},
                window={'topic_base': 'zigbee/0x2222222222222222'}, manual_control_enabled=False)


class BindingTests(unittest.TestCase):
    def validate(self, document):
        return m.validate(document, installation_id=IDENTITY, profile_sha256=CHECKSUM)

    def test_explicit_config_is_copied_and_does_not_enable_manual_control(self):
        result = self.validate(DOCUMENT)
        self.assertFalse(result['manual_control_enabled'])
        result['thermostat']['topic_base'] = 'changed'
        self.assertEqual(DOCUMENT['thermostat']['topic_base'], 'zigbee/0x1111111111111111')

    def test_foreign_house_stale_profile_and_wrong_schema_rejected(self):
        for field, value in (('installation_id', '00000000-0000-0000-0000-000000000001'),
                             ('installation_profile_sha256', 'b' * 64), ('schema', 'bad')):
            with self.subTest(field=field), self.assertRaises(m.BindingError):
                self.validate({**DOCUMENT, field: value})

    def test_no_wildcards_fuzzy_names_suffixes_or_duplicate_device(self):
        for topic in ('zigbee/#', 'zigbee/+', '0x1111111111111111', 'zigbee/other',
                      'zigbee/0x1111111111111111/set', 'zigbee/0x2222222222222222'):
            with self.subTest(topic=topic), self.assertRaises(m.BindingError):
                self.validate({**DOCUMENT, 'thermostat': {'topic_base': topic}})

    def test_only_explicit_boolean_manual_opt_in_and_no_secrets(self):
        for value in (None, 'true', 1):
            with self.subTest(value=value), self.assertRaises(m.BindingError):
                self.validate({**DOCUMENT, 'manual_control_enabled': value})
        with self.assertRaises(m.BindingError):
            self.validate({**DOCUMENT, 'password': 'forbidden'})

    def test_duplicate_keys_oversize_and_malformed_json_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'binding.json'
            for content in ('{"a":1,"a":2}', '{"a":NaN}', '[' * 1000, ' ' * 16385):
                path.write_text(content)
                with self.subTest(content=content[:20]), self.assertRaises(m.BindingError):
                    m.read(path)

    def test_missing_environment_means_disabled_and_config_is_cached(self):
        m._configured.cache_clear()
        self.addCleanup(m._configured.cache_clear)
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(m.load())
        m._configured.cache_clear()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'binding.json'
            path.write_text(json.dumps(DOCUMENT))
            profile_module = SimpleNamespace(load=lambda: {'installation_id': IDENTITY}, fingerprint=lambda _: CHECKSUM)
            with patch.dict(os.environ, {'HC_RADIATOR_PROFILE': str(path)}), \
                    patch.dict(sys.modules, {'installation_profile': profile_module}):
                self.assertEqual(m.load(), DOCUMENT)
                path.write_text('{}')
                self.assertEqual(m.load(), DOCUMENT)

    def test_offline_cli_inspect_works_without_database_driver(self):
        root = Path(__file__).resolve().parents[3]
        result = subprocess.run([sys.executable, '-B',
            str(root / 'maintenance/installation-onboarding-20261211/radiator_setup.py'),
            str(root / 'maintenance/installation-onboarding-20261211/examples/second-house.json'),
            str(root / 'maintenance/installation-radiator-20261212/second-house-radiator.json'), '--inspect'],
            capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(json.loads(result.stdout)['manual_control_enabled'])


if __name__ == '__main__':
    unittest.main()
