import copy
import unittest
from datetime import timedelta
from test_utility_clock_skew import rows
from test_p1_provenance_pipeline import BASE
from electricity_saldo_service import counter_rows, daily_balance, point
from p1_provenance_contract import usable_row, usable_utility_row

def balance(data):
    reconstructed=counter_rows(data)
    return daily_balance(data,BASE,point(reconstructed[-1]))

class ReceiptContextTests(unittest.TestCase):
    def test_positive_to_zero_skew_is_not_a_meter_change(self):
        data=rows();data[1]['source_time']=data[1]['received_at'];data[2]['source_time']=data[2]['received_at']
        result=balance(data)
        self.assertAlmostEqual(result['balance_kwh'],-.02)
        self.assertFalse(result.get('integrity_error',False))

    def test_skew_sign_can_change_both_ways_on_receipt_timed_counters(self):
        data=rows()
        for r,lead in zip(data,(-2,0,5)):r['source_time']=r['received_at']+timedelta(seconds=lead)
        self.assertAlmostEqual(balance(data)['balance_kwh'],-.02)
        self.assertEqual(point(counter_rows(data)[-1])['time_basis'],'receipt')

    def test_sparse_counter_times_are_still_estimated(self):
        data=rows();data[1].update(recording_mode='thinned',exported_stored=False)
        data[1]['source_time']=data[1]['received_at']
        self.assertTrue(point(counter_rows(data)[1])['estimated'])
        self.assertAlmostEqual(balance(data)['balance_kwh'],-.02)

    def test_real_counter_drop_still_blocks_the_balance(self):
        data=rows();data[1]['imported']='1'
        self.assertTrue(balance(data)['integrity_error'])
        self.assertIsNone(balance(data)['balance_kwh'])

    def test_real_source_configuration_and_identity_changes_still_block(self):
        for key in ('source_id','device_id','configuration_version','topic','measurement_point','authentication','meter_serial'):
            data=rows();data[1][key]='changed'
            with self.subTest(key=key):
                self.assertIsNone(balance(data)['balance_kwh'])
                self.assertTrue(balance(data)['integrity_error'])

    def test_strict_physical_gate_and_60_second_utility_limit_are_unchanged(self):
        self.assertFalse(usable_row(rows()[0]))
        self.assertTrue(usable_utility_row(rows(60)[0]))
        self.assertIsNone(point(rows(60.001)[0]))

    def test_bad_evidence_is_excluded_and_input_is_not_rewritten(self):
        data=rows();original=copy.deepcopy(data);balance(data);self.assertEqual(data,original)
        for extra in ({'crc_validated':False},{'retained':True},{'replayed':True},{'origin':'simulated'},{'origin':'estimated'}):
            with self.subTest(extra=extra):self.assertIsNone(point(dict(data[0],**extra)))
