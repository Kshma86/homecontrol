"""Read only: selected P1 identity/health and cleanup of this lab label."""
import json,subprocess
from pathlib import Path
HERE=Path(__file__).resolve().parent
EXPECTED={
 'homecontrol-backend':('610457061dcc7a3d1746f6741e147d681fa8000678b249265b85ba4402adbd30','sha256:0aa2819277b5ddffd98144c8ace4d66194aec9ea3df49b246bf4f92045db8c86'),
 'homecontrol-ingest':('2aaddb250fcd55295da50764811255e89880ca0fdcd44c1fd5a3769fbe65316e','sha256:017310dbdf5792f1c14df26ef078605e6104510418fdae810ebd4001700c3d89'),
 'homecontrol-frontend':('a8af9a4df210a26167fb2078251826ac25ee6bf0c25cfa181ee475019677e431','sha256:c110b2b1ff6d45c82feb01695ebe33fec47ee273bafce5d9eef824df2b3ef5ea')}
def run(args):return subprocess.check_output(args,text=True,timeout=20)
result={'production_changed':False,'runtime':{},'growatt_runtime_recheck_performed':False}
for name,(cid,image) in EXPECTED.items():
 row=json.loads(run(['docker','inspect','--format','{"id":{{json .Id}},"image":{{json .Image}},"health":{{json .State.Health.Status}},"restarts":{{json .RestartCount}}}',name]))
 value=dict(same_container_id=row['id']==cid,same_image=row['image']==image,healthy=row['health']=='healthy',restart_count=row['restarts'])
 assert all(value[k] for k in ('same_container_id','same_image','healthy')) and row['restarts']==0,(name,value)
 result['runtime'][name]=value
labels=('energy-annual-replay-20261130','energy-release-staging-20261130','energy-release-frontend-20261130','energy-site-ui-20261130','energy-release-lab-full-20261130','energy-release-lab-history-20261130','energy-release-lab-off-20261130')
for label in labels:assert not run(['docker','ps','-aq','--filter','label=hc.audit='+label]).strip(),label
ids=set()
for profile in ('release-full-v1','release-history-v1','release-off-rollback-v1','release-off-rollback-v2'):
 summary=json.loads((HERE/profile/'summary.json').read_text())
 for key in ('containers','candidate_containers_before_rollback'):
  ids.update(v['id'] for v in summary.get(key,{}).values())
 ids.add(summary['database']['container_id'])
annual=json.loads((HERE/'results/summary.json').read_text())
ids.update(annual[k]['container_id'] for k in ('source_isolation','restore_isolation'))
for cid in ids:assert not run(['docker','ps','-aq','--filter','id='+cid]).strip(),cid
result['removed_lab_container_ids_verified']=len(ids)
result['empty_lab_labels_verified']=list(labels)
result['lab_cleanup_verified']=True
(HERE/'runtime-isolation-check.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result))
