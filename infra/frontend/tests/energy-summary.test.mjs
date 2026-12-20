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
const render = items => renderToStaticMarkup(React.createElement(EnergyHistoryChart,{data:{hours:['2026-11-21T10:00:00Z'],series:items}}));
test('house energy uses production plus import minus export and defaults to today',()=>{
 const html=render(series);
 assert.match(html,/13,322 kWh/);
 assert.match(html,/Ház mai fogyasztása/);
 assert.match(html,/value="day" selected=""/);
 assert.match(html,/aria-label="plusz">\+/);
 assert.match(html,/aria-label="mínusz">−/);
 assert.match(html,/aria-label="egyenlő">=/);
});
test('missing inputs do not produce a house total; measured zeros do',()=>{
 assert.match(render(series.slice(0,2)),/Ház mai fogyasztása<strong>Nincs adat/);
 assert.match(render(series.map(s=>({...s,values_kwh:[0]}))),/Ház mai fogyasztása<strong>0 kWh/);
});

test('network balance distinguishes export surplus from house consumption in the reported example',()=>{
 const values={production:7.7,grid_import:1.203,grid_export:5.448};
 const html=render(series.map(s=>({...s,values_kwh:[values[s.role]]})));
 assert.match(html,/Ház mai fogyasztása<strong>3,455 kWh/);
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
