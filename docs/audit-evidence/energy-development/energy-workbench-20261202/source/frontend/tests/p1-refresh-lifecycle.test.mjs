import assert from 'node:assert/strict';
import { test } from 'node:test';
import { build } from 'esbuild';
import Module from 'node:module';
import { fileURLToPath } from 'node:url';
import { dirname } from 'node:path';
import React from 'react';

async function harness(visible='visible') {
 const slots=[],effects=[],requests=[],timers=new Map();let cursor=0,nextTimer=0,cleanup;
 const original=Object.fromEntries(['window','document','setTimeout','clearTimeout','__p1React','__p1Hooks','__p1Api'].map(k=>[k,globalThis[k]]));
 const document=new EventTarget();document.visibilityState=visible;
 globalThis.window=new EventTarget();globalThis.document=document;
 globalThis.setTimeout=(callback,ms)=>{const id=++nextTimer;timers.set(id,{callback,ms});return id;};
 globalThis.clearTimeout=id=>timers.delete(id);
 globalThis.__p1React=React;
 globalThis.__p1Hooks={
  useState(initial){const i=cursor++;slots[i]={value:typeof initial==='function'?initial():initial};return [slots[i].value,value=>{slots[i].value=typeof value==='function'?value(slots[i].value):value;}];},
  useRef(initial){const i=cursor++;slots[i]={current:initial};return slots[i];},
  useEffect(callback){effects.push(callback);},
 };
 globalThis.__p1Api=(url,options)=>new Promise((resolve,reject)=>requests.push({url,signal:options.signal,resolve,reject}));
 const bundled=await build({entryPoints:[process.env.P1_LIFECYCLE_ENTRY || fileURLToPath(new URL('../src/features/utility/UtilityP1.jsx',import.meta.url))],bundle:true,write:false,platform:'node',format:'cjs',jsx:'automatic',external:['react/jsx-runtime','lucide-react'],plugins:[{name:'p1-lifecycle-harness',setup(builder){
  builder.onResolve({filter:/(?:P1Recording|P1LiveChart|P1PhaseStats|ElectricitySaldo)$/},()=>({path:'child',namespace:'child'}));
  builder.onLoad({filter:/.*/,namespace:'child'},()=>({contents:'export default function Child(){return null;}'}));
  builder.onResolve({filter:/^react$/},()=>({path:'react',namespace:'hooks'}));
  builder.onLoad({filter:/.*/,namespace:'hooks'},()=>({contents:'export default globalThis.__p1React; export const {useState,useEffect,useRef}=globalThis.__p1Hooks;'}));
  builder.onResolve({filter:/apiClient$/},()=>({path:'api',namespace:'api'}));
  builder.onLoad({filter:/.*/,namespace:'api'},()=>({contents:'export const api=(...args)=>globalThis.__p1Api(...args);'}));
 }}]});
 const filename=fileURLToPath(new URL('./p1-lifecycle-render.cjs',import.meta.url)),compiled=new Module(filename);
 compiled.paths=Module._nodeModulePaths(dirname(filename));compiled._compile(bundled.outputFiles[0].text,filename);
 compiled.exports.default({});cleanup=effects[0]();
 return {slots,requests,timers,
  visibility(state){document.visibilityState=state;document.dispatchEvent(new Event('visibilitychange'));},
  event(name){window.dispatchEvent(new Event(name));},
  poll(){const entry=[...timers.entries()].find(([,t])=>t.ms===10000);assert.ok(entry,'scheduled poll');timers.delete(entry[0]);entry[1].callback();},
  unmount(){cleanup();},
  restore(){cleanup();for(const [k,v] of Object.entries(original)){if(v===undefined)delete globalThis[k];else globalThis[k]=v;}},
 };
}
const epoch='a'.repeat(32),base=Date.now();
function payload(after,sequences,reset=false){return {status:'received',received_at:new Date(base).toISOString(),rows:[],live_history:{version:1,epoch,after,reset,window_seconds:900,max_samples:2048,samples:sequences.map(sequence=>({sequence,received_at:new Date(base).toISOString(),values:{instantaneous_power_import:String(sequence)}}))}};}
const settle=async()=>{for(let i=0;i<8;i++)await Promise.resolve();};

test('returning from a hidden browser tab cancels an old request and catches up immediately',async()=>{
 const h=await harness();try{
  h.requests[0].resolve(payload(1,[1],true));await settle();h.poll();assert.equal(h.requests.length,2);
  const stale=h.requests[1];h.visibility('hidden');assert.equal(stale.signal.aborted,true);assert.equal(h.timers.size,0);
  h.visibility('visible');assert.equal(h.requests.length,3,'new request starts before old request settles');
  assert.match(h.requests[2].url,/after=1/);h.requests[2].resolve(payload(3,[2,3]));await settle();
  assert.deepEqual(h.slots[5].value.map(p=>p.sequence),[1,2,3]);assert.equal(h.slots[0].value.live_history.after,3);
  stale.resolve(payload(2,[2]));await settle();
  assert.equal(h.slots[0].value.live_history.after,3,'late old response cannot roll back the snapshot');
  assert.deepEqual(h.slots[5].value.map(p=>p.sequence),[1,2,3]);assert.equal(h.timers.size,1);
  h.poll();assert.match(h.requests.at(-1).url,/after=3/,'late response cannot rewind the cursor');
 }finally{h.restore();}
});

test('hidden mount does not poll; focus and page restore resume without parallel requests',async()=>{
 const h=await harness('hidden');try{
  assert.equal(h.requests.length,0);h.event('focus');assert.equal(h.requests.length,0);
  h.visibility('visible');assert.equal(h.requests.length,1);h.event('focus');h.event('pageshow');assert.equal(h.requests.length,1);
  h.requests[0].resolve(payload(1,[1],true));await settle();assert.equal(h.timers.size,1);
  h.event('pagehide');assert.equal(h.timers.size,0);h.event('pageshow');assert.equal(h.requests.length,2);
  h.unmount();assert.equal(h.requests[1].signal.aborted,true);h.event('focus');h.event('pageshow');assert.equal(h.requests.length,2);
 }finally{h.restore();}
});

test('an aborted background error cannot overwrite a successful foreground refresh or its timer',async()=>{
 const h=await harness();try{
  h.requests[0].resolve(payload(1,[1],true));await settle();h.poll();const stale=h.requests[1];h.visibility('hidden');h.visibility('visible');
  h.requests[2].resolve(payload(2,[2]));await settle();stale.reject(new Error('old timeout'));await settle();
  assert.equal(h.slots[1].value,'');assert.equal(h.slots[2].value,false);assert.equal(h.timers.size,1);
  assert.equal(h.slots[0].value.live_history.after,2);h.poll();assert.match(h.requests.at(-1).url,/after=2/);
 }finally{h.restore();}
});
