import copy
from datetime import datetime,timedelta,timezone
import importlib.util
import json
from pathlib import Path
import tempfile
import os
from contextlib import ExitStack
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('tested_daily_worker',HERE/'runtime/worker.py')
w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)
spec=importlib.util.spec_from_file_location('tested_daily_install',HERE/'install.py')
i=importlib.util.module_from_spec(spec);spec.loader.exec_module(i)
CONFIG=json.loads((HERE/'runtime/config.json').read_text())
SEED=json.loads((HERE.with_name('p1-day-collection-20261202')/'readonly-preview.json').read_text())['report']


def at(value):return datetime.fromisoformat(value.replace('Z','+00:00'))


def report(bucket):
    value=copy.deepcopy(SEED);offset=w.day(bucket)-w.day(CONFIG['start'])
    for key in ('bucket_start','bucket_end','scan_start'):
        value[key]=(at(value[key])+offset).isoformat().replace('+00:00','Z')
    for segment in value['segments']:
        for key in ('start','end'):segment[key]=(at(segment[key])+offset).isoformat().replace('+00:00','Z')
    return value


class Fake:
    def __init__(self):
        self.store={CONFIG['start']:[dict(report=SEED,sha256=CONFIG['seed_sha256'])]}
        self.calls=[];self.crash_after_commit=False;self.bad_read=False

    def backend(self,action,bucket,**extra):
        self.calls.append((action,bucket))
        if action=='existing':return copy.deepcopy(self.store.get(bucket,[]))
        if action=='snapshot':
            value=report(bucket);return dict(report=value,sha256=w.canonical(value))
        if action=='validate':return dict(report=extra['report'],sha256=w.canonical(extra['report']))
        if action=='read':
            item=copy.deepcopy(next(r for r in self.store[bucket] if r['sha256']==extra['pin']))
            if self.bad_read:item['report']['rows_examined']+=1
            return item
        raise AssertionError(action)

    def sql(self,sql,readonly=True):
        raise AssertionError('Use AppendFake to bind the actual SQL builder input')


class FlowTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.state=Path(self.temp.name);self.engine=Fake();self.append=w.append_sql
        def append(value,bucket,pin,config):
            result=self.append(value,bucket,pin,config)
            self.writing=(value,bucket,pin)
            return result
        self.patch=patch.object(w,'append_sql',side_effect=append);self.patch.start();self.addCleanup(self.patch.stop)
        def sql(code,readonly=True):
            self.assertFalse(readonly);value,bucket,pin=self.writing
            self.engine.calls.append(('append',bucket))
            self.engine.store.setdefault(bucket,[dict(report=copy.deepcopy(value),sha256=pin)])
            if self.engine.crash_after_commit:
                self.engine.crash_after_commit=False;raise w.Failure('ambiguous_commit')
            return dict(document=value,artifact_sha256=pin)
        self.engine.sql=sql

    def run_days(self,now='2026-12-03T02:00:00Z'):
        return w.process(self.engine,CONFIG,self.state,at(now))

    def test_seed_reused_without_append(self):
        result=self.run_days('2026-12-02T02:00:00Z')
        self.assertEqual(len(result['completed']),1)
        self.assertFalse(result['completed'][0]['inserted'])
        self.assertEqual(result['next_day'],'2026-12-02T00:00:00Z')
        self.assertFalse(any(c[0]=='append' for c in self.engine.calls))

    def test_next_day_snapshot_append_and_exact_read(self):
        result=self.run_days();self.assertEqual(len(result['completed']),2)
        self.assertTrue(result['completed'][1]['inserted'])
        self.assertEqual(result['completed'][1]['covered_seconds'],11191.742344)
        self.assertTrue(result['completed'][1]['partial'])

    def test_repeated_tick_has_no_work(self):
        self.run_days();before=copy.deepcopy(self.engine.store)
        result=self.run_days();self.assertEqual(result['completed'],[])
        self.assertEqual(before,self.engine.store)

    def test_catchup_limited_then_continues(self):
        first=self.run_days('2026-12-20T02:00:00Z')
        self.assertEqual(len(first['completed']),7);self.assertTrue(first['remaining_backlog'])
        second=self.run_days('2026-12-20T02:00:00Z')
        self.assertEqual(len(second['completed']),7)
        self.assertEqual(len(self.engine.store),14)

    def test_ambiguous_commit_retries_same_pending_pin(self):
        self.engine.crash_after_commit=True
        with self.assertRaisesRegex(w.Failure,'ambiguous_commit'):self.run_days()
        pending=w.read(self.state/'pending.json');pin=pending['sha256']
        self.assertEqual(w.read(self.state/'progress.json')['next_day'],pending['day'])
        self.engine.calls=[];result=self.run_days()
        self.assertEqual(result['completed'][0]['sha256'],pin)
        self.assertFalse(any(call[0] in ('snapshot','append') for call in self.engine.calls))
        self.assertEqual(len(self.engine.store[pending['day']]),1)

    def test_readback_failure_retains_pending_without_cursor_advance(self):
        self.engine.bad_read=True
        with self.assertRaises(w.Failure):self.run_days()
        self.assertTrue((self.state/'pending.json').exists())
        self.assertFalse((self.state/'progress.json').exists())
        self.assertFalse((self.state/'last-success.json').exists())

    def test_multiple_variants_are_not_silently_selected(self):
        self.engine.store[CONFIG['start']].append(dict(report=SEED,sha256='0'*64))
        with self.assertRaisesRegex(w.Failure,'ambiguous_existing_day'):self.run_days()
        self.assertFalse((self.state/'progress.json').exists())

    def test_pending_hash_tamper_blocks_before_write(self):
        w.atomic(self.state/'pending.json',dict(day=CONFIG['start'],report=SEED,sha256='0'*64))
        with self.assertRaisesRegex(w.Failure,'artifact_integrity'):self.run_days()
        self.assertEqual(self.engine.calls,[])

    def test_pending_conflicting_existing_pin_blocks(self):
        w.atomic(self.state/'pending.json',dict(day=CONFIG['start'],report=SEED,sha256=CONFIG['seed_sha256']))
        self.engine.store[CONFIG['start']][0]['sha256']='0'*64
        with self.assertRaisesRegex(w.Failure,'existing_pin_conflict'):self.run_days()

    def test_seed_pin_must_not_change(self):
        value=copy.deepcopy(SEED);value['rows_examined']+=1
        self.engine.store[CONFIG['start']]=[dict(report=value,sha256=w.canonical(value))]
        with self.assertRaisesRegex(w.Failure,'seed_pin_changed'):self.run_days()

    def test_progress_write_failure_recovers_committed_day(self):
        atomic=w.atomic
        def fail_progress(path,value):
            if path.name=='progress.json':raise OSError('simulated_disk_failure')
            return atomic(path,value)
        with patch.object(w,'atomic',side_effect=fail_progress):
            with self.assertRaises(OSError):self.run_days('2026-12-02T02:00:00Z')
        self.engine.calls=[];result=self.run_days('2026-12-02T02:00:00Z')
        self.assertEqual(result['next_day'],'2026-12-02T00:00:00Z')
        self.assertFalse(any(c[0]=='snapshot' for c in self.engine.calls))

    def test_empty_day_is_unknown_partial(self):
        backend=self.engine.backend
        def wrapped(action,bucket,**extra):
            item=backend(action,bucket,**extra)
            if action=='snapshot':
                item['report'].update(rows_examined=0,segments=[],issues={})
                item['sha256']=w.canonical(item['report'])
            return item
        self.engine.backend=wrapped
        result=self.run_days()['completed'][-1]
        self.assertEqual(result['covered_seconds'],0)
        self.assertTrue(result['partial']);self.assertFalse(result['physical_balance_verified'])

    def test_midnight_crossing_edge_excluded_from_coverage(self):
        value=copy.deepcopy(SEED)
        value['segments'][0].update(start='2026-11-30T23:59:50Z',end='2026-12-01T00:00:10Z')
        config={**CONFIG,'seed_sha256':w.canonical(value)}
        self.engine.store[config['start']]=[dict(report=value,sha256=config['seed_sha256'])]
        result=w.process(self.engine,config,self.state,at('2026-12-02T02:00:00Z'))
        self.assertAlmostEqual(result['completed'][0]['covered_seconds'],11191.742344-309.948622)

    def test_symlink_state_file_rejected(self):
        target=self.state/'target';target.write_text('{}')
        link=self.state/'progress.json';link.symlink_to(target)
        with self.assertRaisesRegex(w.Failure,'symlink_state_file'):self.run_days()


class PlanTests(unittest.TestCase):
    def test_open_day_excluded(self):
        self.assertEqual(w.planned_days(CONFIG['start'],at('2026-12-01T22:00:00Z'),CONFIG),[])

    def test_grace_period_excluded(self):
        self.assertEqual(w.planned_days(CONFIG['start'],at('2026-12-02T00:59:59Z'),CONFIG),[])

    def test_grace_boundary_included(self):
        self.assertEqual(w.planned_days(CONFIG['start'],at('2026-12-02T01:00:00Z'),CONFIG),[CONFIG['start']])

    def test_offset_clock_converted_by_comparison(self):
        self.assertEqual(w.planned_days(CONFIG['start'],at('2026-12-02T01:30:00+02:00'),CONFIG),[])

    def test_utc_boundary_not_local_dst(self):
        config={**CONFIG,'start':'2027-03-27T00:00:00Z'}
        self.assertEqual(w.planned_days(config['start'],at('2027-03-29T01:00:00Z'),config),['2027-03-27T00:00:00Z','2027-03-28T00:00:00Z'])

    def test_invalid_calendar_date_rejected(self):
        with self.assertRaises(ValueError):w.day('2026-02-30T00:00:00Z')

    def test_non_midnight_rejected(self):
        with self.assertRaises(w.Failure):w.day('2026-12-01T01:00:00Z')

    def test_naive_clock_rejected(self):
        with self.assertRaises(w.Failure):w.planned_days(CONFIG['start'],datetime(2026,12,2),CONFIG)

    def test_excess_limit_rejected(self):
        with self.assertRaises(w.Failure):w.planned_days(CONFIG['start'],at('2026-12-10T00:00:00Z'),{**CONFIG,'max_days_per_run':8})

    def test_root_required_before_worker_io(self):
        with patch.object(w.os,'geteuid',return_value=1000),patch.object(w,'seal') as seal:
            self.assertEqual(w.main(['run']),1);seal.assert_not_called()

    def test_sql_literal_markers_escaped(self):
        self.assertTrue(w.literal('$hc_daily_0$').startswith('$hc_daily_1$'))
        with self.assertRaises(w.Failure):w.literal('a\0b')


class InstallerTests(unittest.TestCase):
    def test_root_required_before_preflight(self):
        with patch.object(i.os,'geteuid',return_value=1000),patch.object(i,'preflight') as check:
            with self.assertRaisesRegex(i.worker.Failure,'root_required'):i.install(object(),enable=True)
            check.assert_not_called()

    def test_enable_required_before_preflight(self):
        with patch.object(i.os,'geteuid',return_value=0),patch.object(i,'preflight') as check:
            with self.assertRaisesRegex(i.worker.Failure,'explicit_enable_required'):i.install(object(),enable=False)
            check.assert_not_called()

    def test_activation_checks_before_enable(self):
        events=[]
        class Host:
            def verify_units(self):events.append('verify')
            def execute(self,action):events.append(action);return {'ok':True}
            def systemctl(self,*args):events.append(args)
            def timer_active(self):events.append('active');return True
        i.activate(Host())
        self.assertEqual(events,['verify','check','run',('daemon-reload',),('enable','--now',i.NAMES[1]),'active'])

    def test_bootstrap_failure_does_not_enable_timer(self):
        events=[]
        class Host:
            def verify_units(self):pass
            def execute(self,action):return {'ok':action!='run'}
            def systemctl(self,*args):events.append(args)
        with self.assertRaisesRegex(i.worker.Failure,'bootstrap_failed'):i.activate(Host())
        self.assertEqual(events,[])

    def test_atomic_install_file_never_overwrites_collision(self):
        with tempfile.TemporaryDirectory() as name:
            path=Path(name)/'unit';path.write_bytes(b'old')
            with self.assertRaises(FileExistsError):i.write_new(path,b'new')
            self.assertEqual(path.read_bytes(),b'old')
            self.assertEqual([p.name for p in Path(name).iterdir()],['unit'])

    def install_flow(self,fail=False):
        events=[]
        with tempfile.TemporaryDirectory() as name,ExitStack() as stack:
            root=Path(name);lib=root/'lib';units=root/'units';units.mkdir();state=root/'state';state.mkdir()
            files={lib/'worker.py':b'reviewed',units/i.NAMES[0]:b'service',units/i.NAMES[1]:b'timer'}
            class Host:
                def app_state(self):return {'app':'unchanged'}
                def verify_units(self):events.append('verify')
                def execute(self,action):
                    events.append(action)
                    if action=='run':(state/'progress.json').write_text('retained')
                    return dict(ok=True)
                def systemctl(self,*args):events.append(args)
                def timer_active(self):return not fail
            for name,value in [('LIB',lib),('UNITS',units),('STATE',state)]:stack.enter_context(patch.object(i,name,value))
            stack.enter_context(patch.object(i.os,'geteuid',return_value=0))
            stack.enter_context(patch.object(i,'preflight',return_value={'ok':True}))
            stack.enter_context(patch.object(i,'expected_files',return_value=files))
            stack.enter_context(patch.object(i,'private_state',side_effect=lambda:os.open(state/'lock',os.O_CREAT|os.O_RDWR,0o600)))
            try:result=i.install(Host(),enable=True)
            except i.worker.Failure as error:result=str(error)
            remaining=[p.exists() for p in files]
            progress=(state/'progress.json').read_text()
            receipt=(state/'installation.json').exists()
        return result,events,remaining,progress,receipt

    def test_installer_success_writes_receipt_after_activation(self):
        result,events,remaining,progress,receipt=self.install_flow()
        self.assertEqual(result['phase'],'daily_timer_enabled')
        self.assertTrue(all(remaining));self.assertTrue(receipt)
        self.assertNotIn(('stop',i.NAMES[0]),events)

    def test_installer_failure_reverts_files_keeps_day_progress(self):
        result,events,remaining,progress,receipt=self.install_flow(fail=True)
        self.assertEqual(result,'timer_not_active');self.assertFalse(any(remaining))
        self.assertEqual(progress,'retained');self.assertFalse(receipt)
        self.assertIn(('disable','--now',i.NAMES[1]),events)


if __name__=='__main__':unittest.main()
