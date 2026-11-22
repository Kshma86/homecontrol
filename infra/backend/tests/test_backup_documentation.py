"""RA-02: help reflects effective policy/settings and refreshes without global mutation."""
import json
import unittest
from unittest.mock import patch

import deployment_policy
from system_status_service import SystemStatusService


class BackupDocumentationTest(unittest.TestCase):
    def setUp(self):
        self.service = SystemStatusService(
            lambda *a: [], lambda *a: {}, None, None, None, None, None, False,
            backup_settings=lambda: self.settings)
        self.settings = {'backup_target': 'router_ftp', 'restic_enabled': True,
                         'ai_weekly_backup_enabled': True, 'include_gitea': True,
                         'ai_weekly_shutdown_after': True, 'git_offsite_enabled': True}
        self.service.about_source_stats = lambda: {'modules': []}
        self.service.documentation_bindings = lambda: []
        self.service.documentation_devices = lambda: []

    def snapshot(self, restricted=True, profile='router-ftp', valid=True):
        policy = {'restricted': restricted, 'valid': valid, 'profile': 'ai-offline' if restricted else 'standard',
                  'backup_profile': profile}
        with patch.object(deployment_policy, 'policy', return_value=policy):
            payload = self.service.documentation_snapshot()
        return next(row for row in payload['modules'] if row['key'] == 'backup')

    def test_router_help_uses_router_and_no_ai_procedures(self):
        result = self.snapshot()
        self.assertEqual(result['backup_profile'], 'router-ftp')
        text = json.dumps(result, ensure_ascii=False)
        self.assertIn('rclone/FTP', text)
        self.assertIn('Restic: engedélyezve', text)
        self.assertNotIn('900 másodperc', text)
        self.assertNotIn('sftp:a@', text)
        self.assertNotIn('Gitea-dump és siker utáni', text)
        button = next(row for row in result['buttons'] if row['name'] == 'Run Router Backup')
        self.assertIn('routeres', button['does'].lower())

    def test_ai_profile_only_when_policy_permits_and_flags_are_conditional(self):
        self.settings['backup_target'] = 'ai_sftp'
        result = self.snapshot(restricted=False)
        self.assertEqual(result['backup_profile'], 'ai-sftp')
        self.assertIn('SFTP', result['summary'])
        self.settings['restic_enabled'] = False
        self.settings['ai_weekly_backup_enabled'] = False
        result = self.snapshot(restricted=False)
        self.assertIn('Restic: kikapcsolva', json.dumps(result, ensure_ascii=False))
        self.assertIn('Heti feladat: kikapcsolva', json.dumps(result, ensure_ascii=False))
        # Stale SFTP settings cannot make a restricted AI-offline deployment
        # recommend AI power operations or SFTP as its current backup target.
        self.assertEqual(self.snapshot()['backup_profile'], 'local-only')

    def test_local_only_and_invalid_policy_have_no_remote_button_or_dependency(self):
        for profile, valid in [('local-only', True), ('router-ftp', False)]:
            with self.subTest(profile=profile, valid=valid):
                result = self.snapshot(profile=profile, valid=valid)
                self.assertEqual(result['backup_profile'], 'local-only')
                self.assertFalse(any(row['name'] in ('Run Full AI Backup', 'Run Router Backup') for row in result['buttons']))
                self.assertEqual(result['prerequisites'], ['Írható HC backup könyvtár és működő host futtató.'])

    def test_refresh_uses_current_settings_without_polluting_module_constants(self):
        first = self.snapshot()
        self.settings['backup_target'] = 'ai_sftp'
        second = self.snapshot(restricted=False)
        self.settings['backup_target'] = 'router_ftp'
        third = self.snapshot()
        self.assertEqual(first, third)
        self.assertNotEqual(first['deep_dive'], second['deep_dive'])

if __name__ == '__main__': unittest.main()
