"""Hermetic transaction failure tests. No Docker, sudo, DB or live files."""
import copy,hashlib,importlib.util,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('p1_release',Path(__file__).with_name('release.py'))
r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)

class Fake:
    def __init__(self,m):
        self.m=m;self.events=[];self.fail_up=False;self.edit_on_up=False;self.fail_migration=False;self.quiet_calls=0;self.fail_quiet_at=None;self.stamp=100
        self.containers={i['container']:{'Id':s,'Image':i['previous_image_id'],'RestartCount':0,'State':{'Health':{'Status':'healthy'}},'Config':{'Cmd':['run'],'Env':['SYNTHETIC=1']},'HostConfig':{'NetworkMode':'lab'},'Mounts':[]} for s,i in m['services'].items()}
    def inspect(self,name):return copy.deepcopy(self.containers[name])
    def image(self,ref):
        info=next(i for i in self.m['services'].values() if ref in (i['previous_ref'],i['previous_image_id'],i['candidate_image_id']))
        new=ref==info['candidate_image_id']
        return {'Id':info['candidate_image_id'] if new else info['previous_image_id'],'Config':{'Env':['SYNTHETIC=1']},'RootFS':{'Layers':['base','new'] if new else ['base']}}
    def model(self,path,resolve=True):return json.loads(path.read_text())
    def quiet(self):
        self.quiet_calls+=1
        if self.quiet_calls==self.fail_quiet_at:raise r.ReleaseError('active_control_cycle')
        return {'active':0}
    def database(self,args,**kw):
        command=args('synthetic','synthetic');self.events.append(command[0]);return b'SYNTHETIC-DUMP'
    def stop(self,names):self.events.append('stop')
    def sql(self,body,readonly=True):
        self.events.append('read' if readonly else 'migration')
        if not readonly:
            if self.fail_migration:raise r.ReleaseError('migration_failed')
            return
        self.stamp+=1;return {'newest':self.stamp,'with_sidecar':True}
    def up(self,path,services):
        self.events.append('up');model=json.loads(path.read_bytes())
        if self.edit_on_up:
            path.write_bytes(path.read_bytes()+b'\n');raise r.ReleaseError('startup_failed')
        if self.fail_up:self.fail_up=False;raise r.ReleaseError('startup_failed')
        for s,i in self.m['services'].items():
            self.containers[i['container']]['Image']=i['previous_image_id'] if model['services'][s]['image']==i['previous_ref'] else i['candidate_image_id']
    def probes(self,name):self.events.append('probes')
    def sources(self,*args):pass
    def site_disabled(self,*args):self.events.append('site-disabled')

class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);root=Path(self.tmp.name);self.here=root/'package';self.here.mkdir();self.state=root/'state';self.state.mkdir();self.compose=root/'compose.json'
        services={s:{'container':'test-'+s,'role':role,'previous_ref':'old-'+s,'previous_image_id':'sha256:old-'+s,'candidate_image_id':'sha256:new-'+s,'baseline_container_id':s} for s,role in [('backend','backend'),('hc_ingest','ingest'),('frontend','frontend')]}
        raw=json.dumps({'services':{s:{'image':i['previous_ref'],'unchanged':'keep'} for s,i in services.items()}},indent=2).encode();self.compose.write_bytes(raw)
        updated=raw
        for i in services.values():updated=updated.replace(('"image": "'+i['previous_ref']+'"').encode(),('"image": "'+i['candidate_image_id']+'"').encode())
        self.m={'release':'synthetic','compose_file':str(self.compose),'compose_sha256':r.digest(raw),'promoted_compose_sha256':r.digest(updated),'services':services,'migration':'079.sql','runtime_files':{}}
        (self.here/'release-manifest.json').write_text(json.dumps(self.m));(self.here/'079.sql').write_text('synthetic additive migration')
        (self.here/'release-status.json').write_text(json.dumps({'artifact_checks_passed':True}))
        self.original=raw;self.fake=Fake(self.m)
        self.release=r.Release(self.here,self.state,self.fake,lambda:{'release_ready':True})
        self.seal()
        self.addCleanup(patch.stopall);patch.object(r.time,'sleep',return_value=None).start()
    def seal(self):
        files=sorted(self.here.glob('*'));(self.here/'SHA256SUMS').write_text(''.join(r.digest(p.read_bytes())+'  '+p.name+'\n' for p in files if p.name!='SHA256SUMS'))
    def test_success_backups_before_stop_and_confirms_three_new_samples(self):
        self.release.deploy();self.assertTrue(self.release.record['ok']);self.assertEqual(self.release.record['p1_confirmations'],3)
        self.assertLess(self.fake.events.index('pg_dump'),self.fake.events.index('stop'))
        self.assertEqual((self.state/'compose.before.json').read_bytes(),self.original)
        self.assertEqual((self.state/'p1.before.dump').stat().st_mode&0o777,0o600)
    def test_failed_preflight_makes_no_backup_or_runtime_change(self):
        self.release.check=lambda:{'release_ready':False}
        with self.assertRaises(r.ReleaseError):self.release.deploy()
        self.assertFalse((self.state/'compose.before.json').exists());self.assertEqual(self.fake.events,[])
    def test_active_cycle_appearing_after_backup_prevents_stop(self):
        self.fake.fail_quiet_at=2
        with self.assertRaises(r.ReleaseError):self.release.deploy()
        self.assertNotIn('stop',self.fake.events);self.assertEqual(self.compose.read_bytes(),self.original)
    def test_migration_failure_restores_old_images_and_compose(self):
        self.fake.fail_migration=True
        with self.assertRaises(r.ReleaseError):self.release.deploy()
        self.assertTrue(self.release.record['rolled_back']);self.assertEqual(self.compose.read_bytes(),self.original)
    def test_startup_failure_rolls_back_without_database_destruction(self):
        self.fake.fail_up=True
        with self.assertRaises(r.ReleaseError):self.release.deploy()
        self.assertTrue(self.release.record['rolled_back']);self.assertTrue(self.release.record['schema_additive_retained_on_rollback'])
        self.assertNotIn('drop',self.fake.events)
    def test_concurrent_compose_edit_is_preserved_when_rollback_refuses(self):
        self.fake.edit_on_up=True
        with self.assertRaises(r.ReleaseError):self.release.deploy()
        self.assertTrue(self.release.record['rollback_failed']);self.assertNotEqual(r.digest(self.compose.read_bytes()),self.m['promoted_compose_sha256'])
    def test_second_deploy_refuses_to_overwrite_backup(self):
        self.release.deploy();saved=(self.state/'compose.before.json').read_bytes()
        with self.assertRaisesRegex(r.ReleaseError,'previous_attempt'):self.release.deploy()
        self.assertEqual((self.state/'compose.before.json').read_bytes(),saved)
    def test_tampered_backup_is_never_restored(self):
        self.release.deploy();(self.state/'compose.before.json').write_bytes(b'tampered')
        with self.assertRaisesRegex(r.ReleaseError,'backup_changed'):self.release.rollback()
    def test_changed_manifest_or_payload_fails_package_seal(self):
        (self.here/'079.sql').write_text('changed')
        with self.assertRaisesRegex(r.ReleaseError,'package_changed'):r.seal(self.here)
    def test_environment_and_mount_drift_fail_compatibility(self):
        a=self.fake.inspect('test-backend');b=copy.deepcopy(a);b['Config']['Env']=['SYNTHETIC=2']
        with self.assertRaises(r.ReleaseError):r.compatible(a,b)
        b=copy.deepcopy(a);b['Mounts']=[{'Type':'bind','Source':'foreign','Destination':'/app','RW':True}]
        with self.assertRaises(r.ReleaseError):r.compatible(a,b)
    def test_atomic_write_preserves_original_when_replace_fails(self):
        with patch.object(r.os,'replace',side_effect=OSError('synthetic failure')):
            with self.assertRaises(OSError):r.atomic(self.compose,b'new')
        self.assertEqual(self.compose.read_bytes(),self.original)
    def test_structure_only_never_claims_release_ready(self):
        with patch.object(self.fake,'sql',return_value={'version':16,'provenance_present':True,'view_present':True,'site_absent':True,'parent_append_only':True,'samples':100,'bytes':1000}):
            result=r.preflight(self.here,self.fake,structure_only=True)
        self.assertTrue(result['ok']);self.assertFalse(result['release_ready']);self.assertFalse(result['protected_env_resolved'])
    def test_full_preflight_refuses_changed_runtime_environment(self):
        self.fake.containers['test-backend']['Config']['Env']=['SYNTHETIC=changed']
        with self.assertRaisesRegex(r.ReleaseError,'environment_drift') as caught:r.preflight(self.here,self.fake)
        self.assertEqual(caught.exception.details,{'environment_drift':[{'service':'backend','only_in_compose':[],'only_in_runtime':[],'different_values':['SYNTHETIC']}]})
    def test_compose_serialized_dollars_are_decoded_exactly_once(self):
        actual={'HASH':'$synth$cost$payload','DOUBLE':'a$$b','SUBSTITUTION':'${SYNTHETIC}','EMPTY':'','QUOTES':'"quoted"','UNSET':None}
        rendered={'services':{'backend':{'environment':{k:v.replace('$','$$') if isinstance(v,str) else v for k,v in actual.items()}},'frontend':{}}}
        with patch.object(r,'command',return_value=json.dumps(rendered).encode()):
            model=r.Engine().model(self.compose)
        self.assertEqual(model['services']['backend']['environment'],actual)
    def test_structure_model_does_not_decode_unresolved_values(self):
        rendered={'services':{'backend':{'environment':{'LITERAL':'$$SYNTHETIC'}}}}
        with patch.object(r,'command',return_value=json.dumps(rendered).encode()) as call:
            self.assertEqual(r.Engine().model(self.compose,resolve=False),rendered)
        self.assertIn('--no-env-resolution',call.call_args.args[0]);self.assertIn('--no-interpolate',call.call_args.args[0])
    def test_environment_diagnostic_contains_names_only_for_all_services(self):
        self.fake.containers['test-backend']['Config']['Env']=['SYNTHETIC=private-runtime','ADDED=private-added']
        self.fake.containers['test-hc_ingest']['Config']['Env']=[]
        with self.assertRaises(r.ReleaseError) as caught:r.preflight(self.here,self.fake)
        rows=caught.exception.details['environment_drift']
        self.assertEqual([v['service'] for v in rows],['backend','hc_ingest'])
        self.assertEqual(rows[0]['only_in_runtime'],['ADDED']);self.assertEqual(rows[1]['only_in_compose'],['SYNTHETIC'])
        self.assertNotIn('private',str(caught.exception)+json.dumps(caught.exception.details))
    def test_dollar_decode_does_not_hide_changed_credentials(self):
        rendered={'services':{'backend':{'environment':{'SYNTHETIC':'$$synth$$changed'}}}}
        with patch.object(r,'command',return_value=json.dumps(rendered).encode()):model=r.Engine().model(self.compose)
        self.assertEqual(r.environment_difference(model['services']['backend']['environment'],{'SYNTHETIC':'$synth$original'})['different_values'],['SYNTHETIC'])
    def test_nonstandard_environment_names_do_not_leak_in_diagnostic(self):
        difference=r.environment_difference({'nonstandard-secret=value':'hidden'},{})
        self.assertEqual(difference['only_in_compose'],['<nonstandard_name>'])

class FoundationGuards(unittest.TestCase):
    setUp=ReleaseTests.setUp
    seal=ReleaseTests.seal
    def test_multiple_additive_image_layers_retain_the_verified_base(self):
        image=self.fake.image
        def more(ref):
            value=image(ref)
            if value['RootFS']['Layers']==['base','new']:value['RootFS']['Layers']=['base','overlay','pip-install','cleanup']
            return value
        with patch.object(self.fake,'image',side_effect=more),patch.object(self.fake,'sql',return_value={'version':16,'provenance_present':True,'view_present':True,'site_absent':True,'parent_append_only':True,'samples':100,'bytes':1000}):
            self.assertTrue(r.preflight(self.here,self.fake)['release_ready'])
    def test_foreign_image_base_is_refused(self):
        image=self.fake.image
        def foreign(ref):
            value=image(ref)
            if value['RootFS']['Layers']==['base','new']:value['RootFS']['Layers']=['foreign','new']
            return value
        with patch.object(self.fake,'image',side_effect=foreign),self.assertRaisesRegex(r.ReleaseError,'image_config_changed'):r.preflight(self.here,self.fake)
    def test_active_site_flag_is_refused_before_any_database_work(self):
        self.fake.containers['test-backend']['Config']['Env'].append('ENERGY_SITE_ENABLED=true')
        with self.assertRaisesRegex(r.ReleaseError,'site_activation_requires'):r.preflight(self.here,self.fake)
        self.assertNotIn('read',self.fake.events);self.assertNotIn('stop',self.fake.events)
    def test_existing_site_schema_is_refused(self):
        with patch.object(self.fake,'sql',return_value={'version':16,'provenance_present':True,'view_present':True,'site_absent':False,'parent_append_only':True,'samples':100,'bytes':1000}),self.assertRaisesRegex(r.ReleaseError,'unexpected_database_baseline'):r.preflight(self.here,self.fake)
    def test_disabled_route_failure_rolls_back(self):
        with patch.object(self.fake,'site_disabled',side_effect=r.ReleaseError('site_not_disabled')),self.assertRaises(r.ReleaseError):self.release.deploy()
        self.assertTrue(self.release.record['rolled_back']);self.assertEqual(self.compose.read_bytes(),self.original)

if __name__=='__main__':unittest.main(verbosity=2)
