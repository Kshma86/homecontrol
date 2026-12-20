"""Offline replay; current snapshot has no future observed outcomes."""
import json
from pathlib import Path
from comparison import compare,score_record,METHODS
root=Path('/kit')
dataset=json.loads(Path('/baseline/dataset.json').read_text())
report=compare(dataset)
assert report==json.loads((root/'comparison-result.json').read_text())
record=json.loads((root/'first-prospective-record.json').read_text())
evidence=json.loads((root/'capture-evidence.json').read_text())
assert evidence['persistence']['record_sha256']==record['record_sha256']
score=score_record(record,evidence['sample']['dataset']['history'],observed_at=evidence['persistence']['persisted_at'])
assert all(c['pending_hours']==len(record['eligible_hour_starts']) and c['statistics']['matched_hours']==0
           and c['statistics']['mae_kwh'] is None for channels in score['results'].values() for c in channels.values())
print(json.dumps(dict(ok=True,comparison_reproduced=True,record_hash_verified=True,
    initial_future_outcomes_remain_pending=True,pending_hours=len(record['eligible_hour_starts']),
    retrospective_dataset_sha256=report['dataset_sha256'],record_sha256=record['record_sha256'],
    database_access=False,production_changed=False)))
