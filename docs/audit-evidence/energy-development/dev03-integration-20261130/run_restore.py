"""Synthetic P1 provenance dump/restore across two fresh, isolated PG16 containers."""
import hashlib,json,subprocess
from pathlib import Path
from run_selected import database,client_args,image,call,now
HERE=Path(__file__).resolve().parent
OUT=HERE/'restore-results'
SQL="""select coalesce(jsonb_agg(jsonb_build_object('parent',to_jsonb(s),'evidence',to_jsonb(p)) order by s.sample_id),'[]'::jsonb)::text from hc.utility_p1_sample s left join hc.utility_p1_provenance p using(sample_id)"""
PRIV="""select jsonb_build_object('app_select',has_table_privilege('hc_app','hc.utility_p1_provenance','select'),'app_insert',has_table_privilege('hc_app','hc.utility_p1_provenance','insert'),'app_update',has_table_privilege('hc_app','hc.utility_p1_provenance','update'),'app_delete',has_table_privilege('hc_app','hc.utility_p1_provenance','delete'),'lab_select',has_table_privilege('hc_lab','hc.utility_p1_provenance','select'),'lab_insert',has_table_privilege('hc_lab','hc.utility_p1_provenance','insert'))::text"""
def query(name,db,sql):return call(['docker','exec',name,'psql','-X','-qAt','-v','ON_ERROR_STOP=1','-h','127.0.0.1','-U','postgres','-d',db,'-c',sql]).stdout.strip()
def snapshot(name,db):
 body=query(name,db,SQL);rows=json.loads(body);counts={}
 for row in rows:
  origin=(row['evidence'] or {}).get('origin','unknown');counts[origin]=counts.get(origin,0)+1
 return dict(rows_sha256=hashlib.sha256(body).hexdigest(),rows=len(rows),origins=counts,privileges=json.loads(query(name,db,PRIV)))
def main():
 OUT.mkdir();report=dict(started_at=now(),production_changed=False,scope='synthetic fixture data only; fresh source and restore PG namespaces')
 db='hc_energy_provenance_test'
 code="""import os,uuid,psycopg
from pathlib import Path
from p1_ingest import persist_p1
from p1_contract import ESP_TOPIC
from tests.test_p1_provenance_pipeline import payload,BASE
from tests.test_energy_provenance_postgres import EnergyProvenancePostgresTests
EnergyProvenancePostgresTests.setUpClass()
case=EnergyProvenancePostgresTests();case.setUp()
try:
 with case.conn.cursor() as cur:
  assert persist_p1(cur,ESP_TOPIC,payload(False),False,BASE.timestamp())=='stored'
  assert persist_p1(cur,ESP_TOPIC,payload(True),False,BASE.timestamp()+1)=='stored'
  case.parent(cur,uuid.uuid4())
finally:case.doCleanups()
"""
 with database(db) as (name,isolation):
  args=client_args('backend',name)+['--env','ENERGY_PROVENANCE_TEST_POSTGRES=1','--env','ENERGY_PROVENANCE_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/'+db,image('backend'),'python','-B','-c',code]
  call(args);before=snapshot(name,db)
  assert before['origins']=={'measured':1,'simulated':1,'unknown':1}
  archive=call(['docker','exec',name,'pg_dump','-h','127.0.0.1','-U','postgres','-d',db,'--format=custom','--no-owner']).stdout
  (OUT/'synthetic-provenance.dump').write_bytes(archive)
  report['source_isolation']=isolation
 # The source DB/container is destroyed before restoring a new cluster.
 restored='hc_energy_provenance_restored_test'
 with database(restored) as (name,isolation):
  query(name,restored,'create role hc_app login noinherit;create role hc_lab')
  call(['docker','exec','-i',name,'pg_restore','-h','127.0.0.1','-U','postgres','-d',restored,'--exit-on-error','--no-owner'],input=archive)
  after=snapshot(name,restored);report['restore_isolation']=isolation
  assert before==after,(before,after)
  assert after['privileges']==dict(app_select=True,app_insert=True,app_update=False,app_delete=False,lab_select=True,lab_insert=False)
 report.update(ok=True,finished_at=now(),archive_sha256=hashlib.sha256(archive).hexdigest(),archive_bytes=len(archive),before=before,after=after,source_destroyed_before_restore=True)
 (OUT/'restore-summary.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
if __name__=='__main__':main()
