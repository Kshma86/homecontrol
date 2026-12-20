import test from 'node:test';
import assert from 'node:assert/strict';
import {checkedForecast,quantity,requiredInput,sessionLabel,keyFor,timeLabel} from '../src/features/utility/energyWorkbenchModel.mjs';
function fixture(){return {ok:true,forecast:{schema:'hc.energy.forecast.v1',slots:Array.from({length:24},(_,i)=>({start:new Date(Date.UTC(2026,11,5,i)).toISOString(),end:new Date(Date.UTC(2026,11,5,i+1)).toISOString(),production:null,household:null,grid_import:{kwh:0},grid_export:{kwh:1}}))}};}
test('valid nullable forecast',()=>assert.equal(checkedForecast(fixture()).slots.length,24));
test('missing hours rejected',()=>{const v=fixture();v.forecast.slots.pop();assert.throws(()=>checkedForecast(v));});
test('wrong schema rejected',()=>{const v=fixture();v.forecast.schema='other';assert.throws(()=>checkedForecast(v));});
test('numeric strings rejected',()=>{const v=fixture();v.forecast.slots[0].grid_import.kwh='1';assert.throws(()=>checkedForecast(v));});
test('negative energy rejected',()=>{const v=fixture();v.forecast.slots[0].grid_import.kwh=-1;assert.throws(()=>checkedForecast(v));});
test('nonfinite energy rejected',()=>{const v=fixture();v.forecast.slots[0].grid_import.kwh=Infinity;assert.throws(()=>checkedForecast(v));});
test('bad date rejected',()=>{const v=fixture();v.forecast.slots[0].start='bad';assert.throws(()=>checkedForecast(v));});
test('missing values do not become zero',()=>{assert.equal(quantity(null),'Nincs adat');assert.equal(quantity(undefined),'Nincs adat');assert.notEqual(quantity(0),'Nincs adat');});
test('manual takeover shown explicitly',()=>assert.match(sessionLabel('manual_takeover'),/Kézi/));
test('unknown command outcome calls for checking',()=>assert.match(sessionLabel('unknown'),/ellenőrizd/));
test('missing domain conditions explained',()=>assert.match(requiredInput('domain_reservation'),/Másik automatika/));
test('timing and control input explained',()=>{assert.match(requiredInput('timing.deadline'),/időbeli/);assert.match(requiredInput('control.can_stop'),/vezérlési/);});
test('request key changes with expected revision',()=>assert.notEqual(keyFor({revision:1}),keyFor({revision:2})));
test('Budapest time formatted',()=>assert.match(timeLabel('2026-12-05T12:00:00Z'),/13:00/));

import {forecastCoverage} from '../src/features/utility/energyWorkbenchModel.mjs';
test('coverage distinguishes zero from missing',()=>{
 const rows=Array.from({length:24},()=>({production:{kwh:0},grid_import:{kwh:1},grid_export:{kwh:0},household:null}));
 const value=forecastCoverage({slots:rows});assert.equal(value[0].available,24);assert.equal(value[0].state,'complete');assert.equal(value[3].state,'missing');
});
test('one missing hour remains partial',()=>{
 const rows=Array.from({length:24},()=>({production:{kwh:0}}));rows[23].production=null;
 assert.equal(forecastCoverage({slots:rows})[0].available,23);assert.equal(forecastCoverage({slots:rows})[0].state,'partial');
});
test('invalid energy is never counted as covered',()=>{
 const slots=[{production:{kwh:-1}},{production:{kwh:NaN}},{production:{kwh:'1'}}];assert.equal(forecastCoverage({slots})[0].available,0);
});
