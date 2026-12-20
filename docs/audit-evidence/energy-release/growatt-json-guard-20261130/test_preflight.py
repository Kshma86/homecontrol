import copy,unittest
from preflight import CheckError,SERVICE,compose_pair,environment_matches,fresh_health,image_pair

class PreflightTests(unittest.TestCase):
 def test_unrelated_service_or_environment_change_is_rejected(self):
  old={'services':{SERVICE:{'image':'old','environment':{'HA_TOKEN':'synthetic'}},'mqtt':{'image':'keep'}}}
  new=copy.deepcopy(old);new['services'][SERVICE]['image']='new';compose_pair(old,new,'new')
  for service,field,value in [('mqtt','image','changed'),(SERVICE,'environment',{'HA_TOKEN':'different'})]:
   changed=copy.deepcopy(new);changed['services'][service][field]=value
   with self.assertRaises(CheckError):compose_pair(old,changed,'new')
 def test_image_command_or_dependency_layer_drift_is_rejected(self):
  old={'Config':{'Cmd':['python','ha_growatt_poller.py']},'RootFS':{'Layers':['base','dependencies']}}
  new=copy.deepcopy(old);new['RootFS']['Layers'].append('patch');image_pair(old,new)
  for change in ('command','layer'):
   bad=copy.deepcopy(new)
   if change=='command':bad['Config']['Cmd']=['other']
   else:bad['RootFS']['Layers'][1]='replaced-dependencies'
   with self.assertRaises(CheckError):image_pair(old,bad)
 def test_resolved_secret_drift_is_rejected_without_disclosing_values(self):
  model={'services':{SERVICE:{'environment':{'HA_TOKEN':'synthetic-secret'}}}}
  image={'Config':{'Env':['LANG=C']}};container={'Config':{'Env':['LANG=C','HA_TOKEN=synthetic-secret']}}
  environment_matches(model,image,container)
  container['Config']['Env'][-1]='HA_TOKEN=different-secret'
  with self.assertRaises(CheckError) as exc:environment_matches(model,image,container)
  self.assertNotIn('synthetic-secret',str(exc.exception));self.assertNotIn('different-secret',str(exc.exception))
 def test_stale_health_and_old_success_do_not_pass(self):
  valid=dict(written_at=1000,last_success_age_sec=10,live=True,ready=True,mqtt_connected=True,configured=True)
  fresh_health(valid,1005)
  for changes in ({'written_at':900},{'written_at':1006},{'last_success_age_sec':181},{'last_success_age_sec':float('nan')},{'ready':False},{'mqtt_connected':False}):
   with self.subTest(changes=changes),self.assertRaises(CheckError):fresh_health({**valid,**changes},1005)
if __name__=='__main__':unittest.main(verbosity=2)
