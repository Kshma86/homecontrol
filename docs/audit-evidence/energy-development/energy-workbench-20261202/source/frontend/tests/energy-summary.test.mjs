import assert from "node:assert/strict";
import { test } from "node:test";
import { build } from "esbuild";
import Module from "node:module";
import { fileURLToPath } from "node:url";
import { dirname } from "node:path";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";

const bundled = await build({entryPoints:[fileURLToPath(new URL('../src/features/powerWall/EnergyHistory.jsx',import.meta.url))],bundle:true,write:false,platform:'node',format:'cjs',jsx:'automatic',external:['react','lucide-react']});
const filename=fileURLToPath(new URL('./energy-summary-render.cjs',import.meta.url));
const compiled=new Module(filename);compiled.paths=Module._nodeModulePaths(dirname(filename));compiled._compile(bundled.outputFiles[0].text,filename);
const {EnergyHistoryChart}=compiled.exports;
const series = [['production',15.2],['grid_import',8.468],['grid_export',10.346]].map(([role,value])=>({id:role,label:role,role,values_kwh:[value],coverage:[1]}));
const render = (items, options={}, props={}) => {
 const start=Date.parse('2026-11-21T10:00:00Z')/1000,end=start+3600;
 const input={schema:'hc.energy.balance.v1',unit:'kWh',start,end,topology:'grid_pv_no_storage',boundary_id:'site-ac',configuration_version:'c1',channels:{}};
 for(const s of items) input.channels[s.role]={value:s.values_kwh[0],unit:'kWh',start,end,covered_seconds:3600,origin:'measured',time_basis:'physical',boundary_id:'site-ac',configuration_version:'c1'};
 return renderToStaticMarkup(React.createElement(EnergyHistoryChart,{data:{hours:['2026-11-21T10:00:00Z'],start:'2026-11-21T10:00:00Z',end:'2026-11-21T11:00:00Z',observed_until:'2026-11-21T11:00:00Z',series:items,balance_input:input,...options},...props}));
};
test('house energy uses production plus import minus export and defaults to today',()=>{
 const html=render(series);
 assert.match(html,/13,322 kWh/);
 assert.match(html,/Ház mai fogyasztása/);
 assert.match(html,/value="day" selected=""/);
});
test('missing inputs do not produce a house total; measured zeros do',()=>{
 assert.match(render(series.slice(0,2)),/Ház mai fogyasztása · eddig<strong>Nincs adat/);
 assert.match(render(series.map(s=>({...s,values_kwh:[0]}))),/Ház mai fogyasztása · eddig<strong>0 kWh/);
});

test('network balance distinguishes export surplus from house consumption in the reported example',()=>{
 const values={production:7.7,grid_import:1.203,grid_export:5.448};
 const html=render(series.map(s=>({...s,values_kwh:[values[s.role]]})));
 assert.match(html,/Ház mai fogyasztása · eddig<strong>3,455 kWh/);
 assert.match(html,/Mai hálózati egyenleg<strong>\+4,245 kWh/);
 assert.match(html,/Pluszban · visszatáplálási többlet/);
});
test('import surplus is negative, while rounded zero and missing data are distinct',()=>{
 const negative=render(series);
 assert.match(negative,/Mai hálózati egyenleg<strong>\+1,878 kWh/);
 const imports=render(series.map(s=>({...s,values_kwh:[s.role==='grid_import'?12:s.role==='grid_export'?2:15]})));
 assert.match(imports,/Mai hálózati egyenleg<strong>-10 kWh/);
 assert.match(imports,/Mínuszban · vételezési többlet/);
 const zero=render(series.map(s=>({...s,values_kwh:[1]})));
 assert.match(zero,/Mai hálózati egyenleg<strong>0 kWh/);
 assert.match(zero,/Kiegyenlített/);
 const tiny=render(series.map(s=>({...s,values_kwh:[s.role==='grid_export'?1-Number.EPSILON:1]})));
 assert.match(tiny,/Mai hálózati egyenleg<strong>0 kWh/);
 assert.match(tiny,/Kiegyenlített/);
 const missing=render(series.filter(s=>s.role!=='grid_export'));
 assert.match(missing,/Mai hálózati egyenleg<strong>Nincs adat/);
 assert.doesNotMatch(missing,/Pluszban|Mínuszban|Kiegyenlített/);
});

test('legacy sums never masquerade as a house total',()=>{
 assert.match(render(series,{balance_input:null}),/Ház mai fogyasztása · eddig<strong>Nincs adat/);
});

test('clock-skew graph totals stay visible without becoming a physical house balance',()=>{
 const html=render(series.map(s=>({...s,data_quality:{receipt_time_estimated_samples:3}})),{balance_input:null});
 assert.match(html,/P1-görbék fogadási idő alapján becsültek/);
 assert.match(html,/nyers mérési idők változatlanok/);
 assert.match(html,/Ház mai fogyasztása · eddig<strong>Nincs adat/);
 assert.match(html,/8,468 kWh/);
});

const observedSaldo={ok:true,available:true,generated_at:'2026-11-21T11:00:00Z',daily:{start:'2026-11-21T10:00:00Z',observed_start:'2026-11-21T10:00:10Z',observed_end:'2026-11-21T10:59:50Z',balance_kwh:-1.511,estimated:true,partial:true}};
test('daily P1 register balance remains visible when physical house evidence is missing',()=>{
 const html=render(series,{balance_input:null},{saldo:observedSaldo});
 assert.match(html,/Mai P1-szaldó · mért rész/);assert.match(html,/≈ -1,511 kWh/);
 assert.match(html,/P1-szaldó megfigyelt időszaka/);
 assert.match(html,/Ház mai fogyasztása · eddig<strong>Nincs adat/);
 assert.doesNotMatch(html,/Nincs elegendő P1-adat/);
});
test('a previous day, rolling period, missing value or invalid register interval cannot reuse the daily balance',()=>{
 for(const extra of [{daily:{...observedSaldo.daily,start:'2026-11-20T10:00:00Z'}},{daily:{...observedSaldo.daily,balance_kwh:null}},{daily:{...observedSaldo.daily,observed_end:'2026-11-21T11:00:01Z'}},{daily:{...observedSaldo.daily,integrity_error:true}}]){
  const html=render(series,{balance_input:null},{saldo:{...observedSaldo,...extra}});assert.doesNotMatch(html,/Mai P1-szaldó|≈ -1,511/);
 }
 assert.doesNotMatch(render(series,{balance_input:null},{saldo:observedSaldo,window:'rolling'}),/Mai P1-szaldó|≈ -1,511/);
});
test('a known zero P1 balance is retained and a failed refresh is visible',()=>{
 const html=render(series,{balance_input:null},{saldo:{...observedSaldo,daily:{...observedSaldo.daily,balance_kwh:0}},saldoError:'offline'});
 assert.match(html,/≈ 0 kWh/);assert.match(html,/Kiegyenlített/);assert.match(html,/P1-szaldó frissítése késik/);
});
