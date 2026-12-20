"""Synthetic Compose config/create comparison; containers are never started."""
import importlib.util,json,subprocess,tempfile
from pathlib import Path

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('p1_release',HERE/'release.py')
r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)
PROJECT='hc-p1-env-check-20261130'
IMAGE='sha256:10d45f0a284971b1cfbee15b91750e3383847c63f99a419eedc51f13d9d6fa05'

def run(args):
    p=subprocess.run(args,capture_output=True,timeout=60)
    if p.returncode:raise RuntimeError('synthetic_command_failed: '+args[0])
    return p.stdout

def check():
    assert not run(['docker','ps','-aq','--filter','label=com.docker.compose.project='+PROJECT]).strip(),'synthetic_project_already_exists'
    run(['docker','image','inspect',IMAGE])
    result={'test':'actual_compose_config_vs_created_container','production_inputs_used':False,'production_changed':False,'containers_started':False,'services':[]}
    with tempfile.TemporaryDirectory(prefix='hc-p1-env-fixture-',dir='/tmp') as tmp:
        root=Path(tmp)
        raw={'SYNTHETIC_HASH':'$synth$cost$payload','SYNTHETIC_DOLLAR':'x${NOT_A_REAL_HC_VARIABLE}$$','SYNTHETIC_EQUALS':'a=b=c','SYNTHETIC_QUOTED':'"quoted value"','SYNTHETIC_EMPTY':'','SYNTHETIC_SPACE_HASH':'x #literal'}
        (root/'raw.env').write_text(''.join(k+'='+v+'\n' for k,v in raw.items()))
        (root/'normal.env').write_text("SYNTHETIC_HASH='$synth$cost$payload'\nSYNTHETIC_DOUBLE='a$$b'\nSYNTHETIC_EMPTY=\n")
        services={
            'raw':{'env_file':[{'path':str(root/'raw.env'),'format':'raw'}]},
            'normal':{'env_file':[str(root/'normal.env')]},
            'inline':{'environment':{'SYNTHETIC_HASH':'$$synth$$cost$$payload','SYNTHETIC_DOUBLE':'a$$$$b','SYNTHETIC_MULTILINE':'line1\nline2','SYNTHETIC_EMPTY':'','SYNTHETIC_UNSET':None}},
        }
        for service in services.values():service.update(image=IMAGE,network_mode='none',entrypoint=['/bin/true'],mem_limit='64m',labels={'hc.audit':'p1-env-check-synthetic'})
        path=root/'compose.json';path.write_text(json.dumps({'services':services}))
        cli=['docker','compose','-p',PROJECT,'-f',str(path)]
        original=json.loads(run(cli+['config','--format','json']))
        decoded=r.Engine().model(path)
        base=dict(v.split('=',1) for v in json.loads(run(['docker','image','inspect',IMAGE]))[0]['Config']['Env'])
        try:
            run(cli+['create','--no-build','--pull','never'])
            for name in services:
                ids=run(cli+['ps','-aq',name]).decode().splitlines();assert len(ids)==1
                c=json.loads(run(['docker','inspect',ids[0]]))[0]
                assert c['State']['Status']=='created' and c['State']['StartedAt'].startswith('0001-')
                assert c['HostConfig']['NetworkMode']=='none' and not c.get('Mounts')
                assert c['Config']['Labels']['hc.audit']=='p1-env-check-synthetic'
                actual=dict(v.split('=',1) for v in c['Config']['Env'] if '=' in v)
                def expected(model):
                    env=dict(base)
                    for key,value in model['services'][name]['environment'].items():
                        if value is None:env.pop(key,None)
                        else:env[key]=str(value)
                    return env
                old=expected(original);fixed=expected(decoded)
                assert old!=actual,'original_false_positive_not_reproduced'
                assert fixed==actual,'decoded_environment_does_not_match_engine'
                changed=dict(actual);changed['SYNTHETIC_HASH']='$synth$different'
                assert r.environment_difference(fixed,changed)['different_values']==['SYNTHETIC_HASH']
                result['services'].append({'name':name,'original_false_positive_reproduced':True,'fixed_matches_container_environment':True,'real_value_drift_still_detected':True,'variables_compared':len(actual)})
        finally:run(cli+['down','--remove-orphans'])
    assert not run(['docker','ps','-aq','--filter','label=com.docker.compose.project='+PROJECT]).strip()
    result.update(ok=True,cleanup_verified=True,compose_version=run(['docker','compose','version','--short']).decode().strip())
    return result

if __name__=='__main__':
    result=check();(HERE/'compose-environment-check.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
