// Tool V8 compatibility checks only. No Node module loader, JSX, React or DOM.
function runEnergyModelSuites(sources) {
  const strip = source => source.replace(/^import .*;\r?\n/mg, "").replace(/^export /mg, "");
  const base = 'infra/frontend/src/features/energy/energyBalance.mjs';
  const fixture = sources['infra/frontend/tests/fixtures/energy_balance_v1.json'];
  const same = (a,b) => Object.is(a,b) || (a && b && typeof a === 'object' && typeof b === 'object'
    && Array.isArray(a) === Array.isArray(b) && Object.keys(a).length === Object.keys(b).length
    && Object.keys(a).every(k => Object.hasOwn(b,k) && same(a[k],b[k])));
  const assert = {
    equal(a,b) { if (!Object.is(a,b)) throw Error(`Expected ${String(b)}, received ${String(a)}`); },
    deepEqual(a,b) { if (!same(a,b)) throw Error('Deep equality failed'); },
    ok(v) { if (!v) throw Error('Expected truthy value'); },
    throws(fn) { let threw=false; try { fn(); } catch { threw=true; } if (!threw) throw Error('Expected exception'); },
    match(v,p) { if (!p.test(v)) throw Error('Pattern did not match'); },
  };
  function run(models, tests, references=false) {
    const results=[];
    const test = (name,fn) => {
      try {
        const value=fn();
        if (value && typeof value.then === 'function') throw Error('Async tests unsupported');
        results.push({name,ok:true});
      } catch (error) { results.push({name,ok:false,error:String(error.message)}); }
    };
    let code = strip(sources[tests]);
    if (tests === 'infra/frontend/tests/energy-power.test.mjs') code=code.replace(/^const powerReferences = .*;\r?$/m, 'const powerReferences = '+JSON.stringify(JSON.parse(sources['infra/frontend/tests/fixtures/energy_power_v1.json'])))+';';
    if (tests === 'infra/frontend/tests/energy-storage.test.mjs') code=code.replace(/^const storageReferences = .*;\r?$/m, 'const storageReferences = '+sources['infra/frontend/tests/fixtures/energy_storage_v1.json']+';');
    if (tests === 'infra/frontend/tests/energy-readiness.test.mjs') code=code.replace(/^const readinessReferences = .*;\r?$/m, 'const readinessReferences = '+sources['infra/frontend/tests/fixtures/energy_readiness_v1.json']+';');
    if (references) code = code.replace(/^const references = .*;\r?$/m, 'const references = '+fixture+';');
    // The only cloned inputs here are JSON wire fixtures. This adapter deliberately
    // drops WeakMap receipt identity, as structuredClone of those wire objects does.
    const cloneWire = value => JSON.parse(JSON.stringify(value));
    new Function('assert','test','structuredClone',models.map(n => strip(sources[n])).join('\n')+'\n'+code)(assert,test,cloneWire);
    return {tests:results.length,failures:results.filter(v=>!v.ok).length,errors:0,skipped:0,cases:results};
  }
  const powerModel='infra/frontend/src/features/energy/energyPowerModel.mjs';
  const powerFixture=JSON.parse(sources['infra/frontend/tests/fixtures/energy_power_v1.json']);
  const profiles = {
    shared_balance:run([base],'infra/frontend/tests/energy-balance.test.mjs',true),
    home:run(['infra/frontend/src/observationClock.mjs',base,powerModel,'infra/frontend/src/features/home/energyFlowModel.mjs'],'infra/frontend/tests/home-energy-flow.test.mjs'),
    power:run(['infra/frontend/src/observationClock.mjs',base,powerModel,'infra/frontend/src/features/home/energyFlowModel.mjs'],'infra/frontend/tests/energy-power.test.mjs'),
    storage:run(['infra/frontend/src/observationClock.mjs',base,powerModel,'infra/frontend/src/features/home/energyFlowModel.mjs'],'infra/frontend/tests/energy-storage.test.mjs'),
    readiness:run(['infra/frontend/src/observationClock.mjs','infra/frontend/src/features/energy/energyReadinessModel.mjs'],'infra/frontend/tests/energy-readiness.test.mjs'),
    history:run([base,'infra/frontend/src/features/powerWall/energyHistoryModel.mjs'],'infra/frontend/tests/energy-history.test.mjs'),
    site:run([base,'infra/frontend/src/features/energy/energySiteModel.mjs','infra/frontend/tests/fixtures/energySiteFixture.mjs'],'infra/frontend/tests/energy-site.test.mjs'),
    p1_live:run(['infra/frontend/src/features/utility/p1LiveModel.mjs'],'infra/frontend/tests/p1-live.test.mjs'),
  };
  const parity = new Function('references',strip(sources[base])+'\nreturn references.cases.map(c=>({id:c.id,result:energyBalance(c.input)}));')(JSON.parse(fixture));
  const pipeline = new Function(strip(sources[base])+'\n'+strip(sources['infra/frontend/src/features/energy/energySiteModel.mjs'])+'\nreturn energySiteModel;')();
  const sitePayloads = JSON.parse(sources['site-service-fixtures.json']);
  const sitePipeline = sitePayloads.cases.map(c => {
    const actual=pipeline(c.payload);
    return {id:c.id,ok:same(actual.house,c.expected_house) && same(actual.grid,c.expected_grid),actual};
  });
  const powerPipelineModel = new Function('mark',strip(sources['infra/frontend/src/observationClock.mjs'])+'\n'+strip(sources[powerModel])+'\nreturn (payload,now)=>{markObservationReceived(payload,0,100);return energyPowerModel(payload,now);};')();
  const powerPipeline=JSON.parse(sources['power-service-fixtures.json']).cases.map(c=>{const actual=powerPipelineModel(c.payload,c.monotonic_now);return {id:c.id,ok:same(actual,c.expected),actual};});
  const powerParity = new Function('references',strip(sources['infra/frontend/src/observationClock.mjs'])+'\n'+strip(sources[powerModel])+'\n'+strip(sources['infra/frontend/tests/energy-power.test.mjs']).split('for (const reference of powerReferences.cases)')[0].replace(/^const powerReferences = .*;\r?$/m,'const powerReferences = references;')+'\nreturn powerReferences.cases.map(c=>({id:c.id,result:powerBalance(powerReferenceInput(c),c.elapsed_seconds)}));')(powerFixture);
  const storageParity = new Function('references',strip(sources['infra/frontend/src/observationClock.mjs'])+'\n'+strip(sources[powerModel])+'\n'+strip(sources['infra/frontend/tests/energy-storage.test.mjs']).split('for (const reference of storageReferences.cases)')[0].replace(/^const storageReferences = .*;\r?$/m,'const storageReferences = references;')+'\nreturn storageReferences.cases.map(c=>({id:c.id,result:powerBalance(storageReferenceInput(c),c.elapsed_seconds)}));')(JSON.parse(sources['infra/frontend/tests/fixtures/energy_storage_v1.json']));
  const storagePipeline=JSON.parse(sources['storage-service-fixtures.json']).cases.map(c=>{const actual=powerPipelineModel(c.payload,c.monotonic_now);return {id:c.id,ok:same(actual,c.expected),actual};});
  const readinessPipelineModel=new Function(strip(sources['infra/frontend/src/observationClock.mjs'])+'\n'+strip(sources['infra/frontend/src/features/energy/energyReadinessModel.mjs'])+'\nreturn payload=>{markObservationReceived(payload,0,100);return energyReadinessModel(payload,100);};')();
  const readinessPipeline=JSON.parse(sources['infra/frontend/tests/fixtures/energy_readiness_v1.json']).cases.map(c=>{const actual=readinessPipelineModel(c.payload);return {id:c.id,ok:Object.entries(c.expected).every(([k,v])=>same(actual[k],v)),actual};});
  return {sitePipeline,powerPipeline,powerParity,storageParity,storagePipeline,readinessPipeline,engine:'functions.exec V8 evaluator; not Node/JSX/React/build',
    adaptations:['strip ESM import/export; inject JSON fixture in place of node:fs read',
      'synchronous test/assert compatibility methods', 'structuredClone adapter for JSON wire fixtures only'],
    profiles, parity, ok:Object.values(profiles).every(p=>p.tests>0 && p.failures===0) && sitePipeline.every(c=>c.ok) && powerPipeline.every(c=>c.ok) && storagePipeline.every(c=>c.ok) && readinessPipeline.every(c=>c.ok)};
}
