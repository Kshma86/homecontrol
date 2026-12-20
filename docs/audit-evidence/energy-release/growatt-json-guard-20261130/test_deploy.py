import copy,hashlib,json,stat,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import deploy

class FakeEngine:
 def __init__(self,compose):
  self.compose=compose;self.calls=[];self.fail_once=False;self.drift=False;self.concurrent=False
 def inspect(self):
  image=json.loads(self.compose.read_text())['services'][deploy.SERVICE]['image']
  return dict(Id='container-'+image,Image=image,RestartCount=0,Name='/'+deploy.SERVICE,
   State=dict(Status='running',Health=dict(Status='healthy'),StartedAt='fixture-time'),
   Config=dict(Cmd=['python','ha_growatt_poller.py'],Env=['HA_TOKEN=synthetic-secret'],Labels={}),
   HostConfig=dict(NetworkMode='host',RestartPolicy={'Name':'unless-stopped'},LogConfig={}),
   Mounts=[dict(Type='bind',Source='/fixture/secret',Destination='/run/secrets/password',RW=False)])
 def inventory(self):return {'backend':{'id':'untouched'}}
 def up(self,compose):
  self.calls.append(json.loads(compose.read_text())['services'][deploy.SERVICE]['image'])
  if self.concurrent:
   compose.write_text('concurrent edit');raise deploy.DeployError('fixture concurrent edit')
  if self.fail_once:
   self.fail_once=False;raise deploy.DeployError('fixture startup failure')
 def verified(self,image,source_hash):
  result=self.inspect()
  if self.drift and image=='new':result['Config']['Env']=['HA_TOKEN=other-secret']
  return result

class DeploymentTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory(prefix='hc-growatt-deploy-test-');self.addCleanup(self.temp.cleanup)
  self.here=Path(self.temp.name);self.compose=self.here/'compose.json'
  self.old=(json.dumps({'services':{deploy.SERVICE:{'image':'old'},'backend':{'image':'keep'}}},indent=2)+'\n').encode()
  self.new=self.old.replace(b'"image": "old"',b'"image": "new"');self.compose.write_bytes(self.old);self.compose.chmod(0o640)
  manifest=dict(compose_file=str(self.compose),compose_sha256=deploy.digest(self.old),promoted_compose_sha256=deploy.digest(self.new),previous_image_id='old',candidate_image_id='new',previous_source_sha256='old-source',candidate_source_sha256='new-source')
  (self.here/'release-manifest.json').write_text(json.dumps(manifest))
  self.engine=FakeEngine(self.compose);self.state=self.here/'state';self.evidence=self.here/'public'
 def release(self,check=None):return deploy.Release(self.here,self.state,self.evidence,self.engine,check or (lambda:{'release_ready':True}))
 def test_success_backups_exact_compose_preserves_mode_and_never_records_env(self):
  result=self.release().run('deploy')
  self.assertTrue(result['ok']);self.assertEqual(self.compose.read_bytes(),self.new)
  self.assertEqual((self.state/'compose.before.json').read_bytes(),self.old)
  self.assertEqual(stat.S_IMODE(self.compose.stat().st_mode),0o640)
  self.assertEqual(stat.S_IMODE((self.state/'compose.before.json').stat().st_mode),0o600)
  self.assertEqual(self.engine.calls,['new']);self.assertTrue(result['other_containers_unchanged'])
  for p in [self.state/'transaction.json',self.evidence/'deployment-receipt.json']:
   self.assertNotIn('synthetic-secret',p.read_text());self.assertNotIn('HA_TOKEN',p.read_text())
 def test_failed_startup_restores_exact_file_and_previous_image(self):
  self.engine.fail_once=True
  with self.assertRaises(deploy.DeployError):self.release().run('deploy')
  self.assertEqual(self.compose.read_bytes(),self.old);self.assertEqual(self.engine.calls,['new','old'])
  result=json.loads((self.evidence/'deployment-receipt.json').read_text())
  self.assertEqual(result['phase'],'rolled_back');self.assertFalse(result['ok']);self.assertTrue(result['rolled_back'])
 def test_changed_runtime_environment_causes_rollback(self):
  self.engine.drift=True
  with self.assertRaises(deploy.DeployError):self.release().run('deploy')
  self.assertEqual(self.compose.read_bytes(),self.old);self.assertEqual(self.engine.calls,['new','old'])
 def test_concurrent_compose_change_is_not_overwritten_by_rollback(self):
  self.engine.concurrent=True
  with self.assertRaises(deploy.DeployError):self.release().run('deploy')
  self.assertEqual(self.compose.read_text(),'concurrent edit')
  result=json.loads((self.evidence/'deployment-receipt.json').read_text())
  self.assertEqual(result['phase'],'manual_recovery_required');self.assertTrue(result['rollback_failed'])
 def test_failed_preflight_makes_no_production_change_or_backup(self):
  with self.assertRaises(deploy.DeployError):self.release(lambda:{'release_ready':False}).run('deploy')
  self.assertEqual(self.compose.read_bytes(),self.old);self.assertEqual(self.engine.calls,[])
  self.assertFalse((self.state/'compose.before.json').exists())
 def test_explicit_rollback_works_after_successful_deploy(self):
  self.release().run('deploy');result=self.release().run('rollback')
  self.assertTrue(result['ok']);self.assertTrue(result['rolled_back'])
  self.assertEqual(self.compose.read_bytes(),self.old);self.assertEqual(self.engine.calls,['new','old'])
 def test_real_command_builder_limits_recreation_to_single_service(self):
  engine=deploy.Engine();calls=[]
  with patch.object(engine,'command',side_effect=lambda args,**kw:calls.append(args)):
   engine.up(self.compose)
  up=calls[-1]
  self.assertEqual(up[-1],deploy.SERVICE)
  for option in ('--no-deps','--no-build','--wait','--pull'):self.assertIn(option,up)
  self.assertEqual(up[up.index('--pull')+1],'never')
  self.assertNotIn('--remove-orphans',up)
if __name__=='__main__':unittest.main(verbosity=2)
