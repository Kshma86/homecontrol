import copy
import unittest
from datetime import datetime,timedelta,timezone
from decimal import Decimal
from energy_tariff_model import _hash,calculate
from energy_tariff_annual import (build_day,validate_day,make_manifest,validate_manifest,assemble_period,estimate_net_period,AnnualError,ALGORITHM,DAY_SCHEMA)
from energy_tariff_p1 import SOURCES
from test_energy_tariff_p1 import row,at,SOURCE,short_tariff

DAY='2026-12-02T00:00:00Z'
END='2026-12-03T00:00:00Z'


def full_day(day=DAY,imp='1',exp='0.25',left='100',context='a'*64):
    # Synthetic persisted evidence fixture. Real collector is independently
    # tested with raw 300s checkpoints, not claimed to generate this fixture.
    start=datetime.fromisoformat(day.replace('Z','+00:00'));end=(start+timedelta(days=1)).isoformat().replace('+00:00','Z')
    return dict(schema=DAY_SCHEMA,algorithm=ALGORITHM,source_id=SOURCE,bucket_start=day,bucket_end=end,
        scan_start=(start-timedelta(seconds=360)).isoformat().replace('+00:00','Z'),input_sha256=_hash(['synthetic',day,imp,exp,left]),
        rows_examined=289,issues={},segments=[dict(start=day,end=end,import_kwh=imp,export_kwh=exp,
        left_import=left,right_import=str(Decimal(left)+Decimal(imp)),left_export='0',right_export=exp,context_sha256=context)])


def chain_days(count,start=DAY):
    result=[];first=datetime.fromisoformat(start.replace('Z','+00:00'))
    for i in range(count):
        day=(first+timedelta(days=i)).isoformat().replace('+00:00','Z')
        report=full_day(day,left=str(100+i))
        report['segments'][0].update(left_export=str(Decimal(i)/4),right_export=str(Decimal(i+1)/4))
        result.append(report)
    return result


def manifest(reports,start=None,end=None):
    return make_manifest(SOURCE,start or reports[0]['bucket_start'],end or reports[-1]['bucket_end'],
                         {r['bucket_start']:_hash(r) for r in reports})


class AnnualTests(unittest.TestCase):
    def test_real_checkpoint_day_compacts_without_energy_loss(self):
        start=datetime(2026,12,2,tzinfo=timezone.utc);rows=[]
        for i in range(289):
            point=row(0,str(100+i),str(20+i));stamp=(start+timedelta(seconds=300*i)).isoformat().replace('+00:00','Z')
            point.update(received_at=stamp,source_time=stamp,source_timestamp=stamp,recording_mode='checkpoint');rows.append(point)
        report=build_day(rows,SOURCE,DAY)
        self.assertEqual(len(report['segments']),1);self.assertEqual(report['segments'][0]['import_kwh'],'288')
        self.assertEqual(report['segments'][0]['left_import'],'100');self.assertEqual(report['segments'][0]['right_import'],'388')

    def test_midnight_crossing_edge_owned_by_end_not_split(self):
        base=datetime(2026,12,2,tzinfo=timezone.utc);rows=[]
        for sec,imp in [(-10,'100'),(10,'101'),(20,'102')]:
            r=row(0,imp,'20');stamp=(base+timedelta(seconds=sec)).isoformat().replace('+00:00','Z')
            r.update(received_at=stamp,source_time=stamp,source_timestamp=stamp);rows.append(r)
        report=build_day(rows,SOURCE,DAY)
        self.assertEqual(len(report['segments']),2)
        self.assertEqual(report['segments'][0]['start'],'2026-12-01T23:59:50Z')
        data=assemble_period(manifest([report]),[report]);self.assertEqual(data['diagnostics']['boundary_edges_excluded'],1)
        self.assertEqual(data['diagnostics']['known_import_kwh'],'1')

    def test_day_gap_not_compacted_away(self):
        r=full_day();seg=r['segments'][0];seg['end']='2026-12-02T12:00:00Z'
        validate_day(r);data=assemble_period(manifest([r]),[r]);self.assertEqual(data['diagnostics']['covered_seconds'],'43200')
        self.assertEqual(data['energy_input']['intervals'][-1]['quality'],'unknown')

    def test_two_days_join_with_endpoint_counter_check(self):
        reports=chain_days(2);data=assemble_period(manifest(reports),reports)
        self.assertEqual(data['diagnostics']['covered_seconds'],'172800');self.assertEqual(data['diagnostics']['known_import_kwh'],'2')

    def test_cross_day_counter_conflict_not_complete(self):
        reports=chain_days(2);reports[1]['segments'][0].update(left_import='500',right_import='501')
        data=assemble_period(manifest(reports),reports)
        self.assertEqual(data['diagnostics']['endpoint_conflicts'],1)
        self.assertEqual(data['diagnostics']['covered_seconds'],'0')

    def test_cross_day_context_conflict_not_complete(self):
        reports=chain_days(2);reports[1]['segments'][0]['context_sha256']='b'*64
        data=assemble_period(manifest(reports),reports);self.assertEqual(data['diagnostics']['endpoint_conflicts'],1)

    def test_no_silent_latest_artifact_substitution(self):
        reports=chain_days(1);m=manifest(reports);changed=copy.deepcopy(reports[0]);changed['input_sha256']='f'*64
        with self.assertRaises(AnnualError):assemble_period(m,[changed])
        self.assertEqual(assemble_period(m,reports),assemble_period(m,copy.deepcopy(reports)))

    def test_missing_pinned_day_is_error(self):
        with self.assertRaises(AnnualError):assemble_period(manifest(chain_days(1)),[])

    def test_explicit_missing_day_is_unknown(self):
        reports=chain_days(3);refs={r['bucket_start']:_hash(r) for r in [reports[0],reports[2]]}
        m=make_manifest(SOURCE,reports[0]['bucket_start'],reports[-1]['bucket_end'],refs)
        data=assemble_period(m,[reports[0],reports[2]])
        self.assertEqual(data['diagnostics']['days_missing'],1);self.assertEqual(data['diagnostics']['covered_seconds'],'172800')
        self.assertEqual(len(data['energy_input']['intervals']),3)

    def test_annual_net_reference_365_days(self):
        reports=chain_days(365,'2025-01-01T00:00:00Z');m=manifest(reports);t=short_tariff(mode='net_period')
        t.update(start=m['start'],end=m['end']);t['rates'][0].update(start=t['start'],end=t['end'])
        result=estimate_net_period(t,m,reports)
        # (365 import - 91.25 export) * synthetic40 = 10950.
        self.assertEqual(result['estimate']['model_total'],'10950.00')
        self.assertEqual(result['diagnostics']['days_pinned'],365)
        self.assertTrue(result['estimate']['energy_estimated']);self.assertFalse(result['estimate']['supplier_invoice'])

    def test_leap_year_366_days(self):
        reports=chain_days(366,'2024-01-01T00:00:00Z');data=assemble_period(manifest(reports),reports)
        self.assertEqual(data['diagnostics']['known_import_kwh'],'366')
        self.assertEqual(data['diagnostics']['covered_seconds'],str(366*86400))

    def test_partial_net_year_not_published_as_partial_net_cost(self):
        reports=chain_days(2);m=make_manifest(SOURCE,reports[0]['bucket_start'],reports[-1]['bucket_end'],{reports[0]['bucket_start']:_hash(reports[0])})
        t=short_tariff(mode='net_period');t.update(start=m['start'],end=m['end']);t['rates'][0].update(start=t['start'],end=t['end'])
        result=estimate_net_period(t,m,[reports[0]])
        self.assertIsNone(result['estimate']['model_total']);self.assertIsNone(result['estimate']['known_interval_net_subtotal'])

    def test_intraday_price_allocation_not_invented_for_gross(self):
        reports=chain_days(1);m=manifest(reports);t=short_tariff();t.update(start=m['start'],end=m['end']);t['rates'][0].update(start=t['start'],end=t['end'])
        with self.assertRaises(AnnualError):estimate_net_period(t,m,reports)

    def test_mismatched_tariff_period(self):
        with self.assertRaises(AnnualError):estimate_net_period(short_tariff(mode='net_period'),manifest(chain_days(1)),chain_days(1))

    def test_altered_counter_delta_or_noncanonical_report_rejected(self):
        for key,value in [('import_kwh','2'),('left_import','0100'),('right_import','99'),('context_sha256','bad')]:
            r=full_day();r['segments'][0][key]=value
            with self.subTest(key=key):
                with self.assertRaises((AnnualError,ValueError)):validate_day(r)

    def test_manifest_validation_and_period_limit(self):
        m=manifest(chain_days(1));m['days'].append(copy.deepcopy(m['days'][0]))
        with self.assertRaises(AnnualError):validate_manifest(m)
        with self.assertRaises(AnnualError):make_manifest(SOURCE,DAY,'2028-01-01T00:00:00Z',{})
        with self.assertRaises(AnnualError):make_manifest(SOURCE,DAY,END,{'2026-12-04T00:00:00Z':None})

    def test_utc_days_cover_local_offset_period(self):
        m=make_manifest(SOURCE,'2026-12-02T00:00:00+01:00','2026-12-03T00:00:00+01:00',{})
        self.assertEqual(len(m['days']),2);self.assertEqual(m['start'],'2026-12-01T23:00:00Z')

    def test_empty_year_is_unknown_not_free_energy(self):
        m=make_manifest(SOURCE,'2025-01-01T00:00:00Z','2026-01-01T00:00:00Z',{})
        data=assemble_period(m,[]);self.assertEqual(data['diagnostics']['days_missing'],365)
        self.assertEqual(data['energy_input']['intervals'][0]['quality'],'unknown')

    def test_overlap_between_daily_artifacts_rejected(self):
        reports=chain_days(2);second=reports[1]['segments'][0]
        second['start']='2026-12-02T23:59:50Z'
        with self.assertRaises(AnnualError):assemble_period(manifest(reports),reports)

    def test_no_input_mutation(self):
        reports=chain_days(2);m=manifest(reports);before=copy.deepcopy((reports,m))
        assemble_period(m,reports);self.assertEqual((reports,m),before)


if __name__=='__main__':unittest.main()
