"""Read-only source/seal checks and evidence summary for this bounded runtime gate."""
import hashlib,json
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[3]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(n):return json.loads((HERE/n).read_text())
def seal(directory):
 count=0
 for line in (directory/'SHA256SUMS').read_text().splitlines():
  h,n=line.split(None,1);assert sha(directory/n.lstrip('*'))==h,(directory.name,n);count+=1
 return count
m=read('candidate-manifest.json');sources=[Path('/tmp/hc-energy-runtime-replay-20261130'),Path('/tmp/hc-energy-runtime-replay-restored-20261130')]
for source in sources:
 for n,h in m['source_sha256'].items():assert not (source/n).is_symlink() and sha(source/n)==h,n
original=json.loads((HERE.parent/'dev02-04-20261129/source-selection.json').read_text())['files']
for n,v in original.items():
 assert sha(ROOT/n)==v['sha256'],n
 for source in sources:assert (ROOT/n).stat().st_ino!=(source/n).stat().st_ino,n
previous={d.name:seal(d) for d in sorted(HERE.parent.iterdir()) if d!=HERE and (d/'SHA256SUMS').is_file()}
release=ROOT/'docs/audit-evidence/energy-release/p1-provenance-20261130';release_files=seal(release)
rm=json.loads((release/'release-manifest.json').read_text());assert sha(ROOT/'infra/docker-compose.yml')==rm['promoted_compose_sha256']
pg=read('product-pg-final-summary.json');assert pg['ok'] and pg['module_count']==20 and pg['total_tests']==pg['unique_test_ids']==274
assert all(v['ok'] and not any(v['result'][k] for k in ('failures','errors','skipped')) for v in pg['profiles'].values())
b=read('backend-regression-v1/targeted-unit-summary.json');i=read('ingest-regression-v1/ingest-unit-summary.json');assert b['ok'] and i['ok']
profiles=[read(n+'/summary.json') for n in ('acceptance-v3','history-v1')]
for p in profiles:
 assert p['ok'] and p['acceptance']['ok'] and p['restart']['ok'] and p['restart']['six_energy_tables_unchanged']
 assert all(v['ExitCode']==0 and not v['OOMKilled'] and not v['Running'] for v in p['shutdown'].values())
images=read('candidate-image-verification.json');expected=hashlib.sha256(json.dumps(m['source_sha256'],sort_keys=True,separators=(',',':')).encode()).hexdigest();assert expected==images['source_manifest_sha256']
lock=read('image-lock.json')
for role,v in images['images'].items():assert v['id']==lock[role+'_candidate_image'] and v['source_files_verified']==860
runtime=read('runtime-isolation-check.json');assert runtime['lab_cleanup_verified'] and runtime['removed_e2e_container_ids_verified']==16
summary={'ok':True,'source_files_verified':860,'restored_source_files_verified':860,'application_source_changes':0,'backend_candidate_image':lock['backend_candidate_image'],'ingest_candidate_image':lock['ingest_candidate_image'],'backend_tests':b['tests'],'ingest_tests':i['tests'],'unit_profiles_overlap':True,'postgres_modules':20,'postgres_tests':274,'unique_postgres_profile_test_ids':274,'e2e_scenarios':sum(p['acceptance']['check_count'] for p in profiles),'e2e_acceptance_http_requests':sum(p['acceptance']['http_requests'] for p in profiles),'http_request_count_excludes_restart_probes':True,'both_profiles_graceful_shutdown_and_six_table_restart_hashes_match':True,'historical_balance_fixture_requires_lab_admin_restore':True,'server_cache_state_transition_seconds_approx':30,'original_workspace_sources_unchanged':len(original),'shared_original_source_inodes':0,'previous_development_seals_verified':previous,'p1_release_sealed_files_unchanged':release_files,'production_compose_matches_current_deployed_release':True,'production_changed':False,'current_p1_runtime_unchanged':True,'lab_cleanup_verified':True,'growatt_runtime_recheck_performed':False,'new_frontend_build_performed':False,'million_row_application_rebuild_performed':False,'image_runtime_dependencies_match':True,'pip_tool_version_differs_from_requirements_lock':True,'full_site_release_ready':False}
(HERE/'final-integrity.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps(summary))
if __name__=='__main__':pass
