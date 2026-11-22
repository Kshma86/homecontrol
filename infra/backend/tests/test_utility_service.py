from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
from decimal import Decimal
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from utility_service import (UtilityError, aggregate, amount, intervals_for, meter_report,
                             period_bounds, reminder, validate_sequence)


def reading(day, value, replacement=False, closing=None, id=1):
    return dict(id=id, meter_id=1, read_on=date.fromisoformat(day), value=Decimal(str(value)),
                is_replacement=replacement, previous_final_value=Decimal(str(closing)) if closing is not None else None,
                note='')


METER = dict(id=1, name='Villanyóra', kind='electricity', register='Vételezés', serial='',
             billing_month=8, billing_day=1, reminder_enabled=True, reminder_day=15)


class UtilityCalculationsTest(unittest.TestCase):
    def test_gas_alert_starts_at_six_and_persists_until_reading(self):
        meter = {**METER, 'kind': 'gas', 'reminder_day': 9}
        rows = [reading('2026-10-21', 100)]
        zone = ZoneInfo('Europe/Budapest')
        for stamp, due in [(datetime(2026, 11, 8, 12, tzinfo=zone), False),
                           (datetime(2026, 11, 9, 5, 59, tzinfo=zone), False),
                           (datetime(2026, 11, 9, 6, tzinfo=zone), True),
                           (datetime(2026, 11, 30, 23, tzinfo=zone), True),
                           (datetime(2026, 12, 8, 5, tzinfo=zone), True)]:
            with self.subTest(stamp=stamp):
                self.assertEqual(reminder(meter, rows, stamp.date(), stamp)['due'], due)
        saved = rows + [reading('2026-11-10', 120, id=2)]
        self.assertFalse(reminder(meter, saved, date(2026, 11, 10), datetime(2026, 11, 10, 8, tzinfo=zone))['due'])
        self.assertTrue(reminder(meter, saved, date(2026, 12, 9), datetime(2026, 12, 9, 6, tzinfo=zone))['due'])

    def test_overdue_gas_alert_is_not_hidden_before_six_next_month(self):
        meter = {**METER, 'kind': 'gas', 'reminder_day': 9}
        stamp = datetime(2026, 12, 9, 5, tzinfo=ZoneInfo('Europe/Budapest'))
        self.assertTrue(reminder(meter, [reading('2026-10-21', 100)], stamp.date(), stamp)['due'])

    def test_gas_alert_converts_utc_to_budapest_in_summer_and_winter(self):
        meter = {**METER, 'kind': 'gas', 'reminder_day': 9}
        for month, utc_hour in ((7, 4), (11, 5)):
            rows = [reading(f'2026-{month:02d}-01', 100)]
            before = datetime(2026, month, 9, utc_hour - 1, 59, tzinfo=timezone.utc)
            at_six = datetime(2026, month, 9, utc_hour, tzinfo=timezone.utc)
            self.assertFalse(reminder(meter, rows, before.date(), before)['due'])
            self.assertTrue(reminder(meter, rows, at_six.date(), at_six)['due'])

    def test_electricity_alert_disabled_even_if_unread(self):
        self.assertEqual(reminder({**METER, 'reminder_enabled': False}, [], date(2026, 11, 10)),
                         {'due': False, 'next_on': None})

    def test_export_history_does_not_bridge_unknown_meter_replacement(self):
        rows = [reading('2026-01-01', 100), reading('2026-02-01', 0, True, 150, 2), reading('2026-03-01', 20, id=3)]
        rows[0]['export_value'] = Decimal(300)
        rows[2]['export_value'] = Decimal(10)
        validate_sequence(rows, 'export_value', 'previous_final_export_value')
        self.assertEqual(intervals_for(rows, 'export_value', 'previous_final_export_value'), [])

    def test_decimal_comma_zero_precision_and_invalid_values(self):
        self.assertEqual(amount('12,345'), Decimal('12.345'))
        self.assertEqual(amount(0), Decimal(0))
        for value in (True, None, '', [], 'NaN', 'Infinity', '-1', '0.0001', '10000000000000'):
            with self.subTest(value=value), self.assertRaises(UtilityError):
                amount(value)

    def test_exact_interval_and_zero_are_measured_not_missing(self):
        rows = [reading('2026-01-01', 100), reading('2026-02-01', 100, id=2)]
        report = meter_report(METER, rows, 'month', date(2026, 1, 15), date(2026, 11, 10))['report']
        self.assertEqual(report['value'], 0)
        self.assertEqual(report['covered_days'], 31)
        self.assertEqual(report['missing_days'], 0)
        self.assertFalse(report['estimated'])

    def test_single_reading_never_implies_zero_consumption(self):
        report = meter_report(METER, [reading('2026-01-15', 100)], 'month', date(2026, 1, 15), date(2026, 2, 1))['report']
        self.assertIsNone(report['value'])
        self.assertIsNone(report['daily_average'])
        self.assertEqual(report['missing_days'], 31)

    def test_irregular_readings_split_months_and_label_estimates(self):
        intervals = intervals_for([reading('2026-01-16', 100), reading('2026-02-15', 400, id=2)])
        january = aggregate(intervals, date(2026, 1, 1), date(2026, 2, 1))
        february = aggregate(intervals, date(2026, 2, 1), date(2026, 3, 1))
        self.assertEqual(january['value'], 160)
        self.assertEqual(february['value'], 140)
        self.assertTrue(january['estimated'])
        self.assertTrue(february['estimated'])
        self.assertEqual(january['covered_days'] + february['covered_days'], 30)
        self.assertFalse(aggregate(intervals, date(2026, 1, 1), date(2026, 3, 1))['estimated'])

    def test_no_extrapolation_after_last_reading(self):
        rows = [reading('2026-01-01', 100), reading('2026-02-01', 131, id=2)]
        report = meter_report(METER, rows, 'year', date(2026, 11, 10), date(2026, 11, 10))['report']
        self.assertEqual(report['value'], 31)
        self.assertEqual(report['covered_days'], 31)
        self.assertEqual(report['missing_days'], 282)
        self.assertIsNone(report['monthly'][2]['value'])

    def test_replacement_counts_old_final_then_starts_new_register(self):
        rows = [reading('2026-01-01', 100), reading('2026-02-01', 5, True, 150, 2), reading('2026-03-01', 25, id=3)]
        validate_sequence(rows)
        intervals = intervals_for(rows)
        self.assertEqual([i['value'] for i in intervals], [Decimal(50), Decimal(20)])
        self.assertEqual(aggregate(intervals, date(2026, 1, 1), date(2026, 3, 1))['value'], 70)
        # Deleting the replacement would silently corrupt the later delta.
        with self.assertRaises(UtilityError):
            validate_sequence([rows[0], rows[2]])

    def test_backdated_reading_checked_against_both_neighbors(self):
        rows = [reading('2026-01-01', 100), reading('2026-03-01', 200, id=2)]
        validate_sequence(rows + [reading('2026-02-01', 150, id=3)])
        for value in (99, 201):
            with self.assertRaises(UtilityError):
                validate_sequence(rows + [reading('2026-02-01', value, id=3)])
        with self.assertRaises(UtilityError) as duplicate:
            validate_sequence(rows + [reading('2026-01-01', 100, id=3)])
        self.assertEqual(duplicate.exception.status, 409)

    def test_first_reading_cannot_be_replacement(self):
        with self.assertRaises(UtilityError):
            validate_sequence([reading('2026-02-01', 0, True, 100)])

    def test_billing_year_can_span_calendar_years(self):
        self.assertEqual(period_bounds('billing', date(2026, 7, 31), METER, [], date(2026, 11, 10)),
                         (date(2025, 8, 1), date(2026, 8, 1)))
        self.assertEqual(period_bounds('billing', date(2026, 8, 1), METER, [], date(2026, 11, 10)),
                         (date(2026, 8, 1), date(2027, 8, 1)))

    def test_leap_day_anniversary_clamps_and_keeps_original_day(self):
        meter = {**METER, 'billing_month': 2, 'billing_day': 29}
        self.assertEqual(period_bounds('billing', date(2023, 3, 1), meter, [], date(2026, 11, 10)),
                         (date(2023, 2, 28), date(2024, 2, 29)))

    def test_reminder_month_end_and_reading_clears_current_cycle(self):
        meter = {**METER, 'reminder_day': 31}
        self.assertTrue(reminder(meter, [], date(2026, 2, 28))['due'])
        rows = [reading('2026-02-28', 0)]
        self.assertEqual(reminder(meter, rows, date(2026, 2, 28)), {'due': False, 'next_on': '2026-03-31'})
        self.assertFalse(reminder(meter, rows, date(2026, 3, 30))['due'])
        self.assertTrue(reminder(meter, rows, date(2026, 3, 31))['due'])

    def test_reminder_reading_before_due_does_not_clear_due(self):
        self.assertTrue(reminder(METER, [reading('2026-11-14', 100)], date(2026, 11, 15))['due'])
        self.assertFalse(reminder(METER, [reading('2026-11-15', 100)], date(2026, 11, 15))['due'])
        self.assertFalse(reminder({**METER, 'reminder_enabled': False}, [], date(2026, 11, 15))['due'])


if __name__ == '__main__':
    unittest.main()
