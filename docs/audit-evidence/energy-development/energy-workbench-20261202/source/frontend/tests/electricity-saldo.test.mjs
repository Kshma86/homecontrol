import assert from "node:assert/strict";
import { test } from "node:test";
import { build } from "esbuild";
import Module from "node:module";
import { fileURLToPath } from "node:url";
import { dirname } from "node:path";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
const bundled=await build({entryPoints:[fileURLToPath(new URL('../src/features/utility/ElectricitySaldo.jsx',import.meta.url))],bundle:true,write:false,platform:'node',format:'cjs',jsx:'automatic',external:['react','lucide-react']});
const filename=fileURLToPath(new URL('./saldo-render.cjs',import.meta.url)),compiled=new Module(filename);
compiled.paths=Module._nodeModulePaths(dirname(filename));compiled._compile(bundled.outputFiles[0].text,filename);
const {ElectricitySaldoContent}=compiled.exports;
const measured={balance_kwh:20,export_kwh:30,import_kwh:10,estimated:false,partial:false,observed_start:'2026-08-28T00:00:00+02:00',observed_end:'2026-11-16T20:00:00+01:00',opening_source:'manual_exact',opening_import_kwh:100,opening_export_kwh:200,current_import_kwh:110,current_export_kwh:230};
const data={available:true,meter_name:'Villanyóra',billing_start:'2026-08-28',billing_end:'2027-08-28',billing_month:8,billing_day:28,days_to_turnover:285,annual:measured,daily:{...measured,balance_kwh:-2,export_kwh:0,import_kwh:2},last_sample_at:'2026-11-16T20:00:00+01:00'};
const render=props=>renderToStaticMarkup(React.createElement(ElectricitySaldoContent,props));
test('saldo signs use export minus import, with saved annual turnover and separate daily figures',()=>{
 const html=render({data});assert.match(html,/data-saldo-balance="annual"[^>]*>\+20 kWh/);
 assert.match(html,/data-saldo-balance="daily"[^>]*>-2 kWh/);assert.match(html,/2026-08-28/);assert.match(html,/2027-08-28/);
 assert.match(html,/8\. hó 28\. nap/);assert.match(html,/30 kWh/);assert.match(html,/10 kWh/);
 assert.match(html,/Growatt termelését nem adjuk hozzá/);
});
test('estimated anniversary and partial first-day coverage are clearly identified',()=>{
 const html=render({data:{...data,annual:{...measured,estimated:true,opening_source:'manual_interpolated',opening_bracket:['2026-08-05','2026-09-28']},daily:{...measured,partial:true}}});
 assert.match(html,/≈ \+20 kWh/);assert.match(html,/Becsült éves szaldó/);assert.match(html,/2026-08-05 és 2026-09-28/);
 assert.match(html,/Mai szaldó · mért rész/);assert.match(html,/Hiányzik a mai éjféli nyitóállás/);
});
test('zero balance is known while missing opening does not turn into a zero budget',()=>{
 const html=render({data:{...data,annual:{...measured,balance_kwh:0},daily:{balance_kwh:null,reason:'Hiányzik a nyitóállás'}}});
 assert.match(html,/\+0 kWh/);assert.match(html,/Nincs adat/);assert.match(html,/Hiányzik a nyitóállás/);
});
test('loading, unavailable configuration and refresh failure preserve useful status',()=>{
 assert.match(render({loading:true}),/Szaldó betöltése/);
 assert.match(render({data:{available:false,reason:'Kétértelmű mérő'}}),/Kétértelmű mérő/);
 const html=render({data,error:'outage'});assert.match(html,/legutóbb betöltött adatok/);assert.match(html,/\+20 kWh/);
});

test('two trends appear below register details with signed daily data and explicit gaps',()=>{
 const points=[{date:'2026-11-13',balance_kwh:2},{date:'2026-11-14',balance_kwh:null},{date:'2026-11-15',balance_kwh:0},{date:'2026-11-16',balance_kwh:-2,estimated:true,partial:true}];
 const html=render({data:{...data,trends:{annual:points,daily:points}}});
 assert.equal((html.match(/<figure/g)||[]).length,2);
 assert.match(html,/Éves szaldó alakulása/);assert.match(html,/Napok szaldója/);
 assert.ok(html.indexOf('</details>')<html.indexOf('<figure'));
 assert.match(html,/2026-11-15: \+0 kWh/);assert.match(html,/2026-11-16: ≈ -2 kWh · mért rész/);
 assert.match(html,/2026-11-14<\/th><td>Nincs adat/);
 assert.equal((html.match(/class="saldo-trend-line"/g)||[]).length,1);
 assert.equal((html.match(/class="saldo-trend-bar /g)||[]).length,3);
 assert.doesNotMatch(html,/NaN|Infinity/);
});
test('empty trend stays unknown without plotting fabricated zero',()=>{
 const html=render({data});assert.equal((html.match(/még nincs elegendő mentett óraállás/g)||[]).length,2);
 assert.doesNotMatch(html,/saldo-trend-point/);
});

test('clock-skew estimates keep numeric results and explain receipt-time uncertainty',()=>{
 const html=render({data:{...data,data_quality:{daily_samples:{receipt_time_estimated_samples:3}}}});
 assert.match(html,/mérő és a szerver órája eltér/);
 assert.match(html,/fogadási idő alapján becsültek/);
 assert.match(html,/közös fizikai energiamérleg nem igazolható/);
 assert.doesNotMatch(html,/NaN|Infinity/);
});
