"""Sequential source/new-cluster restore; only own isolated containers are used."""
import argparse,hashlib,json,subprocess,time,uuid
from contextlib import contextmanager
from pathlib import Path
HERE=Path(__file__).resolve().parent
PG='sha256:518afd764e2fde609ec89ad9873fef6143d754faeffd7b49a93101ccb9e76787'
CLIENT='sha256:29977c94e248f5ffcf75e68a17c5d64197a4e30ab224b6cd31956fc83573add2'
LABEL='energy-site-scale-20261130'
DB='hc_energy_site_scale_test'

def run(args,**kw):return subprocess.run(args,capture_output=True,check=True,timeout=600,**kw)

@contextmanager
def database():
    name='hc-site-scale-'+uuid.uuid4().hex[:12]
    args=['docker','run','-d','--pull','never','--name',name,'--label','hc.audit='+LABEL,'--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','999:999','--pids-limit','128','--memory','10g','--cpus','1',
      '--tmpfs','/var/lib/postgresql/data:rw,nosuid,nodev,size=8g,uid=999,gid=999,mode=0700','--tmpfs','/var/run/postgresql:rw,nosuid,nodev,size=8m,uid=999,gid=999','--tmpfs','/tmp:rw,nosuid,nodev,size=64m',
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
      '--volume',str(source)+':/src:ro','--volume',str(HERE)+':/checks:ro','--volume',str(out)+':/out:rw',CLIENT,'python','-B','/checks/scale_case.py',phase]
    with (out/(phase+'.log')).open('wb') as log:
        try:subprocess.run(args,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=1200)
        finally:
            rows=json.loads(run(['docker','ps','-aq','--filter','name=^/'+container+'$','--format','{{json .ID}}']).stdout or b'null')
            if rows:
                inspect=json.loads(run(['docker','inspect',container]).stdout)[0]
                assert inspect['Config']['Labels'].get('hc.audit')==LABEL
                run(['docker','rm','-f',container])

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--source',type=Path,required=True);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    assert args.source.resolve().parent==Path('/tmp') and not args.source.is_symlink()
    args.output.mkdir();out=args.output.resolve();summary={'ok':False,'production_changed':False,'clusters_sequential':True};dump=out/'synthetic-site.dump'
    try:
        with database() as (name,isolation):
            summary['source_isolation']=isolation
            client(name,'source',args.source.resolve(),out)
            started=time.monotonic()
            with dump.open('wb') as f:subprocess.run(['docker','exec',name,'pg_dump','-h','127.0.0.1','-U','postgres','-d',DB,'-Fc','--schema=hc'],stdout=f,stderr=subprocess.PIPE,check=True,timeout=300)
            summary['dump']={'bytes':dump.stat().st_size,'sha256':hashlib.sha256(dump.read_bytes()).hexdigest(),'seconds':round(time.monotonic()-started,3)}
            print(json.dumps({'event':'source_removed_after_dump','dump':summary['dump']}),flush=True)
        with database() as (name,isolation):
            summary['restore_isolation']=isolation
            run(['docker','exec',name,'psql','-X','-v','ON_ERROR_STOP=1','-h','127.0.0.1','-U','postgres','-d',DB,'-c','create role hc_app login noinherit;create role hc_lab'])
            started=time.monotonic()
            with dump.open('rb') as f:subprocess.run(['docker','exec','-i',name,'pg_restore','-h','127.0.0.1','-U','postgres','-d',DB,'--exit-on-error'],stdin=f,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=600)
            summary['restore_seconds']=round(time.monotonic()-started,3)
            client(name,'restored',args.source.resolve(),out)
        summary.update(ok=True,lab_cleanup_verified=True,source=json.loads((out/'source-summary.json').read_text()),restore=json.loads((out/'restore-summary.json').read_text()))
    finally:(out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(json.dumps({'ok':summary['ok'],'rows':summary['source']['raw_rows'],'rebuild_seconds':summary['source']['actual_rebuild_seconds'],'restore_seconds':summary['restore_seconds'],'production_changed':False}))

if __name__=='__main__':main()
