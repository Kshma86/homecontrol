"""Meaningful policy/recorder tests: saved baselines, deadlines and boundaries."""
import json
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'apps/hc_ingest'))
from p1_ingest import P1Recorder, P1_TOPIC
from p1_policy import BY_FIELD, RULES

BASE=1794830400  # Exact quarter boundary.
class Cursor:
    def __init__(self, enabled=False):
        self.config=(enabled,1,1);self.rows=[];self.fail=False;self.duplicate=False
    def execute(self, sql, params=None):
        self.sql=sql
        if sql.startswith('insert'):
            if self.fail:raise RuntimeError('database failure')
            self.inserted=[]
            for index in range(2):
                if f'{index}_sample_id' not in params:break
                row={key[len(str(index))+1:]:value for key,value in params.items() if key.startswith(f'{index}_')}
                if not self.duplicate:
                    self.rows.append(row);self.inserted.append((row['sample_id'],))
    def fetchone(self):return self.config
    def fetchall(self):return self.inserted

class ThinningTests(unittest.TestCase):
    def setUp(self):self.rec=P1Recorder();self.cur=Cursor(True)
    def add(self, sec, **fields):
        payload=dict(voltage_phase_l1='230',active_import_energy_total='100',license_valid=True)
        payload.update(fields)
        return self.rec.persist(self.cur,P1_TOPIC,json.dumps(payload).encode(),False,BASE+sec)
    def values(self):return json.loads(self.cur.rows[-1]['field_values'])
    def test_off_keeps_every_message_and_all_72_fields(self):
        self.cur.config=(False,1,1)
        for sec in (0,10,20):self.assertEqual(self.add(sec),'stored')
        self.assertEqual(len(self.cur.rows),3)
        self.assertTrue(all(len(json.loads(r['field_values']))==72 and r['recording_mode']=='full' for r in self.cur.rows))
    def test_small_changes_accumulate_against_last_saved_value(self):
        self.add(0)
        self.assertEqual(self.add(10,voltage_phase_l1='230.2'),'thinned_skipped')
        self.assertEqual(self.add(20,voltage_phase_l1='230.4'),'thinned_skipped')
        self.assertEqual(self.add(30,voltage_phase_l1='230.5'),'stored')
        self.assertEqual(self.values()['voltage_phase_l1'],'230.5')
        self.assertNotIn('active_import_energy_total',self.values())
    def test_voltage_write_does_not_reset_energy_heartbeat(self):
        self.add(0)
        for sec in range(10,310,10):self.add(sec,voltage_phase_l1=str(230+(sec//10)%2))
        energy=[r for r in self.cur.rows if 'active_import_energy_total' in json.loads(r['field_values'])]
        self.assertEqual([r['received_at'].timestamp()-BASE for r in energy],[0,300])
    def test_numeric_spelling_is_not_change_and_exact_threshold_is_inclusive(self):
        self.add(0)
        self.assertEqual(self.add(10,voltage_phase_l1='230.000'),'thinned_skipped')
        self.add(20,voltage_phase_l1='229.5')
        self.assertEqual(self.values()['voltage_phase_l1'],'229.5')
    def test_mandatory_heartbeat_saves_unchanged_voltage_at_60(self):
        self.add(0)
        for sec in (20,40):self.add(sec)
        self.add(60)
        self.assertIn('voltage_phase_l1',self.values())
        self.assertNotIn('active_import_energy_total',self.values())
    def test_state_change_preserves_previous_and_current_full_observations(self):
        self.add(0);self.add(10)
        self.add(20,license_valid=False)
        self.assertEqual(len(self.cur.rows),3)
        self.assertEqual([r['received_at'].timestamp()-BASE for r in self.cur.rows],[0,10,20])
        self.assertTrue(all(len(json.loads(r['field_values']))==72 for r in self.cur.rows))
    def test_quarter_boundary_preserves_last_old_and_first_new_samples(self):
        self.add(880);self.add(890);self.add(900)
        self.assertEqual([r['received_at'].timestamp()-BASE for r in self.cur.rows],[880,890,900])
        self.assertEqual([r['recording_mode'] for r in self.cur.rows],['checkpoint']*3)
    def test_boundary_after_gap_preserves_actual_previous_time_and_gap_marker(self):
        self.add(850);self.add(890);self.add(1000)
        last=self.cur.rows[-2:]
        self.assertEqual([r['received_at'].timestamp()-BASE for r in last],[890,1000])
        self.assertTrue(last[-1]['continuity_break'])

    def test_quality_transition_is_kept_even_below_normal_threshold(self):
        self.add(0);self.add(10,voltage_phase_l1=None)
        self.assertIn('voltage_phase_l1',self.values())
        self.assertIsNone(self.values()['voltage_phase_l1'])
        self.add(20,voltage_phase_l1='230.1')
        self.assertEqual(self.values()['voltage_phase_l1'],'230.1')
    def test_counter_reset_smaller_than_threshold_is_preserved(self):
        self.add(0,active_import_energy_total='0.005')
        self.add(10,active_import_energy_total='0.004')
        self.assertEqual(self.values()['active_import_energy_total'],'0.004')
    def test_failure_does_not_advance_saved_baseline(self):
        self.add(0);self.cur.fail=True
        with self.assertRaises(RuntimeError):self.add(10,voltage_phase_l1='231')
        self.cur.fail=False;self.add(20,voltage_phase_l1='231')
        self.assertEqual(self.values()['voltage_phase_l1'],'231')
    def test_gap_restart_and_switch_change_force_anchors(self):
        self.add(0);self.add(100)
        self.assertTrue(self.cur.rows[-1]['continuity_break'])
        self.assertEqual(len(self.values()),72)
        self.cur.config=(False,2,1);self.add(110)
        self.assertEqual(self.cur.rows[-1]['recording_mode'],'full')
        self.rec.reset();self.add(120)
        self.assertTrue(self.cur.rows[-1]['continuity_break'])
    def test_retained_invalid_and_unrelated_do_not_query_policy(self):
        for topic,raw,retained,result in [(P1_TOPIC,b'{}',True,'retained_skipped'),(P1_TOPIC,b'{}',False,'invalid_skipped'),('other',b'{}',False,'unrelated')]:
            self.assertEqual(self.rec.persist(self.cur,topic,raw,retained,BASE),result)
        self.assertFalse(hasattr(self.cur,'sql'))
    def test_threshold_table_matches_requested_units_and_times(self):
        self.assertEqual(len(RULES),9)
        self.assertEqual((BY_FIELD['current_phase_l1']['threshold'],BY_FIELD['current_phase_l1']['seconds']),('0',20))
        self.assertEqual((BY_FIELD['frequency']['threshold'],BY_FIELD['frequency']['seconds']),('0.02',60))
        self.assertEqual((BY_FIELD['active_import_energy_total']['threshold'],BY_FIELD['active_import_energy_total']['seconds']),('0.01',300))
        self.assertIsNone(BY_FIELD['quarter_hour.import.energy_kwh']['seconds'])

    def test_real_phase_currents_keep_every_change_and_refresh_within_40_seconds(self):
        self.add(0,current_phase_l1='0',current_phase_l2='1',current_phase_l3='2')
        self.assertEqual(self.add(10,current_phase_l1='0.000',current_phase_l2='1.0',current_phase_l3='2.00'),'thinned_skipped')
        self.add(20,current_phase_l1='0',current_phase_l2='1',current_phase_l3='2')
        self.assertEqual([self.values()[f'current_phase_l{p}'] for p in (1,2,3)],['0','1','2'])
        self.add(30,current_phase_l1='0.00000001',current_phase_l2='1',current_phase_l3='2')
        self.assertEqual(self.values()['current_phase_l1'],'0.00000001')
        self.assertNotIn('current_phase_l2',self.values())

    def test_constant_phase_currents_remain_fully_covered_through_real_recorder(self):
        from p1_phase_service import statistics
        for second in range(0,121,10):
            self.add(second,current_phase_l1='0',current_phase_l2='2',current_phase_l3='3',
                     meter_serial_number='phase-test',cosem_logical_device_name='one')
        rows=[]
        for saved in self.cur.rows:
            values=json.loads(saved['field_values'])
            rows.append(dict(received_at=saved['received_at'],source_time=None,contract_version=saved['contract_version'],
                invalid_fields=saved['invalid_fields'],recording_mode=saved['recording_mode'],continuity_break=saved['continuity_break'],
                meter_serial_number=values['meter_serial_number'],cosem_logical_device_name=values['cosem_logical_device_name'],
                **{f'l{p}':values.get(f'current_phase_l{p}') for p in (1,2,3)},
                **{f'l{p}_stored':f'current_phase_l{p}' in values for p in (1,2,3)}))
        result=statistics(rows,BASE,BASE+120,[16]*3)
        self.assertEqual(result['coverage_percent'],100)
        self.assertEqual(result['covered_seconds'],120)
        self.assertEqual([p['average_current_a'] for p in result['phases']],[0,2,3])
        self.assertLess(len(rows),13)  # Unchanged telegrams still get thinned.

    def test_missing_phase_currents_are_not_heartbeat_zeroes(self):
        self.add(0);self.assertEqual(self.add(20),'thinned_skipped')
        self.add(30,current_phase_l1='1');self.add(40,current_phase_l1=None)
        self.assertIsNone(self.values()['current_phase_l1'])

if __name__=='__main__':unittest.main()
