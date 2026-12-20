import copy
import unittest
from decimal import localcontext
from energy_tariff_model import calculate, validate_tariff, TariffError

START='2026-12-01T00:00:00Z'
MID='2026-12-01T12:00:00Z'
END='2026-12-02T00:00:00Z'


def tariff(mode='gross_interval'):
    return dict(schema='hc.energy.tariff.snapshot.v1', contract_id='synthetic-example-not-a-supplier-price',
                revision=1,currency='HUF',minor_units=2,rounding='half_up',settlement_mode=mode,
                start=START,end=END,rates=[dict(rate_id='all',start=START,end=END,
                import_per_kwh='40',export_per_kwh='10')],fixed_charge='100',other_fees_complete=True)


def energy(imported='10',exported='2'):
    return dict(schema='hc.energy.tariff.input.v1',source_id='synthetic-reference',source_revision='fixture-v1',
                intervals=[dict(start=START,end=END,import_kwh=imported,export_kwh=exported,quality='measured')])


class TariffTests(unittest.TestCase):
    def test_gross_hand_calculated(self):
        r=calculate(tariff(),energy())
        self.assertEqual((r['import_cost'],r['export_credit'],r['variable_net_cost'],r['model_total']),('400.00','20.00','380.00','480.00'))
        self.assertTrue(r['complete_within_declared_model']);self.assertTrue(r['is_estimate'])
        self.assertFalse(r['supplier_invoice']);self.assertFalse(r['household_total_verified'])

    def test_net_import_residual_differs_from_gross(self):
        r=calculate(tariff('net_period'),energy())
        self.assertEqual((r['import_cost'],r['export_credit'],r['model_total']),('320.00','0.00','420.00'))

    def test_net_export_residual(self):
        r=calculate(tariff('net_period'),energy('2','10'))
        self.assertEqual((r['import_cost'],r['export_credit'],r['model_total']),('0.00','80.00','20.00'))

    def test_net_balanced(self):
        self.assertEqual(calculate(tariff('net_period'),energy('10','10'))['model_total'],'100.00')

    def test_negative_prices_are_signed(self):
        t=tariff();t['rates'][0].update(import_per_kwh='-3',export_per_kwh='-2');t['fixed_charge']='0'
        self.assertEqual(calculate(t,energy())['model_total'],'-26.00')

    def test_no_unknown_fee_becomes_zero(self):
        t=tariff();t['fixed_charge']=None;r=calculate(t,energy())
        self.assertIsNone(r['model_total']);self.assertIsNone(r['fixed_charge']);self.assertEqual(r['variable_net_cost'],'380.00')
        self.assertIn('fixed_charge_unknown',r['missing'])

    def test_known_zero_fee(self):
        t=tariff();t['fixed_charge']='0';self.assertEqual(calculate(t,energy())['model_total'],'380.00')

    def test_unconfirmed_other_fees(self):
        t=tariff();t['other_fees_complete']=False;r=calculate(t,energy())
        self.assertIsNone(r['model_total']);self.assertIn('other_fees_unconfirmed',r['missing'])

    def test_missing_energy_channel_is_not_zero(self):
        r=calculate(tariff(),energy(None,'2'))
        self.assertIsNone(r['model_total']);self.assertIsNone(r['import_cost']);self.assertIn('energy_values_missing',r['missing'])

    def test_unknown_energy_quality_requires_null_values(self):
        e=energy();e['intervals'][0]['quality']='unknown'
        with self.assertRaises(TariffError):calculate(tariff(),e)
        e['intervals'][0].update(import_kwh=None,export_kwh=None)
        self.assertIsNone(calculate(tariff(),e)['model_total'])

    def test_estimated_input_flag(self):
        e=energy();e['intervals'][0]['quality']='estimated';r=calculate(tariff(),e)
        self.assertTrue(r['energy_estimated']);self.assertTrue(r['is_estimate'])

    def test_missing_price(self):
        t=tariff();t['rates'][0]['export_per_kwh']=None;r=calculate(t,energy())
        self.assertIsNone(r['model_total']);self.assertIn('rate_values_missing',r['missing'])

    def test_empty_energy_is_incomplete(self):
        e=energy();e['intervals']=[];r=calculate(tariff(),e)
        self.assertIsNone(r['model_total']);self.assertIsNone(r['known_interval_net_subtotal'])

    def test_energy_gap_retains_only_known_gross_subtotal(self):
        e=energy();e['intervals'][0]['end']=MID;r=calculate(tariff(),e)
        self.assertIsNone(r['model_total']);self.assertIsNone(r['variable_net_cost'])
        self.assertEqual(r['known_interval_net_subtotal'],'380.00')

    def test_net_gap_never_prices_partial_net(self):
        e=energy();e['intervals'][0]['end']=MID;r=calculate(tariff('net_period'),e)
        self.assertIsNone(r['known_interval_net_subtotal']);self.assertIsNone(r['model_total'])

    def test_two_aligned_rates(self):
        t=tariff();t['rates'][0]['end']=MID
        t['rates'].append(dict(rate_id='second',start=MID,end=END,import_per_kwh='60',export_per_kwh='20'))
        e=energy('4','1');e['intervals'][0]['end']=MID
        e['intervals'].append(dict(start=MID,end=END,import_kwh='6',export_kwh='1',quality='measured'))
        self.assertEqual(calculate(t,e)['model_total'],'590.00')

    def test_no_prorating_across_tariff_change(self):
        t=tariff();t['rates'][0]['end']=MID
        t['rates'].append(dict(rate_id='second',start=MID,end=END,import_per_kwh='60',export_per_kwh='20'))
        r=calculate(t,energy());self.assertIsNone(r['model_total']);self.assertIn('interval_tariff_not_aligned',r['missing'])

    def test_net_multirate_requires_explicit_later_model(self):
        t=tariff('net_period');t['rates'][0]['end']=MID
        t['rates'].append(dict(rate_id='second',start=MID,end=END,import_per_kwh='60',export_per_kwh='20'))
        r=calculate(t,energy());self.assertIn('net_multiple_rate_periods_unsupported',r['missing'])
        self.assertIsNone(r['model_total']);self.assertIsNone(r['known_interval_net_subtotal'])

    def test_tariff_gap_not_silently_zero(self):
        t=tariff();t['rates'][0]['start']=MID;r=calculate(t,energy())
        self.assertIn('tariff_period_incomplete',r['missing']);self.assertIsNone(r['model_total'])

    def test_empty_tariffs(self):
        t=tariff();t['rates']=[];self.assertIsNone(calculate(t,energy())['model_total'])

    def test_overlap_energy_rejected(self):
        e=energy();e['intervals'].append(copy.deepcopy(e['intervals'][0]))
        with self.assertRaises(TariffError):calculate(tariff(),e)

    def test_overlap_tariffs_rejected(self):
        t=tariff();r=copy.deepcopy(t['rates'][0]);r['rate_id']='second';t['rates'].append(r)
        with self.assertRaises(TariffError):calculate(t,energy())

    def test_duplicate_rate_id_rejected(self):
        t=tariff();r=copy.deepcopy(t['rates'][0]);t['rates'][0]['end']=MID;r['start']=MID;t['rates'].append(r)
        with self.assertRaises(TariffError):calculate(t,energy())

    def test_outside_period_rejected(self):
        e=energy();e['intervals'][0]['start']='2026-11-30T00:00:00Z'
        with self.assertRaises(TariffError):calculate(tariff(),e)

    def test_zero_and_reversed_period_rejected(self):
        for end in [START,'2026-11-30T00:00:00Z']:
            with self.subTest(end=end):
                t=tariff();t['end']=end
                with self.assertRaises(TariffError):calculate(t,energy())

    def test_half_open_boundary(self):
        e=energy('4','1');e['intervals'][0]['end']=MID
        e['intervals'].append(dict(start=MID,end=END,import_kwh='6',export_kwh='1',quality='measured'))
        self.assertEqual(calculate(tariff(),e)['model_total'],'480.00')

    def test_dst_offset_duration_not_wall_clock(self):
        t=tariff();t.update(start='2026-10-25T02:00:00+02:00',end='2026-10-25T02:00:00+01:00')
        t['rates'][0].update(start=t['start'],end=t['end']);e=energy();e['intervals'][0].update(start=t['start'],end=t['end'])
        self.assertEqual(calculate(t,e)['model_total'],'480.00')

    def test_naive_timestamp_rejected(self):
        t=tariff();t['start']='2026-12-01T00:00:00'
        with self.assertRaises(TariffError):calculate(t,energy())

    def test_equivalent_offsets_same_hash(self):
        t=tariff();e=energy();r=calculate(t,e)
        t['start']=t['rates'][0]['start']='2026-12-01T01:00:00+01:00'
        self.assertEqual(calculate(t,e),r)

    def test_fractional_seconds_order(self):
        t=tariff();t['rates'][0]['start']=t['start']='2026-12-01T00:00:00.1Z'
        e=energy();e['intervals'][0]['start']=t['start']
        self.assertEqual(calculate(t,e)['model_total'],'480.00')

    def test_submicrosecond_timestamps_not_silently_truncated(self):
        t=tariff();t['start']='2026-12-01T00:00:00.1234567Z'
        with self.assertRaises(TariffError):calculate(t,energy())

    def test_malformed_nested_input_rejected(self):
        for value in [None,True,[],{},'register:100kWh']:
            with self.subTest(value=value):
                e=energy();e['intervals']=[value]
                with self.assertRaises(TariffError):calculate(tariff(),e)

    def test_documented_input_limits(self):
        t=tariff();t['rates']=[{}]*4097
        with self.assertRaises(TariffError):calculate(t,energy())
        e=energy();e['intervals']=[{}]*50001
        with self.assertRaises(TariffError):calculate(tariff(),e)

    def test_settlement_mode_change_does_not_rewrite_old_snapshot(self):
        previous=tariff('net_period');future=copy.deepcopy(previous)
        old_result=calculate(previous,energy())
        future.update(settlement_mode='gross_interval',revision=2)
        new_result=calculate(future,energy())
        self.assertEqual(old_result['model_total'],'420.00')
        self.assertEqual(new_result['model_total'],'480.00')
        self.assertNotEqual(old_result['tariff_sha256'],new_result['tariff_sha256'])
        self.assertEqual(calculate(previous,energy()),old_result)

    def test_rounding_components_retain_exact_audit_amounts(self):
        t=tariff();t['rates'][0].update(import_per_kwh='0.004',export_per_kwh='0');t['fixed_charge']='0.004'
        r=calculate(t,energy('1','0'))
        self.assertEqual((r['import_cost'],r['fixed_charge'],r['model_total']),('0.00','0.00','0.01'))
        self.assertEqual(r['unrounded']['model_total'],'0.008')
        self.assertEqual(r['rounding_scope'],'aggregate_amounts_not_per_interval')

    def test_round_once_after_summing(self):
        t=tariff();t['rates'][0].update(import_per_kwh='0.005',export_per_kwh='0');t['fixed_charge']='0'
        e=energy('1','0');e['intervals'][0]['end']=MID
        e['intervals'].append(dict(start=MID,end=END,import_kwh='1',export_kwh='0',quality='measured'))
        self.assertEqual(calculate(t,e)['model_total'],'0.01')

    def test_explicit_rounding(self):
        t=tariff();t['rates'][0]['import_per_kwh']='0.005';t['fixed_charge']='0';e=energy('1','0')
        self.assertEqual(calculate(t,e)['model_total'],'0.01');t['rounding']='half_even'
        self.assertEqual(calculate(t,e)['model_total'],'0.00')

    def test_currency_precision(self):
        t=tariff();t['minor_units']=0;self.assertEqual(calculate(t,energy())['model_total'],'480')

    def test_negative_zero_not_exposed(self):
        t=tariff();t['fixed_charge']='0';t['rates'][0].update(import_per_kwh='-0.0001',export_per_kwh='0')
        self.assertEqual(calculate(t,energy('1','0'))['model_total'],'0.00')

    def test_decimal_context_does_not_change_results(self):
        with localcontext() as c:
            c.prec=2
            self.assertEqual(calculate(tariff(),energy())['model_total'],'480.00')

    def test_invalid_decimal_types_formats_and_bounds(self):
        for value in [True,1,1.2,'NaN','Infinity','1e2','01','1.0000000001','-1','1000000000001']:
            with self.subTest(value=value):
                with self.assertRaises(TariffError):calculate(tariff(),energy(value,'0'))

    def test_invalid_config(self):
        for field,value in [('revision',True),('revision',0),('minor_units',True),('minor_units',5),('currency','huf'),('rounding','floor'),('settlement_mode','automatic'),('other_fees_complete',1),('contract_id',''),('fixed_charge','-1')]:
            with self.subTest(field=field,value=value):
                t=tariff();t[field]=value
                with self.assertRaises(TariffError):calculate(t,energy())

    def test_strict_schema_fields(self):
        for field in ['extra','missing']:
            with self.subTest(field=field):
                t=tariff()
                if field=='extra':t['price']=1
                else:del t['revision']
                with self.assertRaises(TariffError):calculate(t,energy())

    def test_reproducibility_and_input_immutability(self):
        t=tariff();e=energy();before=copy.deepcopy((t,e));r=calculate(t,e)
        self.assertEqual(calculate(t,e),r);self.assertEqual((t,e),before)
        t['revision']=2;self.assertNotEqual(calculate(t,e)['tariff_sha256'],r['tariff_sha256'])
        e['source_revision']='fixture-v2';self.assertNotEqual(calculate(t,e)['input_sha256'],r['input_sha256'])

    def test_tariff_payload_does_not_claim_approval(self):
        t=tariff();t['rates'][0]['current_tariff']='T1'
        with self.assertRaises(TariffError):validate_tariff(t)

    def test_canonical_sorted_interval_input(self):
        e=energy('4','1');e['intervals'][0]['end']=MID
        e['intervals'].append(dict(start=MID,end=END,import_kwh='6',export_kwh='1',quality='measured'))
        a=calculate(tariff(),e);e['intervals'].reverse();self.assertEqual(calculate(tariff(),e),a)

    def test_small_interval_split_invariant(self):
        e=energy('0.1','0.02');e['intervals'][0]['end']=MID
        e['intervals'].append(dict(start=MID,end=END,import_kwh='0.2',export_kwh='0.03',quality='measured'))
        self.assertEqual(calculate(tariff(),e)['model_total'],calculate(tariff(),energy('0.3','0.05'))['model_total'])


if __name__=='__main__':unittest.main()
