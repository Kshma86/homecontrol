import test from 'node:test';import assert from 'node:assert/strict';
import {checkedDailyCoverage,dailyEnergy,dailyCoverageHours} from '../src/features/utility/dailyCoverageModel.mjs';
function fixture(){return {ok:true,available:true,report:{schema:'hc.energy.daily.coverage.v1',source_id:'esp-p1-1',source_options:['esp-p1-1'],period:{days:1,timezone:'UTC'},days:[{day:'2026-12-02',state:'partial',coverage_ratio:.5,known_import_kwh:'0',known_export_kwh:null}]}};}
test('known zero remains visible',()=>assert.equal(dailyEnergy('0'),'0 kWh'));
test('missing is not converted into zero',()=>assert.equal(dailyEnergy(null),'Nincs adat'));
test('partial day stays partial',()=>{const r=checkedDailyCoverage(fixture());assert.equal(r.days[0].state,'partial');assert.equal(dailyCoverageHours(r.days[0]),'12 / 24 óra');});
test('duplicate calendar days rejected',()=>{const x=fixture();x.report.period.days=2;x.report.days.push({...x.report.days[0]});assert.throws(()=>checkedDailyCoverage(x));});
test('invalid calendar date rejected',()=>{const x=fixture();x.report.days[0].day='2026-02-30';assert.throws(()=>checkedDailyCoverage(x));});
test('negative energy rejected',()=>{const x=fixture();x.report.days[0].known_import_kwh='-1';assert.throws(()=>checkedDailyCoverage(x));});
test('wrong source identity rejected',()=>{const x=fixture();x.report.source_id='other';assert.throws(()=>checkedDailyCoverage(x));});
test('coverage cannot exceed a full day',()=>{const x=fixture();x.report.days[0].coverage_ratio=1.1;assert.throws(()=>checkedDailyCoverage(x));});
