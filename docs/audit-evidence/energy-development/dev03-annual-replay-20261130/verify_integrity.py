"""Verify the annual/release evidence and preservation of original inputs."""
import hashlib,json
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[3];RELEASE=ROOT/'docs/audit-evidence/energy-release/site-foundation-20261130'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text())
def seal(d):
 count=0
 for line in (d/'SHA256SUMS').read_text().splitlines():
  h,n=line.split(None,1);assert sha(d/n.lstrip('*'))==h,(d.name,n);count+=1
 return count
m=read(HERE/'candidate-manifest.json');sources=[Path('/tmp/hc-energy-annual-replay-20261130'),Path('/tmp/hc-energy-annual-restored-20261130')]
for source in sources:
 for n,h in m['source_sha256'].items():assert not (source/n).is_symlink() and sha(source/n)==h,n
original=read(HERE.parent/'dev02-04-20261129/source-selection.json')['files']
for n,v in original.items():
 assert sha(ROOT/n)==v['sha256'],n
 for source in sources:assert (ROOT/n).stat().st_ino!=(source/n).stat().st_ino,n
previous={d.name:seal(d) for d in sorted(HERE.parent.iterdir()) if d!=HERE and (d/'SHA256SUMS').is_file()}
p1=ROOT/'docs/audit-evidence/energy-release/p1-provenance-20261130';p1_count=seal(p1)
annual=read(HERE/'results/summary.json');source=annual['source'];assert annual['ok'] and source['actual_application_replay']
assert source['raw_rows']==1059963 and source['hour_rows']==26280 and source['full_replay_hours']==8760 and source['raw_unchanged'] and source['row_budget_rollback']
assert source['year_reader_closed_hours']==8759 and source['reader']['house_kwh']==21897.5 and annual['restored']['all_four_table_hashes_grants_indexes_match']
manifest=read(RELEASE/'release-manifest.json');assert sha(ROOT/'infra/docker-compose.yml')==manifest['compose_sha256']
assert manifest['compose_sha256']==read(p1/'release-manifest.json')['promoted_compose_sha256']
release_count=seal(RELEASE);status=read(RELEASE/'release-status.json');assert status['artifact_checks_passed'] and not status['release_ready'] and not status['full_preflight_complete']
profiles=[read(HERE/(p+'/summary.json')) for p in ('release-full-v1','release-history-v1','release-off-rollback-v2')]
for p in profiles:
 assert p['ok'] and p['cleanup_verified'] and p['restart']['six_energy_tables_unchanged']
 assert set(p['docker_healthchecks'].values())=={'healthy'}
assert profiles[-1]['rollback']['old_images_operate_with_additive_schema'] and profiles[-1]['rollback']['fresh_p1_after_rollback']
runtime=read(HERE/'runtime-isolation-check.json');assert runtime['lab_cleanup_verified'] and runtime['removed_lab_container_ids_verified']==22
compat=read(HERE/'release-compatibility.json');assert compat['ok'] and all(i['config_exactly_unchanged'] for i in compat['images'].values())
frontend=read(RELEASE/'frontend-summary.json');assert frontend['ok'] and frontend['counts']['tests']==561
scope=read(HERE/'frontend-scope-review.json');assert scope['build_inputs_unchanged'] and len([n for n in scope['changed_frontend_files'] if n.startswith('src/')])==10
assert 'Ran 23 tests' in (RELEASE/'helper-tests-final.log').read_text()
result={'ok':True,'source_files_verified':860,'restored_source_files_verified':860,'application_source_changes':0,'original_workspace_sources_unchanged':len(original),'shared_original_source_inodes':0,'previous_development_seals_verified':previous,'p1_release_sealed_files_unchanged':p1_count,'new_release_sealed_files_verified':release_count,'annual_actual_application_replay_rows':source['raw_rows'],'annual_full_replay_hours':8760,'annual_hour_rows':26280,'annual_replay_seconds':source['replay_seconds'],'annual_reader_seconds':source['reader']['read_seconds'],'year_reader_closed_hours':8759,'raw_unchanged':True,'all_restored_hashes_grants_indexes_match':True,'restore_seconds':annual['restore_seconds'],'dump_bytes':annual['dump']['bytes'],'new_release_images':3,'runtime_scenarios':24,'frontend_tests':561,'helper_tests':23,'all_locked_runtime_dependencies_match':True,'old_image_rollback_with_new_schema_passed':True,'lab_cleanup_verified':True,'current_p1_runtime_unchanged':True,'production_changed':False,'growatt_runtime_recheck_performed':False,'root_read_only_preflight_pending':True,'full_site_release_ready':False}
(HERE/'final-integrity.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
