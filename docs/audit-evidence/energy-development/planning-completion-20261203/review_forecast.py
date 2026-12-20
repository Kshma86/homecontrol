"""Read-only follow-up for the existing prospective forecast after this release.
The forecast algorithms/history modules are identical across the two images.
"""
import argparse,base64,hashlib,importlib.util,json
from pathlib import Path
from datetime import datetime,timezone
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
FORECAST=HERE.with_name('forecast-comparison-20261203')
RELEASE=ROOT/'docs/audit-evidence/energy-release/planning-completion-20261203'
PREVIOUS=RELEASE.with_name('joint-planning-final-20261203')
def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',required=True,type=Path);args=parser.parse_args();out=args.output.resolve();out.mkdir(parents=True,exist_ok=True)
 if (out/'forecast-score.json').exists():raise ValueError('previous_evidence_exists')
 spec=importlib.util.spec_from_file_location('forecast_snapshot_helpers',FORECAST/'run.py');helpers=importlib.util.module_from_spec(spec);spec.loader.exec_module(helpers)
 for p in (FORECAST,RELEASE,PREVIOUS):helpers.verify_seal(p)
 old=json.loads((PREVIOUS/'release-manifest.json').read_text());new=json.loads((RELEASE/'release-manifest.json').read_text())
 for name,expected in old['backend_sources'].items():
  if name not in {'energy_workbench_api.py','energy_joint_optimizer.py','energy_power_observation.py','energy_recommendation_observation.py'} and new['backend_sources'].get(name)!=expected:raise ValueError('forecast_dependency_changed')
 names=[s['container'] for s in new['services'].values()]+list(new['unrelated_containers']);before=helpers.snapshot(names)
 image=before['homecontrol-backend']['image'];source=(old['backend_sources'] if image==old['services']['backend']['candidate_image_id'] else new['backend_sources'] if image==new['services']['backend']['candidate_image_id'] else None)
 if source is None:raise ValueError('unreviewed_backend_image')
 compose=Path(new['compose_file']);compose_before=hashlib.sha256(compose.read_bytes()).hexdigest()
 modules={name:base64.b64encode((FORECAST/(name+'.py')).read_bytes()).decode() for name in ('baseline_backtest','comparison','sample_readonly')}
 record=json.loads((FORECAST/'first-prospective-record.json').read_text())
 program='''import json,base64,sys,types
sys.path.insert(0,'/app')
for name,payload in MODULES.items():
 m=types.ModuleType(name);sys.modules[name]=m;exec(compile(base64.b64decode(payload),name,'exec'),m.__dict__)
try:
 sample=sys.modules['sample_readonly'].collect(SOURCES)
 score=sys.modules['comparison'].score_record(RECORD,sample['dataset']['history'],observed_at=sample['dataset']['issued_at'])
 print(json.dumps(dict(ok=True,sample=sample,score=score),allow_nan=False))
except Exception as error:
 print(json.dumps(dict(ok=False,error_type=type(error).__name__,error='forecast_review_failed')));sys.exit(1)
'''.replace('MODULES',repr(modules)).replace('SOURCES',repr(source)).replace('RECORD',repr(record))
 result=json.loads(helpers.command(['docker','exec','-i','homecontrol-backend','python','-B','-'],data=program.encode()))
 if not result.get('ok'):raise ValueError('forecast_review_failed')
 after=helpers.snapshot(names)
 if before!=after or compose_before!=hashlib.sha256(compose.read_bytes()).hexdigest():raise ValueError('runtime_changed')
 result['preservation']=dict(containers_unchanged=True,compose_unchanged=True,backend_image=image,forecast_dependencies_unchanged=True,production_changed=False,checked_at=datetime.now(timezone.utc).isoformat())
 helpers.atomic_json(out/'forecast-score.json',result)
 print(json.dumps(dict(ok=True,record_sha256=result['score']['record_sha256'],outcome_collection_complete=result['score']['outcome_collection_complete'],production_changed=False)))
if __name__=='__main__':main()
