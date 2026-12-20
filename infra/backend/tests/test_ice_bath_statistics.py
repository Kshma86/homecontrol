import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from admin_service import AdminService


class IceBathStatisticsTest(unittest.TestCase):
    def payload(self, samples):
        service = AdminService.__new__(AdminService)
        rows = [dict(entity_id=865, entity_name="Ice bath", device_name="Ice bath",
                     device_ext_id="0xa4c138dc6d03898b", location="Ice bath", is_outdoor=True,
                     ts=f"2026-11-24T18:{index:02d}:00Z", temperature=air,
                     probe_temperature=water, humidity=humidity, pressure_hpa=None)
                for index, (air, water, humidity) in enumerate(samples)]
        service.fetch_all = Mock(side_effect=[rows, []])
        service.fetch_one = Mock(return_value=None)
        service.opening_sensors_payload = Mock(return_value={"opening_sensors": [], "rain_sensor": None})
        service.absolute_humidity_g_m3 = Mock(side_effect=lambda t, rh: None if t is None or rh is None else t + rh)
        result = service._build_homecontrol_statistics_payload("24h", ("24 hours", "minute"))
        return result["temp_humidity_sensors"][0], service

    def test_air_and_water_remain_separate_in_history_and_latest_values(self):
        sensor, service = self.payload([(1.2, 5.1, 60), (0, 4.8, 61)])
        self.assertEqual(sensor["latest_temperature"], 0)
        self.assertEqual(sensor["latest_probe_temperature"], 4.8)
        self.assertEqual([s["probe_temperature"] for s in sensor["samples"]], [5.1, 4.8])
        self.assertTrue(sensor["is_outdoor"])
        self.assertEqual(sensor["device_ext_id"], "0xa4c138dc6d03898b")
        # Relative/absolute humidity describes the air, never the water probe.
        self.assertEqual(service.absolute_humidity_g_m3.call_args_list[-1].args, (0, 61))

    def test_partial_report_preserves_each_channels_own_last_value(self):
        sensor, _ = self.payload([(1.2, 0, 60), (0.8, None, None)])
        self.assertEqual(sensor["latest_temperature"], 0.8)
        self.assertEqual(sensor["latest_probe_temperature"], 0)
        self.assertIsNone(sensor["samples"][-1]["probe_temperature"])

    def test_missing_probe_is_not_replaced_with_air(self):
        sensor, _ = self.payload([(1.2, None, 60)])
        self.assertIsNone(sensor["latest_probe_temperature"])


if __name__ == "__main__":
    unittest.main()
