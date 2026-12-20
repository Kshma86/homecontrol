import test from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import Module from 'node:module';
import {fileURLToPath} from 'node:url';
import {dirname} from 'node:path';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
const now=Date.now(),end=now/1000-60;
const fixture=()=>({schema:'hc.energy.monitor.balance.v1',generated_at:new Date(now).toISOString(),requested_start:new Date(now-3600000).toISOString(),window:'day',estimated:true,partial:true,physical_balance_verified:false,time_basis:'common_receipt_observation_intervals',state:'available',available:true,configuration:{revision:'c1',boundary_id:'house-ac',topology:'grid_pv_no_storage'},period:{start:end-20,end,covered_seconds:20,partial:true},channels_kwh:{production:4,grid_import:1,grid_export:2},house_kwh:3,grid_balance_kwh:1});
async function load(path){
 const b=await build({entryPoints:[fileURLToPath(new URL(path,import.meta.url))],bundle:true,write:false,platform:'node',format:'cjs',jsx:'automatic',external:['react','lucide-react']});
 const filename=fileURLToPath(new URL('./monitor-render.cjs',import.meta.url)),m=new Module(filename);m.paths=Module._nodeModulePaths(dirname(filename));m._compile(b.outputFiles[0].text,filename);return m.exports;
}
const {default:Monitor}=await load('../src/features/energy/EnergyMonitor.jsx');
const {EnergyHistoryChart}=await load('../src/features/powerWall/EnergyHistory.jsx');
const render=d=>renderToStaticMarkup(React.createElement(Monitor,{data:d}));
test('monitor always declares estimate partial interval and lack of physical verification',()=>{
 const html=render(fixture());assert.match(html,/becsült \/ részleges/);assert.match(html,/≈ 3 kWh/);assert.match(html,/Megfigyelt időszak/);assert.match(html,/nem igazolt fizikai vagy elszámolási mérleg/);
});
test('bad or stale payload never prints a numeric household estimate',()=>{
 for(const d of [null,{},dictState('inconsistent_counters'),{...fixture(),generated_at:'2000-01-01T00:00:00Z'}]){
  const html=render(d);assert.doesNotMatch(html,/≈ 3 kWh/);assert.doesNotMatch(html,/NaN|Infinity/);
 }
});
function dictState(state){return {...fixture(),state,available:false};}
test('chart uses explicitly marked own observation period only on matching day',()=>{
 const d=fixture();
 const data={start:d.requested_start,end:new Date(now).toISOString(),hours:[],series:[],balance_input:null};
 const chart=props=>renderToStaticMarkup(React.createElement(EnergyHistoryChart,{data,monitor:d,...props}));
 assert.match(chart({window:'day'}),/Ház becsült fogyasztása · közös részidőszak<strong>≈ 3 kWh/);
 assert.doesNotMatch(chart({window:'rolling'}),/közös részidőszak<strong>≈ 3 kWh/);
 assert.doesNotMatch(chart({window:'day',data:{...data,start:'2000-01-01T00:00:00Z'}}),/közös részidőszak<strong>≈ 3 kWh/);
 // Missing and differently selected consumer curves cannot change the independent monitor.
 assert.match(chart({window:'day',data:{...data,series:[{id:'one',role:'consumption',values_kwh:[],coverage:[],total_kwh:999}]}}),/közös részidőszak<strong>≈ 3 kWh/);
});
