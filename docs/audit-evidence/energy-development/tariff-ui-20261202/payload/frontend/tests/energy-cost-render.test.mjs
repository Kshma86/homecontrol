import test from 'node:test';import assert from 'node:assert/strict';import fs from 'node:fs';import {build} from 'esbuild';import Module from 'node:module';import {fileURLToPath} from 'node:url';import {dirname} from 'node:path';import React from 'react';import {renderToStaticMarkup} from 'react-dom/server';
const fixture=JSON.parse(fs.readFileSync(new URL('./fixtures/cost_preview_v1.json',import.meta.url)));
const filename=fileURLToPath(new URL('./energy-cost-render.cjs',import.meta.url));
const compiled=await build({stdin:{contents:`export {default,CostPreview} from './src/features/utility/EnergyCost.jsx';`,resolveDir:fileURLToPath(new URL('..',import.meta.url))},bundle:true,write:false,platform:'node',format:'cjs',jsx:'automatic',external:['react','lucide-react']});
const m=new Module(filename);m.paths=Module._nodeModulePaths(dirname(filename));m._compile(compiled.outputFiles[0].text,filename);
const render=(p)=>renderToStaticMarkup(React.createElement(m.exports.CostPreview,{preview:p}));
test('closed panel is lazy and does not render price forms or actions',()=>{
 const html=renderToStaticMarkup(React.createElement(m.exports.default,{request:()=>{throw Error('SSR must not fetch');}}));
 assert.match(html,/Tarifák és költségbecslés/);assert.doesNotMatch(html,/Új árverzió mentése|Import egységára|Szerződés azonosítója/);
});
test('preview labels currency, period and noninvoice provenance',()=>{
 const html=render(fixture.response.preview);assert.match(html,/75,00 HUF/);assert.match(html,/Nem szolgáltatói számla/);assert.match(html,/Nincs archiválva/);assert.match(html,/HC-beérkezési/);
});
test('incomplete total remains visibly missing with a reason',()=>{
 const p=structuredClone(fixture.response.preview);p.estimate.model_total=null;p.estimate.complete_within_declared_model=false;p.estimate.missing=['rate_values_missing'];
 const html=render(p);assert.match(html,/Részleges \/ hiányos/);assert.match(html,/Nincs adat/);assert.match(html,/egységár még ismeretlen/);
});
test('unexpected reason is described without raw code or HTML',()=>{
 const p=structuredClone(fixture.response.preview);p.estimate.missing=['<img src=x onerror=alert(1)>'];
 const html=render(p);assert.doesNotMatch(html,/<img|onerror/);assert.match(html,/További mérési adat/);
});
