import {test} from 'node:test';import assert from 'node:assert/strict';
import {planComparison,highPowerImport} from '../src/features/utility/planComparisonModel.mjs';
const row=(hour,extra)=>({start:`2026-12-03T${hour}:00:00Z`,end:`2026-12-03T${hour}:30:00Z`,additional_import_kwh:extra,lost_export_kwh:1-extra,load_kwh:1,high_power_additional_import_kwh:extra+.1});
function plan(){const baseline=row('12',1),recommended=row('18',0);return {schema:'hc.energy.optimizer.v1',status:'ready',objective:'estimated_additional_grid_import',baseline,recommended,candidates:[baseline,recommended]};}
test('shows known zero import without replacing it with missing',()=>assert.equal(planComparison(plan()).recommended.additional_import_kwh,0));
test('same start is explicit when no better start exists',()=>{const p=plan();p.recommended=p.baseline;assert.equal(planComparison(p).sameStart,true)});
test('does not present unequal service energy as a comparison',()=>{const p=plan();p.recommended.load_kwh=2;assert.equal(planComparison(p),null)});
test('does not present unequal run durations',()=>{const p=plan();p.recommended.end='2026-12-03T19:00:00Z';assert.equal(planComparison(p),null)});
test('missing old archive detail and invalid energy have a safe fallback',()=>{assert.equal(planComparison({}),null);const p=plan();p.baseline.additional_import_kwh=NaN;assert.equal(planComparison(p),null)});
test('a chosen start must exist in the evaluated candidates',()=>{const p=plan();p.candidates=[p.baseline];assert.equal(planComparison(p),null)});
test('candidate list is bounded and costs do not appear without a configured objective',()=>{const p=plan();assert.doesNotMatch(planComparison(p).objective,/díj/);p.candidates=Array(98).fill(p.baseline);assert.equal(planComparison(p),null)});
test('power sensitivity missing or inconsistent is not a zero or guarantee',()=>{assert.equal(highPowerImport(row('12',1)),1.1);assert.equal(highPowerImport({additional_import_kwh:1}),null);assert.equal(highPowerImport({additional_import_kwh:1,high_power_additional_import_kwh:.5}),null)});
