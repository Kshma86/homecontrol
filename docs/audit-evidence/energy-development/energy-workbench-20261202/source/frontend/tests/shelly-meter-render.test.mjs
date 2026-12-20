import test from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import Module from 'node:module';
import {fileURLToPath} from 'node:url';
import {dirname} from 'node:path';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
const state={devices:[{platform:'wifi',meter_only:true,entity_id:999,entity_name:'Kazán fogyasztásmérő – asztali próba',status:'online',state:{power:{value:0},current:{value:0},mains_voltage_v:{value:230},energy_kwh:{value:0}}}],summary:{total:1,shelly:1}};
const result=await build({entryPoints:[fileURLToPath(new URL('../src/features/powerWall/PowerWall.jsx',import.meta.url))],bundle:true,write:false,platform:'node',format:'cjs',jsx:'automatic',loader:{'.css':'empty'},external:['react','lucide-react'],plugins:[{name:'read-model-fixture',setup(b){b.onResolve({filter:/apiClient$/},()=>({path:'test-api',namespace:'fixture'}));b.onLoad({filter:/.*/,namespace:'fixture'},()=>({contents:`export const api=()=>{throw Error('unexpected command')};export const usePolledContext=()=>({data:${JSON.stringify(state)},loading:false,error:'',refresh:()=>{},setError:()=>{}});`,loader:'js'}));}}]});
const filename=fileURLToPath(new URL('./shelly-render.cjs',import.meta.url)),m=new Module(filename);m.paths=Module._nodeModulePaths(dirname(filename));m._compile(result.outputFiles[0].text,filename);
test('standalone consumption meter shows zero and units without switch or automation controls',()=>{
 const html=renderToStaticMarkup(React.createElement(m.exports.default,{}));
 assert.match(html,/Kazán fogyasztásmérő/);assert.match(html,/Fogyasztásmérő/);assert.match(html,/0 W/);assert.match(html,/230 V/);assert.match(html,/0 kWh/);
 assert.doesNotMatch(html,/Always on|Turning on|Turning off|>ON<|>OFF<|>Switch<|>Rename</);
});
