import os
import unittest
from datetime import datetime,timedelta,timezone
from unittest.mock import Mock,patch
from p1_phase_service import P1PhaseService,statistics,phase_limits,register_p1_phase_routes,MAX_ROWS

BASE=datetime(2026,11,16,12,tzinfo=timezone.utc)

def row(seconds,values=('1','2','3'),**extra):
    result = dict(received_at=BASE+timedelta(seconds=seconds),source_time=BASE+timedelta(seconds=seconds),
                contract_version=1,recording_mode='full',continuity_break=False,invalid_fields=[],
                meter_serial_number='one',cosem_logical_device_name='one',
                **{f'{p}_stored':True for p in ('l1','l2','l3')},**dict(zip(('l1','l2','l3'),values)))
    result.update(extra)
    return result


def analyze(rows,start=0,end=100):
    return statistics(rows,BASE.timestamp()+start,BASE.timestamp()+end,[16]*3)


class PhaseStatisticsTest(unittest.TestCase):
    def test_time_weighted_current_share_and_capacity_are_distinct(self):
        result=analyze([row(0,('2','4','8')),row(10,('4','4','4')),row(40,('1','2','3'))],end=40)
        self.assertEqual(result['covered_seconds'],40)
        self.assertEqual(result['coverage_percent'],100)
        phases=result['phases']
        self.assertEqual([p['average_current_a'] for p in phases],[3.5,4,5])
        self.assertEqual([p['peak_current_a'] for p in phases],[4,4,8])
        self.assertEqual(phases[0]['share_percent'],28)
        self.assertEqual(phases[0]['average_utilization_percent'],21.88)
        self.assertEqual(phases[2]['peak_utilization_percent'],50)

    def test_clips_start_and_never_extends_last_sample(self):
        result=analyze([row(-20),row(20),row(40)],end=100)
        self.assertEqual(result['covered_seconds'],40)
        self.assertEqual(result['coverage_percent'],40)
        self.assertEqual(result['phases'][0]['average_current_a'],1)

    def test_gap_invalid_and_missing_are_not_zero(self):
        for bad in (None,True,'NaN','1e999','-1','Infinity'):
            result=analyze([row(0),row(10,(bad,'2','3')),row(20),row(30)])
            self.assertEqual(result['covered_seconds'],10)
            self.assertEqual(result['phases'][0]['average_current_a'],1)
        self.assertEqual(analyze([row(0),row(41)])['covered_seconds'],0)
        self.assertEqual(analyze([row(0),row(10,invalid_fields=['current_phase_l1'])])['covered_seconds'],0)

    def test_idle_measurements_are_known_but_share_is_undefined(self):
        result=analyze([row(0,('0','0','0')),row(20,('0','0','0'))])
        self.assertTrue(result['no_measurable_load'])
        self.assertEqual(result['covered_seconds'],20)
        for phase in result['phases']:
            self.assertEqual(phase['average_current_a'],0)
            self.assertEqual(phase['average_utilization_percent'],0)
            self.assertIsNone(phase['share_percent'])

    def test_peaks_can_exceed_capacity_and_are_not_clamped(self):
        result=analyze([row(0,('20','0','0')),row(10,('1','1','1'))])
        self.assertEqual(result['phases'][0]['peak_utilization_percent'],125)
        self.assertEqual(result['phases'][0]['share_percent'],100)

    def test_common_coverage_excludes_incomparable_phase_intervals(self):
        result=analyze([row(0,('9',None,'0')),row(10,('1','1','1')),row(20,('1','1','1'))])
        self.assertEqual(result['covered_seconds'],10)
        self.assertEqual([p['average_current_a'] for p in result['phases']],[1,1,1])
        self.assertEqual([p['peak_current_a'] for p in result['phases']],[1,1,1])

    def test_thinned_patches_preserve_fields_only_until_their_own_expiry(self):
        patch_row=row(20,('2',None,None));patch_row.update(recording_mode='thinned',l2_stored=False,l3_stored=False)
        expired=row(45,('2',None,None));expired.update(recording_mode='thinned',l2_stored=False,l3_stored=False)
        result=analyze([row(0),patch_row,expired,row(50),row(60)])
        self.assertEqual(result['covered_seconds'],30)
        self.assertEqual(result['phases'][0]['average_current_a'],1)

    def test_continuity_identity_version_and_source_clock_break(self):
        for extra in [dict(continuity_break=True),dict(meter_serial_number='two'),dict(contract_version=99),
                      dict(source_time=BASE-timedelta(seconds=1))]:
            middle=row(10);middle.update(extra)
            self.assertEqual(analyze([row(0),middle])['covered_seconds'],0)

    def test_duplicate_receipt_has_zero_duration(self):
        result=analyze([row(0),row(0,('2','2','2')),row(10)])
        self.assertEqual(result['covered_seconds'],10)
        self.assertEqual(result['phases'][0]['average_current_a'],2)

    def test_empty_and_one_sample_have_no_average(self):
        for rows in ([],[row(10)]):
            result=analyze(rows)
            self.assertEqual(result['covered_seconds'],0)
            self.assertTrue(all(p['average_current_a'] is None for p in result['phases']))

    def test_custom_unequal_capacity(self):
        result=statistics([row(0),row(10)],BASE.timestamp(),BASE.timestamp()+10,[10,20,None])
        self.assertEqual(result['phases'][0]['average_utilization_percent'],10)
        self.assertEqual(result['phases'][1]['average_utilization_percent'],10)
        self.assertIsNone(result['phases'][2]['average_utilization_percent'])

    def test_capacity_default_is_users_3_by_16_and_invalid_config_fails(self):
        with patch.dict(os.environ,{},clear=True):self.assertEqual(phase_limits(),[16,16,16])
        for raw in ('16,16','0,16,16','NaN,16,16','1001,16,16','a,b,c'):
            with patch.dict(os.environ,{'ADA_P1_PHASE_LIMITS_A':raw}):
                with self.assertRaises(ValueError):phase_limits()

    def test_day_window_is_local_midnight_including_both_dst_days(self):
        for now,expected in [(datetime(2026,3,29,22,tzinfo=timezone.utc),0),
                             (datetime(2026,3,29,21,tzinfo=timezone.utc),22),
                             (datetime(2026,10,25,22,tzinfo=timezone.utc),24)]:
            fetch=Mock(return_value=[])
            payload=P1PhaseService(fetch,now=lambda:now).snapshot('day')
            self.assertEqual((now-datetime.fromisoformat(payload['start'])).total_seconds()/3600,expected)
            self.assertEqual(fetch.call_args.args[1][1],now)
            self.assertIn('limit %s',fetch.call_args.args[0])

    def test_rolling_window_and_bound(self):
        fetch=Mock(return_value=[])
        payload=P1PhaseService(fetch,now=lambda:BASE).snapshot()
        self.assertEqual(payload['period'],'24h')
        self.assertEqual(payload['start'],(BASE-timedelta(days=1)).isoformat())
        self.assertEqual(fetch.call_args.args[1][-1],MAX_ROWS+1)
        with self.assertRaises(ValueError):P1PhaseService(fetch).snapshot('year')
        with self.assertRaises(ValueError):P1PhaseService(Mock(return_value=[{}]*(MAX_ROWS+1))).snapshot()


class PhaseRouteTest(unittest.TestCase):
    def test_read_only_route_period_refresh_and_no_store(self):
        from flask import Flask
        app=Flask(__name__);callback=Mock(return_value={'ok':True,'period':'day'})
        register_p1_phase_routes(app,get_payload=callback)
        client=app.test_client();response=client.get('/api/utility/p1/phases?period=day&refresh=1')
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.headers['Cache-Control'],'no-store')
        callback.assert_called_once_with('day',True)
        self.assertEqual(client.post('/api/utility/p1/phases').status_code,405)
        callback.reset_mock()
        self.assertEqual(client.get('/api/utility/p1/phases?period=year').status_code,400)
        callback.assert_not_called()

    def test_errors_do_not_expose_database_or_config_details(self):
        from flask import Flask
        app=Flask(__name__)
        register_p1_phase_routes(app,get_payload=Mock(side_effect=Exception('private-database-credentials')))
        response=app.test_client().get('/api/utility/p1/phases')
        self.assertEqual(response.status_code,503)
        self.assertNotIn('private',response.get_data(as_text=True))

class ReaderV2PhaseTest(unittest.TestCase):
    def test_v2_current_fields_preserve_statistics_across_contract_upgrade(self):
        result=analyze([row(0),row(10,contract_version=2),row(20,contract_version=2)],end=20)
        self.assertEqual(result['covered_seconds'],20)
        self.assertEqual(result['phases'][0]['average_current_a'],1)
