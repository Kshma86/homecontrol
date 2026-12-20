"""Recompute the pinned report from the saved hourly dataset. No SQL/network."""
import json
from pathlib import Path
from backtest import evaluate

HERE = Path(__file__).resolve().parent
result = evaluate(**json.loads((HERE/'dataset.json').read_text()))
saved = json.loads((HERE/'live-report.json').read_text())['report']
saved.pop('collection')
if result != saved:
    raise ValueError('replayed_report_mismatch')
print(json.dumps(dict(ok=True, dataset_sha256=result['dataset_sha256'],
                     report_reproduced=True, database_access=False, production_changed=False)))
