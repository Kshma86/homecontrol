import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { build } from 'esbuild';
import Module from 'node:module';
import { fileURLToPath } from 'node:url';
import { dirname } from 'node:path';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
const fixture=JSON.parse(fs.readFileSync(new URL('./fixtures/consumer_profiles_v1.json',import.meta.url)));
const filename=fileURLToPath(new URL('./consumer-profiles-render.cjs',import.meta.url));
const compiled=await build({stdin:{contents:`export {ConsumerProfilesContent} from './src/features/powerWall/ConsumerProfiles.jsx';export {markObservationReceived} from './src/observationClock.mjs';`,resolveDir:fileURLToPath(new URL('..',import.meta.url))},bundle:true,write:false,platform:'node',format:'cjs',jsx:'automatic',external:['react','lucide-react']});
const module=new Module(filename);module.paths=Module._nodeModulePaths(dirname(filename));module._compile(compiled.outputFiles[0].text,filename);
function render(props={}) {
  const data=structuredClone(fixture);module.exports.markObservationReceived(data,0,100);
  return renderToStaticMarkup(React.createElement(module.exports.ConsumerProfilesContent,{data,now:100,...props}));
}
test('read-only cards show meter, automation and explicit lack of Energy approval',()=>{
  const html=render();assert.match(html,/Kazán fogyasztásmérő/);assert.match(html,/Csak mérés/);
  assert.match(html,/Időzített kapcsolás/);assert.match(html,/20:00–06:00/);assert.match(html,/12–35 perc/);
  assert.match(html,/Energiaütemezéshez nincs jóváhagyva/);assert.doesNotMatch(html,/type="checkbox"|>Bekapcsolás<|>Kikapcsolás</);
});
test('name search and type filtering remove unrelated cards',()=>{
  const html=render({kind:'measurement_only',search:'kazán'});assert.match(html,/Kazán fogyasztásmérő/);assert.doesNotMatch(html,/Kerti aljzat/);
  assert.match(render({search:'does not exist'}),/Nincs a szűrésnek megfelelő eszköz/);
});
test('failed or locally stale refresh removes previous cards',()=>{
  for(const props of [{error:'network'},{now:60001}]) {
    const html=render(props);assert.doesNotMatch(html,/Kazán fogyasztásmérő|Kerti aljzat/);assert.match(html,/role="status"/);
  }
});
test('loading and empty list are explicit and unknown metadata is escaped',()=>{
  assert.match(render({data:null,loading:true}),/Profilok betöltése/);
  const empty=structuredClone(fixture);empty.profiles=[];module.exports.markObservationReceived(empty,0,100);
  assert.match(render({data:empty}),/Még nincs fogyasztóprofil/);
  const data=structuredClone(fixture);data.profiles[0].name='<img src=x onerror=alert(1)>';
  module.exports.markObservationReceived(data,0,100);const html=render({data});assert.match(html,/&lt;img/);assert.doesNotMatch(html,/<img src=x/);
});

test('constraint editor stays hidden without explicit server capability',()=>{
  assert.doesNotMatch(render(),/Korláttervezet szerkesztése és szimuláció/);
  for(const cap of [{available:true},{schema:'hc.energy.consumer.editor.capability.v1',available:false,mode:'legacy_shared'},
    {schema:'hc.energy.consumer.editor.capability.v1',available:true,mode:'unknown'}]) {
    const data=structuredClone(fixture);data.constraint_editor=cap;module.exports.markObservationReceived(data,0,100);
    assert.doesNotMatch(render({data}),/Korláttervezet szerkesztése és szimuláció/);
  }
});
test('explicit shared mode exposes lazy editor and truthful attribution notice',()=>{
  const data=structuredClone(fixture);data.constraint_editor={schema:'hc.energy.consumer.editor.capability.v1',available:true,mode:'legacy_shared',individually_attributed:false};
  module.exports.markObservationReceived(data,0,100);const html=render({data});
  assert.match(html,/Korláttervezet szerkesztése és szimuláció/);
  assert.match(html,/közös kezelőnéven/);assert.match(html,/nem egyéni jóváhagyás/);
  assert.doesNotMatch(html,/Módosítás indoka/);
});
