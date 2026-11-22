import copy
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
import shutil
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[3]/'scripts'
sys.path.insert(0, str(SCRIPTS))
import prepare_esp_mqtt as prepare
import activate_esp_mqtt as activate

CONFIG = (SCRIPTS.parent/'docs/audit-evidence/hc41-esp-review-20261121/live-mosquitto.conf').read_text()
LEGACY = ('topic write homecontrol/tele/irrigation/esp-irrigation-1/#\n'
          'topic write homecontrol/stat/irrigation/esp-irrigation-1/#\n'
          'topic read homecontrol/cmd/irrigation/esp-irrigation-1/#\n')


class MigrationTest(unittest.TestCase):
    def setup_files(self, root):
        original = root/'original'
        original.mkdir()
        for name, content in (
                ('mosquitto.conf', CONFIG), ('passwords', 'synthetic-hash-only'),
                ('authenticated.acl', 'user hc_backend\ntopic read homecontrol/#\n'),
                ('legacy.acl', LEGACY),
                ('ada-p1.acl', 'pattern readwrite homecontrol/tele/p1/ada-1/#\n')):
            (original/name).write_text(content)
        sketch = (SCRIPTS.parent/'firmware/irrigation/esp/esp.ino').read_text()
        prepare.build_files(root, original, sketch, 's'*48)
        for phase in ('stage', 'final'):
            (root/phase/'hc41-esp.passwords').write_text('synthetic-hash-only')
        return original

    def test_both_phases_preserve_internal_and_p1_listener_bytes(self):
        for phase in ('stage', 'final'):
            result = prepare.render_config(CONFIG, phase)
            self.assertEqual(result.split('listener 1884')[1].split('listener 1883')[0],
                             CONFIG.split('listener 1884')[1].split('listener 1883')[0])
            self.assertEqual(result.split('listener 1882')[1], CONFIG.split('listener 1882')[1])
            self.assertEqual(result.count('password_file /mosquitto/config/hc41-esp.passwords'), 1)
        self.assertIn('allow_anonymous false', prepare.render_config(CONFIG, 'final').split('listener 1883')[1])

    def test_refuses_unknown_security_configuration(self):
        for content in (CONFIG.replace('1883 0.0.0.0', '1885 0.0.0.0'),
                        CONFIG.replace('allow_anonymous true', 'allow_anonymous false'),
                        CONFIG+'include_dir /foreign\n',
                        CONFIG.replace('acl_file /mosquitto/config/legacy.acl', 'acl_file /foreign'),
                        CONFIG.replace('listener 1883', 'password_file /foreign\nlistener 1883')+'listener 1883\n'):
            with self.assertRaises(ValueError):
                prepare.render_config(content, 'final')

    def test_single_file_provisioning_needs_expected_source_and_safe_password(self):
        source = (SCRIPTS.parent/'firmware/irrigation/esp/esp.ino').read_text()
        result = prepare.provision_sketch(source, 's'*48)
        self.assertIn('MQTT_PASSWORD = "'+'s'*48+'";', result)
        self.assertEqual(result.replace('s'*48, ''), source)
        for password in ('short', '"'*48, 'x\n'*24):
            with self.assertRaises(ValueError):
                prepare.provision_sketch(source, password)
        with self.assertRaises(ValueError):
            prepare.provision_sketch(result, 's'*48)

    def test_file_preparation_keeps_existing_roles_and_separates_esp(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            original = self.setup_files(root)
            for phase in ('stage', 'final'):
                for name in ('passwords', 'authenticated.acl', 'ada-p1.acl', 'legacy.acl'):
                    self.assertEqual((root/phase/name).read_bytes(), (original/name).read_bytes())
                self.assertEqual((root/phase/'hc41-esp.acl').read_text(), 'user hc_esp_irrigation\n'+LEGACY)
            self.assertEqual((root/'esp/esp.ino').stat().st_mode & 0o777, 0o600)

    def test_state_machine_requires_stage_before_final(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.setup_files(root)
            self.assertEqual(activate.previous_phase(root, 'stage', activate.current_hashes(root/'original')), 'original')
            with self.assertRaises(ValueError):
                activate.previous_phase(root, 'final', activate.current_hashes(root/'original'))
            self.assertEqual(activate.previous_phase(root, 'final', activate.current_hashes(root/'stage')), 'stage')

    def test_rollback_recovers_every_interrupted_extra_file_write(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); self.setup_files(root)
            for config_phase in ('original', 'stage', 'final'):
                for count in range(4):
                    before = activate.current_hashes(root/'original')
                    before['mosquitto.conf'] = prepare.digest(root/config_phase/'mosquitto.conf')
                    for name in prepare.EXTRA[:count]:
                        before[name] = prepare.digest(root/'stage'/name)
                    self.assertTrue(activate.previous_phase(root, 'rollback', before))

    def test_rollback_never_overwrites_foreign_edits(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); self.setup_files(root)
            for name in ('passwords', 'ada-p1.acl', 'new-file', 'hc41-esp.acl', 'mosquitto.conf'):
                before = activate.current_hashes(root/'stage')
                before[name] = 'foreign-digest'
                with self.assertRaises(ValueError):
                    activate.previous_phase(root, 'rollback', before)

    def activation_fixture(self, root):
        package = root/'backups/mqtt-access/test-package'
        package.mkdir(parents=True, mode=0o700)
        self.setup_files(package)
        target = root/'infra/ssh/test/mqtt/broker'
        shutil.copytree(package/'original', target)
        (root/'secrets').mkdir()
        (root/'secrets/manifest.txt').write_text(str(package)+'\n')
        (package/'backup.age').write_text('synthetic-archive')
        (package/'manifest.json').write_text('{}')
        (package/'backup-verified.json').write_text(json.dumps(dict(
            decrypted_readback_verified=True, manifest_sha256=prepare.digest(package/'manifest.json'),
            archive=str(package/'backup.age'), archive_sha256=prepare.digest(package/'backup.age'))))
        manifest = dict(broker_source=str(target), container='fixture-only', image='synthetic-image', ports={})
        inspect = json.dumps(dict(image='synthetic-image', ports={}, mounts=[dict(
            Destination='/mosquitto/config', Source=str(target))]))
        return package, target, manifest, inspect

    def test_activation_installs_only_esp_files_and_preserves_roles(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            package, target, manifest, inspect = self.activation_fixture(root)
            with patch.object(activate, 'ROOT', root), patch.object(activate, 'verify_package', return_value=manifest), \
                    patch.object(activate, 'run', side_effect=[inspect, 'restarted']):
                activate.apply(package, 'stage')
            self.assertEqual(activate.current_hashes(target), activate.current_hashes(package/'stage'))
            self.assertEqual((target/'passwords').read_bytes(), (package/'original/passwords').read_bytes())

    def test_restart_failure_restores_previous_files_and_records_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            package, target, manifest, inspect = self.activation_fixture(root)
            with patch.object(activate, 'ROOT', root), patch.object(activate, 'verify_package', return_value=manifest), \
                    patch.object(activate, 'run', side_effect=[inspect, RuntimeError('fixture daemon failure'), 'restored']):
                with self.assertRaises(RuntimeError):
                    activate.apply(package, 'stage')
            self.assertEqual(activate.current_hashes(target), activate.current_hashes(package/'original'))
            receipt = json.loads(next(package.glob('activation-*.json')).read_text())
            self.assertEqual(receipt['state'], 'failed_previous_configuration_restored')
            # Recovery must remain possible even if backup bookkeeping was lost.
            activate.install_phase(package, target, 'stage', (target/'mosquitto.conf').stat())
            (root/'secrets/manifest.txt').unlink()
            (package/'backup-verified.json').unlink()
            with patch.object(activate, 'ROOT', root), patch.object(activate, 'verify_package', return_value=manifest), \
                    patch.object(activate, 'run', side_effect=[inspect, 'restored']):
                activate.apply(package, 'rollback')
            self.assertEqual(activate.current_hashes(target), activate.current_hashes(package/'original'))

    def test_mutated_backup_prevents_any_install(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            package, target, manifest, inspect = self.activation_fixture(root)
            (package/'backup.age').write_text('changed')
            with patch.object(activate, 'ROOT', root), patch.object(activate, 'verify_package', return_value=manifest), \
                    patch.object(activate, 'run', return_value=inspect) as run:
                with self.assertRaises(ValueError):
                    activate.apply(package, 'stage')
                self.assertEqual(run.call_count, 1)
            self.assertEqual(activate.current_hashes(target), activate.current_hashes(package/'original'))

    def payload(self):
        diag = dict(firmware_version=prepare.VERSION, boot_id='freshboot', mqtt_auth='username_password', mqtt_port=1883)
        nano = dict(gateway_boot_id='freshboot', nano_boot_id=18, online=True, serial_healthy=True,
                    state_valid=True, pump=0, protection=dict(valve_drive=0),
                    control=dict(selected_mode='manual'), season=dict(profile='winter'))
        def topic(data):
            return dict(json=data, timestamp=100, retain=False, connection_generation=3)
        return dict(live=dict(mqtt_connected=True, connection_generation=3,
                             topics=dict(esp_diag=topic(diag), esp_nano_status=topic(nano))))

    def log(self):
        return "New client connected from 192.168.1.179:45000 as esp-irrigation-1-aabbccdd (p2, c1, k15, u'hc_esp_irrigation')."

    def test_fresh_broker_and_idle_identity_pass_without_claiming_physical_stop(self):
        result = activate.validate_live(self.payload(), self.log(), 101)
        self.assertTrue(result['fresh_authenticated_idle'])
        self.assertFalse(result['physical_stop_verified'])

    def test_stale_retained_and_other_generation_rejected(self):
        for field, value in (('timestamp', 1), ('timestamp', 200), ('retain', True), ('connection_generation', 2)):
            for name in ('esp_diag', 'esp_nano_status'):
                payload = self.payload()
                payload['live']['topics'][name][field] = value
                with self.assertRaises(ValueError):
                    activate.validate_live(payload, self.log(), 101)

    def test_wrong_firmware_auth_port_boot_and_unhealthy_feedback_rejected(self):
        for topic, changes in (
                ('esp_diag', dict(firmware_version='2.9.1-S13a')),
                ('esp_diag', dict(mqtt_auth='anonymous')),
                ('esp_diag', dict(mqtt_port=1884)),
                ('esp_nano_status', dict(gateway_boot_id='otherboot')),
                ('esp_nano_status', dict(online=False)),
                ('esp_nano_status', dict(pump=1)),
                ('esp_nano_status', dict(protection=dict(valve_drive=1))),
                ('esp_nano_status', dict(control=dict(selected_mode='auto'))),
                ('esp_nano_status', dict(season=dict(profile='summer')))):
            payload = self.payload()
            payload['live']['topics'][topic]['json'].update(changes)
            with self.assertRaises(ValueError):
                activate.validate_live(payload, self.log(), 101)

    def test_no_broker_auth_evidence_means_no_finalization(self):
        for log in ('', self.log().replace("u'hc_esp_irrigation'", "u'hc_backend'"),
                    self.log().replace('esp-irrigation-1-', 'other-device-')):
            with self.assertRaises(ValueError):
                activate.validate_live(self.payload(), log, 101)


if __name__ == '__main__':
    unittest.main()

