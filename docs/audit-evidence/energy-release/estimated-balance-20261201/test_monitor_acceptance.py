import copy
import importlib.util
from pathlib import Path
import unittest
spec=importlib.util.spec_from_file_location('monitor_release',Path(__file__).with_name('release.py'))
release=importlib.util.module_from_spec(spec);spec.loader.exec_module(release)
class AcceptanceTests(unittest.TestCase):
    def data(self):
        return dict(schema='hc.energy.monitor.balance.v1',available=True,state='available',estimated=True,partial=True,
                    physical_balance_verified=False,time_basis='common_receipt_observation_intervals',window='day',
                    generated_at='2026-12-01T10:01:00+00:00',requested_start='2026-11-30T23:00:00+00:00',
                    period=dict(start=1796119200,end=1796119220,covered_seconds=20,partial=True),
                    channels_kwh=dict(production=0,grid_import=0,grid_export=0),house_kwh=0,
                    configuration=dict(topology='grid_pv_no_storage',revision='c1',boundary_id='test'),
                    self_consumption_ratio=None,self_sufficiency_ratio=None)
    def test_numeric_zero_is_valid_estimate_without_physical_promotion(self):
        d=self.data();r=release.acceptable_monitor(d,now=1796119260)
        self.assertEqual(r['house_kwh'],0);self.assertFalse(r['physical_balance_verified'])
    def test_semantically_bad_http200_is_rejected(self):
        for mutate in [lambda d:d.update(physical_balance_verified=True),lambda d:d.update(estimated=False),
                       lambda d:d.update(house_kwh=3),lambda d:d.update(house_kwh=float('nan')),
                       lambda d:d['period'].update(covered_seconds=0),lambda d:d.update(generated_at='bad'),
                       lambda d:d.update(generated_at='2000-01-01T00:00:00Z'),lambda d:d.update(available=False),
                       lambda d:d['configuration'].update(topology='storage')]:
            d=copy.deepcopy(self.data());mutate(d)
            with self.assertRaises(release.engine.guard.ReleaseError):release.acceptable_monitor(d,now=1796119260)
