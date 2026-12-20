import test from 'node:test';
import assert from 'node:assert/strict';
import {energyMonitorModel} from '../src/features/energy/energyMonitorModel.mjs';
const now=Date.now(),end=now/1000-60;
export const monitorFixture=()=>({schema:'hc.energy.monitor.balance.v1',generated_at:new Date(now).toISOString(),requested_start:new Date(now-3600000).toISOString(),window:'day',estimated:true,partial:true,physical_balance_verified:false,time_basis:'common_receipt_observation_intervals',state:'available',available:true,configuration:{revision:'c1',boundary_id:'house-ac',topology:'grid_pv_no_storage'},period:{start:end-20,end,covered_seconds:20,partial:true},channels_kwh:{production:4,grid_import:1,grid_export:2},house_kwh:3,grid_balance_kwh:1});
test('observation model computes formula and ratios on its own common interval',()=>{
 const m=energyMonitorModel(monitorFixture(),now);assert.equal(m.house,3);assert.equal(m.own,2);assert.equal(m.consumptionRatio,.5);assert.equal(m.sufficiencyRatio,2/3);
});
test('unknown physical proof cannot be promoted by payload or UI',()=>{
 for(const change of [d=>d.estimated=false,d=>d.physical_balance_verified=true,d=>d.schema='hc.energy.balance.v1',d=>d.time_basis='physical',d=>d.partial=false,d=>d.configuration.topology='storage',d=>d.available=false]){
  const d=monitorFixture();change(d);assert.equal(energyMonitorModel(d,now),null);
 }
});
test('bad periods, mismatched totals, stale response and nonfinite numbers show no estimate',()=>{
 for(const change of [d=>d.period.start=d.period.end,d=>d.period.covered_seconds=50,d=>d.period.end=now/1000+5,d=>d.period.start=0,d=>d.house_kwh=999,d=>d.channels_kwh.grid_import=null,d=>d.house_kwh=NaN,d=>d.grid_balance_kwh=Infinity,d=>d.generated_at=new Date(now-180001).toISOString()]){
  const d=monitorFixture();change(d);assert.equal(energyMonitorModel(d,now),null);
 }
});
test('known zero is retained with unknown zero-denominator ratios',()=>{
 const d=monitorFixture();d.channels_kwh={production:0,grid_import:0,grid_export:0};d.house_kwh=0;d.grid_balance_kwh=0;
 const m=energyMonitorModel(d,now);assert.equal(m.house,0);assert.equal(m.own,0);assert.equal(m.consumptionRatio,null);assert.equal(m.sufficiencyRatio,null);
});
test('inconsistent own consumption is not clamped into a ratio',()=>{
 const d=monitorFixture();d.channels_kwh={production:1,grid_import:10,grid_export:2};d.house_kwh=9;d.grid_balance_kwh=-8;
 const m=energyMonitorModel(d,now);assert.equal(m.house,9);assert.equal(m.own,null);assert.equal(m.consumptionRatio,null);
});
