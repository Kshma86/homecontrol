import copy
import unittest
from datetime import datetime,timedelta,timezone
from uuid import uuid4
from energy_tariff_p1 import adapt_p1,P1TariffError,SOURCES,MAX_ROWS
from energy_tariff_model import calculate,TariffError
from test_energy_tariff_model import tariff

BASE=datetime(2026,12,2,10,tzinfo=timezone.utc)
SOURCE='esp-p1-1'

def at(seconds):return (BASE+timedelta(seconds=seconds)).isoformat().replace('+00:00','Z')

def row(seconds,imp='100',exp='20',**changes):
    value=dict(sample_id=str(uuid4()),received_at=at(seconds),source_time=at(seconds),source_timestamp=at(seconds),
        contract_version=2,invalid_fields=[],recording_mode='full',continuity_break=False,topic=SOURCES[SOURCE],
        provenance_version=1,origin='measured',source_id=SOURCE,configuration_version='configured-v1',
        authentication='unauthenticated',principal_id=None,channel_id='fixture-channel',adapter_id=SOURCE,device_id=SOURCE,
        measurement_point='grid',topology='configured',origin_evidence='fixture',crc_validated=True,crc_evidence='fixture',
        data_path='local',retained=False,replayed=False,import_stored=True,export_stored=True,
        active_import_energy_total=imp,active_export_energy_total=exp,meter_serial_number='SYNTHETIC-TEST-METER',
        cosem_logical_device_name='SYNTHETIC-DEVICE')
    value.update(changes);return value


def short_tariff(start=0,end=20,mode='gross_interval'):
    t=tariff(mode);t.update(start=at(start),end=at(end),fixed_charge='0')
    t['rates'][0].update(start=t['start'],end=t['end']);return t


class P1AdapterTests(unittest.TestCase):
    def adapt(self,rows,end=20):return adapt_p1(rows,SOURCE,at(0),at(end))
    def cost(self,rows,end=20,mode='gross_interval'):
        return calculate(short_tariff(end=end,mode=mode),self.adapt(rows,end)['energy_input'])

    def test_exact_paired_counter_differences(self):
        result=self.adapt([row(0),row(10,'101','20.2'),row(20,'102','20.5')])
        self.assertEqual([(i['import_kwh'],i['export_kwh']) for i in result['energy_input']['intervals']],[('1','0.2'),('1','0.3')])
        self.assertTrue(result['diagnostics']['full_receipt_coverage'])
        self.assertEqual(self.cost([row(0),row(20,'102','20.5')])['model_total'],'75.00')

    def test_fixed_width_obis_counters_keep_decimal_precision(self):
        rows=[row(0,'00000100.000','00000020.000'),row(20,'00000102.001','00000020.500')]
        data=self.adapt(rows)
        self.assertEqual(data['energy_input']['intervals'][0]['import_kwh'],'2.001')
        self.assertEqual(self.cost(rows)['model_total'],'75.04')
        self.assertEqual(rows[0]['active_import_energy_total'],'00000100.000')

    def test_zero_counter_change_is_known_zero(self):
        r=self.cost([row(0),row(20)])
        self.assertEqual(r['model_total'],'0.00');self.assertTrue(r['energy_estimated'])

    def test_receipt_basis_never_claims_verified_measurement(self):
        d=self.adapt([row(0),row(20)])['diagnostics']
        self.assertEqual(d['time_basis'],'receipt_observation_intervals')
        for key in ['publisher_identity_verified','physical_time_verified','price_boundary_interpolation','held_counter_timestamp_refresh']:
            self.assertFalse(d[key])

    def test_missing_start_and_end_explicit_unknown(self):
        r=self.adapt([row(5),row(15,'101','20')]);self.assertEqual(r['diagnostics']['unknown_intervals'],2)
        self.assertIsNone(self.cost([row(5),row(15,'101','20')])['model_total'])

    def test_empty_rows_not_zero_bill(self):
        r=self.adapt([]);self.assertEqual(r['diagnostics']['unknown_intervals'],1)
        self.assertIsNone(self.cost([])['model_total'])

    def test_one_point_not_a_delta(self):
        self.assertEqual(self.adapt([row(0)])['diagnostics']['known_intervals'],0)

    def test_sparse_omission_not_held_timestamp(self):
        rows=[row(0,recording_mode='checkpoint'),row(10,'101',None,recording_mode='thinned',export_stored=False),
              row(20,'102','20.5',recording_mode='checkpoint')]
        r=self.adapt(rows);self.assertEqual(r['diagnostics']['known_intervals'],1)
        self.assertEqual(r['energy_input']['intervals'][0]['start'],at(0))
        self.assertEqual(r['energy_input']['intervals'][0]['import_kwh'],'2')

    def test_stored_null_is_barrier(self):
        rows=[row(0),row(10,None),row(20,'102','20')]
        self.assertEqual(self.adapt(rows)['diagnostics']['known_intervals'],0)

    def test_full_missing_register_is_barrier(self):
        rows=[row(0),row(10,export_stored=False),row(20,'102','20')]
        self.assertIsNone(self.cost(rows)['model_total'])

    def test_invalid_sparse_register_is_barrier(self):
        rows=[row(0),row(10,recording_mode='thinned',import_stored=False,export_stored=False,invalid_fields=['active_import_energy_total']),row(20)]
        self.assertEqual(self.adapt(rows)['diagnostics']['known_intervals'],0)

    def test_import_or_export_reset_not_negative_cost(self):
        for imp,exp in [('99','20'),('100','19')]:
            rows=[row(0),row(10,imp,exp),row(20,'101','21')]
            with self.subTest(imp=imp):
                self.assertEqual(self.adapt(rows)['diagnostics']['issues']['counter_reset'],1)
                self.assertIsNone(self.cost(rows)['model_total'])

    def test_reset_in_sparse_row_invalidates_anchor(self):
        rows=[row(0),row(10,'99',None,recording_mode='thinned',export_stored=False),row(20,'101','21')]
        self.assertEqual(self.adapt(rows)['diagnostics']['known_intervals'],0)

    def test_receipt_gap_full_capture(self):
        r=self.adapt([row(0),row(61,'101','21')],end=61)
        self.assertEqual(r['diagnostics']['covered_seconds'],0)

    def test_thinned_heartbeat_360_boundary(self):
        rows=[row(0,recording_mode='checkpoint'),row(360,'101','21',recording_mode='checkpoint')]
        self.assertEqual(self.adapt(rows,end=360)['diagnostics']['covered_seconds'],360)
        rows[1]['received_at']=rows[1]['source_time']=rows[1]['source_timestamp']=at(361)
        self.assertEqual(self.adapt(rows,end=361)['diagnostics']['covered_seconds'],0)

    def test_continuity_break_starts_new_segment(self):
        rows=[row(0),row(10,'101','20',continuity_break=True),row(20,'102','20')]
        r=self.adapt(rows);self.assertEqual(r['diagnostics']['covered_seconds'],10)
        self.assertEqual(r['energy_input']['intervals'][0]['quality'],'unknown')

    def test_meter_or_configuration_or_auth_change(self):
        for key,value in [('meter_serial_number','OTHER-METER'),('configuration_version','v2'),('principal_id','new'),('authentication','authenticated')]:
            rows=[row(0),row(10,**{key:value}),row(20,**{key:value})]
            with self.subTest(key=key):self.assertIsNone(self.cost(rows)['model_total'])

    def test_rejected_origins_crc_retained_replay(self):
        for key,value in [('origin','simulated'),('origin','estimated'),('crc_validated',False),('retained',True),('replayed',True),('meter_serial_number','SIMULATED-METER')]:
            with self.subTest(key=key,value=value):
                self.assertEqual(self.adapt([row(0),row(10,**{key:value}),row(20)])['diagnostics']['known_intervals'],0)

    def test_source_mismatch(self):
        for key,value in [('topic',SOURCES['ada-1']),('source_id','ada-1')]:
            with self.subTest(key=key):self.assertIsNone(self.cost([row(0),row(20,**{key:value})])['model_total'])

    def test_legacy_unknown_is_only_estimated(self):
        rows=[row(0,provenance_version=None,origin=None,source_id=None),row(20,provenance_version=None,origin=None,source_id=None)]
        r=self.cost(rows);self.assertEqual(r['model_total'],'0.00');self.assertTrue(r['energy_estimated'])

    def test_no_identity_not_accepted(self):
        rows=[row(0),row(20,meter_serial_number=None,cosem_logical_device_name=None)]
        self.assertIsNone(self.cost(rows)['model_total'])

    def test_malformed_contract_and_boolean(self):
        for key,value in [('contract_version',True),('provenance_version',True),('retained','false'),('recording_mode','unknown'),('invalid_fields','bad')]:
            with self.subTest(key=key):self.assertIsNone(self.cost([row(0),row(20,**{key:value})])['model_total'])

    def test_known_bad_source_time_not_hidden_by_receipt(self):
        for value in [at(81),at(-341),'invalid']:
            with self.subTest(value=value):self.assertIsNone(self.cost([row(0),row(20,source_time=value)])['model_total'])

    def test_clock_lead_boundary_60_seconds(self):
        rows=[row(0,source_time=at(60)),row(20,source_time=at(80))]
        self.assertEqual(self.cost(rows)['model_total'],'0.00')
        self.assertFalse(self.adapt(rows)['diagnostics']['physical_time_verified'])

    def test_source_clock_backwards_breaks(self):
        rows=[row(0,source_time=at(-10)),row(20,source_time=at(-20))]
        self.assertIsNone(self.cost(rows)['model_total'])

    def test_source_time_basis_change_breaks(self):
        rows=[row(0),row(20,source_time=at(21))]
        self.assertIsNone(self.cost(rows)['model_total'])

    def test_unparsed_timestamp_not_treated_as_legacy_absence(self):
        self.assertIsNone(self.cost([row(0),row(20,source_time=None,source_timestamp='bad')])['model_total'])

    def test_duplicate_receipt_retracts_ambiguous_endpoint(self):
        rows=[row(0),row(10,'101','20'),row(10,'200','20'),row(20,'201','20')]
        r=self.adapt(rows);self.assertEqual(r['diagnostics']['known_intervals'],0)
        self.assertIsNone(self.cost(rows)['model_total'])

    def test_tariff_boundary_crossing_not_interpolated(self):
        evidence=self.adapt([row(0),row(20,'102','20.5')]);t=short_tariff()
        t['rates'][0]['end']=at(10)
        t['rates'].append(dict(rate_id='second',start=at(10),end=at(20),import_per_kwh='60',export_per_kwh='20'))
        result=calculate(t,evidence['energy_input']);self.assertIsNone(result['model_total'])
        self.assertIn('interval_tariff_not_aligned',result['missing'])

    def test_net_period_hole_does_not_publish_partial_net(self):
        r=self.cost([row(5),row(20,'101','21')],mode='net_period')
        self.assertIsNone(r['model_total']);self.assertIsNone(r['known_interval_net_subtotal'])

    def test_source_revision_includes_rejected_evidence(self):
        rows=[row(0),row(10,retained=True),row(20)]
        a=self.adapt(rows);rows[1]['crc_evidence']='changed-but-still-excluded'
        self.assertNotEqual(a['energy_input']['source_revision'],self.adapt(rows)['energy_input']['source_revision'])

    def test_determinism_and_no_input_mutation(self):
        rows=[row(0),row(20)];before=copy.deepcopy(rows);a=self.adapt(rows)
        self.assertEqual(a,self.adapt(rows));self.assertEqual(rows,before)

    def test_unsafe_input_shapes_and_bounds(self):
        for rows in [None,{},[None],[row(0),row(-1)], [row(0),row(0,sample_id=None)]]:
            with self.subTest(rows=type(rows).__name__):
                with self.assertRaises((P1TariffError,TariffError)):self.adapt(rows)
        with self.assertRaises(P1TariffError):adapt_p1([],SOURCE,at(0),at(7*86400+1))
        with self.assertRaises(P1TariffError):self.adapt([{}]*(MAX_ROWS+1))
        with self.assertRaises(P1TariffError):adapt_p1([],"' or 1=1 --",at(0),at(20))

    def test_duplicate_sample_id_not_double_counted(self):
        rows=[row(0),row(20)];rows[1]['sample_id']=rows[0]['sample_id']
        with self.assertRaises(P1TariffError):self.adapt(rows)

    def test_non_numeric_counter_never_zero(self):
        for value in [False,1.5,'NaN','-1','1e3']:
            with self.subTest(value=value):self.assertIsNone(self.cost([row(0),row(20,value)])['model_total'])


if __name__=='__main__':unittest.main()
