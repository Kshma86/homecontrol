import test from 'node:test';
import assert from 'node:assert/strict';
import {energyBuckets,energyLinePath} from '../src/features/powerWall/energyHistoryModel.mjs';
const data={hours:['a','b','c'],series:[
 {id:'1',role:'consumption',values_kwh:[1,0,null],coverage:[1,1,0]},
 {id:'2',role:'consumption',values_kwh:[2,null,null],coverage:[.5,0,0]},
 {id:'s',role:'production',values_kwh:[4,null,2],coverage:[1,0,.5]},
]};
test('stacked total preserves missing, measured zero, and partial coverage',()=>{
 const b=energyBuckets(data);assert.equal(b[0].consumption.value,3);assert.equal(b[0].consumption.partial,true);
 assert.equal(b[1].consumption.value,0);assert.equal(b[2].consumption.value,null);assert.equal(b[2].consumption.missing,2);
});
test('legend filtering recomputes only selected consumers without changing solar',()=>{
 const b=energyBuckets(data,new Set(['2']));assert.equal(b[0].consumption.value,1);assert.equal(b[0].consumption.partial,false);assert.equal(b[0].production.value,4);
 assert.equal(energyBuckets(data,new Set(['s']))[0].production.value,null);
 assert.equal(energyBuckets(data,new Set(['1','2']))[0].consumption.value,null);
});
test('production line breaks at missing hours and retains known zeros',()=>{
 const b=energyBuckets(data);assert.equal(energyLinePath(b,i=>i,v=>v),'M0.00,4.00 M2.00,2.00');
 b[1].production.value=0;assert.equal(energyLinePath(b,i=>i,v=>v),'M0.00,4.00 L1.00,0.00 L2.00,2.00');
});
test('malformed numeric values never become energy or a zero',()=>{
 const b=energyBuckets({hours:['a'],series:[{id:'x',role:'consumption',values_kwh:['1'],coverage:[1]}]});assert.equal(b[0].consumption.value,null);
});
test('P1 directions are independent overlays and never enter the appliance stack',()=>{
 const source={...data,series:[...data.series,
  {id:'p1-import',role:'grid_import',values_kwh:[10,0,null],coverage:[.5,1,0]},
  {id:'p1-export',role:'grid_export',values_kwh:[0,.5,null],coverage:[1,1,0]},
 ]};
 const b=energyBuckets(source);
 assert.equal(b[0].consumption.value,3);assert.equal(b[0].production.value,4);
 assert.equal(b[0].grid_import.value,10);assert.equal(b[0].grid_import.partial,true);
 assert.equal(b[0].grid_export.value,0);assert.equal(b[0].grid_export.partial,false);
 assert.equal(b[2].grid_import.value,null);
 assert.equal(energyLinePath(b,i=>i,v=>v,'grid_import'),'M0.00,10.00 L1.00,0.00');
 const hidden=energyBuckets(source,new Set(['p1-import']));
 assert.equal(hidden[0].grid_import.value,null);assert.equal(hidden[1].grid_export.value,.5);
 assert.equal(hidden[0].consumption.value,3);
});
test('current-hour details end at the observation time and retain in-progress metadata',()=>{
 const source={hours:['2026-11-16T11:00:00Z','2026-11-16T12:00:00Z'],
  includes_current_hour:true,current_hour:'2026-11-16T12:00:00Z',
  hour_ends:['2026-11-16T12:00:00Z','2026-11-16T12:42:00Z'],series:[]};
 const b=energyBuckets(source);
 assert.equal(b[0].in_progress,false);assert.equal(b[1].in_progress,true);
 assert.equal(b[1].end,'2026-11-16T12:42:00Z');
});


test('calendar day keeps future hours empty without treating them as gaps or zero energy',()=>{
  const data={window:'day',current_hour:'2026-11-16T12:00:00Z',includes_current_hour:true,
    hours:['2026-11-16T11:00:00Z','2026-11-16T12:00:00Z','2026-11-16T13:00:00Z'],
    hour_ends:['2026-11-16T12:00:00Z','2026-11-16T12:42:00Z','2026-11-16T14:00:00Z'],
    series:[{id:'a',role:'consumption',values_kwh:[null,.2,null],coverage:[0,.1,0]},
      {id:'b',role:'grid_export',values_kwh:[null,0,null],coverage:[0,.1,0]}]};
  const buckets=energyBuckets(data);
  assert.equal(buckets[0].consumption.partial,true);
  assert.equal(buckets[1].in_progress,true);
  assert.equal(buckets[1].end,'2026-11-16T12:42:00Z');
  assert.equal(buckets[1].grid_export.value,0);
  assert.equal(buckets[2].future,true);
  assert.deepEqual(buckets[2].consumption,{value:null,partial:false,missing:0});
  assert.equal(buckets[2].segments[0].value,null);
  assert.equal(energyLinePath(buckets,i=>i,v=>v,'grid_export'),'M1.00,0.00');
});
