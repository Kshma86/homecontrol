import hashlib,json,subprocess
from pathlib import Path
HERE=Path(__file__).resolve().parent
m=json.loads((HERE/'release-package/release-manifest.json').read_text());source=json.loads((HERE/'source-checksums.json').read_text());result={'ok':True,'production_changed':False,'images':{}}
for svc,row in m['services'].items():
 old=json.loads(subprocess.check_output(['docker','image','inspect',row['previous_image_id']],timeout=20))[0]
 new=json.loads(subprocess.check_output(['docker','image','inspect',row['candidate_image_id']],timeout=20))[0]
 assert old['Config']==new['Config'],[k for k in old['Config'].keys()|new['Config'].keys() if old['Config'].get(k)!=new['Config'].get(k)]
 assert new['RootFS']['Layers'][:len(old['RootFS']['Layers'])]==old['RootFS']['Layers']
 result['images'][svc]={'id':row['candidate_image_id'],'base_id':row['previous_image_id'],'config_exactly_unchanged':True,'base_layers_retained':True,'overlay_layer_count':len(new['RootFS']['Layers'])-len(old['RootFS']['Layers'])}
core=['energy_site_aggregation.py','energy_counter.py','energy_site_contract.py','energy_sample_contract.py','energy_adapters.py','energy_site_storage.py','energy_site_aggregate_service.py','energy_site_service.py']
assert all(m['runtime_files']['backend']['source'][n]==source['infra/backend/'+n] for n in core)
result['annual_test_energy_modules_identical_to_release']=core
(HERE/'release-compatibility.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
