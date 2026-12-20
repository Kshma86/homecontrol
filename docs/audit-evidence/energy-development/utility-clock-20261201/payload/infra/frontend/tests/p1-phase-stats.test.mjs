import assert from "node:assert/strict";
import { test } from "node:test";
import { build } from "esbuild";
import Module from "node:module";
import { fileURLToPath } from "node:url";
import { dirname } from "node:path";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";

const bundled = await build({entryPoints:[fileURLToPath(new URL('../src/features/utility/P1PhaseStats.jsx',import.meta.url))],bundle:true,write:false,platform:'node',format:'cjs',jsx:'automatic',external:['react','lucide-react']});
const filename=fileURLToPath(new URL('./p1-phase-stats-render.cjs',import.meta.url));
const compiled=new Module(filename);compiled.paths=Module._nodeModulePaths(dirname(filename));compiled._compile(bundled.outputFiles[0].text,filename);
const {P1PhaseStatsContent}=compiled.exports;
const data={period:'24h',start:'2026-11-15T12:00:00Z',end:'2026-11-16T12:00:00Z',covered_seconds:3600,coverage_percent:4.17,last_sample_at:'2026-11-16T12:00:00Z',phases:[{phase:'l1',share_percent:0,average_current_a:0,peak_current_a:20,limit_a:16,average_utilization_percent:0,peak_utilization_percent:125}]};
const render=props=>renderToStaticMarkup(React.createElement(P1PhaseStatsContent,props));

test('phase statistics distinguish zero load, load share and capacity; peak is not clamped',()=>{
 const html=render({data});
 assert.match(html,/data-phase-share="l1">0 %/);
 assert.match(html,/data-phase-utilization="l1">0 %/);
 assert.match(html,/16 A/);assert.match(html,/125 %/);
 assert.match(html,/4,17 %/);assert.match(html,/1 óra 0 perc/);
 assert.match(html,/nem fázisonkénti fogyasztási kWh/);
});
test('missing and idle data do not invent a phase share or a utilization gauge',()=>{
 const phase={...data.phases[0],share_percent:null,average_current_a:null,average_utilization_percent:null};
 const html=render({data:{...data,covered_seconds:0,phases:[phase]}});
 assert.match(html,/Nincs adat/);assert.match(html,/még nincs összehasonlítható mérési idő/);assert.doesNotMatch(html,/<meter/);
 const idle=render({data:{...data,no_measurable_load:true,phases:[{...phase,average_current_a:0,average_utilization_percent:0}]}});
 assert.match(idle,/mért árama nulla volt/);assert.match(idle,/value="0"/);
});
test('failed refresh keeps last statistics with a visible notice',()=>{
 const html=render({data,error:'outage'});
 assert.match(html,/legutóbb betöltött adatok/);assert.match(html,/125 %/);
 assert.match(render({loading:true}),/betöltése/);
});

test('clock-skew estimates keep numeric results and explain receipt-time uncertainty',()=>{
 const html=render({data:{...data,data_quality:{receipt_time_estimated_samples:3}}});
 assert.match(html,/mérő és a szerver órája eltér/);
 assert.match(html,/fogadási idő alapján becsültek/);
 assert.match(html,/közös fizikai energiamérleg nem igazolható/);
 assert.doesNotMatch(html,/NaN|Infinity/);
});
