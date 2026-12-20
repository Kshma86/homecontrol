import test from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import Module from 'node:module';
import {fileURLToPath} from 'node:url';
import {dirname} from 'node:path';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {siteFixture} from './fixtures/energySiteFixture.mjs';

const bundled=await build({entryPoints:[fileURLToPath(new URL('../src/features/energy/EnergySiteBalance.jsx',import.meta.url))],bundle:true,write:false,platform:'node',format:'cjs',jsx:'automatic',external:['react','lucide-react']});
const filename=fileURLToPath(new URL('./energy-site-render.cjs',import.meta.url));
const compiled=new Module(filename);compiled.paths=Module._nodeModulePaths(dirname(filename));compiled._compile(bundled.outputFiles[0].text,filename);
const {EnergySiteBalanceContent}=compiled.exports;
const render=data=>renderToStaticMarkup(React.createElement(EnergySiteBalanceContent,{data}));
test('verified interval displays household own-use and ratios',()=>{
  const html=render(siteFixture());assert.match(html,/2,5 kWh/);assert.match(html,/75%/);assert.match(html,/60%/);
  assert.match(html,/Teljes kért időszak/);
});
test('partial interval is explicitly labelled and includes month year choices',()=>{
  const data=siteFixture();data.requested.end='2026-11-30T02:00:00Z';
  const html=render(data);assert.match(html,/Közösen mért részidőszak/);assert.match(html,/Aktuális hónap/);assert.match(html,/Aktuális év/);
});
test('disabled data path does not invent household or grid values',()=>{
  const html=render({schema:'hc.energy.site.balance.v1',state:'disabled'});
  assert.match(html,/még nincs bekapcsolva/);assert.match(html,/Nincs adat/);assert.doesNotMatch(html,/NaN|Infinity|100%/);
});

test('hourly history explicitly excludes the open UTC hour and declares quality scope',()=>{
 const data=siteFixture();data.aggregation={source:'hour_rollup'};
 const html=render(data);assert.match(html,/Órás történeti összesítés/);assert.match(html,/aktuális UTC-óra még nincs benne/);
});
test('unprocessed or dirty streams explain why historical energy is unavailable',()=>{
 for(const state of ['aggregate_incomplete','aggregate_rebuild_required']) {
  const data=siteFixture();data.state=state;data.house=null;
  const html=render(data);assert.match(html,/összesítés/);assert.match(html,/Nincs adat/);
 }
});
test('aggregate safety limit never renders truncated household energy',()=>{
 const data=siteFixture();data.state='aggregate_limit_exceeded';data.house=null;data.grid=null;
 const html=render(data);assert.match(html,/lekérdezési korlátot/);assert.doesNotMatch(html,/2,5 kWh/);
});
