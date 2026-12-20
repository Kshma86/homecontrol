"""Disposable, offline backend+ingest+MQTT+PG integration. Never loads production env."""
import argparse,json,subprocess,time,uuid,traceback
from contextlib import contextmanager
from pathlib import Path
import run_selected as lab

HERE=Path(__file__).resolve().parent
lab.LABEL='energy-release-lab-e2e-20261130'
MQTT='sha256:077fe4ff4c49df1e860c98335c77dda08360629e0e2a718147027e4db3eace9d'

def command(args,**kwargs):
    return subprocess.run(args,capture_output=True,text=True,timeout=180,**kwargs)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);parser.add_argument('--profile',choices=('full','history','off'),default='full');args=parser.parse_args();lab.LABEL='energy-release-lab-'+args.profile+'-20261130'
    out=args.output;out.mkdir();report={'ok':False,'production_changed':False,'containers':{},'profile':args.profile}
    names=[]
    def cleanup():
        for name,ident in reversed(names):
            info=json.loads(lab.call(['docker','inspect',name]).stdout)[0]
            assert info['Id']==ident and info['Config']['Labels']['hc.audit']==lab.LABEL
            command(['docker','stop','--time','25',name])
            log=command(['docker','logs',name]);(out/(name+'.log')).write_text(log.stdout+log.stderr)
            lab.call(['docker','rm','-f',name])
        names.clear()
    @contextmanager
    def scope():
        with lab.database('hc_energy_e2e_test') as info:
            try:yield info
            finally:cleanup()
    try:
        report['baked_sources']={role:lab.verify_baked(role,out) for role in ('backend','ingest')}
        with scope() as (db,isolation):
            report['database']=isolation
            def start(role,image,entry,env=None,extra=None):
                name='hc-energy-e2e-'+role+'-'+uuid.uuid4().hex[:10]
                base=lab.client_args(role,db);base.remove('--rm')
                if role in ('backend','ingest'):
                    ix=base.index('--user');del base[ix:ix+2]
                    paths='/app:/src/infra/backend:/src/apps/hc_ingest' if role=='backend' else '/app:/src/apps/hc_ingest:/src/infra/backend'
                    base+=['--env','PYTHONPATH='+paths,'--volume','/tmp/hc-energy-annual-replay-20261130:/src:ro']
                base+=['-d','--name',name,'--volume',str(HERE)+':/lab:ro']
                if env:
                    for k,v in env.items():base+=['--env',k+'='+v]
                base+=extra or [];base+=[image]+entry
                r=command(base);assert r.returncode==0,r.stderr
                ident=r.stdout.strip();names.append((name,ident))
                inspect=json.loads(lab.call(['docker','inspect',name]).stdout)[0]
                assert inspect['Id']==ident
                assert inspect['HostConfig']['NetworkMode'] in ('container:'+db,'container:'+isolation['container_id']),inspect['HostConfig']['NetworkMode']
                assert not inspect['HostConfig'].get('PortBindings')
                assert all(m['Type']=='tmpfs' or (m['Source']==str(HERE) and m['Destination']=='/lab' and not m['RW']) or (m['Source']=='/tmp/hc-energy-annual-replay-20261130' and m['Destination']=='/src' and not m['RW']) for m in inspect['Mounts'])
                report['containers'][role]={'id':ident,'image':inspect['Image'],'read_only':inspect['HostConfig']['ReadonlyRootfs'],'network':'isolated database namespace','published_ports':False,'source_mount':'own read-only fixture and schema source; application imports verified from /app','user':inspect['Config']['User'],'cmd':inspect['Config']['Cmd']}
                return name
            def client(script,log):
                r=command(lab.client_args('backend',db)+['--env','PYTHONPATH=/app:/src/infra/backend:/src/apps/hc_ingest','--volume','/tmp/hc-energy-annual-replay-20261130:/src:ro','--volume',str(HERE)+':/lab:ro',lab.image('backend'),'python','-B','/lab/'+script])
                (out/log).write_text(r.stderr+r.stdout)
                assert r.returncode==0,(script,r.stderr[-3000:],r.stdout[-3000:])
                return json.loads(r.stdout.splitlines()[-1])
            report['schema']=client('setup_history.py' if args.profile=='history' else 'setup_db.py','setup.log')
            broker=start('mqtt',MQTT,['-c',"printf 'listener 1883 127.0.0.1\nallow_anonymous true\npersistence false\nlog_dest stdout\n' > /tmp/lab.conf; exec /usr/sbin/mosquitto -c /tmp/lab.conf"],extra=['--entrypoint','/bin/sh','--tmpfs','/mosquitto/data:rw,nosuid,nodev,size=8m','--tmpfs','/mosquitto/log:rw,nosuid,nodev,size=8m'])
            common={'MQTT_HOST':'127.0.0.1','MQTT_PORT':'1883','ENERGY_SITE_ENABLED':'0' if args.profile=='off' else '1','ENERGY_SITE_POWER_ENABLED':'0' if args.profile=='off' else '1','ENERGY_SITE_AGGREGATION_ENABLED':'0' if args.profile=='off' else '1','PYTHONUNBUFFERED':'1'}
            backend=start('backend',lab.image('backend'),[],env={**common,'DATABASE_URL':'postgresql://hc_app@127.0.0.1:5432/hc_energy_e2e_test','HC_BACKUP_DIR':'/tmp/lab-backups','X10_MAP_DIR':'/tmp/lab-x10','GREE_CLIMATE_IP':'127.0.0.1','GREE_CLIMATE_MAC':'000000000000','MOWER_REMOTE_URL':'http://127.0.0.1:9','AI_SERVER_URL':'http://127.0.0.1:9','IRRIGATION_SCHEDULER_POLL_SECONDS':'1','POWER_WALL_GUARD_SECONDS':'2'})
            ingest=start('ingest',lab.image('ingest'),[],env={**common,'PG_HOST':'127.0.0.1','PG_PORT':'5432','PG_DB':'hc_energy_e2e_test','PG_USER':'hc_app','P1_RECORDING_ENABLED':'1','HEARTBEAT_WRITE_INTERVAL_SECONDS':'1'})
            report['acceptance']=client('acceptance_history.py' if args.profile=='history' else 'acceptance_off.py' if args.profile=='off' else 'acceptance_full.py','acceptance.log')
            report['ok']=report['acceptance']['ok']
            before=client('snapshot.py','snapshot-before.log')
            report['docker_healthchecks']={}
            for appname in (backend,ingest):
                for attempt in range(60):
                    state=json.loads(lab.call(['docker','inspect',appname]).stdout)[0]['State'].get('Health',{}).get('Status')
                    if state=='healthy':break
                    time.sleep(.25)
                assert state=='healthy',(appname,state)
                report['docker_healthchecks'][appname.split('-')[3]]=state
            # Actual SIGTERM/graceful shutdown, with PostgreSQL and MQTT still available.
            for name in (backend,ingest):
                r=command(['docker','stop','--time','25',name]);assert r.returncode==0,r.stderr
                state=json.loads(lab.call(['docker','inspect',name]).stdout)[0]['State']
                report.setdefault('shutdown',{})[name.split('-')[3]]={k:state[k] for k in ('ExitCode','OOMKilled','Running')}
                assert state['ExitCode']==0 and not state['OOMKilled'] and not state['Running'],state
            r=command(['docker','start',backend,ingest]);assert r.returncode==0,r.stderr
            report['restart']=client('restart_history.py' if args.profile=='history' else 'restart_off.py' if args.profile=='off' else 'restart_acceptance.py','restart.log')
            after=client('snapshot.py','snapshot-after.log')
            assert before==after,dict(before=before,after=after)
            report['restart']['six_energy_tables_unchanged']=True
            report['restart']['table_hashes']=after
            if args.profile=='off':
                report['candidate_containers_before_rollback']=dict(report['containers'])
                for name in (backend,ingest):command(['docker','stop','--time','25',name])
                baseline=json.loads((HERE/'release-image-manifest.json').read_text())['roles']
                for role in ('backend','ingest'):
                    env={v.split('=',1)[0]:v.split('=',1)[1] for v in json.loads(lab.call(['docker','inspect',backend if role=='backend' else ingest]).stdout)[0]['Config']['Env']}
                    start(role,baseline[role]['base_image'],[],env=env)
                report['rollback']=client('rollback_acceptance.py','rollback.log')

            # Final cleanup also stops both restarted processes before DB/broker.
    except Exception as exc:
        report['ok']=False;report['error']=str(exc);(out/'runner-error.log').write_text(traceback.format_exc())
    finally:
        # Only exact IDs and the laboratory label can be removed.
        cleanup()
        leftovers=lab.call(['docker','ps','-aq','--filter','label=hc.audit='+lab.LABEL]).stdout.strip()
        report['cleanup_verified']=not leftovers
        (out/'summary.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps({k:v for k,v in report.items() if k in ('ok','error','shutdown','cleanup_verified')}))
    return 0 if report['ok'] else 1

if __name__=='__main__':raise SystemExit(main())
