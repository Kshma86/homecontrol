"""Synthetic full-recorder/reader checks; live services are never started."""
import copy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from p1_ingest import sample_from_message, P1Recorder, persist_p1, P1_TOPIC
from p1_contract import ESP_TOPIC
from p1_provenance_contract import summary, usable_row
from energy_history_service import p1_hourly_energy, EnergyHistoryService
from electricity_saldo_service import counter_rows, point, difference
from p1_phase_service import statistics, P1PhaseService
from p1_source_service import P1SourceMonitor
from tests.test_p1_thinning import Cursor

FIXTURE=json.loads(Path(__file__).with_name('fixtures').joinpath('energy_adapters_v1.json').read_text())
BASE=datetime(2026,11,29,12,tzinfo=timezone.utc)


def payload(simulated=False):
    value=copy.deepcopy(FIXTURE['esp'])
    if simulated:value.update(source='simulator',simulated=True,data_origin='simulation',crc_validated=False)
    return json.dumps(value).encode()


class RecordingCursor(Cursor):
    def __init__(self):
        super().__init__(True);self.statements=[]
    def execute(self,sql,params=None):
        self.statements.append((sql,copy.deepcopy(params)))
        super().execute(sql,params)


def energy_row(second,value='100',**extra):
    row=dict(received_at=BASE+timedelta(seconds=second),source_time=BASE+timedelta(seconds=second),
             source_timestamp=None,contract_version=2,invalid_fields=[],recording_mode='full',continuity_break=False,
             active_import_energy_total=value,active_export_energy_total='200',meter_serial_number='LAB-METER-A',
             cosem_logical_device_name='one',imported=value,exported='200',meter_serial='LAB-METER-A',logical_device='one',
             l1='1',l2='2',l3='3')
    row.update(extra);return row


class ProvenancePipelineTests(unittest.TestCase):
    def test_same_value_and_time_with_different_origin_has_a_different_fingerprint_and_uuid(self):
        real=sample_from_message(ESP_TOPIC,payload(),BASE.timestamp())
        simulated=sample_from_message(ESP_TOPIC,payload(True),BASE.timestamp())
        self.assertEqual(real['field_values'],simulated['field_values'])
        self.assertEqual(real['received_at'],simulated['received_at'])
        self.assertNotEqual(real['payload_hash'],simulated['payload_hash'])
        self.assertNotEqual(real['sample_id'],simulated['sample_id'])
        self.assertEqual(real['provenance']['origin'],'measured')
        self.assertEqual(simulated['provenance']['origin'],'simulated')

    def test_secrets_and_payload_auth_claims_are_not_stored_or_hashed_as_identity(self):
        raw=json.loads(payload());raw.update(password='synthetic-private',principal_id='forged',authentication='authenticated')
        clean=sample_from_message(ESP_TOPIC,payload(),BASE.timestamp())
        other=sample_from_message(ESP_TOPIC,json.dumps(raw).encode(),BASE.timestamp())
        self.assertEqual(clean,other)
        self.assertNotIn('synthetic-private',str(other))
        self.assertEqual(other['provenance']['authentication'],'unknown')

    def test_origin_only_change_survives_thinning_and_checkpoint_keeps_prior_evidence(self):
        recorder,cur=P1Recorder(),RecordingCursor()
        self.assertEqual(recorder.persist(cur,ESP_TOPIC,payload(),False,BASE.timestamp()),'stored')
        self.assertEqual(recorder.persist(cur,ESP_TOPIC,payload(),False,BASE.timestamp()+10),'thinned_skipped')
        self.assertEqual(recorder.persist(cur,ESP_TOPIC,payload(True),False,BASE.timestamp()+20),'stored')
        sql,params=cur.statements[-1]
        self.assertTrue(sql.startswith('with inserted_samples'))
        self.assertIn('insert into hc.utility_p1_sample',sql)
        self.assertIn('insert into hc.utility_p1_provenance',sql)
        self.assertEqual(params['p0_origin'],'measured')
        self.assertEqual(params['p1_origin'],'simulated')
        self.assertEqual(params['0_received_at'],BASE+timedelta(seconds=10))
        self.assertTrue(params['1_continuity_break'])
        self.assertEqual(len(json.loads(params['1_field_values'])),72)
        self.assertEqual(params['p0_sample_id'],params['0_sample_id'])
        self.assertEqual(params['p1_sample_id'],params['1_sample_id'])

    def test_single_packet_writer_also_uses_one_atomic_parent_and_sidecar_statement(self):
        cur=Mock(rowcount=1)
        self.assertEqual(persist_p1(cur,ESP_TOPIC,payload(),False,BASE.timestamp()),'stored')
        self.assertEqual(cur.execute.call_count,1)
        sql,params=cur.execute.call_args.args
        self.assertIn('join inserted_samples',sql)
        self.assertEqual(params['p0_sample_id'],params['0_sample_id'])

    def test_origin_change_failure_does_not_advance_recorder_or_last_saved_evidence(self):
        recorder,cur=P1Recorder(),RecordingCursor()
        recorder.persist(cur,ESP_TOPIC,payload(),False,BASE.timestamp())
        before=copy.deepcopy(recorder.previous)
        cur.fail=True
        with self.assertRaises(RuntimeError):recorder.persist(cur,ESP_TOPIC,payload(True),False,BASE.timestamp()+10)
        self.assertEqual(recorder.previous,before)

    def test_simulation_without_magic_meter_name_is_excluded_by_all_three_readers(self):
        rows=[energy_row(0,origin='simulated',provenance_version=1),energy_row(10,'101',origin='simulated',provenance_version=1)]
        history=p1_hourly_energy(rows,BASE.timestamp(),BASE.timestamp()+60)
        self.assertEqual(history[0]['values_kwh'],[None])
        self.assertEqual(counter_rows(rows),[])
        self.assertIsNone(point(rows[0]))
        self.assertEqual(statistics(rows,BASE.timestamp(),BASE.timestamp()+60,[16]*3)['covered_seconds'],0)

    def test_old_unknown_history_remains_numeric_and_explicitly_unverified(self):
        rows=[energy_row(0),energy_row(10,'101')]
        self.assertEqual(p1_hourly_energy(rows,BASE.timestamp(),BASE.timestamp()+60)[0]['values_kwh'],[1])
        self.assertEqual(point(rows[0])['provenance']['origin'],'unknown')
        quality=summary(rows)
        self.assertTrue(quality['unknown_origin_present'])
        self.assertFalse(quality['publisher_identity_verified'])
        self.assertEqual(quality['origin_counts']['unknown'],2)

    def test_provenance_context_change_breaks_energy_phase_and_saldo_edges(self):
        for field in ('source_id','configuration_version','channel_id'):
            a=energy_row(0,provenance_version=1,origin='measured',**{field:'a'})
            b=energy_row(10,'101',provenance_version=1,origin='measured',**{field:'b'})
            with self.subTest(field=field):
                self.assertEqual(p1_hourly_energy([a,b],BASE.timestamp(),BASE.timestamp()+60)[0]['values_kwh'],[None])
                self.assertEqual(statistics([a,b],BASE.timestamp(),BASE.timestamp()+60,[16]*3)['covered_seconds'],0)
                self.assertTrue(difference(point(a),point(b))['integrity_error'])

    def test_retained_replayed_estimated_and_failed_crc_records_are_excluded(self):
        for extra in ({'retained':True},{'replayed':True},{'origin':'estimated'},{'crc_validated':False}):
            row=energy_row(0,provenance_version=1,**extra)
            with self.subTest(extra=extra):
                self.assertFalse(usable_row(row));self.assertIsNone(point(row))
                self.assertEqual(summary([row])['excluded_samples'],1)

    def test_known_bad_or_future_meter_time_is_excluded_without_fabricating_receipt_time(self):
        for row in (energy_row(0,provenance_version=1,source_time=None,source_timestamp='bad'),
                    energy_row(0,provenance_version=1,source_time=BASE+timedelta(seconds=61))):
            self.assertFalse(usable_row(row))
            self.assertIsNone(point(row))
        legacy=energy_row(0,source_time=None,source_timestamp=None)
        self.assertTrue(usable_row(legacy))
        self.assertEqual(summary([legacy])['unknown_measurement_time_samples'],1)

    def test_actual_service_queries_use_the_additive_left_join_view(self):
        fetch=Mock(return_value=[])
        energy=EnergyHistoryService(fetch,now=lambda:BASE).build()
        p1query=next(call.args[0] for call in fetch.call_args_list if 'utility_p1_sample' in call.args[0])
        self.assertIn('utility_p1_sample_with_provenance',p1query)
        self.assertTrue(all('data_quality' in s for s in energy['series'] if s['role'].startswith('grid_')))
        fetch.reset_mock();P1PhaseService(fetch,now=lambda:BASE).snapshot()
        self.assertIn('utility_p1_sample_with_provenance',fetch.call_args.args[0])

    def test_shared_image_modules_match_and_ingest_dockerfile_packages_them(self):
        root=Path(__file__).resolve().parents[3]
        docker=(root/'apps/hc_ingest/Dockerfile').read_text()
        for name in ('energy_sample_contract.py','energy_adapters.py','energy_provenance_storage.py','p1_provenance_contract.py'):
            self.assertEqual((root/'infra/backend'/name).read_bytes(),(root/'apps/hc_ingest'/name).read_bytes())
            self.assertIn(name,docker)

    def test_live_snapshot_and_history_preserve_original_raw_reader_provenance(self):
        settings=Mock();settings.snapshot.return_value=dict(source_id='esp-p1-1',revision=1,updated_at='1970-01-01T00:00:00+00:00')
        monitor=P1SourceMonitor('localhost',1884,settings)
        monitor._on_connect(Mock(),None,{},0)
        monitor._on_message(None,None,SimpleNamespace(topic=ESP_TOPIC,payload=payload(True),retain=False))
        result=monitor.snapshot()
        self.assertEqual(result['provenance']['origin'],'simulated')
        self.assertEqual(result['live_history']['samples'][0]['provenance']['origin'],'simulated')
        result['live_history']['samples'][0]['provenance']['origin']='measured'
        self.assertEqual(monitor.snapshot()['live_history']['samples'][0]['provenance']['origin'],'simulated')


if __name__=='__main__':unittest.main()
