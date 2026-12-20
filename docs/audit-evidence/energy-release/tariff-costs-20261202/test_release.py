import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('constraints_release',Path(__file__).with_name('release.py'))
release=importlib.util.module_from_spec(spec);spec.loader.exec_module(release)


def db_state(installed=False):
    value=copy.deepcopy(release.schema_guard.expected())
    if not installed:
        for row in value['tables']+value['functions']:row['present']=False
    return value


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        patcher=patch.object(release,'database_state',side_effect=lambda engine:db_state(engine.installed))
        patcher.start();self.addCleanup(patcher.stop)

    def fixture(self,path):
        compose=path/'compose.json'
        model={'services':{'backend':{'image':'old-b','environment':{'PRIVATE_KEEP':'private-value'}},
            'frontend':{'image':'old-f'},'hc_ingest':{'image':'same'}}}
        raw=(json.dumps(model,indent=2)+'\n').encode();compose.write_bytes(raw)
        m=dict(release='lab',compose_file=str(compose),compose_sha256=release.guard.digest(raw),
            environment_patch=release.PATCH,services={},disabled_flags=['ENERGY_SITE_ENABLED'],
            previous_backend_sources={},backend_sources={},unrelated_containers={},
            ingest_container_id='ingest',ingest_image_id='ingest-image',frontend_index_sha256='index',
            immutable_function_sha256='function')
        for service,old,new in [('backend','old-b','new-b'),('frontend','old-f','new-f')]:
            m['services'][service]=dict(container=service,baseline_container_id=service+'-id',
                previous_ref=old,previous_image_id=old,candidate_image_id=new)
            model['services'][service]['image']=new
        model['services']['backend']['environment'].update(release.PATCH)
        updated=(json.dumps(model,indent=2,ensure_ascii=False)+'\n').encode()
        m['promoted_compose_sha256']=release.guard.digest(updated)
        class FakeEngine:
            def __init__(self):
                self.installed=False;self.up_calls=[];self.migration_calls=0
                self.active=False;self.fail_migration=False;self.fail_up=False
                self.concurrent_backup=False;self.concurrent_migration=False;self.fail_utility=False
            def inspect(self,name):
                if name=='homecontrol-ingest':return dict(Id='ingest',Image='ingest-image')
                item=json.loads(compose.read_text())['services'][name]
                return dict(Id=name+'-id',Image=item['image'],RestartCount=0,
                    Config={'Env':[k+'='+v for k,v in item.get('environment',{}).items()]},HostConfig={},
                    State={'Health':{'Status':'healthy'},'StartedAt':'same'})
            def image(self,name):return dict(Config={'Env':[]},RootFS={'Layers':['base']})
            def model(self,path,resolve=True):return json.loads(Path(path).read_text())
            def sources(self,*args):pass
            def probes(self,*args):pass
            def site_disabled(self,*args):pass
            def frontend(self,*args):pass
            def quiet(self):
                if self.active:raise release.guard.ReleaseError('active_control_cycle',details={'power_sessions':1})
                return dict(irrigation=0,solar_pump=0,scheduler=0,power_sessions=0)
            def utility(self):
                if self.fail_utility:raise release.guard.ReleaseError('daily_saldo_missing')
                return {'daily_balance_kwh':0,'consumer_profiles':{'total':19}}
            def editor(self):return dict(ok=True,no_draft_written_by_probe=True)
            def tariff(self):return dict(ok=True,no_tariff_or_archive_written=True)
            def sql(self,sql,readonly=True):
                result=db_state(self.installed);result.pop('function_sha256',None)
                result['function_body']='function' if self.installed else None
                return result
            def backup_schema(self):
                if self.concurrent_backup:compose.write_bytes(raw+b'\n')
                return b'schema-only-backup'
            def migrate(self):
                self.migration_calls+=1
                if self.fail_migration:raise release.guard.ReleaseError('migration_failed')
                self.installed=True
                if self.concurrent_migration:compose.write_bytes(raw+b'\n')
            def up(self,path,services):
                self.up_calls.append(services)
                if self.fail_up and len(self.up_calls)==1:raise release.guard.ReleaseError('startup_failed')
        m['immutable_function_sha256']=release.guard.digest(b'function')
        state=path/'state';state.mkdir()
        return m,FakeEngine(),state,raw

    def test_promotion_changes_only_two_images_and_two_backend_flags(self):
        with tempfile.TemporaryDirectory() as root:
            m,e,state,raw=self.fixture(Path(root));before=json.loads(raw);after=json.loads(release.promoted(raw,m))
            expected=copy.deepcopy(before)
            expected['services']['backend']['environment'].update(release.PATCH)
            for name in ('backend','frontend'):expected['services'][name]['image']=m['services'][name]['candidate_image_id']
            self.assertEqual(after,expected)

    def test_promotion_rejects_modified_compose_or_wrong_patch(self):
        with tempfile.TemporaryDirectory() as root:
            m,e,state,raw=self.fixture(Path(root))
            with self.assertRaises(release.guard.ReleaseError):release.promoted(raw+b' ',m)
            m['environment_patch']={'unexpected':'1'}
            with self.assertRaises(release.guard.ReleaseError):release.promoted(raw,m)

    def test_structure_preflight_never_claims_release_ready(self):
        with tempfile.TemporaryDirectory() as root:
            m,e,state,raw=self.fixture(Path(root));result=release.preflight(m,e,structure_only=True)
            self.assertFalse(result['release_ready']);self.assertFalse(result['can_deploy_now'])
            self.assertEqual(e.migration_calls,0);self.assertEqual(e.up_calls,[])

    def test_full_preflight_accepts_baseline(self):
        with tempfile.TemporaryDirectory() as root:
            m,e,state,raw=self.fixture(Path(root));result=release.preflight(m,e)
            self.assertTrue(result['release_ready']);self.assertTrue(result['can_deploy_now'])

    def test_saldo_failure_blocks_before_backup_or_migration(self):
        with tempfile.TemporaryDirectory() as root:
            m,e,state,raw=self.fixture(Path(root));e.fail_utility=True
            with self.assertRaisesRegex(release.guard.ReleaseError,'daily_saldo_missing'):release.deploy(m,e,state)
            self.assertFalse(list(state.iterdir()));self.assertFalse(e.installed)
            self.assertEqual(Path(m['compose_file']).read_bytes(),raw)

    def test_active_control_blocks_deploy(self):
        with tempfile.TemporaryDirectory() as root:
            m,e,state,raw=self.fixture(Path(root));e.active=True
            with self.assertRaisesRegex(release.guard.ReleaseError,'active_control_cycle'):release.deploy(m,e,state)
            self.assertEqual(e.up_calls,[]);self.assertFalse(e.installed)

    def test_existing_or_partial_schema_blocks_preflight(self):
        for group in ('tables','functions'):
            value=db_state(False);value[group][0]['present']=True
            with self.assertRaisesRegex(release.guard.ReleaseError,'already_present'):
                release.schema_acceptable(value,{},installed=False)

    def test_installed_shape_guard_rejects_each_missing_protection(self):
        value=db_state(True);release.schema_acceptable(value,{},installed=True)
        for key in ('owner_not_runtime','runtime_select','public_revoked'):
            changed=copy.deepcopy(value);changed['tables'][0][key]=False
            with self.subTest(key=key),self.assertRaises(release.guard.ReleaseError):release.schema_acceptable(changed,{},installed=True)
        for key in ('not_definer','owner_not_runtime','public_revoked'):
            changed=copy.deepcopy(value);changed['functions'][0][key]=False
            with self.subTest(key=key),self.assertRaises(release.guard.ReleaseError):release.schema_acceptable(changed,{},installed=True)

    def test_installed_columns_types_function_and_checks_are_verified(self):
        for key in ('columns','constraints','indexes','triggers'):
            value=db_state(True);value['tables'][0][key]=[]
            with self.assertRaises(release.guard.ReleaseError):release.schema_acceptable(value,{},installed=True)
        value=db_state(True);value['functions'][0]['body_sha256']='changed'
        with self.assertRaises(release.guard.ReleaseError):release.schema_acceptable(value,{},installed=True)
        value=db_state(True);value['version']=15
        with self.assertRaises(release.guard.ReleaseError):release.schema_acceptable(value,{},installed=True)

    def test_day_table_must_not_gain_runtime_insert_permission(self):
        value=db_state(True)
        row=next(row for row in value['tables'] if row['name']=='energy_tariff_p1_day');row['runtime_insert']=True
        with self.assertRaises(release.guard.ReleaseError):release.schema_acceptable(value,{},installed=True)

    def test_success_backs_up_before_migration_and_replaces_two_services(self):
        with tempfile.TemporaryDirectory() as root:
            m,e,state,raw=self.fixture(Path(root));result=release.deploy(m,e,state)
            self.assertTrue(result['ok']);self.assertTrue(result['database_changed'])
            self.assertEqual(e.up_calls,[['backend','frontend']]);self.assertEqual(e.migration_calls,1)
            self.assertEqual((state/'compose.before.json').read_bytes(),raw)
            self.assertEqual((state/'hc-schema.before.dump').read_bytes(),b'schema-only-backup')
            self.assertFalse(result['site_activation'])

    def test_failed_migration_rolls_back_without_schema_or_data_loss(self):
        with tempfile.TemporaryDirectory() as root:
            m,e,state,raw=self.fixture(Path(root));e.fail_migration=True
            with self.assertRaisesRegex(release.guard.ReleaseError,'migration_failed'):release.deploy(m,e,state)
            receipt=json.loads((state/'transaction.json').read_text())
            self.assertTrue(receipt['rolled_back']);self.assertFalse(receipt['database_changed'])
            self.assertEqual(Path(m['compose_file']).read_bytes(),raw)

    def test_startup_failure_restores_old_images_and_retains_additive_schema(self):
        with tempfile.TemporaryDirectory() as root:
            m,e,state,raw=self.fixture(Path(root));e.fail_up=True
            with self.assertRaisesRegex(release.guard.ReleaseError,'startup_failed'):release.deploy(m,e,state)
            self.assertTrue(e.installed);self.assertEqual(Path(m['compose_file']).read_bytes(),raw)
            receipt=json.loads((state/'transaction.json').read_text());self.assertTrue(receipt['rolled_back'])
            self.assertTrue(receipt['database_changed']);self.assertEqual(len(e.up_calls),2)

    def test_semantic_failure_rolls_back_and_retains_schema(self):
        with tempfile.TemporaryDirectory() as root:
            m,e,state,raw=self.fixture(Path(root))
            with patch.object(e,'editor',side_effect=release.guard.ReleaseError('editor_failed')):
                with self.assertRaisesRegex(release.guard.ReleaseError,'editor_failed'):release.deploy(m,e,state)
            self.assertTrue(e.installed);self.assertEqual(Path(m['compose_file']).read_bytes(),raw)

    def test_manual_rollback_requires_idle_and_preserves_backup(self):
        with tempfile.TemporaryDirectory() as root:
            m,e,state,raw=self.fixture(Path(root));release.deploy(m,e,state);e.active=True
            promoted=Path(m['compose_file']).read_bytes()
            with self.assertRaises(release.guard.ReleaseError):release.rollback(m,e,state)
            self.assertEqual(Path(m['compose_file']).read_bytes(),promoted)
            e.active=False;self.assertTrue(release.rollback(m,e,state)['rolled_back'])
            self.assertTrue(e.installed);self.assertEqual((state/'compose.before.json').read_bytes(),raw)

    def test_previous_attempt_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as root:
            m,e,state,raw=self.fixture(Path(root));(state/'compose.before.json').write_bytes(raw)
            with self.assertRaisesRegex(release.guard.ReleaseError,'previous_attempt'):release.deploy(m,e,state)

    def test_concurrent_compose_edit_during_backup_is_preserved(self):
        with tempfile.TemporaryDirectory() as root:
            m,e,state,raw=self.fixture(Path(root));e.concurrent_backup=True
            with self.assertRaises(release.guard.ReleaseError):release.deploy(m,e,state)
            self.assertEqual(Path(m['compose_file']).read_bytes(),raw+b'\n');self.assertFalse(e.installed)

    def test_concurrent_compose_edit_during_migration_blocks_rollback_overwrite(self):
        with tempfile.TemporaryDirectory() as root:
            m,e,state,raw=self.fixture(Path(root));e.concurrent_migration=True
            with self.assertRaises(release.guard.ReleaseError):release.deploy(m,e,state)
            self.assertEqual(Path(m['compose_file']).read_bytes(),raw+b'\n');self.assertTrue(e.installed)
            self.assertTrue(json.loads((state/'transaction.json').read_text())['rollback_failed'])

    def test_env_compatibility_allows_only_declared_additions(self):
        before={'Config':{'Env':['SECRET=preserved']},'HostConfig':{}}
        after=copy.deepcopy(before);after['Config']['Env']+=['%s=%s'%item for item in release.PATCH.items()]
        release.compatible(before,after);release.compatible(after,before,rollback=True)
        after['Config']['Env'][0]='SECRET=changed-sensitive-value'
        with self.assertRaises(release.guard.ReleaseError) as error:release.compatible(before,after)
        self.assertNotIn('changed-sensitive-value',str(error.exception));self.assertEqual(error.exception.details['different_values'],['SECRET'])

    def test_migration_is_one_transaction_without_existing_data_updates(self):
        sql=release.migration_sql()
        self.assertTrue(sql.startswith('BEGIN;'));self.assertTrue(sql.endswith('COMMIT;'))
        self.assertIn("lock_timeout='3s'",sql);self.assertIn('pg_advisory_xact_lock',sql)
        self.assertNotIn('drop table',sql.lower());self.assertNotIn('update hc.',sql.lower())

    def test_verify_rejects_wrong_image(self):
        with tempfile.TemporaryDirectory() as root:
            m,e,state,raw=self.fixture(Path(root))
            with self.assertRaisesRegex(release.guard.ReleaseError,'wrong_running_image'):release.verify(m,e)


if __name__=='__main__':unittest.main(verbosity=2)
