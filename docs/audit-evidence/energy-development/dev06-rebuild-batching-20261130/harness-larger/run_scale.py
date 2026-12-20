"""Sequential source/new-cluster restore; only own isolated containers are used."""
import argparse,hashlib,json,subprocess,time,uuid
from contextlib import contextmanager
from pathlib import Path
HERE=Path(__file__).resolve().parent
PG='sha256:518afd764e2fde609ec89ad9873fef6143d754faeffd7b49a93101ccb9e76787'
CLIENT='sha256:29977c94e248f5ffcf75e68a17c5d64197a4e30ab224b6cd31956fc83573add2'
LABEL='energy-rebuild-batching-20261130'
DB='hc_energy_site_scale_test'

def run(args,**kw):return subprocess.run(args,capture_output=True,check=True,timeout=600,**kw)

@contextmanager
def database():
    name='hc-site-scale-'+uuid.uuid4().hex[:12]
    args=['docker','run','-d','--pull','never','--name',name,'--label','hc.audit='+LABEL,'--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','999:999','--pids-limit','128','--memory','2g','--cpus','1',
      '--tmpfs','/var/lib/postgresql/data:rw,nosuid,nodev,size=1g,uid=999,gid=999,mode=0700','--tmpfs','/var/run/postgresql:rw,nosuid,nodev,size=8m,uid=999,gid=999','--tmpfs','/tmp:rw,nosuid,nodev,size=64m',
      '--env','PGDATA=/var/lib/postgresql/data/db','--env','POSTGRES_HOST_AUTH_METHOD=trust','--env','POSTGRES_USER=postgres',PG,'postgres','-c','shared_buffers=128MB','-c','max_wal_size=256MB','-c','checkpoint_timeout=60s']
    cid=run(args).stdout.decode().strip()
    try:
        for _ in range(120):
            if subprocess.run(['docker','exec',name,'pg_isready','-h','127.0.0.1','-U','postgres'],capture_output=True).returncode==0:break
            time.sleep(.25)
        else:raise RuntimeError('Own scale database not ready')
        row=json.loads(run(['docker','inspect',name]).stdout)[0]
        assert row['Id']==cid and row['HostConfig']['NetworkMode']=='none' and row['HostConfig']['ReadonlyRootfs']
        assert not row['HostConfig'].get('PortBindings') and all(m['Type']=='tmpfs' for m in row['Mounts'])
        run(['docker','exec',name,'createdb','-h','127.0.0.1','-U','postgres',DB])
        yield name,{'container_id':cid,'network':'none','tmpfs_only':True,'ports_published':False,'production_mounts':False}
    finally:
        row=json.loads(run(['docker','inspect',name]).stdout)[0];assert row['Id']==cid and row['Config']['Labels']['hc.audit']==LABEL
        run(['docker','rm','-f',name])

def client(name,phase,source,out):
    container='hc-site-scale-client-'+uuid.uuid4().hex[:12]
    args=['docker','run','--rm','--pull','never','--name',container,'--label','hc.audit='+LABEL,'--network','container:'+name,'--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','1000:1000','--pids-limit','128','--memory','1g','--cpus','1',
      '--tmpfs','/tmp:rw,nosuid,nodev,size=64m','--env','PYTHONDONTWRITEBYTECODE=1','--env','PYTHONPATH=/src/infra/backend','--env','SITE_SCALE_TEST_DSN=postgresql://postgres@127.0.0.1:5432/'+DB,
      '--volume',str(source)+':/src:ro','--volume',str(HERE)+':/checks:ro','--volume',str(out)+':/out:rw',CLIENT,'python','-B','/checks/profile_case.py',phase]
    with (out/(phase+'.log')).open('wb') as log:
        try:subprocess.run(args,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=1200)
        finally:
            rows=json.loads(run(['docker','ps','-aq','--filter','name=^/'+container+'$','--format','{{json .ID}}']).stdout or b'null')
            if rows:
                inspect=json.loads(run(['docker','inspect',container]).stdout)[0]
                assert inspect['Config']['Labels'].get('hc.audit')==LABEL
                run(['docker','rm','-f',container])

def main():
    p=argparse.ArgumentParser();p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();a.output.mkdir()
    with database() as (name,isolation):
        (a.output/'isolation.json').write_text(json.dumps(isolation,indent=2))
        client(name,'source',a.source,a.output)
    print((a.output/'profile.json').read_text(),flush=True)
if __name__=='__main__':main()
