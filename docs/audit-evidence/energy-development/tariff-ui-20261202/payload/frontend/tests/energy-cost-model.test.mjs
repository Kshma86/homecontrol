import test from 'node:test';import assert from 'node:assert/strict';import fs from 'node:fs';
import {emptyTariff,valuesFromTariff,documentFromValues,decimal,instantMicros,snapshotRecord,contractResponse,capability,previewRequest,checkedPreview,dayKeys,money,previewExpired,requestUuid} from '../src/features/utility/energyCostModel.mjs';
const fixture=JSON.parse(fs.readFileSync(new URL('./fixtures/cost_preview_v1.json',import.meta.url)));
const fresh=()=>structuredClone(fixture);
test('blank configuration has no invented prices or billing defaults',()=>{
 const v=emptyTariff();assert.equal(v.currency,'');assert.equal(v.fixedCharge,'');assert.equal(v.feesComplete,false);assert.deepEqual(v.rates,[]);
 assert.throws(()=>documentFromValues(v,'contract',1));
});
test('serialize exact amounts, known zero and explicit unknown',()=>{
 const {record}=fresh();const v=valuesFromTariff(record.document);v.fixedCharge='';v.rates[0].exportPrice='';
 const d=documentFromValues(v,record.contract_id,2);assert.equal(d.fixed_charge,null);assert.equal(d.rates[0].export_per_kwh,null);assert.equal(d.revision,2);
 v.fixedCharge='0';assert.equal(documentFromValues(v,record.contract_id,2).fixed_charge,'0');
});
test('decimal prices remain strings without binary floating point',()=>{
 assert.equal(decimal('999999999999.123456789'),'999999999999.123456789');assert.equal(decimal('-0.050000000',{signed:true}),'-0.05');
 for(const v of [1.2,true,'01','1e2','NaN','0.0000000001','-1'])assert.throws(()=>decimal(v));
 assert.throws(()=>decimal('1000000.000000001',{signed:true,limit:'1000000'}));
});
test('offset, microseconds and actual calendar are checked',()=>{
 assert.equal(instantMicros('2026-12-02T11:00:00.123456+01:00'),instantMicros('2026-12-02T10:00:00.123456Z'));
 assert.equal(instantMicros('2026-12-02T10:00:00.000002Z')-instantMicros('2026-12-02T10:00:00.000001Z'),1n);
 for(const v of ['2026-02-29T00:00:00Z','2026-12-02T00:00:00','2026-12-02T24:00:00Z','0000-01-01T00:00:00Z'])assert.throws(()=>instantMicros(v));
});
test('overlapping tariff intervals cannot be saved',()=>{
 const {record}=fresh();const v=valuesFromTariff(record.document);v.rates.push({...v.rates[0],id:'other'});
 assert.throws(()=>documentFromValues(v,record.contract_id,2));
});
test('net and gross snapshots remain distinct',()=>{
 const {record}=fresh();const v=valuesFromTariff(record.document);v.mode='net_period';
 assert.equal(documentFromValues(v,record.contract_id,2).settlement_mode,'net_period');assert.equal(record.document.settlement_mode,'gross_interval');
});
test('snapshot belongs to selected contract and carries no execution authority',()=>{
 const {record}=fresh();assert.equal(snapshotRecord(record,record.contract_id),record);
 assert.throws(()=>snapshotRecord(record,'other'));record.can_issue_energy_commands=true;assert.throws(()=>snapshotRecord(record,record.contract_id));
});
test('history page cannot masquerade as current editor head',()=>{
 const {record}=fresh(),data={ok:true,schema:'hc.energy.cost.contract.v1',contract_id:record.contract_id,latest:record,history:{snapshots:[record],next_before_revision:null}};
 assert.equal(contractResponse(data,record.contract_id).latest.revision,1);
 assert.throws(()=>contractResponse(data,record.contract_id,{historyPage:true}));data.latest=null;
 assert.equal(contractResponse(data,record.contract_id,{historyPage:true}).latest,null);
});
test('capability is explicitly known and device control remains false',()=>{
 assert.equal(capability({available:true}),false);
 const cap={ok:true,schema:'hc.energy.cost.capability.v1',available:true,input_modes:['raw_p1','daily_artifacts'],can_issue_energy_commands:false,collection_enabled:false};
 assert.equal(capability(cap),true);cap.can_issue_energy_commands=true;assert.equal(capability(cap),false);
});
test('short preview request is pinned and cannot contain client kWh',()=>{
 const {record,request}=fresh();assert.deepEqual(previewRequest(record,'esp-p1-1','raw_p1'),request);
 assert.throws(()=>previewRequest(record,'','raw_p1'));assert.throws(()=>previewRequest(record,'esp-p1-1',''));
 record.document.end='2026-12-12T10:00:00Z';assert.throws(()=>previewRequest(record,'esp-p1-1','raw_p1'));
});
test('long gross preview is explicitly unsupported',()=>{
 const {record}=fresh();assert.throws(()=>previewRequest(record,'esp-p1-1','daily_artifacts'));
});
test('daily references are exact hashes or explicit missing',()=>{
 const {record}=fresh();record.document.settlement_mode='net_period';
 const req=previewRequest(record,'esp-p1-1','daily_artifacts',{'2026-12-02T00:00:00Z':'b'.repeat(64)});
 assert.equal(req.daily_references['2026-12-02T00:00:00Z'],'b'.repeat(64));
 assert.throws(()=>previewRequest(record,'esp-p1-1','daily_artifacts',{'2026-12-02T00:00:00Z':'money:100'}));
});
test('UTC day count covers local-offset period and leap year',()=>{
 assert.equal(dayKeys('2026-12-02T00:00:00+01:00','2026-12-03T00:00:00+01:00').length,2);
 assert.equal(dayKeys('2024-01-01T00:00:00Z','2025-01-01T00:00:00Z').length,366);
 assert.throws(()=>dayKeys('2024-01-01T00:00:00Z','2026-01-01T00:00:00Z'));
});
test('accept genuine server-calculated synthetic preview',()=>{
 const {record,request,response}=fresh();assert.equal(checkedPreview(response,request,record.contract_id,record).estimate.model_total,'75.00');
});
test('mismatched hash, period, currency or revision cannot render as own result',()=>{
 for(const edit of [p=>p.snapshot_ref.revision++,p=>p.estimate.currency='EUR',p=>p.estimate.minor_units=0,p=>p.estimate.period.end='2026-12-03T00:00:00Z',p=>p.input_ref.source_revision='d'.repeat(64)]){
  const {record,request,response}=fresh();edit(response.preview);assert.throws(()=>checkedPreview(response,request,record.contract_id,record));
 }
});
test('invoice, persisted or device-authority claims are rejected',()=>{
 for(const edit of [p=>p.estimate.supplier_invoice=true,p=>p.persisted=true,p=>p.can_issue_energy_commands=true,p=>p.evidence.physical_time_verified=true]){
  const {record,request,response}=fresh();edit(response.preview);assert.throws(()=>checkedPreview(response,request,record.contract_id,record));
 }
});
test('partial data cannot carry a complete model total',()=>{
 const {record,request,response}=fresh();response.preview.estimate.complete_within_declared_model=false;response.preview.estimate.missing=['energy_values_missing'];
 assert.throws(()=>checkedPreview(response,request,record.contract_id,record));response.preview.estimate.model_total=null;
 assert.equal(checkedPreview(response,request,record.contract_id,record).estimate.model_total,null);
});
test('money rendering preserves large exact server amounts',()=>{
 assert.equal(money('123456789012345678.90','HUF'),'123 456 789 012 345 678,90 HUF');assert.equal(money(null,'HUF'),'Nincs adat');assert.equal(money('0.00','HUF'),'0,00 HUF');
});
test('raw result expiration uses monotonic observation age',()=>{
 assert.equal(previewExpired(100,60099,'raw_p1'),false);assert.equal(previewExpired(100,60100,'raw_p1'),true);
 assert.equal(previewExpired(100,99,'raw_p1'),true);assert.equal(previewExpired(100,100000000,'daily_artifacts'),false);
});
test('secure UUID fallback supports browsers without randomUUID',()=>{
 assert.equal(requestUuid({getRandomValues:b=>{b.fill(0);return b;}}),'00000000-0000-4000-8000-000000000000');
 assert.throws(()=>requestUuid({}));assert.equal(requestUuid({randomUUID:()=> 'trusted-uuid'}),'trusted-uuid');
});
