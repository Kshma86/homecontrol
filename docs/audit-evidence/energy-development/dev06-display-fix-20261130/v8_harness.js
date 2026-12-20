// Selected real model suites under tool V8. Not Node/React/JSX/build.
function checkDisplayFix(sources) {
  const strip=s=>s.replace(/^import .*;\r?\n/mg,"").replace(/^export /mg,"");
  const same=(a,b)=>Object.is(a,b)||(a&&b&&typeof a==='object'&&typeof b==='object'&&Array.isArray(a)===Array.isArray(b)&&Object.keys(a).length===Object.keys(b).length&&Object.keys(a).every(k=>Object.hasOwn(b,k)&&same(a[k],b[k])));
  const assert={equal(a,b){if(!Object.is(a,b))throw Error(`Expected ${b}, received ${a}`);},deepEqual(a,b){if(!same(a,b))throw Error('Deep equality failed');},ok(v){if(!v)throw Error('Expected truthy');},match(v,p){if(!p.test(v))throw Error('Pattern mismatch');}};
  const models=['infra/frontend/src/observationClock.mjs','infra/frontend/src/features/energy/energyBalance.mjs','infra/frontend/src/features/energy/energyPowerModel.mjs','infra/frontend/src/features/home/energyFlowModel.mjs'];
  const profiles={};
  for (const name of ['home-energy-flow','energy-power','energy-storage']) {
    const cases=[];const test=(name,fn)=>{try{const value=fn();if(value?.then)throw Error('Async unsupported');cases.push({name,ok:true});}catch(error){cases.push({name,ok:false,error:String(error.message)});}};
    let code=strip(sources[`infra/frontend/tests/${name}.test.mjs`]);
    for(const [variable,file] of [['powerReferences','energy_power_v1'],['storageReferences','energy_storage_v1']])
      code=code.replace(new RegExp('^const '+variable+' = .*;\\r?$','m'),'const '+variable+' = '+sources[`infra/frontend/tests/fixtures/${file}.json`]+';');
    new Function('test','assert','structuredClone',models.map(n=>strip(sources[n])).join('\n')+'\n'+code)(test,assert,v=>JSON.parse(JSON.stringify(v)));
    profiles[name]={tests:cases.length,failures:cases.filter(c=>!c.ok).length,cases};
  }
  return {engine:'functions.exec V8 evaluator; not Node/React/JSX/build',adaptations:['ESM import/export strip','JSON fixture injection','synchronous test/assert and JSON-wire clone adapters'],profiles,tests:Object.values(profiles).reduce((n,p)=>n+p.tests,0),ok:Object.values(profiles).every(p=>p.tests>0&&p.failures===0)};
}
