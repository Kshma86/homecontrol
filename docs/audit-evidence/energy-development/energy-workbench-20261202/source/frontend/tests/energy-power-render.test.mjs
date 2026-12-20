import test from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import Module from 'node:module';
import {fileURLToPath} from 'node:url';
import {dirname} from 'node:path';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
const bundle=await build({entryPoints:[fileURLToPath(new URL('../src/features/home/HomeEnergyFlow.jsx',import.meta.url))],bundle:true,write:false,platform:'node',format:'cjs',jsx:'automatic',loader:{'.css':'empty'},external:['react','lucide-react']});
const filename=fileURLToPath(new URL('./energy-power-render.cjs',import.meta.url));
const compiled=new Module(filename);compiled.paths=Module._nodeModulePaths(dirname(filename));compiled._compile(bundle.outputFiles[0].text,filename);
const {HomeEnergyFlowContent}=compiled.exports;
const model={production:2400,imported:400,exported:0,home:2800,homeReason:null,todayHome:null,todayGrid:null,
    todayHomeReason:'missing_input',todayGridReason:'missing_input',todayProduction:null,monthProduction:null,
    gridFresh:true,solarFresh:true,flows:{solar:2400,import:400,export:0,home:2800}};
const render=(changes={},batteryEnabled=false)=>renderToStaticMarkup(React.createElement(HomeEnergyFlowContent,{model:{...model,...changes},batteryEnabled}));
test('common-time household power is shown as a calculated value with physical-time explanation',()=>{
 const html=render();assert.match(html,/2,8 kW/);assert.match(html,/Közös fizikai időpontra/);assert.doesNotMatch(html,/≈ 2,8 kW/);
});
test('expired or mismatched physical measurement has a reason and no household watts',()=>{
 for(const reason of ['stale_input','physical_time_mismatch']) {
  const html=render({home:null,homeReason:reason,flows:{...model.flows,home:null}});
  assert.doesNotMatch(html,/2,8 kW/);assert.match(html,/Nincs becslés/);
  assert.match(html,reason==='stale_input'?/már nem elég friss/:/időpontjai eltérnek/);
 }
});
test('battery display can coexist with a configured no-storage result without inventing battery power',()=>{
 const html=render({},true);assert.match(html,/2,8 kW/);assert.match(html,/Akkumulátor: nincs bekötött mérés/);
});

test('configured storage is visible even when the optional display checkbox is off',()=>{
 const html=render({home:2200,storageConfigured:true,batteryCharge:600,batteryDischarge:0,storageReason:null},false);
 assert.match(html,/AC-oldali töltés: 600 W/);assert.match(html,/AC-oldali kisütés: 0 W/);assert.match(html,/2,2 kW/);
});
test('physical direction conflict explains the unavailable house without battery flow',()=>{
 const html=render({home:null,homeReason:'storage_direction_conflict',storageConfigured:true,batteryCharge:null,batteryDischarge:null,storageReason:'storage_direction_conflict',flows:{...model.flows,home:null}});
 assert.match(html,/egyidejű töltést és kisütést/);assert.doesNotMatch(html,/2,8 kW/);
});
test('configured storage historical limitation is visible independently of instantaneous result',()=>{
 const html=render({home:2200,storageConfigured:true,batteryCharge:600,batteryDischarge:0,storageReason:null,todayHomeReason:'storage_history_unsupported'});
 assert.match(html,/külön töltés- és kisütésszámlálók/);
});

test('observation power is visibly approximate and explains the delayed cloud source',()=>{
 const html=render({homeEstimated:true});
 assert.match(html,/≈ 2,8 kW/);assert.match(html,/Becsült fogyasztás/);assert.match(html,/felhőadata késleltetett/);
 assert.doesNotMatch(html,/Közös fizikai időpontra számolt/);
});
test('observed energy identifies its own partial interval rather than claiming a full day',()=>{
 const html=render({homeEstimated:true,todayHome:3,todayGrid:1,observedPeriod:{start:1795514400,end:1795518000}});
 assert.match(html,/≈3 kWh/);assert.match(html,/Közös megfigyelt részidőszak/);assert.match(html,/nem teljes napi fogyasztás/);
});
