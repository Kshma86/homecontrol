// Tool V8 compatibility checks only; not Node/React/build.
function checkLabels(sources) {
 const strip=s=>s.replace(/^import .*;\r?\n/mg,"").replace(/^export /mg,"");
 const same=(a,b)=>Object.is(a,b)||(a&&b&&typeof a==='object'&&typeof b==='object'&&Object.keys(a).length===Object.keys(b).length&&Object.keys(a).every(k=>Object.hasOwn(b,k)&&same(a[k],b[k])));
 const assert={equal(a,b){if(!Object.is(a,b))throw Error(`Expected ${b}, received ${a}`);},ok(v){if(!v)throw Error('Expected truthy');}};
 const cases=[];const test=(name,fn)=>{try{fn();cases.push({name,ok:true});}catch(e){cases.push({name,ok:false,error:String(e.message)});}};
 const code=strip(sources.tests).replace(/^const readinessReferences = .*;\r?$/m,'const readinessReferences = '+sources.fixture+';');
 const models=strip(sources.clock)+'\n'+strip(sources.model);
 new Function('test','assert','structuredClone',models+'\n'+code)(test,assert,v=>JSON.parse(JSON.stringify(v)));
 const model=new Function(models+'\nreturn payload=>{markObservationReceived(payload,0,100);return energyReadinessModel(payload,100);};')();
 const pipeline=JSON.parse(sources.fixture).cases.map(c=>{const actual=model(c.payload);return {id:c.id,ok:Object.entries(c.expected).every(([k,v])=>same(actual[k],v))};});
 return {engine:'functions.exec V8; not Node/React/build',adaptations:['ESM strip, JSON fixture injection, synchronous test/assert, JSON-wire clone'],tests:cases.length,cases,payload_cases:pipeline.length,pipeline,ok:cases.every(c=>c.ok)&&pipeline.every(c=>c.ok)};
}
