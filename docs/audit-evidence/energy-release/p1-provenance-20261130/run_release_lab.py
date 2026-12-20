"""Exact runtime-image acceptance, scale/migration/restore, and old-image rollback."""
import argparse,hashlib,json,subprocess,time,traceback,uuid
from pathlib import Path
import run_selected as lab

HERE=Path(__file__).resolve().parent
INPUT=Path('/tmp/hc-p1-tests-20261130')
OLD=json.loads((HERE/'runtime-baseline.json').read_text())
FILES=json.loads((HERE/'runtime-files.json').read_text())
MQTT='sha256:077fe4ff4c49df1e860c98335c77dda08360629e0e2a718147027e4db3eace9d'

def run(args,timeout=240,**kw):return subprocess.run(args,capture_output=True,timeout=timeout,**kw)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    out=args.output;out.mkdir();report={'ok':False,'production_changed':False};names=[]
    def cleanup():
        for name,ident in reversed(names):
            row=json.loads(lab.call(['docker','inspect',name]).stdout)[0]
            assert row['Id']==ident and row['Config']['Labels']['hc.audit']==lab.LABEL
            run(['docker','stop','--time','25',name])
            log=run(['docker','logs',name]);(out/(name.split('-')[3]+'.log')).write_bytes(log.stdout+log.stderr)
            lab.call(['docker','rm','-f',name])
        names.clear()
    try:
        for role in ('backend','ingest'):
            before=json.loads(lab.call(['docker','image','inspect',OLD['homecontrol-'+role]['image']]).stdout)[0]
            after=json.loads(lab.call(['docker','image','inspect',lab.image(role)]).stdout)[0]
            assert before['Config']==after['Config'],role
            assert after['RootFS']['Layers'][:-1]==before['RootFS']['Layers']
        with lab.database('hc_energy_e2e_test') as (db,isolation):
            try:
                report['isolation']=isolation
                def base(role):return lab.client_args(role,db)+['--env','PYTHONDONTWRITEBYTECODE=1','--env','PYTHONPATH=/app:/src/infra/backend:/src/support','--volume',str(HERE)+':/lab:ro','--volume',str(INPUT)+':/src:ro']
                def client(script,log):
                    p=run(base('backend')+[lab.image('backend'),'python','-B','/lab/'+script])
                    (out/log).write_bytes(p.stderr+p.stdout)
                    assert p.returncode==0,(script,p.stderr.decode()[-4000:])
                    return json.loads(p.stdout.decode().splitlines()[-1])
                report['setup']=client('setup_db.py','setup.log')
                report['scale_migration']=client('scale_migration.py','scale-migration.log')
                def start(role,image,entry,env=None,extra=None):
                    name='hc-p1-release-'+role+'-'+uuid.uuid4().hex[:10]
                    command=base(role);command.remove('--rm');command+=['-d','--name',name]
                    for k,v in (env or {}).items():command+=['--env',k+'='+v]
                    command+=extra or [];command+=[image]+entry
                    p=run(command);assert p.returncode==0,p.stderr
                    names.append((name,p.stdout.decode().strip()))
                    row=json.loads(lab.call(['docker','inspect',name]).stdout)[0]
                    assert row['HostConfig']['NetworkMode'] in ('container:'+db,'container:'+isolation['container_id'])
                    assert not row['HostConfig'].get('PortBindings')
                    assert all(m['Type']=='tmpfs' or (m['Source'] in (str(HERE),str(INPUT)) and not m['RW']) for m in row['Mounts'])
                    return name
                broker=start('mqtt',MQTT,['-c',"printf 'listener 1883 127.0.0.1\nallow_anonymous true\npersistence false\n' > /tmp/m.conf;exec /usr/sbin/mosquitto -c /tmp/m.conf"],extra=['--entrypoint','/bin/sh','--tmpfs','/mosquitto/data:rw,size=8m','--tmpfs','/mosquitto/log:rw,size=8m'])
                common={'MQTT_HOST':'127.0.0.1','MQTT_PORT':'1883','PYTHONUNBUFFERED':'1'}
                backend_env={**common,'DATABASE_URL':'postgresql://hc_app@127.0.0.1:5432/hc_energy_e2e_test','HC_BACKUP_DIR':'/tmp/backups','X10_MAP_DIR':'/tmp/maps','GREE_CLIMATE_IP':'127.0.0.1','GREE_CLIMATE_MAC':'000000000000','MOWER_REMOTE_URL':'http://127.0.0.1:9','AI_SERVER_URL':'http://127.0.0.1:9'}
                entry=['gunicorn','--config','gunicorn_conf.py','--bind','127.0.0.1:5000','--workers','1','--threads','8','--timeout','600','--access-logfile','-','--error-logfile','-','wsgi:app']
                backend=start('backend',lab.image('backend'),entry,backend_env)
                ingest=start('ingest',lab.image('ingest'),['python','mqtt_ingest_multi.py'],{**common,'PG_HOST':'127.0.0.1','PG_PORT':'5432','PG_DB':'hc_energy_e2e_test','PG_USER':'hc_app','P1_RECORDING_ENABLED':'1','HEARTBEAT_WRITE_INTERVAL_SECONDS':'1'})
                report['http']=client('acceptance.py','acceptance.log')
                # Consistent full synthetic backup, restored into a second database.
                dump=run(['docker','exec',db,'pg_dump','-h','127.0.0.1','-U','postgres','-Fc','hc_energy_e2e_test'])
                assert dump.returncode==0,dump.stderr
                (out/'synthetic.dump').write_bytes(dump.stdout)
                lab.call(['docker','exec',db,'createdb','-h','127.0.0.1','-U','postgres','hc_p1_restore_test'])
                restore=run(['docker','exec','-i',db,'pg_restore','-h','127.0.0.1','-U','postgres','--exit-on-error','--no-owner','-d','hc_p1_restore_test'],input=dump.stdout)
                assert restore.returncode==0,restore.stderr
                report['restore']=client('verify_restore.py','restore.log')
                report['restore'].update(archive_bytes=len(dump.stdout),archive_sha256=hashlib.sha256(dump.stdout).hexdigest())
                for name in (backend,ingest):
                    lab.call(['docker','stop','--time','25',name]);state=json.loads(lab.call(['docker','inspect',name]).stdout)[0]['State'];assert state['ExitCode']==0 and not state['OOMKilled'],state
                # Start the actual PREVIOUS images against the retained new schema.
                start('oldbackend',OLD['homecontrol-backend']['image'],entry,backend_env)
                start('oldingest',OLD['homecontrol-ingest']['image'],['python','mqtt_ingest_multi.py'],{**common,'PG_HOST':'127.0.0.1','PG_PORT':'5432','PG_DB':'hc_energy_e2e_test','PG_USER':'hc_app','P1_RECORDING_ENABLED':'1'})
                report['rollback']=client('rollback_acceptance.py','rollback.log')
                report['ok']=all(report[k]['ok'] for k in ('scale_migration','http','restore','rollback'))
            finally:cleanup()
    except Exception as exc:
        report['ok']=False;report['error']=str(exc);(out/'error.log').write_text(traceback.format_exc())
    finally:
        cleanup();report['cleanup_verified']=not lab.call(['docker','ps','-aq','--filter','label=hc.audit='+lab.LABEL]).stdout.strip()
        (out/'summary.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps({k:v for k,v in report.items() if k in ('ok','error','cleanup_verified')}))
    return 0 if report['ok'] else 1
if __name__=='__main__':raise SystemExit(main())
