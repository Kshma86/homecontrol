import unittest
from unittest.mock import Mock
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from robot_service import RobotService


class FakeMonitor:
    def __init__(self, values):
        self.values = values

    def snapshot(self):
        return {
            "mqtt_connected": True,
            "last_error": "",
            "broker": "mqtt:1883",
            "base_topic": "homecontrol/xiaomi_x10",
            "topics": {},
            "raw": [],
        }

    def value(self, key):
        return self.values.get(key)


class RobotServiceTest(unittest.TestCase):
    def service(self, values):
        return self.service_with_map_dir(values, None)

    def service_with_map_dir(self, values, map_dir):
        return RobotService(
            fetch_all=lambda *args, **kwargs: [],
            normalize_text=lambda value, default="": str(value or "").strip() or default,
            publish_mqtt=lambda *args, **kwargs: (True, "published"),
            invalidate_context=lambda *args, **kwargs: None,
            context_meta=lambda *sections: {"invalidated": list(sections)},
            monitor=FakeMonitor(values),
            base_topic="homecontrol/xiaomi_x10",
            map_dir=map_dir,
        )

    def test_state_payload_treats_none_strings_as_missing_telemetry(self):
        payload = self.service({
            "bridge/online": "1",
            "bridge/status": "online",
            "state": {"state": None, "state_text": "unknown_None", "battery": None},
            "robot_state": "None",
            "robot_state_text": "unknown_None",
            "battery": "None",
            "charge_status": "None",
            "task_state": "None",
            "clean_mode": "None",
            "suction": "None",
            "water_level": "None",
        }).state_payload()

        self.assertIsNone(payload["robot_state_text"])
        self.assertIsNone(payload["battery"])
        self.assertFalse(payload["telemetry_available"])
        self.assertIn("robot_state_text", payload["missing_telemetry_fields"])

    def test_state_payload_uses_state_topic_as_fallback(self):
        payload = self.service({
            "state": {"state": 8, "state_text": "charging", "battery": 82},
            "robot_state": "None",
            "robot_state_text": "None",
            "battery": "None",
        }).state_payload()

        self.assertEqual(payload["robot_state"], 8)
        self.assertEqual(payload["robot_state_text"], "charging")
        self.assertEqual(payload["battery"], 82)

    def test_state_payload_exposes_consumables_without_losing_zero_or_sample_time(self):
        consumables = {"items": {"sensors": {"percent": 0, "hours": 0}}, "sampled_at": 123,
                       "error": "read_failed", "last_attempt_at": 234}
        payload = self.service({"consumables": consumables}).state_payload()
        self.assertEqual(payload["consumables"], consumables)

    def test_state_payload_handles_bridge_without_consumables(self):
        self.assertEqual(self.service({}).state_payload()["consumables"], {})

    def test_reset_requires_a_supported_target_and_correlated_request_before_publish(self):
        service=self.service({})
        service.publish_mqtt=Mock(return_value=(True,'published'))
        for payload in (None,[],{}, {'consumable':'bag','request_id':'request-test-123'},
                        {'consumable':'filter','request_id':'x'},
                        {'consumable':'filter','request_id':'request-test-123','siid':15}):
            with self.subTest(payload=payload),self.assertRaises(ValueError):
                service.command({'command':'reset_consumable','payload':payload})
        service.publish_mqtt.assert_not_called()
        for target in ('filter','main_brush','side_brush','sensors'):
            payload={'consumable':target,'request_id':'request-test-123'}
            self.assertTrue(service.command({'command':'reset_consumable','payload':payload})['ok'])
            service.publish_mqtt.assert_called_with('homecontrol/xiaomi_x10/command/reset_consumable',payload)

    def test_reset_results_are_exposed_without_losing_request_identity(self):
        results={'request-test-123':{'consumable':'filter','status':'verified','request_id':'request-test-123'}}
        self.assertEqual(self.service({'consumables/reset_results':results}).state_payload()['consumable_reset_results'],results)

    def test_state_payload_uses_latest_capture_status_when_mqtt_telemetry_is_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            capture_dir = Path(tmp) / "captures"
            capture_dir.mkdir()
            (capture_dir / "latest.jsonl").write_text(
                '{"kind":"status","ts":1784308125,"iso":"2026-07-17T19:08:45","label":"1. Szint","map_id":197,'
                '"data":{"battery":93,"charge_status":1,"clean_mode":0,"mop_attached":0,"state":6,'
                '"state_text":"idle_docked","suction":3,"task_state":6,"water_level":2}}\n',
                encoding="utf-8",
            )

            payload = self.service_with_map_dir({
                "state": {"state": None, "state_text": "unknown_None", "battery": None},
                "robot_state": "None",
                "robot_state_text": "unknown_None",
                "battery": "None",
                "charge_status": "None",
                "task_state": "None",
                "clean_mode": "None",
                "suction": "None",
                "water_level": "None",
            }, Path(tmp)).state_payload()

        self.assertTrue(payload["telemetry_available"])
        self.assertEqual(payload["telemetry_source"], "capture")
        self.assertEqual(payload["robot_state_text"], "idle_docked")
        self.assertEqual(payload["battery"], 93)
        self.assertEqual(payload["clean_mode"], 0)
        self.assertEqual(payload["suction"], 3)
        self.assertEqual(payload["water_level"], 2)


if __name__ == "__main__":
    unittest.main()
