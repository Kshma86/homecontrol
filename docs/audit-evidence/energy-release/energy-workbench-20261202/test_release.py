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
        for name in ('backend','frontend'):model['services'][name]['image']='new-'+name
        model['services']['backend']['environment'].update(r.PATCH)
        self.updated=(json.dumps(model,indent=2,ensure_ascii=False)+'\n').encode()
        self.m=dict(compose_sha256=r.guard.digest(self.raw),promoted_compose_sha256=r.guard.digest(self.updated),environment_patch=r.PATCH,
                    services={name:dict(previous_ref='old-'+name,candidate_image_id='new-'+name) for name in ('backend','frontend')})
    def test_exact_promotion(self):self.assertEqual(r.promoted(self.raw,self.m),self.updated)
    def test_concurrent_compose_edit(self):
        with self.assertRaisesRegex(r.guard.ReleaseError,'compose_changed'):r.promoted(self.raw+b' ',self.m)
    def test_only_declared_environment_patch(self):
        self.m['environment_patch']={'UNRELATED':'1'}
        with self.assertRaisesRegex(r.guard.ReleaseError,'unexpected_environment_patch'):r.promoted(self.raw,self.m)
    def test_existing_enable_flag_not_overwritten(self):
        model=json.loads(self.raw);model['services']['backend']['environment'].update(r.PATCH);raw=json.dumps(model).encode();self.m['compose_sha256']=r.guard.digest(raw)
        with self.assertRaisesRegex(r.guard.ReleaseError,'operator_config_already_present'):r.promoted(raw,self.m)
    def test_other_image_not_replaced(self):
        self.m['services']['backend']['previous_ref']='other'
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
    def engine(self,present,count=0):
        engine=r.Engine();engine.sql=MagicMock(side_effect=[dict(irrigation=0,solar_pump=0,scheduler=0,power_sessions=0),dict(present=present),dict(active=count)])
        return engine
    def test_pre_migration_quiet(self):self.assertNotIn('energy_pilot',self.engine(False).quiet())
    def test_post_migration_idle(self):self.assertEqual(self.engine(True).quiet()['energy_pilot'],0)
    def test_active_or_unknown_pilot_blocks_restart(self):
        with self.assertRaisesRegex(r.guard.ReleaseError,'active_control_cycle'):self.engine(True,1).quiet()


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
    def test_failed_migration_calls_rollback_and_keeps_backups(self):
        with tempfile.TemporaryDirectory() as name:
            state=Path(name);compose=state/'current-compose.json';compose.write_bytes(b'old')
            engine=MagicMock();engine.inspect.return_value={};engine.backup_schema.return_value=b'valid-lab-schema-dump';engine.migrate.side_effect=RuntimeError('synthetic failure')
            m=dict(compose_file=str(compose),compose_sha256=r.guard.digest(b'old'),services={'backend':{'container':'lab-backend'}})
            with patch.object(r,'preflight',return_value={'can_deploy_now':True,'database':{}}),patch.object(r,'promoted',return_value=b'new'),patch.object(r,'rollback',return_value={'ok':True}) as rollback,patch.object(r,'database_state',return_value={'tables':[{'present':False}]}):
                with self.assertRaises(RuntimeError):r.deploy(m,engine,state)
                rollback.assert_called_once();engine.up.assert_not_called()
                self.assertEqual((state/'compose.before.json').read_bytes(),b'old')
                self.assertEqual((state/'hc-schema.before.dump').read_bytes(),b'valid-lab-schema-dump')
                self.assertTrue(json.loads((state/'transaction.json').read_text())['rolled_back'])


if __name__=='__main__':unittest.main()
