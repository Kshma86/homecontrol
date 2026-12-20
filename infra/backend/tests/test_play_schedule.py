import sys, unittest
from pathlib import Path
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo
from unittest.mock import Mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests import test_power_wall_service as power_wall_tests

class PlayScheduleTest(unittest.TestCase):
    def service(self):
        service=power_wall_tests.PowerWallServiceTest().service()
        service.publish_switch=Mock(return_value=(True,'ok','topic',{}))
        service.execute_one=Mock(return_value={'entity_id':4})
        service.command_entity=Mock(return_value={'entity_id':4})
        return service

    def test_day_and_overnight_boundaries(self):
        s=self.service()
        for start,end,points in [
          (time(17),time(23),[(time(16,59),False),(time(17),True),(time(22,59),True),(time(23),False)]),
          (time(18),time(1),[(time(17,59),False),(time(18),True),(time(0,59),True),(time(1),False)])]:
            for stamp,wanted in points:
                self.assertEqual(s.is_time_in_window(stamp,start,end),wanted)
        # Winter and summer both use the user's Budapest wall clock.
        for stamp in ['2026-12-01T17:00','2027-06-01T17:00']:
            now=datetime.fromisoformat(stamp).replace(tzinfo=ZoneInfo('Europe/Budapest'))
            self.assertTrue(s.is_time_in_window(now.time(),time(17),time(23)))

    def test_reconcile_after_restart_and_no_duplicate_command_after_feedback(self):
        s=self.service();now=datetime(2026,12,1,18,tzinfo=ZoneInfo('Europe/Budapest'))
        row={'entity_id':4,'status':'online','switch_bool':False}
        s.window_scheduler_tick(row,now,True)
        s.publish_switch.assert_called_once_with(row,True,'homecontrol-power-wall-window')
        self.assertIn('schedule_on',s.execute_one.call_args.args[1])
        s.publish_switch.reset_mock()
        row['switch_bool']=True;s.window_scheduler_tick(row,now,True)
        s.publish_switch.assert_not_called()
        s.window_scheduler_tick(row,now,False)
        s.publish_switch.assert_called_once_with(row,False,'homecontrol-power-wall-window')

    def test_missing_or_offline_feedback_and_retry_throttle(self):
        s=self.service();now=datetime.now(ZoneInfo('Europe/Budapest'))
        for row in [
            {'status':'offline','switch_bool':False},
            {'status':'online','switch_bool':None},
            {'status':'online','switch_bool':False,'last_action_at':now-timedelta(seconds=10)}]:
            s.window_scheduler_tick(row,now,True)
        s.publish_switch.assert_not_called()
        row={'entity_id':4,'status':'online','switch_bool':False,'last_action_at':now-timedelta(seconds=31)}
        s.publish_switch.return_value=(False,'mqtt failed','topic',{})
        s.window_scheduler_tick(row,now,True)
        self.assertIn('mqtt failed',s.execute_one.call_args.args[1])

    def test_window_policy_persists_mode_and_rejects_equal_times(self):
        s=self.service()
        for data in [{'enabled':True,'mode':'window','window_start':'17:00','window_end':'17:00'},
                     {'enabled':True,'mode':'other'},
                     {'enabled':True,'mode':'window','window_start':'xx'}]:
            with self.assertRaises(ValueError):s.set_scheduler_policy(4,data)
        s.execute_one.assert_not_called()
        s.set_scheduler_policy(4,{'enabled':False,'mode':'window','window_start':'17:00','window_end':'23:00'})
        sql,args=s.execute_one.call_args_list[0].args
        self.assertEqual(sql.count('%s'),len(args))
        self.assertIn('window',args)
        s.publish_switch.assert_not_called()

    def test_window_tick_does_not_enter_random_session_logic(self):
        s=self.service()
        s.scheduler_rows=Mock(return_value=[{'entity_id':4,'scheduler_mode':'window',
           'status':'online','switch_bool':True,'scheduler_window_start':time(0),'scheduler_window_end':time(23,59)}])
        s.window_scheduler_tick=Mock()
        s.scheduler_tick()
        s.window_scheduler_tick.assert_called_once()
        s.execute_one.assert_not_called()

    def test_selected_days_and_overnight_week_boundary(self):
        s=self.service()
        row={'scheduler_window_start':time(18),'scheduler_window_end':time(1), 'scheduler_weekdays':[4,6]}
        for stamp,wanted in [
            ('2026-11-27T17:59',False), ('2026-11-27T18:00',True),
            ('2026-11-28T00:59',True), ('2026-11-28T01:00',False),
            ('2026-11-28T18:00',False), ('2026-11-29T00:30',False),
            ('2026-11-29T18:00',True), ('2026-11-30T00:59',True),
            ('2026-11-30T01:00',False), ('2026-11-30T18:00',False)]:
            with self.subTest(stamp=stamp):
                now=datetime.fromisoformat(stamp).replace(tzinfo=ZoneInfo('Europe/Budapest'))
                self.assertEqual(s.is_scheduled_window(row,now),wanted)
        row.update(scheduler_window_start=time(16),scheduler_window_end=time(20))
        for stamp,wanted in [('2026-11-27T16:00',True),('2026-11-27T20:00',False),('2026-11-28T18:00',False)]:
            self.assertEqual(s.is_scheduled_window(row,datetime.fromisoformat(stamp)),wanted)
        row.pop('scheduler_weekdays')
        self.assertTrue(s.is_scheduled_window(row,datetime(2026,11,28,18)))

    def test_unselected_day_reconciles_on_socket_to_off(self):
        s=self.service()
        # No weekday selected means no desired ON window, regardless of wall time.
        row={'entity_id':4,'scheduler_mode':'window','status':'online','switch_bool':True,
             'scheduler_window_start':time(0),'scheduler_window_end':time(23,59),
             'scheduler_weekdays':[]}
        s.scheduler_rows=Mock(return_value=[row])
        s.scheduler_tick()
        s.publish_switch.assert_called_once_with(row,False,'homecontrol-power-wall-window')
