"""Pin four research forecasts before their target hours; never change live model."""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

HERE=Path(__file__).resolve().parent


def command(args, *, data=None, timeout=70):
    result=subprocess.run(args,input=data,capture_output=True,timeout=timeout)
    if result.returncode:raise RuntimeError('forecast_comparison_subprocess_failed')
    return result.stdout


def verify_seal(path):
    for line in (path/'SHA256SUMS').read_text().splitlines():
        expected,name=line.split('  ',1)
        if hashlib.sha256((path/name).read_bytes()).hexdigest()!=expected:
            raise ValueError('sealed_evidence_changed')


def atomic_json(path,document):
    """Publish a complete file exclusively. A previous capture cannot be replaced."""
    payload=(json.dumps(document,indent=2,allow_nan=False)+'\n').encode()
    fd,temp=tempfile.mkstemp(prefix='.forecast-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:
            stream.write(payload);stream.flush();os.fsync(stream.fileno())
        os.link(temp,path)  # Atomic no-replace, including against a concurrent writer.
        directory=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(directory)
        finally:os.close(directory)
    finally:os.unlink(temp)


def snapshot(names):
    rows=json.loads(command(['docker','inspect',*names]))
    return {r['Name'].lstrip('/'):dict(id=r['Id'],image=r['Image'],
        started=r['State']['StartedAt'],restarts=r['RestartCount'],status=r['State']['Status'],
        health=r['State'].get('Health',{}).get('Status')) for r in rows}


def main():
    root=HERE.parents[3]
    release=root/'docs/audit-evidence/energy-release/power-observation-20261203'
    baseline=HERE.with_name('forecast-backtest-20261203')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=HERE)
    args=parser.parse_args();out=args.output.resolve();out.mkdir(parents=True,exist_ok=True)
    if any((out/name).exists() for name in ('comparison-result.json','first-prospective-record.json','capture-evidence.json')):
        raise ValueError('previous_evidence_exists_choose_new_directory')
    verify_seal(release);verify_seal(baseline)
    if (HERE/'SHA256SUMS').exists():verify_seal(HERE)
    manifest=json.loads((release/'release-manifest.json').read_text())
    image=manifest['services']['backend']['candidate_image_id']
    names=[s['container'] for s in manifest['services'].values()]+list(manifest['unrelated_containers'])
    before=snapshot(names)
    if before['homecontrol-backend']['image']!=image:raise ValueError('runtime_model_changed')
    compose_before=hashlib.sha256(Path(manifest['compose_file']).read_bytes()).hexdigest()
    # Reuse the pinned existing retrospective dataset, with no DB/network.
    program="import json;from comparison import compare;print(json.dumps(compare(json.load(open('/baseline/dataset.json'))),allow_nan=False))"
    retrospective=json.loads(command(['docker','run','--rm','--pull','never','--network','none',
        '--read-only','--user','1000:1000','--memory','256m','--cpus','1','--pids-limit','64',
        '--cap-drop','ALL','--security-opt','no-new-privileges',
        '--env','PYTHONPATH=/app:/kit','--mount',f'type=bind,src={HERE},dst=/kit,readonly',
        '--mount',f'type=bind,src={baseline},dst=/baseline,readonly',
        '--entrypoint','python',image,'-B','-c',program]))
    modules={name:base64.b64encode((HERE/(name+'.py')).read_bytes()).decode()
             for name in ('baseline_backtest','comparison','sample_readonly')}
    program='''import base64,sys,types,json
from datetime import datetime,timezone
sys.path.insert(0,'/app')
for name,payload in MODULES.items():
 m=types.ModuleType(name);m.__file__='/forecast-comparison/'+name+'.py';sys.modules[name]=m
 exec(compile(base64.b64decode(payload),m.__file__,'exec'),m.__dict__)
try:
 sample=sys.modules['sample_readonly'].collect(SOURCES)
 record=sys.modules['comparison'].record_forecasts(sample['dataset'],recorded_at=datetime.now(timezone.utc).isoformat())
 print(json.dumps(dict(ok=True,sample=sample,record=record),allow_nan=False))
except Exception as error:
 print(json.dumps(dict(ok=False,error_type=type(error).__name__,error='forecast_capture_failed')));sys.exit(1)
'''.replace('MODULES',repr(modules)).replace('SOURCES',repr(manifest['backend_sources']))
    captured=json.loads(command(['docker','exec','-i','homecontrol-backend','python','-B','-'],data=program.encode()))
    if captured.get('ok') is not True:raise ValueError('forecast_capture_failed')
    after=snapshot(names)
    compose_after=hashlib.sha256(Path(manifest['compose_file']).read_bytes()).hexdigest()
    if before!=after or compose_before!=compose_after:raise ValueError('runtime_changed_during_capture')
    record=captured['record'];first=datetime.fromisoformat(record['eligible_hour_starts'][0])
    if (first-datetime.now(timezone.utc)).total_seconds()<30:
        raise ValueError('insufficient_remaining_recording_margin')
    atomic_json(out/'first-prospective-record.json',record)
    persisted=datetime.now(timezone.utc)
    if persisted>=first:raise ValueError('record_persistence_missed_target_start')
    source_hashes={name:hashlib.sha256((HERE/(name+'.py')).read_bytes()).hexdigest() for name in modules}
    captured.pop('record');captured['persistence']=dict(persisted_at=persisted.isoformat(),
        before_first_target=True,record_sha256=record['record_sha256'],source_hashes=source_hashes,
        no_replace_file=True,containers_unchanged=True,containers=after,compose_unchanged=True,
        compose_sha256=compose_after,production_changed=False,application_restarted=False,
        automatic_collection_enabled=False)
    atomic_json(out/'capture-evidence.json',captured)
    atomic_json(out/'comparison-result.json',retrospective)
    print(json.dumps(dict(ok=True,record_sha256=record['record_sha256'],
        eligible_hours=len(record['eligible_hour_starts']),first_target=record['eligible_hour_starts'][0],
        last_target=record['eligible_hour_starts'][-1],production_changed=False,
        automatic_collection_enabled=False)))


if __name__=='__main__':main()
