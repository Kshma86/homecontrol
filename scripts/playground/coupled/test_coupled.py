import copy
from datetime import datetime,timezone
from pathlib import Path
import sys
import unittest
sys.path.extend([str(Path(__file__).parent.parent/'window'),str(Path(__file__).parent.parent/'history')])
from coupled_engine import ReplayEngine


def snapshot(events,end=1150):
    return dict(start=1000,end=end,binding_verified=True,primary_role_verified=True,
        config=dict(fan=dict(fan_on_w=50,fan_off_w=20,fan_on_seconds=5,fan_off_seconds=5),
                    window=dict(open_delay_seconds=10,close_delay_seconds=10)),raw_rows=len(events),
        points=[dict(seed=at<1000,retained=False,sample=dict(metric=kind,value=value,
            measured_at=datetime.fromtimestamp(at,timezone.utc).isoformat(),source_ref=f'{i:064x}',archive_sha256='b'*64))
            for i,(at,kind,value) in enumerate(sorted(events))])


def run(s):
    e=ReplayEngine(s);rows=[]
    for point in s['points']:rows+=e.step(point)
    rows+=e.finish()
    return e.report(),rows


class CoupledTests(unittest.TestCase):
    def test_primary_opening_is_exempt_only_after_confirmed_extractor_on(self):
        report,rows=run(snapshot([(990,'contact',0),(995,'power',100)]))
        self.assertTrue(any(r['profile']=='extractor' and r['desired'] and r['at']==1005 for r in rows))
        self.assertTrue(any(r['profile']=='coordinated' and r['desired'] and r['primary_exempt'] for r in rows))
        self.assertEqual(report['policies']['window_only']['on_seconds'],0)
        self.assertGreater(report['policies']['coordinated']['on_seconds'],0)

    def test_extractor_off_removes_exemption_and_climate_stops_after_window_delay(self):
        report,rows=run(snapshot([(990,'contact',0),(995,'power',100),(1080,'power',0)]))
        self.assertTrue(any(r['profile']=='extractor' and not r['desired'] and r['at']==1085 for r in rows))
        self.assertTrue(any(r['profile']=='coordinated' and not r['desired'] and r['at']==1095 for r in rows))

    def test_stale_power_or_retained_power_cannot_grant_exemption(self):
        for retained in (True,None):
            s=snapshot([(990,'contact',0),(995,'power',100)]);s['points'][1]['retained']=retained
            report,rows=run(s);self.assertFalse(any(r['desired'] for r in rows))
        report,rows=run(snapshot([(990,'contact',0),(995,'power',100)],end=1400))
        self.assertTrue(any(r['reason']=='power_unknown_lab_guard' for r in rows))
        self.assertLess(report['power_coverage_percent'],100)

    def test_closed_window_allows_both_and_unknown_contact_allows_neither(self):
        report,rows=run(snapshot([(990,'contact',1),(995,'power',0)]))
        self.assertEqual(report['policies']['coordinated']['on_seconds'],150)
        self.assertEqual(report['policies']['window_only']['on_seconds'],150)
        s=snapshot([(990,'contact',1),(995,'power',100)]);s['points'][0]['retained']=None
        report,rows=run(s);self.assertFalse(any(r['desired'] for r in rows if r['profile']!='extractor'))

    def test_bound_inputs_required_and_original_events_preserved(self):
        s=snapshot([(990,'contact',0),(995,'power',100),(1090,'contact',1)])
        before=copy.deepcopy(s);report,rows=run(s);self.assertEqual(s,before)
        self.assertEqual([r['at'] for r in report['timeline']],[990,995,1090])
        s['binding_verified']=False
        with self.assertRaises(ValueError):run(s)

    def test_cleanup_is_excluded_and_all_three_models_end_off(self):
        report,rows=run(snapshot([(990,'contact',0),(995,'power',100)]))
        self.assertEqual([r['reason'] for r in rows[-3:]],['cleanup']*3)
        self.assertFalse(any(r['desired'] for r in rows[-3:]))
        self.assertEqual(report['policies']['extractor']['transitions'],1)

    def test_duplicate_and_reordered_inputs_rejected(self):
        s=snapshot([(990,'contact',0),(995,'power',100)]);e=ReplayEngine(s);e.step(s['points'][0])
        with self.assertRaises(ValueError):e.step(s['points'][0])
        s['points'].reverse()
        with self.assertRaises(ValueError):run(s)


if __name__=='__main__':unittest.main(verbosity=2)
