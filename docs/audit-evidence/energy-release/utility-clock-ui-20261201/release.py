"""Frontend-only saldo warning fix; reuse the sealed, tested release engine."""
import importlib.util,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
PARENT=HERE.with_name('utility-clock-20261201')
spec=importlib.util.spec_from_file_location('utility_repair_engine',PARENT/'release.py')
engine=importlib.util.module_from_spec(spec);spec.loader.exec_module(engine)
engine.guard.seal(PARENT)
engine.HERE=HERE
engine.STATE=Path('/srv/docker/homecontrol/maintenance/utility-clock-ui-20261201-state')
original_probe=engine.semantic_probe

def probe(client):
 result=original_probe(client)
 code="import json,urllib.request;d=json.load(urllib.request.urlopen('http://127.0.0.1:5000/api/utility/saldo?refresh=1',timeout=20));print(json.dumps(d.get('data_quality',{}).get('daily_samples',{}).get('receipt_time_estimated_samples',0)))"
 result['clock_estimated_samples']=json.loads(engine.guard.command(['docker','exec','homecontrol-backend','python','-B','-c',code]))
 m=json.loads((HERE/'release-manifest.json').read_text())
 result['backend_reused']=client.inspect('homecontrol-backend')['Id']==m['services']['backend']['baseline_container_id']
 engine.require(result['backend_reused'],'backend_unexpectedly_recreated')
 return result

engine.semantic_probe=probe
if __name__=='__main__':raise SystemExit(engine.main())
