import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from play_schedule import validate_schedule, scheduled_on, next_transition, desired_state

TZ = ZoneInfo('Europe/Budapest')
def stamp(text):
    return datetime.fromisoformat(text).replace(tzinfo=TZ)
def week():
    return [{'day':day,'enabled':True,'start':'16:00','end':'20:00'} for day in range(7)]

class WeeklyScheduleTest(unittest.TestCase):
    def test_independent_daily_times_and_disabled_day(self):
        schedule=week();schedule[4].update(start='18:00',end='23:00');schedule[5]['enabled']=False
        for text,expected in [('2026-11-26T17:00',True),('2026-11-27T17:00',False),
            ('2026-11-27T18:00',True),('2026-11-27T23:00',False),('2026-11-28T18:00',False)]:
            with self.subTest(text=text):self.assertEqual(scheduled_on(schedule,stamp(text)),expected)

    def test_overnight_uses_previous_day_even_when_today_disabled(self):
        schedule=week();schedule[6].update(start='22:00',end='02:00');schedule[0]['enabled']=False
        self.assertTrue(scheduled_on(schedule,stamp('2026-11-30T01:59')))
        self.assertFalse(scheduled_on(schedule,stamp('2026-11-30T02:00')))
        self.assertFalse(scheduled_on(schedule,stamp('2026-11-30T18:00')))

    def test_manual_override_expires_at_next_real_transition_and_survives_reload(self):
        schedule=week();now=stamp('2026-11-27T17:00')
        until=next_transition(schedule,now)
        self.assertEqual(until,stamp('2026-11-27T20:00'))
        row={'weekly_schedule':schedule,'manual_value':False,'manual_until':until}
        self.assertFalse(desired_state(dict(row),now))
        self.assertFalse(desired_state(row,until))
        row.update(manual_value=True,manual_until=stamp('2026-11-27T16:00'))
        self.assertTrue(desired_state(row,stamp('2026-11-27T15:59')))
        self.assertTrue(desired_state(row,stamp('2026-11-27T16:00')))
        self.assertFalse(desired_state(row,stamp('2026-11-27T20:00')))
        row['manual_until']=None
        self.assertTrue(desired_state(row,stamp('2026-11-27T21:00')))

    def test_manual_on_outside_window_stops_at_next_scheduled_start(self):
        schedule=week();now=stamp('2026-11-27T21:00')
        until=next_transition(schedule,now)
        self.assertEqual(until,stamp('2026-11-28T16:00'))
        row={'weekly_schedule':schedule,'manual_value':True,'manual_until':until}
        self.assertTrue(desired_state(row,now))
        self.assertTrue(desired_state(row,until))
        self.assertFalse(desired_state(row,until+timedelta(hours=4)))

    def test_overlaps_and_adjacent_days_do_not_create_false_transition(self):
        schedule=week();schedule[4].update(start='18:00',end='10:00');schedule[5].update(start='09:00',end='12:00')
        self.assertEqual(next_transition(schedule,stamp('2026-11-28T08:00')),stamp('2026-11-28T12:00'))
        schedule[5]['start']='10:00'
        self.assertEqual(next_transition(schedule,stamp('2026-11-28T08:00')),stamp('2026-11-28T12:00'))

    def test_sparse_week_and_summer_winter_clock(self):
        schedule=week()
        for row in schedule:row['enabled']=row['day']==6
        self.assertEqual(next_transition(schedule,stamp('2026-11-30T08:00')),stamp('2026-12-06T16:00'))
        for text in ['2026-12-01T17:00','2027-06-01T17:00']:
            self.assertTrue(scheduled_on(week(),stamp(text)))
        for row in schedule:row['enabled']=False
        self.assertIsNone(next_transition(schedule,stamp('2026-11-30T08:00')))

    def test_seven_complete_unique_valid_rows_required(self):
        self.assertEqual(validate_schedule(list(reversed(week()))),week())
        for value in [None,[],week()[:-1],week()+[week()[0]],
            [{**row,'day':0} for row in week()],
            [{**row,'enabled':1} for row in week()],
            [{**row,'start':'25:00'} for row in week()],
            [{**row,'end':row['start']} for row in week()]]:
            with self.subTest(value=value),self.assertRaises(ValueError):validate_schedule(value)
