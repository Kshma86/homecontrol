import copy,json,sys
from pathlib import Path
from datetime import timedelta
r=Path(sys.argv[1]);output=Path(sys.argv[2]);sys.path[:0]=[str(r/'infra/backend'),str(r/'infra/backend/tests')]
from test_energy_site import point,BASE,FIXTURE
from energy_site_contract import SiteConfiguration
from energy_site_service import EnergySiteService
from energy_balance import energy_balance
cases=[]
for name in ['complete_physical_reference','unknown_pv','storage','new_revision_old_samples','measured_zero','gap_latest_run','disabled']:
 doc=copy.deepcopy(FIXTURE)
 if name=='storage':doc['topology']='storage'
 if name=='new_revision_old_samples':doc['revision']='r2'
 config=SiteConfiguration.parse(doc);rows=[]
 for role,value in [('production',2),('grid_import',1),('grid_export',.5)]:
  stamps=[0,60,180,240] if name=='gap_latest_run' else [0,60]
  for i,stamp in enumerate(stamps):
   changes={}
   if name=='unknown_pv' and role=='production':changes=dict(origin='unknown',measured_at=None)
   if name=='storage':changes['topology']='storage'
   sample=point(role,stamp,0 if name=='measured_zero' else i*value,**changes)
   rows.append(dict(sample=sample))
 rows.sort(key=lambda r:r['sample']['received_at'])
 def fetch(sql,params):return [dict(configuration=doc,configuration_sha256=config.digest)] if 'from hc.energy_site_revision' in sql else rows
 payload=EnergySiteService(fetch,now=lambda:BASE+timedelta(seconds=300),enabled=name!='disabled').build()
 cases.append(dict(id=name,payload=payload,expected_house=payload['house']['balance'] if payload['house'] else energy_balance(None),expected_grid=payload['grid']['balance'] if payload['grid'] else energy_balance(None)))
output.write_text(json.dumps(dict(schema='hc.energy.site.pipeline.references.v1',synthetic_physical_pv_reference=True,cases=cases),indent=2)+'\n')
print('site pipeline reference cases:',len(cases))
