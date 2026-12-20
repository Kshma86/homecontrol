import copy
from datetime import datetime,timezone
from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).absolute().parent.parent
sys.path[:0]=[str(ROOT/'history'),str(ROOT/'window')]
from daily_engine import ReplayEngine,PROFILES

def snapshot(events,end=1600,openings=None):
    points=[dict(channel=channel,seed=at<1000,retained=False,sample=dict(metric='power' if channel=='extractor' else 'contact',value=value,
        measured_at=datetime.fromtimestamp(at,timezone.utc).isoformat(),source_ref=f'{i:064x}',archive_sha256='b'*64)) for i,(at,channel,value) in enumerate(events)]
    points.sort(key=lambda p:(p['sample']['measured_at'],p['sample']['metric'],p['channel']))
    return dict(start=1000,end=end,points=points,raw_rows=len(points),binding_verified=True,primary_role_verified=True,
        openings=openings or {'opening-1':'primary'},config=dict(fan=dict(fan_on_w=50,fan_off_w=20,fan_on_seconds=5,fan_off_seconds=5),
        window=dict(open_delay_seconds=10,close_delay_seconds=10)))
def run(s,checkpoints=()):
    e=ReplayEngine(s)
    for p in s['points']:
        for at in checkpoints:
            if e.clock<at<float(datetime.fromisoformat(p['sample']['measured_at']).timestamp()):e.advance_to(at)
        e.step(p)
    for at in checkpoints:
        if e.clock<at<s['end']:e.advance_to(at)
    e.finish();return e.report(),e.decisions

class DailyTests(unittest.TestCase):
    def test_primary_exemption_and_higher_threshold_difference(self):
        r,rows=run(snapshot([(990,'opening-1',0),(995,'extractor',60)]))
        self.assertGreater(r['policies']['baseline_climate']['on_seconds'],0)
        self.assertEqual(r['policies']['higher_threshold_climate']['on_seconds'],0)
        self.assertTrue(any(x['primary_exempt'] and x['desired'] for x in rows))
    def test_secondary_window_never_exempt(self):
        s=snapshot([(990,'opening-1',0),(990,'opening-2',0),(995,'extractor',100)],openings={'opening-1':'primary','opening-2':'secondary'})
        r,rows=run(s)
        self.assertFalse(any(x['desired'] for x in rows if x['profile'].endswith('_climate')))
    def test_simultaneous_close_open_does_not_create_transient_command(self):
        s=snapshot([(990,'opening-1',0),(990,'opening-2',1),(995,'extractor',0),
                    (1100,'opening-1',1),(1100,'opening-2',0)],openings={'opening-1':'primary','opening-2':None})
        _,rows=run(s)
        self.assertFalse(any(x['desired'] for x in rows if x['profile'].endswith('_climate')))
    def test_all_seeds_loaded_before_initial_command(self):
        s=snapshot([(990,'opening-1',1),(995,'opening-2',0),(999,'extractor',0)],openings={'opening-1':'primary','opening-2':None})
        _,rows=run(s);self.assertFalse(any(x['desired'] for x in rows))
    def test_stale_retained_and_unknown_cannot_grant_exemption(self):
        for retained in (True,None):
            s=snapshot([(990,'opening-1',0),(995,'extractor',100)]);s['points'][1]['retained']=retained
            _,rows=run(s);self.assertFalse(any(x['desired'] for x in rows))
        r,rows=run(snapshot([(990,'opening-1',0),(995,'extractor',100)]))
        self.assertTrue(any(x['reason']=='power_unknown_lab_guard' for x in rows))
        self.assertLess(r['power_coverage_percent'],100)
    def test_unknown_secondary_blocks_despite_active_fan(self):
        s=snapshot([(990,'opening-1',0),(991,'opening-2',1),(995,'extractor',100)],openings={'opening-1':'primary','opening-2':None})
        s['points'][1]['retained']=None
        r,rows=run(s);self.assertEqual(r['coverage_percent'],0)
        self.assertFalse(any(x['desired'] for x in rows if x['profile'].endswith('_climate')))
    def test_one_day_continuity_matches_arbitrary_checkpoints(self):
        s=snapshot([(990,'opening-1',1),(995,'extractor',0),(22598,'opening-1',0),
                    (22601,'extractor',100),(22700,'opening-1',1),(40000,'extractor',0)],end=87400)
        expected=run(s);actual=run(s,checkpoints=(22600,44200,65800))
        self.assertEqual(expected,actual)
        self.assertEqual(len([r for r in actual[1] if r['reason']=='cleanup']),6)
    def test_full_day_with_more_than_old_120_points(self):
        s=snapshot([(990,'opening-1',1)]+[(995+i*300,'extractor',0) for i in range(289)],end=87400)
        before=copy.deepcopy(s);r,rows=run(s)
        self.assertEqual(r['samples'],290);self.assertEqual(s,before)
        self.assertEqual(r['policies']['baseline_climate']['on_seconds'],86400)
        self.assertTrue(all(x['final_off'] for x in r['policies'].values()))
    def test_delayed_vs_immediate_reacts_at_expected_time(self):
        _,rows=run(snapshot([(990,'opening-1',1),(995,'extractor',0),(1100,'opening-1',0)]))
        stops={x['profile']:x['at'] for x in rows if not x['desired'] and x['reason']!='cleanup'}
        self.assertEqual(stops['immediate_climate'],1100)
        self.assertEqual(stops['baseline_climate'],1110)
    def test_duplicate_unordered_unknown_and_missing_series_rejected(self):
        s=snapshot([(990,'opening-1',1),(995,'extractor',0)])
        for mutate in (lambda x:x['points'].reverse(),lambda x:x['points'].append(x['points'][-1]),lambda x:x['openings'].update({'opening-2':'primary'}),lambda x:x['points'][0].update(channel='foreign')):
            bad=copy.deepcopy(s);mutate(bad)
            with self.assertRaises(ValueError):ReplayEngine(bad)
    def test_thirteen_openings_and_missing_contact_are_kept_unknown(self):
        openings={'opening-'+str(i):'primary' if i==1 else None for i in range(1,14)}
        s=snapshot([(990,'opening-1',1),(995,'extractor',100)],openings=openings)
        r,rows=run(s)
        self.assertEqual(r['opening_count'],13);self.assertEqual(r['contact_coverage_percent'],0)
        self.assertFalse(any(x['desired'] for x in rows if x['profile'].endswith('_climate')))
    def test_skip_input_and_incomplete_finish_rejected(self):
        s=snapshot([(990,'opening-1',1),(995,'extractor',0),(1200,'extractor',100)]);e=ReplayEngine(s)
        with self.assertRaises(ValueError):e.advance_to(1300)
        with self.assertRaises(ValueError):e.finish()
    def test_explicit_bounds_and_capacity_no_truncated_success(self):
        s=snapshot([(990,'opening-1',1),(995,'extractor',0)],end=87401)
        with self.assertRaises(ValueError):ReplayEngine(s)
        s['end']=1600;e=ReplayEngine(s)
        for p in s['points']:e.step(p)
        e.decisions=[dict(profile='baseline_fan')]*240
        with self.assertRaises(ValueError):e.record('baseline_fan',True,'test')

if __name__=='__main__':unittest.main(verbosity=2)
