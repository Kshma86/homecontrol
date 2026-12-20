import test from 'node:test';
import assert from 'node:assert/strict';
import {energySiteModel,ratioText} from '../src/features/energy/energySiteModel.mjs';

import {siteFixture} from './fixtures/energySiteFixture.mjs';

test('site model recomputes verified household energy and ratios, never trusts returned totals',()=>{
  const data=siteFixture();data.house.balance={house_kwh:9999};
  const model=energySiteModel(data);
  assert.equal(model.house.house_kwh,2.5);assert.equal(model.house.self_consumption_ratio,.75);
  assert.equal(model.house.self_sufficiency_ratio,.6);assert.equal(model.grid.grid_balance_kwh,-.5);
  assert.equal(model.housePeriod.partial,false);
});
test('partial interval is derived from actual bounds even if server full-period flag is wrong',()=>{
  const data=siteFixture();data.requested.end='2026-11-30T02:00:00Z';data.house.partial=false;
  assert.equal(energySiteModel(data).housePeriod.partial,true);
});
test('house and grid have distinct explicit periods',()=>{
  const data=siteFixture();data.requested.end='2026-11-30T02:00:00Z';
  data.grid.end+=3600;data.grid.input.end+=3600;data.grid.coverage_seconds+=3600;
  for(const row of Object.values(data.grid.input.channels)){row.end+=3600;row.covered_seconds+=3600;}
  const model=energySiteModel(data);
  assert.equal(model.housePeriod.partial,true);assert.equal(model.gridPeriod.partial,false);
});
test('mismatched site revision boundary topology and out-of-window bounds fail closed',()=>{
  for(const alter of [d=>d.configuration.revision='c2',d=>d.configuration.boundary_id='other',
    d=>d.configuration.topology='storage',d=>d.requested.start='2026-11-30T00:01:00Z',
    d=>d.requested.end='2026-11-30T00:59:00Z',d=>d.house.coverage_seconds=3599,
    d=>d.house.start+=1,d=>d.schema='old']){
    const data=siteFixture();alter(data);const model=energySiteModel(data);
    assert.equal(model.house.house_kwh,null);assert.equal(model.housePeriod,null);
  }
});
test('invalid missing unknown and disabled envelopes have no fabricated values',()=>{
  for(const data of [null,{}, {schema:'hc.energy.site.balance.v1',configuration:null,state:'disabled'}]) {
    const model=energySiteModel(data);assert.equal(model.house.house_kwh,null);assert.equal(model.grid.grid_balance_kwh,null);
  }
});
test('measured zero keeps energy zero while denominators remain unavailable',()=>{
  const data=siteFixture();for(const row of Object.values(data.house.input.channels))row.value=0;
  const model=energySiteModel(data);assert.equal(model.house.house_kwh,0);
  assert.equal(model.house.self_consumption_ratio,null);assert.equal(model.house.self_sufficiency_ratio,null);
});
test('storage blocks house and ratios while preserving independently valid grid balance',()=>{
  const data=siteFixture();data.configuration.topology='storage';data.house.input.topology='storage';data.grid.input.topology='storage';
  const model=energySiteModel(data);assert.equal(model.house.house_kwh,null);assert.equal(model.house.house_reason,'storage_unsupported');
  assert.equal(model.grid.grid_balance_kwh,-.5);
});
test('ratio formatting rejects invalid and out-of-bounds values without clamping',()=>{
  assert.equal(ratioText(0),'0%');assert.equal(ratioText(.755),'75,5%');assert.equal(ratioText(1),'100%');
  for(const value of [null,undefined,'0.75',true,-.1,1.1,NaN,Infinity])assert.equal(ratioText(value),'Nincs adat');
});
