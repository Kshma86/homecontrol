"""Calendar acceptance oracles for the deployed, explicitly estimated monitor.

Synthetic cumulative counters: PV 2, import 1, export 0.5 kWh per UTC hour.
Expected household energy is therefore 2.5 kWh per actually covered hour.
No fixture represents a physical installation or a real day-boundary observation.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import unittest
from zoneinfo import ZoneInfo

from energy_monitor_service import EnergyMonitorService, observed_balance
from test_energy_monitor import CONFIG

UTC = timezone.utc
ZONE = ZoneInfo('Europe/Budapest')


def at(value):
    return datetime.fromisoformat(value).replace(tzinfo=UTC)


def histories(first, last):
    p1, pv = [], []
    stamp = first
    while stamp <= last:
        hours = Decimal(str((stamp-first).total_seconds())) / Decimal(3600)
        local = stamp.astimezone(ZONE)
        p1.append(dict(received_at=stamp, source_time=stamp,
                       source_timestamp=local.strftime('%y%m%d%H%M%S') + ('S' if local.dst() else 'W'),
                       provenance_version=1, origin='measured', crc_validated=True,
                       invalid_fields=[], recording_mode='full',
                       field_values=dict(active_import_energy_total=100+hours,
                                         active_export_energy_total=200+hours/2,
                                         meter_serial_number='LAB-CALENDAR')))
        if stamp == first or stamp == last or (stamp-first).total_seconds() % 3600 == 0:
            pv.append(dict(ts=stamp, v_num=1000+hours*2, meta={}))
        stamp += timedelta(minutes=1)
    return p1, pv


def service(p1, pv, now):
    calls = []
    def fetch(sql, params):
        calls.append((sql, params))
        if 'join hc.device' in sql:
            return [{'id': CONFIG['pv_entity_id']}]
        if 'utility_p1_sample_with_provenance' in sql:
            return [r for r in p1 if params[1] <= r['received_at'] <= params[2]]
        if 'hc.measurement' in sql:
            return [r for r in pv if params[1] <= r['ts'] <= params[2]]
        raise AssertionError('unexpected query')
    return EnergyMonitorService(fetch, config=CONFIG, now=now).build(), calls


class CalendarAcceptanceTests(unittest.TestCase):
    def assert_energy(self, result, seconds):
        self.assertTrue(result['available'], result)
        self.assertAlmostEqual(result['period']['covered_seconds'], seconds)
        for role, rate in [('production', 2), ('grid_import', 1), ('grid_export', .5)]:
            self.assertAlmostEqual(result['channels_kwh'][role], seconds/3600*rate, places=8)
        self.assertAlmostEqual(result['house_kwh'], seconds/3600*2.5, places=8)
        self.assertAlmostEqual(result['self_consumption_ratio'], .75)
        self.assertAlmostEqual(result['self_sufficiency_ratio'], .6)

    def test_winter_day_is_24_actual_hours_and_partial_to_last_minute(self):
        first, now = at('2026-11-30T23:00:00'), at('2026-12-01T22:59:00')
        result, _ = service(*histories(first, now), now)
        self.assert_energy(result, 24*3600-60)
        self.assertEqual(result['requested_start'], first.isoformat())
        self.assertTrue(result['estimated'] and result['partial'])
        self.assertFalse(result['physical_balance_verified'])

    def test_spring_dst_day_has_23_actual_hours(self):
        first, now = at('2026-03-28T23:00:00'), at('2026-03-29T21:59:00')
        result, _ = service(*histories(first, now), now)
        self.assert_energy(result, 23*3600-60)
        self.assertEqual(result['requested_start'], first.isoformat())

    def test_autumn_dst_day_has_25_actual_hours(self):
        first, now = at('2026-10-24T22:00:00'), at('2026-10-25T22:59:00')
        result, _ = service(*histories(first, now), now)
        self.assert_energy(result, 25*3600-60)
        self.assertEqual(result['requested_start'], first.isoformat())

    def test_repeated_autumn_wall_hour_keeps_both_distinct_utc_instants(self):
        first, last = at('2026-10-25T00:30:00'), at('2026-10-25T01:30:00')
        self.assertEqual(first.astimezone(ZONE).hour, last.astimezone(ZONE).hour)
        result = observed_balance(*histories(first, last), first, last)
        self.assert_energy(result, 3600)

    def test_exact_midnight_does_not_carry_yesterday_or_invent_zero(self):
        first, midnight = at('2026-12-01T22:59:00'), at('2026-12-01T23:00:00')
        result, _ = service(*histories(first, midnight), midnight)
        self.assertEqual(result['requested_start'], midnight.isoformat())
        self.assertFalse(result['available'])
        self.assertIsNone(result['house_kwh'])
        self.assertIsNone(result['channels_kwh'])

    def test_cross_midnight_interval_is_clipped_to_current_local_day(self):
        first, now = at('2026-12-01T22:59:00'), at('2026-12-01T23:01:00')
        result, _ = service(*histories(first, now), now)
        self.assert_energy(result, 60)
        self.assertEqual(result['period']['start'], at('2026-12-01T23:00:00').timestamp())

    def test_local_new_year_uses_december_31_utc_midnight_boundary(self):
        first, now = at('2026-12-31T22:59:00'), at('2026-12-31T23:01:00')
        result, _ = service(*histories(first, now), now)
        self.assert_energy(result, 60)
        self.assertEqual(result['requested_start'], '2026-12-31T23:00:00+00:00')
        self.assertEqual(now.astimezone(ZONE).year, 2027)

    def test_leap_day_start_uses_february_28_utc(self):
        first, now = at('2028-02-28T22:59:00'), at('2028-02-28T23:01:00')
        result, _ = service(*histories(first, now), now)
        self.assert_energy(result, 60)
        self.assertEqual(result['requested_start'], '2028-02-28T23:00:00+00:00')
        self.assertEqual(now.astimezone(ZONE).day, 29)

    def test_no_current_day_pv_interval_is_unknown_even_with_current_grid(self):
        first, now = at('2026-12-01T22:58:00'), at('2026-12-01T23:02:00')
        p1, _ = histories(first, now)
        pv = [dict(ts=first, v_num=1000, meta={}),
              dict(ts=first+timedelta(minutes=1), v_num=1001, meta={})]
        result, _ = service(p1, pv, now)
        self.assertFalse(result['available'])
        self.assertIsNone(result['house_kwh'])

    def test_night_zero_counters_are_valid_when_both_endpoints_exist(self):
        first, now = at('2026-12-01T22:59:00'), at('2026-12-01T23:01:00')
        p1, pv = histories(first, now)
        for row in pv:
            row['v_num'] = 1000
        for row in p1:
            row['field_values']['active_export_energy_total'] = 200
        result, _ = service(p1, pv, now)
        self.assertTrue(result['available'])
        self.assertEqual(result['channels_kwh']['production'], 0)
        self.assertAlmostEqual(result['house_kwh'], 1/60)
        self.assertIsNone(result['self_consumption_ratio'])
        self.assertEqual(result['self_sufficiency_ratio'], 0)

    def test_overnight_pv_gap_is_not_interpolated_into_new_day(self):
        first, now = at('2026-12-01T22:59:00'), at('2026-12-01T23:01:00')
        p1, _ = histories(first, now)
        pv = [dict(ts=now-timedelta(hours=3), v_num=1000, meta={}),
              dict(ts=now, v_num=1003, meta={})]
        result, _ = service(p1, pv, now)
        self.assertFalse(result['available'])
        self.assertIsNone(result['house_kwh'])

    def test_summer_local_midnight_queries_are_bounded_in_utc(self):
        first, now = at('2026-06-30T21:59:00'), at('2026-06-30T22:01:00')
        result, calls = service(*histories(first, now), now)
        self.assert_energy(result, 60)
        self.assertEqual(result['requested_start'], '2026-06-30T22:00:00+00:00')
        self.assertEqual(calls[1][1][1], at('2026-06-30T21:54:00'))
        self.assertEqual(calls[2][1][1], at('2026-06-30T20:00:00'))
        self.assertTrue(all(sql.strip().lower().startswith('select') for sql, _ in calls))


if __name__ == '__main__':
    unittest.main()
