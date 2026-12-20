import copy
from datetime import datetime, timezone
import unittest
from window_engine import ReplayEngine, validate_request


def snapshot(events, end=1100):
    return dict(start=1000, end=end, config=dict(open_delay_seconds=20, close_delay_seconds=10),
        raw_rows=len(events), points=[dict(seed=at<1000, retained=False,
            sample=dict(metric='contact', value=int(closed), measured_at=datetime.fromtimestamp(at,timezone.utc).isoformat(),
                        source_ref=f'{i:064x}',archive_sha256='b'*64)) for i,(at,closed) in enumerate(events)])


def run(value):
    engine=ReplayEngine(value);rows=[]
    for point in value['points']:rows+=engine.step(point)
    rows+=engine.finish()
    return engine.report(),rows


class WindowTests(unittest.TestCase):
    def test_exact_delays_stop_and_restore_virtual_climate(self):
        report,rows=run(snapshot([(900,True),(1010,False),(1040,True)]))
        base=[(r['at'],r['desired']) for r in rows if r['profile']=='baseline' and r['reason']!='cleanup']
        self.assertEqual(base,[(1000,True),(1030,False),(1050,True)])
        self.assertEqual(report['policies']['baseline']['on_seconds'],80)
        self.assertEqual(report['policies']['immediate']['on_seconds'],70)

    def test_short_opening_is_filtered_by_archived_delay(self):
        report,rows=run(snapshot([(900,True),(1010,False),(1015,True)]))
        self.assertEqual(report['policies']['baseline']['on_seconds'],100)
        self.assertEqual(report['policies']['immediate']['on_seconds'],95)

    def test_unknown_retained_event_blocks_initial_on_and_recovery_waits(self):
        value=snapshot([(900,True),(1030,True)]);value['points'][0]['retained']=True
        report,rows=run(value)
        self.assertEqual(report['known_seconds'],70)
        self.assertEqual(report['policies']['baseline']['on_seconds'],60)
        self.assertTrue(all(not r['desired'] or r['at']>=1030 for r in rows))

    def test_missing_metadata_is_unknown_instead_of_trusted(self):
        value=snapshot([(900,True)]);value['points'][0]['retained']=None
        report,rows=run(value)
        self.assertEqual(report['unknown_metadata_points'],1)
        self.assertEqual(report['known_seconds'],0)
        self.assertFalse(any(r['desired'] for r in rows))

    def test_without_initial_event_time_before_first_event_is_unknown(self):
        report,rows=run(snapshot([(1020,True)]))
        self.assertEqual(report['unknown_seconds'],20)
        self.assertEqual(report['policies']['baseline']['on_seconds'],70)

    def test_no_contact_downsampling_or_invented_measured_timestamps(self):
        value=snapshot([(900,True),(1010.25,False),(1040.75,True)])
        before=copy.deepcopy(value);report,rows=run(value)
        self.assertEqual(value,before)
        self.assertEqual([r['at'] for r in report['timeline']],[900,1010.25,1040.75])
        self.assertEqual(report['raw_rows'],3)

    def test_repeated_out_of_order_future_and_nonboolean_event_rejected(self):
        value=snapshot([(900,True),(1010,False)]);engine=ReplayEngine(value)
        engine.step(value['points'][0])
        with self.assertRaises(ValueError):engine.step(value['points'][0])
        for events in [[(1010,True),(1009,False)],[(1100,False)]]:
            with self.assertRaises(ValueError):run(snapshot(events))
        value=snapshot([(900,True)]);value['points'][0]['sample']['value']=2
        with self.assertRaises(ValueError):run(value)

    def test_request_limits_and_cleanup_are_explicit(self):
        for args in [(True,1100),(1000,22601),(1000,1000)]:
            with self.assertRaises(ValueError):validate_request(*args)
        report,rows=run(snapshot([(900,True)]))
        self.assertEqual(report['policies']['baseline']['transitions'],1)
        self.assertTrue(all(not r['desired'] and r['reason']=='cleanup' for r in rows[-2:]))
        self.assertFalse(report['physical_execution'])


if __name__=='__main__':unittest.main(verbosity=2)
