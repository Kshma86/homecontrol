"""Test the baked /app producer in an isolated container, never a mounted replacement."""
import argparse,hashlib,importlib,importlib.metadata,json,os,signal,sys,unittest
from pathlib import Path
from unittest.mock import patch

def main():
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument('--mode',choices=('candidate','baseline'),required=True)
 args=parser.parse_args()
 release=Path(__file__).resolve().parent
 spec=json.loads((release/'verification-input.json').read_text())
 expected=spec[args.mode+'_source_sha256']
 actual=hashlib.sha256(Path('/app/ha_growatt_poller.py').read_bytes()).hexdigest()
 if actual!=expected:raise ValueError('Baked producer hash mismatch')
 def guard(event,args):
  if event in ('socket.connect','socket.bind','socket.getaddrinfo','subprocess.Popen','os.system','os.posix_spawn','os.posix_spawnp'):
   raise RuntimeError('Offline image verification forbids live I/O: '+event)
 sys.addaudithook(guard)
 sys.path[:0]=['/app',str(release/'source/apps/ha-growatt-poller/tests'),str(release/'source/infra/backend')]
 with patch.dict(os.environ,{'HA_BASE_URL':'http://127.0.0.1:8123','MQTT_CLIENT_ID':'fixture-poller'},clear=True),patch.object(signal,'signal'):
  producer=importlib.import_module('ha_growatt_poller')
 if Path(producer.__file__).resolve()!=Path('/app/ha_growatt_poller.py'):raise ValueError('Mounted producer used instead of baked source')
 import test_ha_growatt_poller
 ids=spec['baseline_test_names'] if args.mode=='baseline' else sorted(n for n in dir(test_ha_growatt_poller.GrowattPollingTest) if n.startswith('test_'))
 suite=unittest.defaultTestLoader.loadTestsFromNames(['test_ha_growatt_poller.GrowattPollingTest.'+n for n in ids])
 result=unittest.TextTestRunner(verbosity=2).run(suite)
 report=dict(schema='hc.growatt.image-check.v1',mode=args.mode,baked_source_sha256=actual,producer_path=producer.__file__,tests=result.testsRun,failures=len(result.failures),errors=len(result.errors),skipped=len(result.skipped),test_names=ids,dependencies={n:importlib.metadata.version(n) for n in ('pip','requests','paho-mqtt','urllib3','certifi','charset-normalizer','idna')},python=sys.version,application_files={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(Path('/app').glob('*.py'))},requirements_sha256=hashlib.sha256(Path('/app/requirements.lock').read_bytes()).hexdigest() if Path('/app/requirements.lock').is_file() else None,real_ha_or_mqtt_used=False)
 report['ok']=result.testsRun==len(ids) and result.wasSuccessful() and not result.skipped
 print(json.dumps(report,sort_keys=True))
 return 0 if report['ok'] else 1
if __name__=='__main__':raise SystemExit(main())
