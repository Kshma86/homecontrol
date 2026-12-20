"""Synthetic in-memory yearly service reference, not a PostgreSQL load test."""
import json
from datetime import datetime,timedelta,timezone
from decimal import Decimal
from pathlib import Path
import sys
import time
root=Path(sys.argv[1]);output=Path(sys.argv[2]);sys.path[:0]=[str(root/'infra/backend'),str(root/'infra/backend/tests')]
from test_energy_site_aggregation import read_rows
from test_energy_site import configuration
from energy_counter import empty_counter_state
from energy_site_contract import SiteConfiguration
config=configuration();doc=config.document;doc['effective_from']='2025-12-31T23:00:00Z';config=SiteConfiguration.parse(doc)
start=datetime(2025,12,31,23,tzinfo=timezone.utc);hours=365*24-1;rows=[]
for role,value in [('production',2),('grid_import',1),('grid_export',.5)]:
 for hour in range(hours):
  left=start+timedelta(hours=hour)
  rows.append(dict(role=role,cursor_state=empty_counter_state(),dirty=False,unprocessed=False,
   bucket_start=left,energy_kwh=Decimal(str(value)),coverage_seconds=Decimal(3600),first_at=left,last_at=left+timedelta(hours=1),run_token=role,mixed_context=False))
before=time.monotonic();result=read_rows(rows,config,window='year',now=datetime(2026,12,31,22,59,tzinfo=timezone.utc));elapsed=time.monotonic()-before
assert result['house']['balance']['house_kwh']==hours*2.5
assert result['house']['coverage_seconds']==hours*3600
report=dict(schema='hc.energy.capacity-reference.v1',kind='synthetic in-memory service reference; not PostgreSQL/runtime SLA',
 derived_rows=len(rows),raw_source_rows_loaded=0,completed_hours=hours,coverage_seconds=result['house']['coverage_seconds'],
 house_kwh=result['house']['balance']['house_kwh'],observed_service_seconds=elapsed,partial=result['house']['partial'],ok=True)
output.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
