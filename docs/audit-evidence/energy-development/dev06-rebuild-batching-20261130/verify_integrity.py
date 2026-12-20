"""Verify source/restore, retained seals, original inputs and current Compose."""
import hashlib,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def seal(directory):
    n=0
    for line in (directory/'SHA256SUMS').read_text().splitlines():
        expected,name=line.split(None,1);name=name.lstrip('*');assert sha(directory/name)==expected,(directory.name,name);n+=1
    return n
m=json.loads((HERE/'candidate-manifest.json').read_text());source=Path('/tmp/hc-energy-rebuild-batching-20261130');restored=Path('/tmp/hc-energy-rebuild-batching-restored-20261130')
for base in (source,restored):
    for name,h in m['source_sha256'].items():assert not (base/name).is_symlink() and sha(base/name)==h,(base,name)
original=json.loads((HERE.parent/'dev02-04-20261129/source-selection.json').read_text())['files'];shared=0
for name,item in original.items():
    p=ROOT/name;assert sha(p)==item['sha256'],name
    for base in (source,restored):assert p.stat().st_ino!=(base/name).stat().st_ino,name
previous={p.name:seal(p) for p in sorted(HERE.parent.iterdir()) if p.is_dir() and p!=HERE and (p/'SHA256SUMS').is_file()}
release=ROOT/'docs/audit-evidence/energy-release/p1-provenance-20261130';release_count=seal(release)
rm=json.loads((release/'release-manifest.json').read_text());assert sha(ROOT/'infra/docker-compose.yml')==rm['promoted_compose_sha256']
tests=json.loads((HERE/'regression-v1/summary.json').read_text());assert tests['ok']
profile=json.loads((HERE/'comparison.json').read_text());assert profile['ok'] and profile['all_raw_cursor_hour_hashes_identical']
runtime=json.loads((HERE/'runtime-isolation-check.json').read_text());assert runtime['lab_cleanup_verified']
# Test run preceded a documentation-only extension; every other source is exact.
tested=json.loads((HERE/'regression-v1/tested-source-checksums.json').read_text())
assert [n for n in tested if tested[n]!=m['source_sha256'][n]]==['docs/energy-site-aggregation-v1.md']
assert (source/'infra/backend/energy_site_aggregation.py').read_bytes()==(source/'apps/hc_ingest/energy_site_aggregation.py').read_bytes()
result={'ok':True,'source_files_verified':len(m['source_sha256']),'restored_source_files_verified':len(m['source_sha256']),'changed_files':len(m['changed_from_parent']),'original_workspace_sources_unchanged':len(original),'shared_original_source_inodes':shared,'previous_development_seals_verified':previous,'p1_release_sealed_files_unchanged':release_count,'production_compose_matches_current_deployed_release':True,'backend_tests':tests['profiles']['backend-unit']['tests'],'ingest_tests':tests['profiles']['ingest-unit']['tests'],'unit_profiles_overlap':True,'postgres_tests':sum(v['tests'] for k,v in tests['profiles'].items() if k.endswith('_postgres')),'weekly_before_seconds':profile['before_seconds'],'weekly_after_seconds':profile['after_seconds'],'double_workload_rows':profile['larger_rows'],'double_workload_seconds':profile['larger_seconds'],'all_raw_cursor_hour_hashes_identical':True,'lab_cleanup_verified':True,'current_p1_runtime_unchanged':True,'production_changed':False,'growatt_runtime_recheck_performed':False,'new_application_image_built':False,'million_row_application_rebuild_performed':False,'full_site_release_ready':False}
(HERE/'final-integrity.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
