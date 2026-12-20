"""Regression: valid device clocks slightly ahead must not erase Utility totals."""
import copy
import unittest
from datetime import timedelta
from test_p1_provenance_pipeline import BASE, energy_row
from p1_provenance_contract import (usable_row, usable_utility_row, utility_summary,
                                    utility_source_time, UTILITY_CLOCK_LEAD_SECONDS)
from energy_history_service import p1_hourly_energy
from electricity_saldo_service import point, counter_rows, daily_balance
from p1_phase_service import statistics


def rows(lead=28):
    return [energy_row(t, str(100+t/1000), provenance_version=1, origin='measured',
                       crc_validated=True, source_timestamp='261201093830W',
                       source_time=BASE+timedelta(seconds=t+lead)) for t in (0,10,20)]


class UtilityClockSkewTests(unittest.TestCase):
    def test_strict_physical_gate_remains_closed_but_utility_estimates_are_available(self):
        data=rows();before=copy.deepcopy(data)
        self.assertTrue(all(not usable_row(r) for r in data))
        self.assertTrue(all(usable_utility_row(r) for r in data))
        self.assertEqual(utility_source_time(data[0]),data[0]['received_at'])
        energy=p1_hourly_energy(data,BASE.timestamp(),BASE.timestamp()+20)
        self.assertAlmostEqual(energy[0]['values_kwh'][0],.02)
        self.assertEqual(energy[0]['coverage_seconds'],[20])
        phases=statistics(data,BASE.timestamp(),BASE.timestamp()+20,[16]*3)
        self.assertEqual(phases['covered_seconds'],20)
        self.assertEqual(phases['valid_samples'],3)
        self.assertEqual([p['average_current_a'] for p in phases['phases']],[1,2,3])
        reconstructed=counter_rows(data);closing=point(reconstructed[-1])
        result=daily_balance(data,BASE,closing)
        self.assertAlmostEqual(result['balance_kwh'],-.02)
        self.assertTrue(closing['estimated'])
        self.assertEqual(closing['time_basis'],'receipt')
        self.assertEqual(data,before)

    def test_policy_is_bounded_and_all_other_evidence_guards_remain(self):
        self.assertTrue(usable_utility_row(rows(UTILITY_CLOCK_LEAD_SECONDS)[0]))
        self.assertFalse(usable_utility_row(rows(UTILITY_CLOCK_LEAD_SECONDS+.001)[0]))
        for extra in ({'crc_validated':False},{'origin':'simulated'},{'origin':'estimated'},
                      {'retained':True},{'replayed':True},{'invalid_fields':['timestamp']},
                      {'source_time':None}):
            value=dict(rows()[0],**extra)
            with self.subTest(extra=extra):
                self.assertFalse(usable_utility_row(value))
                self.assertIsNone(point(value))
        with self.assertRaises(ValueError):usable_row(rows()[0],max_clock_lead_seconds=3600)

    def test_future_clock_never_draws_energy_in_future_bucket(self):
        data=rows();end=BASE.timestamp()+3600
        energy=p1_hourly_energy(data,end-3600,end,bucket_count=2)
        self.assertAlmostEqual(energy[0]['values_kwh'][0],.02)
        self.assertIsNone(energy[0]['values_kwh'][1])

    def test_receipt_basis_transition_breaks_interpolation(self):
        data=rows();data[1]['source_time']=data[1]['received_at'];data[2]['source_time']=data[2]['received_at']
        result=p1_hourly_energy(data,BASE.timestamp(),BASE.timestamp()+20)
        self.assertAlmostEqual(result[0]['values_kwh'][0],.01)
        self.assertEqual(result[0]['coverage_seconds'],[10])

    def test_summary_labels_accepted_skew_separately_from_invalid_rows(self):
        data=rows()+rows(61)[:1]
        quality=utility_summary(data)
        self.assertEqual(quality['clock_ahead_of_receipt_samples'],4)
        self.assertEqual(quality['receipt_time_estimated_samples'],3)
        self.assertEqual(quality['excluded_samples'],1)
        self.assertEqual(quality['clock_lead_tolerance_seconds'],60)
        self.assertFalse(quality['publisher_identity_verified'])

    def test_bad_latest_counter_does_not_fall_back_to_old_good_value(self):
        from test_electricity_saldo import service_fixture, sample, NOW
        bad=sample(NOW,'110','200',provenance_version=1,crc_validated=False)
        good=sample(NOW-timedelta(seconds=10),'109','200',provenance_version=1,crc_validated=True)
        service,cursor=service_fixture(latest=bad,tail=[good,bad])
        result=service.snapshot()
        self.assertIsNone(result['annual']['balance_kwh'])
        self.assertIsNone(result['last_sample_at'])


if __name__=='__main__':unittest.main()
