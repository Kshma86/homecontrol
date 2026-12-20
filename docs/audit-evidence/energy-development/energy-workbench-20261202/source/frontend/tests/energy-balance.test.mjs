import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {energyBalance, historyEnergyBalance} from '../src/features/energy/energyBalance.mjs';
const references = JSON.parse(readFileSync(new URL('./fixtures/energy_balance_v1.json',import.meta.url),'utf8'));
for (const scenario of references.cases) test(`shared balance: ${scenario.id}`,()=>{
  const before = JSON.stringify(scenario.input);
  const actual = energyBalance(scenario.input);
  for (const [key,expected] of Object.entries(scenario.expected)) {
    if (typeof expected === 'number') {
      assert.equal(typeof actual[key],'number',key);
      assert.ok(Math.abs(actual[key]-expected)<1e-10, key);
    }
    else assert.equal(actual[key],expected,key);
  }
  assert.equal(JSON.stringify(scenario.input),before);
});

test('a valid contract cannot belong to another displayed interval',()=>{
  const input = references.cases[0].input;
  const data = {start:new Date(input.start*1000).toISOString(),observed_until:new Date(input.end*1000).toISOString(),
    end:new Date(input.end*1000).toISOString(),balance_input:input};
  assert.equal(historyEnergyBalance(data).house_kwh,2.5);
  assert.equal(historyEnergyBalance({...data,start:'2026-11-30T00:00:00Z'}).house_kwh,null);
  assert.equal(historyEnergyBalance({...data,end:data.start}).house_kwh,null);
});
