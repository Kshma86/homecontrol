import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch,MagicMock

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('tested_workbench_release',HERE/'release.py')
r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)


class PromotionTests(unittest.TestCase):
    def setUp(self):
        self.raw=json.dumps(dict(services={name:dict(image='old-'+name,environment={'OLD_FLAG':'1'}) for name in ('backend','frontend')})).encode()
        model=json.loads(self.raw)
        model['services']['frontend']['image']='new-frontend'
        model['services']['backend']['environment'].update(r.PATCH)
        self.updated=(json.dumps(model,indent=2,ensure_ascii=False)+'\n').encode()
        self.m=dict(compose_sha256=r.guard.digest(self.raw),promoted_compose_sha256=r.guard.digest(self.updated),environment_patch=r.PATCH,
                    services={'frontend':dict(previous_ref='old-frontend',candidate_image_id='new-frontend')})
    def test_exact_promotion(self):self.assertEqual(r.promoted(self.raw,self.m),self.updated)
    def test_frontend_only_promotion_keeps_backend_image(self):
        model=json.loads(self.raw);model['services']['frontend']['image']='new-frontend'
        self.m['services']={'frontend':self.m['services']['frontend']}
        self.m['promoted_compose_sha256']=r.guard.digest((json.dumps(model,indent=2,ensure_ascii=False)+'\n').encode())
        promoted=json.loads(r.promoted(self.raw,self.m))
        self.assertEqual(promoted['services']['backend']['image'],'old-backend')
        self.assertEqual(promoted['services']['frontend']['image'],'new-frontend')
    def test_concurrent_compose_edit(self):
        with self.assertRaisesRegex(r.guard.ReleaseError,'compose_changed'):r.promoted(self.raw+b' ',self.m)
    def test_only_declared_environment_patch(self):
        self.m['environment_patch']={'UNRELATED':'1'}
        with self.assertRaisesRegex(r.guard.ReleaseError,'unexpected_environment_patch'):r.promoted(self.raw,self.m)
    def test_other_image_not_replaced(self):
        self.m['services']['frontend']['previous_ref']='other'
        with self.assertRaisesRegex(r.guard.ReleaseError,'baseline_image_ref_changed'):r.promoted(self.raw,self.m)
    def test_wrong_promoted_hash(self):
        self.m['promoted_compose_sha256']='0'*64
        with self.assertRaisesRegex(r.guard.ReleaseError,'promotion_hash_mismatch'):r.promoted(self.raw,self.m)


class SchemaTests(unittest.TestCase):
    def setUp(self):self.state=r.schema_guard.expected()
    def test_installed_exact(self):self.assertEqual(r.schema_guard.validate(self.state,True),self.state)
    def test_new_schema_absent(self):
        state=copy.deepcopy(self.state)
        for row in state['tables']+state['functions']:row['present']=False
        self.assertEqual(r.schema_guard.validate(state,False),state)
    def test_partial_schema_cannot_be_fresh(self):
        with self.assertRaisesRegex(ValueError,'already_present'):r.schema_guard.validate(self.state,False)
    def test_runtime_cannot_mutate_archive(self):
        self.state['tables'][0]['runtime_update']=True
        with self.assertRaises(ValueError):r.schema_guard.validate(self.state,True)
    def test_pilot_delete_grant_drift(self):
        self.state['tables'][1]['runtime_delete']=True
        with self.assertRaises(ValueError):r.schema_guard.validate(self.state,True)
    def test_archive_trigger_drift(self):
        self.state['functions'][0]['body_sha256']='0'*64
        with self.assertRaises(ValueError):r.schema_guard.validate(self.state,True)
    def test_postgres_major_drift(self):
        self.state['version']=17
        with self.assertRaises(ValueError):r.schema_guard.validate(self.state,True)


class QuietTests(unittest.TestCase):
    def test_frontend_only_checks_preserved_backend_and_all_controls(self):
        m=dict(services={'frontend':{}},unrelated_containers={'homecontrol-backend':{}})
        with patch.object(Path,'read_text',return_value=json.dumps(m)),patch.object(r.previous,'verify_unrelated') as verify:
            self.assertTrue(r.Engine().quiet()['control_services_unchanged']);verify.assert_called_once()
    def test_backend_restart_cannot_use_frontend_only_gate(self):
        m=dict(services={'frontend':{},'backend':{}},unrelated_containers={'homecontrol-backend':{}})
        with patch.object(Path,'read_text',return_value=json.dumps(m)):
            with self.assertRaisesRegex(r.guard.ReleaseError,'frontend_only_scope_required'):r.Engine().quiet()
    def test_control_container_drift_blocks_deployment(self):
        m=dict(services={'frontend':{}},unrelated_containers={'homecontrol-backend':{}})
        with patch.object(Path,'read_text',return_value=json.dumps(m)),patch.object(r.previous,'verify_unrelated',side_effect=r.guard.ReleaseError('container_changed')):
            with self.assertRaisesRegex(r.guard.ReleaseError,'container_changed'):r.Engine().quiet()


class DeploymentTests(unittest.TestCase):
    def test_nonroot_cannot_deploy(self):
        with patch.object(r,'manifest',return_value={}),patch.object(r.os,'geteuid',return_value=1000),patch.object(r,'deploy') as deploy,patch('sys.argv',['release.py','deploy','--accept-maintenance-window']):
            self.assertEqual(r.main(),2);deploy.assert_not_called()
    def test_window_required_before_mutation(self):
        with patch.object(r,'manifest',return_value={}),patch.object(r.os,'geteuid',return_value=0),patch.object(r,'deploy') as deploy,patch('sys.argv',['release.py','deploy']):
            self.assertEqual(r.main(),2);deploy.assert_not_called()
    def test_full_preflight_requires_root(self):
        with patch.object(r.os,'geteuid',return_value=1000),patch.object(r,'manifest') as manifest,patch('sys.argv',['release.py','preflight']):
            self.assertEqual(r.main(),2);manifest.assert_not_called()
    def test_structure_only_cannot_deploy(self):
        with patch.object(r,'manifest') as manifest,patch('sys.argv',['release.py','deploy','--structure-only']):
            self.assertEqual(r.main(),2);manifest.assert_not_called()
    def test_failed_backend_start_calls_rollback_and_keeps_backups(self):
        with tempfile.TemporaryDirectory() as name:
            state=Path(name);compose=state/'current-compose.json';compose.write_bytes(b'old')
            engine=MagicMock();engine.inspect.return_value={};engine.backup_schema.return_value=b'valid-lab-schema-dump';engine.up.side_effect=RuntimeError('synthetic failure')
            m=dict(compose_file=str(compose),compose_sha256=r.guard.digest(b'old'),services={'backend':{'container':'lab-backend'}})
            with patch.object(r,'preflight',return_value={'can_deploy_now':True,'database':{}}),patch.object(r,'promoted',return_value=b'new'),patch.object(r,'rollback',return_value={'ok':True}) as rollback,patch.object(r,'database_state',return_value={}),patch.object(r,'schema_acceptable',return_value={}):
                with self.assertRaises(RuntimeError):r.deploy(m,engine,state)
                rollback.assert_called_once();engine.migrate.assert_not_called()
                self.assertEqual((state/'compose.before.json').read_bytes(),b'old')
                self.assertEqual((state/'hc-schema.before.dump').read_bytes(),b'valid-lab-schema-dump')
                self.assertTrue(json.loads((state/'transaction.json').read_text())['rolled_back'])



class SettledUnknownTests(unittest.TestCase):
 def row(self):
  return dict(entity_id=867,state='unknown',enabled=False,manual_value=False,online=True,is_on=False,
   observed_at='2026-12-02T21:50:00+00:00',intent_at='2026-12-02T21:42:00+00:00',
   meta=dict(retained=False,recv_ts=1796248200,topic_base='lab/zigbee'))
 def test_explicit_manual_off_with_recent_real_off_is_settled(self):self.assertTrue(r.settled_unknown_off(self.row(),1796248205))
 def test_physical_off_without_hc_manual_off_is_not_settled(self):
  row=self.row();row['manual_value']=None;self.assertFalse(r.settled_unknown_off(row,1796248205))
 def test_manual_on_cannot_settle(self):
  row=self.row();row['manual_value']=True;self.assertFalse(r.settled_unknown_off(row,1796248205))
 def test_on_cannot_settle(self):
  row=self.row();row['is_on']=True;self.assertFalse(r.settled_unknown_off(row,1796248205))
 def test_active_session_cannot_settle(self):
  row=self.row();row['state']='running';self.assertFalse(r.settled_unknown_off(row,1796248205))
 def test_old_off_cannot_settle(self):self.assertFalse(r.settled_unknown_off(self.row(),1796248321))
 def test_retained_off_cannot_settle(self):
  row=self.row();row['meta']['retained']=True;self.assertFalse(r.settled_unknown_off(row,1796248205))
 def test_offline_cannot_settle(self):
  row=self.row();row['online']=False;self.assertFalse(r.settled_unknown_off(row,1796248205))
 def test_other_entity_cannot_settle(self):
  row=self.row();row['entity_id']=7;self.assertFalse(r.settled_unknown_off(row,1796248205))
 def test_receipt_mismatch_cannot_settle(self):
  row=self.row();row['meta']['recv_ts']-=10;self.assertFalse(r.settled_unknown_off(row,1796248205))


class TimestampRecoveryTests(unittest.TestCase):
 def row(self):
  return dict(entity_id=867,state='unknown',enabled=False,manual_value=False,online=True,is_on=False,
   observed_at='2026-12-03T08:56:57.12045+01:00',intent_at='2026-12-02T21:42:36.599061+00:00',
   meta=dict(retained=False,recv_ts=1796284617,topic_base='lab/zigbee'))
 def test_actual_postgres_five_digit_timestamp(self):self.assertTrue(r.settled_unknown_off(self.row(),1796284620))
 def test_postgres_fractional_widths_zero_to_six_preserve_instant(self):
  for width in range(7):
   with self.subTest(width=width):
    digits='123456'[:width];raw='2026-12-03T08:56:57'+('.'+digits if digits else '')+'+01:00'
    self.assertAlmostEqual(r.iso_epoch(raw),1796284617+float('0.'+digits) if digits else 1796284617,places=5)
 def test_z_timezone_supported(self):self.assertEqual(r.iso_epoch('2026-12-03T07:56:57Z'),1796284617)
 def test_naive_timestamp_not_accepted(self):
  row=self.row();row['observed_at']='2026-12-03T08:56:57.12045';self.assertFalse(r.settled_unknown_off(row,1796284620))
 def test_invalid_calendar_timestamp_not_accepted(self):
  row=self.row();row['observed_at']='2026-13-03T08:56:57.12045+01:00';self.assertFalse(r.settled_unknown_off(row,1796284620))
 def test_old_five_digit_off_still_blocked(self):self.assertFalse(r.settled_unknown_off(self.row(),1796284738))
 def test_future_five_digit_off_still_blocked(self):self.assertFalse(r.settled_unknown_off(self.row(),1796284611))
 def test_blocked_deploy_reports_control_counts(self):
  counts=dict(irrigation=0,solar_pump=0,scheduler=0,power_sessions=0,energy_pilot=1)
  with tempfile.TemporaryDirectory() as name,patch.object(r,'preflight',return_value=dict(can_deploy_now=False,quiet=counts)):
   with self.assertRaises(r.guard.ReleaseError) as found:r.deploy({},MagicMock(),Path(name))
  self.assertEqual(found.exception.details,counts)

if __name__=='__main__':unittest.main()
