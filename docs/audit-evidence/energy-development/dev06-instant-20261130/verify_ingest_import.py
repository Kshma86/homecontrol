"""Import only the shared modules from a disposable ingest source context."""
import argparse
import hashlib
import importlib
import json
from pathlib import Path
import sys

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source',type=Path,required=True)
parser.add_argument('--output',type=Path,required=True)
args=parser.parse_args();root=args.source.resolve();ingest=root/'apps/hc_ingest'
if root.parent!=Path('/tmp') or not (root/'.hc-energy-input.json').is_file():parser.error('Restored /tmp workspace required')
def deny(event,event_args):
 if event in ('socket.connect','socket.bind','socket.getaddrinfo','subprocess.Popen','os.system','os.posix_spawn','os.posix_spawnp'):raise RuntimeError('Offline imports only')
sys.addaudithook(deny)
sys.path.insert(0,str(ingest))
results={}
for name in ['energy_counter','energy_site_aggregation','energy_site_contract','energy_site_storage','energy_adapters','energy_sample_contract','energy_provenance_storage','p1_provenance_contract']:
 module=importlib.import_module(name);path=Path(module.__file__)
 assert path.parent==ingest
 assert path.read_bytes()==(root/'infra/backend'/path.name).read_bytes()
 results[name]=dict(path=str(path.relative_to(root)),sha256=hashlib.sha256(path.read_bytes()).hexdigest())
report=dict(ok=True,source=str(root),isolated_ingest_only=True,modules=results,production_changed=False,image_built=False)
args.output.write_text(json.dumps(report,indent=2)+'\n')
print('8 shared modules imported from isolated ingest context; no backend/Flask/MQTT app import')
