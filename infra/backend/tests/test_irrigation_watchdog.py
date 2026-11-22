"""The stall probe is an explicit bench action, guarded by fresh saved Winter."""
import copy
import unittest
import test_irrigation_service as fixtures
from test_irrigation_season import live_season


class WatchdogCommandTests(unittest.TestCase):
    def test_no_explicit_confirmation_never_publishes(self):
        service = fixtures.IrrigationServiceTest().service(mqtt_snapshot=live_season)
        result, status = service.command({'name': 'nano_watchdog_test'})
        self.assertEqual(status, 400)
        self.assertFalse(result['ok'])
        self.assertEqual(service.published, [])

    def test_fresh_winter_sends_only_explicit_probe(self):
        service = fixtures.IrrigationServiceTest().service(mqtt_snapshot=live_season)
        result, status = service.command({'name': 'nano_watchdog_test', 'confirm': 'WATCHDOG_TEST'})
        self.assertEqual(status, 200)
        self.assertTrue(result['ok'])
        self.assertEqual(service.published, [('cmd/system', {'cmd': 'nano_watchdog_test', 'confirm': 'WATCHDOG_TEST'})])

    def test_unknown_summer_retained_stale_unstored_or_old_epoch_never_publish(self):
        for mutation in (
            lambda d: d.update(mqtt_connected=False),
            lambda d: d['topics']['esp_nano_status'].update(retain=True),
            lambda d: d['topics']['esp_nano_status'].update(timestamp=0),
            lambda d: d['topics']['esp_nano_status']['json']['season'].update(profile='summer', stored_profile='summer'),
            lambda d: d['topics']['esp_nano_status']['json']['season'].update(persistence_verified=False),
            lambda d: d['topics']['esp_nano_status']['json'].update(gateway_boot_id='previous'),
        ):
            live = copy.deepcopy(live_season())
            mutation(live)
            service = fixtures.IrrigationServiceTest().service(mqtt_snapshot=lambda: live)
            result, status = service.command({'name': 'nano_watchdog_test', 'confirm': 'WATCHDOG_TEST'})
            self.assertEqual(status, 423)
            self.assertFalse(result['ok'])
            self.assertEqual(service.published, [])
