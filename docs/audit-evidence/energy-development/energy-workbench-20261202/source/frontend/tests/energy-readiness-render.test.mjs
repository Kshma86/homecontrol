import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {build} from 'esbuild';
import Module from 'node:module';
import {fileURLToPath} from 'node:url';
import {dirname} from 'node:path';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
const filename=fileURLToPath(new URL('./energy-readiness-render.cjs',import.meta.url));
const refs=JSON.parse(fs.readFileSync(new URL('./fixtures/energy_readiness_v1.json',import.meta.url),'utf8'));
// Use the exact bundled observationClock instance used by the real model.
const clockBundle=await build({stdin:{contents:`export {EnergyReadinessContent} from './src/features/energy/EnergyReadiness.jsx';export {markObservationReceived} from './src/observationClock.mjs';`,resolveDir:fileURLToPath(new URL('..',import.meta.url))},bundle:true,write:false,platform:'node',format:'cjs',jsx:'automatic',external:['react','lucide-react']});
const combined=new Module(filename);combined.paths=Module._nodeModulePaths(dirname(filename));combined._compile(clockBundle.outputFiles[0].text,filename);
function render(id,options={}) {
 const payload=JSON.parse(JSON.stringify(refs.cases.find(c=>c.id===id).payload));combined.exports.markObservationReceived(payload,0,100);
 return renderToStaticMarkup(React.createElement(combined.exports.EnergyReadinessContent,{data:payload,now:100,...options}));
}
test('current HA PV displays both missing evidence axes and independent authentication',()=>{
 const html=render('current_esp_ha_unknown_pv');assert.match(html,/mérési eredet nincs igazolva/);assert.match(html,/Nincs fizikai mérésidő/);assert.match(html,/Nincs igazolva/);
 assert.match(html,/Hálózati vételezés/);assert.match(html,/külön átvételt igényel/);
});
test('eligible synthetic samples do not claim commissioning or physical acceptance',()=>{
 const html=render('synthetic_eligible');assert.match(html,/Az adatszerződés szerint használható/);assert.match(html,/nem igazol teljes napi lefedettséget/);assert.doesNotMatch(html,/Élesítésre kész|Fizikailag átvett/);
});
test('error and local expiration remove usable diagnostics',()=>{
 assert.match(render('synthetic_eligible',{error:'network'}),/most nem érhető el/);
 assert.match(render('synthetic_eligible',{now:30001}),/elavult/);
 assert.doesNotMatch(render('near_power_expiry',{now:1100}),/Pillanatnyi mérleg bemenete: <strong>Az adatszerződés szerint használható/);
});
test('disabled and deferred storage profile do not render fabricated input statuses',()=>{
 assert.match(render('disabled'),/még nincs bekapcsolva/);assert.match(render('unsupported_profile'),/akkumulátor nélküli/);
});
