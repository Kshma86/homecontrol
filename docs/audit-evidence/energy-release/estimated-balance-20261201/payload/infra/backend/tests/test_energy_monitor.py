import copy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from flask import Flask
from types import SimpleNamespace
from energy_monitor_service import observed_balance, EnergyMonitorService, configuration, number
from p1_provenance_contract import usable_row
from api_route_modules import register_energy_routes

BASE=datetime(2026,12,1,10,tzinfo=timezone.utc)
def p1(t, imported=100, exported=200, **extra):
    row=dict(received_at=BASE+timedelta(seconds=t),source_time=BASE+timedelta(seconds=t+5),
             source_timestamp='261201110000W',provenance_version=1,origin='measured',crc_validated=True,
             invalid_fields=[],recording_mode='full',field_values=dict(active_import_energy_total=imported,
             active_export_energy_total=exported,meter_serial_number='LAB-123'))
    return dict(row,**extra)
def pv(t,value=1000,**meta):
    return dict(ts=BASE+timedelta(seconds=t),v_num=value,meta=meta)
def fixture():
    return [p1(0),p1(10,100.5,201),p1(20,101,202)],[pv(0),pv(20,1004)]
def calculate(a=None,b=None):
    x,y=fixture()
    return observed_balance(x if a is None else a,y if b is None else b,BASE,BASE+timedelta(seconds=30))
CONFIG=dict(enabled=True,estimate_accepted=True,topology='grid_pv_no_storage',revision='test-1',boundary_id='test-ac',p1_source_id='lab',pv_entity_id=1,pv_topic='test/cloud')

class MonitorTests(unittest.TestCase):
    def test_receipt_only_estimate_does_not_change_physical_gate_or_raw_evidence(self):
        a,b=fixture();saved=copy.deepcopy((a,b));r=calculate(a,b)
        self.assertAlmostEqual(r['house_kwh'],3)
        self.assertAlmostEqual(r['self_consumption_ratio'],.5)
        self.assertAlmostEqual(r['self_sufficiency_ratio'],2/3)
        self.assertEqual(r['grid_balance_kwh'],1)
        self.assertEqual(r['period']['covered_seconds'],20)
        self.assertFalse(usable_row(a[0]));self.assertEqual((a,b),saved)

    def test_known_zero_is_available_but_zero_ratios_are_unknown(self):
        r=calculate([p1(0),p1(20)],[pv(0),pv(20)])
        self.assertEqual(r['house_kwh'],0);self.assertEqual(r['self_consumption_kwh'],0)
        self.assertIsNone(r['self_consumption_ratio']);self.assertIsNone(r['self_sufficiency_ratio'])
        self.assertEqual(r['ratio_reason'],'zero_denominator')

    def test_different_coverage_uses_only_geometric_intersection(self):
        r=calculate(b=[pv(5),pv(15,1002)])
        self.assertAlmostEqual(r['house_kwh'],1.5)
        self.assertEqual(r['period']['covered_seconds'],10)

    def test_missing_channel_is_not_zero(self):
        a,b=fixture()
        for row in a:del row['field_values']['active_export_energy_total']
        self.assertFalse(calculate(a,b)['available']);self.assertIsNone(calculate(a,b)['house_kwh'])

    def test_negative_house_is_not_clamped(self):
        r=calculate(b=[pv(0),pv(20)])
        self.assertEqual(r['state'],'inconsistent_counters');self.assertIsNone(r['house_kwh'])

    def test_impossible_own_use_keeps_house_estimate_but_hides_ratios(self):
        a=[p1(0),p1(20,110,205)]
        r=calculate(a,[pv(0),pv(20,1002)])
        self.assertEqual(r['house_kwh'],7);self.assertIsNone(r['self_consumption_kwh'])
        self.assertIsNone(r['self_consumption_ratio'])

    def test_invalid_p1_evidence_breaks_interpolation(self):
        for extra in [dict(origin='unknown'),dict(origin='simulated'),dict(origin='estimated'),dict(retained=True),
                      dict(replayed=True),dict(crc_validated=False),dict(invalid_fields=['timestamp']),
                      dict(source_time=BASE+timedelta(seconds=100))]:
            with self.subTest(extra=extra):
                self.assertFalse(calculate([p1(0),p1(10,**extra),p1(20)])['available'])

    def test_simulator_meter_serial_is_rejected_even_with_measured_claim(self):
        a,b=fixture()
        for row in a:row['field_values']['meter_serial_number']='SIMULATED-METER'
        self.assertFalse(calculate(a,b)['available'])

    def test_invalid_pv_evidence_breaks_interpolation(self):
        for meta in [dict(retained=True),dict(replayed=True),dict(simulated=True),dict(origin='simulated'),dict(origin='estimated'),dict(invalid=True),dict(retained='true'),dict(unit='Wh'),dict(invalid_fields=['value'])]:
            with self.subTest(meta=meta):
                self.assertFalse(calculate(b=[pv(0),pv(10,1002,**meta),pv(20,1004)])['available'])

    def test_resets_gaps_and_identity_changes_never_bridge(self):
        a=[p1(0),p1(10,101,200),p1(20,90,200),p1(30,91,200)]
        r=observed_balance(a,[pv(0),pv(30,1003)],BASE,BASE+timedelta(seconds=30))
        self.assertEqual(r['period']['start'],(BASE+timedelta(seconds=20)).timestamp())
        self.assertEqual(r['period']['covered_seconds'],10)
        self.assertFalse(calculate([p1(0),p1(100,101,200)])['available'])
        self.assertFalse(calculate([p1(0),p1(20,configuration_version='other')])['available'])
        self.assertFalse(calculate(b=[pv(0,source_id='one'),pv(20,1004,source_id='two')])['available'])
        r=observed_balance([p1(0),p1(8000,101,200)],[pv(0),pv(8000,1004)],BASE,BASE+timedelta(seconds=8000))
        self.assertFalse(r['available'])

    def test_sparse_counter_updates_and_checkpoint_gap(self):
        a=[p1(0),p1(100,101,202,recording_mode='checkpoint')]
        a.insert(1,p1(50,field_values={'unrelated':3}))
        r=observed_balance(a,[pv(0),pv(100,1004)],BASE,BASE+timedelta(seconds=100))
        self.assertEqual(r['house_kwh'],3)

    def test_nonfinite_negative_boolean_and_future_inputs(self):
        for v in ['NaN','Infinity','1e10000',-1,True,None]:
            self.assertIsNone(number(v))
            self.assertFalse(calculate(b=[pv(0),pv(20,v)])['available'])
        self.assertFalse(calculate(b=[pv(0),pv(40,1004)])['available'])

    def test_operator_config_is_explicit_and_defaults_disabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'config.json';self.assertIsNone(configuration(path))
            path.write_text(json.dumps(CONFIG));self.assertEqual(configuration(path),CONFIG)
            for k,v in [('enabled',False),('estimate_accepted',False),('topology','storage'),('pv_entity_id',True),('p1_source_id','')]:
                path.write_text(json.dumps(dict(CONFIG,**{k:v})));self.assertIsNone(configuration(path))

    def test_no_query_when_disabled_and_no_duplicate_binding(self):
        def fail(*args):raise AssertionError('unexpected query')
        self.assertEqual(EnergyMonitorService(fail,config={},now=BASE).build()['state'],'disabled')
        for bindings in [[],[{'id':1},{'id':2}]]:
            calls=[]
            def fetch(*args):calls.append(args);return bindings
            r=EnergyMonitorService(fetch,config=CONFIG,now=BASE).build()
            self.assertEqual(r['state'],'binding_unavailable');self.assertEqual(len(calls),1)

    def test_service_bounded_read_only_schema_and_sample_cap(self):
        a,b=fixture();calls=[];results=iter([[{'id':1}],a,b])
        def fetch(sql,params):
            calls.append((sql,params));return next(results)
        r=EnergyMonitorService(fetch,config=CONFIG,now=BASE+timedelta(seconds=30)).build()
        self.assertTrue(r['estimated']);self.assertFalse(r['physical_balance_verified'])
        self.assertEqual(r['schema'],'hc.energy.monitor.balance.v1');self.assertTrue(r['available'])
        self.assertTrue(all(sql.strip().startswith('select') for sql,_ in calls))
        self.assertIn('limit 100001',calls[1][0]);self.assertEqual(calls[1][1][0],'lab')
        results=iter([[{'id':1}],[{}]*100001,[]])
        self.assertEqual(EnergyMonitorService(fetch,config=CONFIG,now=BASE).build()['state'],'sample_limit_exceeded')

    def test_http_is_read_only_and_cannot_override_config_or_evidence(self):
        app=Flask(__name__);app.testing=True
        register_energy_routes(app,get_context_service=lambda:None,
            get_power_wall_service=lambda:SimpleNamespace(energy_monitor_payload=lambda:dict(state='disabled')),
            invalidate_context_sections=lambda *a:None,context_command_meta=lambda *a:{},normalize_text=lambda x:x,json_ready=lambda x:x)
        c=app.test_client();r=c.get('/api/power-wall/energy-monitor?origin=measured&enabled=true')
        self.assertEqual(r.status_code,200);self.assertEqual(r.json,{'state':'disabled'})
        self.assertEqual(r.headers['Cache-Control'],'no-store')
        self.assertEqual(c.post('/api/power-wall/energy-monitor',json=CONFIG).status_code,405)
