import assert from "node:assert/strict";
import { test } from "node:test";
import { build } from "esbuild";
import Module from "node:module";
import { fileURLToPath } from "node:url";
import { dirname } from "node:path";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
const bundle = await build({entryPoints:[fileURLToPath(new URL('../src/features/utility/GrowattProductionTile.jsx',import.meta.url))],bundle:true,write:false,platform:'node',format:'cjs',jsx:'automatic',external:['react','lucide-react']});
const filename=fileURLToPath(new URL('./growatt-render.cjs',import.meta.url));const compiled=new Module(filename);compiled.paths=Module._nodeModulePaths(dirname(filename));compiled._compile(bundle.outputFiles[0].text,filename);
const render=props=>renderToStaticMarkup(React.createElement(compiled.exports.GrowattProductionContent,props));
const state=values=>({summary:{status:'online'},state:Object.fromEntries(Object.entries(values).map(([k,value])=>[k,{value}]))});
test('Growatt shows plant generation and daily energy in their own units',()=>{
 const html=render({data:state({plant_output_power_w:2430,output_power_w:1200,plant_energy_today_kwh:20.2})});
 assert.match(html,/Growatt termelés/);assert.match(html,/2,43 kW/);assert.match(html,/Mai termelés: 20,2 kWh/);assert.doesNotMatch(html,/1,2 kW/);
});
test('zero production is retained and inverter fields provide the legacy fallback',()=>{
 assert.match(render({data:state({plant_output_power_w:0,output_power_w:100,plant_energy_today_kwh:0})}),/>0 W</);
 const html=render({data:state({output_power_w:'512',energy_today_kwh:3.125})});assert.match(html,/>512 W</);assert.match(html,/3,125 kWh/);
});
test('missing, malformed and boolean readings do not become zero production',()=>{
 for(const value of [undefined,null,'',false,true,'broken',-1])assert.match(render({data:state({plant_output_power_w:value})}),/>Nincs adat</);
 assert.match(render({loading:true}),/Betöltés/);
});
test('failed refresh and offline source mark cached production as not fresh',()=>{
 const data=state({plant_output_power_w:500});assert.match(render({data,error:'offline'}),/Nem friss adat/);assert.match(render({data:{...data,summary:{status:'offline'}}}),/Nem friss adat/);
});
