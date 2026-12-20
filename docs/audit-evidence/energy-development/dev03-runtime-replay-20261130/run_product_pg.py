"""All discovered PG modules, each with its own DB and actual driver ABI."""
import argparse,hashlib,importlib.util,json,subprocess,sys
from pathlib import Path
import run_selected as lab
HERE=Path(__file__).resolve().parent
lab.LABEL='energy-runtime-replay-pg-20261130'
SOURCE=Path('/tmp/hc-energy-runtime-replay-20261130')

def main():
 global SOURCE
 p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--module',action='append');p.add_argument('--source',type=Path,default=SOURCE);a=p.parse_args();a.output.mkdir();SOURCE=a.source.resolve()
 assert SOURCE.parent==Path('/tmp') and not a.source.is_symlink()
 expected=json.loads((HERE/'source-reference.json').read_text())['source_sha256']
 assert all(hashlib.sha256((SOURCE/n).read_bytes()).hexdigest()==h for n,h in expected.items())
 sys.path.insert(0,str(SOURCE/'scripts'));import check_hc_tests as metadata
 mapping=metadata.postgres_mapping(SOURCE);assert len(mapping)==20
 report={'ok':False,'production_changed':False,'mapping':mapping,'profiles':{}}
 for role in ('backend','ingest'):lab.verify_baked(role,a.output)
 for module,(prefix,database) in sorted(mapping.items()):
  if a.module and module not in a.module:continue
  role='ingest' if prefix=='P1_SOURCE' else 'backend'
  with lab.database(database) as (name,isolation):
   metadata.prepare_postgres(SOURCE,name,module,database)
   if prefix=='HC39':
    prep=lab.client_args('backend',name)+['--env','HC39_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/'+database,'--volume',str(HERE)+':/lab:ro',lab.image('backend'),'python','-B','/lab/prepare_hc39.py']
    r=subprocess.run(prep,capture_output=True,text=True,timeout=60);(a.output/'hc39-prerequisite.log').write_text(r.stdout+r.stderr);assert r.returncode==0
   args=lab.client_args(role,name)
   if prefix=='HC3536':
    hosts=HERE/'postgres-hosts';hosts.write_text('127.0.0.1 localhost hc3536-postgres\n::1 localhost\n')
    args+=['--volume',str(hosts)+':/etc/hosts:ro']
   for k,v in metadata.postgres_environment(prefix,database).items():args+=['--env',k+'='+v]
   proc=subprocess.run(args+[lab.image(role),'python','-B','/src/scripts/hc_test_suite.py','postgres','--module','tests.'+module],capture_output=True,text=True,timeout=240)
   (a.output/(module+'.log')).write_text(proc.stderr+proc.stdout)
   rows=[json.loads(line) for line in proc.stdout.splitlines() if line.startswith('{')];result=rows[-1] if rows else dict(tests=0,errors=1,skipped=0,failures=0)
   ok=proc.returncode==0 and result['tests']>0 and not any(result[k] for k in ('failures','errors','skipped'))
   report['profiles'][module]={'ok':ok,'role':role,'image':lab.image(role),'result':result,'isolation':isolation}
  (a.output/'summary.json').write_text(json.dumps(report,indent=2)+'\n')
  print(json.dumps({'module':module,'ok':ok,'tests':result['tests'],'errors':result['errors'],'failures':result['failures']}),flush=True)
 report['ok']=all(r['ok'] for r in report['profiles'].values());report['total_tests']=sum(r['result']['tests'] for r in report['profiles'].values())
 (a.output/'summary.json').write_text(json.dumps(report,indent=2)+'\n');return 0 if report['ok'] else 1
if __name__=='__main__':raise SystemExit(main())
