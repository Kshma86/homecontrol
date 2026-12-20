const {chromium}=require('/tools/node_modules/playwright-core');const assert=require('assert/strict'),fs=require('fs');const uuid=require('crypto').randomUUID;
const base=process.env.LAB_URL,C='/api/utility/energy-cost';
const report={ok:false,lab_only:true,synthetic_prices_and_p1:true,production_changed:false,full_built_frontend:true,static_injection:false,cost_api_injection:false,non_cost_gets_proxied_to_live:true,transport_failure_injected:true,viewports:[]};
(async()=>{
const browser=await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,env:{...process.env,XDG_CONFIG_HOME:'/tmp/xdg-config',XDG_CACHE_HOME:'/tmp/xdg-cache'},args:['--no-sandbox','--disable-dev-shm-usage']});
try{
 for(const width of [1440,390]){
  const context=await browser.newContext({viewport:{width,height:1000},timezoneId:'Europe/Budapest',serviceWorkers:'block'});
  const page=await context.newPage();const errors=[],httpErrors=[],shutdownHttpErrors=[],blockedWrites=[];let costCalls=0,phaseEnded=false;
  page.on('pageerror',e=>errors.push(e.message));page.on('response',r=>{if(r.status()>=400)(phaseEnded?shutdownHttpErrors:httpErrors).push({path:new URL(r.url()).pathname,status:r.status()});});
  await page.route('**/*',async route=>{
   const request=route.request(),u=new URL(request.url());
   if(u.origin!==base)return route.abort();
   if(u.pathname.startsWith(C)){costCalls++;return route.continue();}
   if(!['GET','HEAD'].includes(request.method())){blockedWrites.push(u.pathname);return route.abort();}
   if(u.pathname.startsWith('/api/')){const response=await route.fetch({url:'http://127.0.0.1:3000'+u.pathname+u.search});return route.fulfill({response});}
   return route.continue();
  });
  await page.clock.install();
  await page.goto(base+'/#utility',{waitUntil:'domcontentloaded'});
  const panel=page.locator('details.energy-cost');await panel.locator(':scope > summary').waitFor({timeout:30000});assert.equal(costCalls,0);
  await panel.locator(':scope > summary').click();await panel.getByLabel('Szerződés azonosítója',{exact:true}).waitFor();
  const id='synthetic-ui-'+width,path=base+C+'/contracts/'+id;
  await panel.getByLabel('Szerződés azonosítója',{exact:true}).fill(id);
  await panel.getByRole('button',{name:'Szerződés betöltése',exact:true}).click();
  await panel.getByText('Aktuális mentett verzió: még nincs.',{exact:false}).waitFor();
  for(const name of ['Pénznem','Teljes időszak fix díja'])assert.equal(await panel.getByLabel(name,{exact:true}).inputValue(),'');
  await panel.getByLabel('Elszámolási mód',{exact:true}).selectOption('gross_interval');
  await panel.getByLabel('Pénznem',{exact:true}).fill('HUF');await panel.getByLabel('Pénzösszeg tizedesjegyei',{exact:true}).selectOption('2');
  await panel.getByLabel('Kerekítés',{exact:true}).selectOption('half_up');
  await panel.getByLabel('Időszak kezdete',{exact:true}).fill('2026-12-02T10:00:00Z');await panel.getByLabel('Időszak vége',{exact:true}).fill('2026-12-02T10:00:20Z');
  await panel.getByLabel('Teljes időszak fix díja',{exact:true}).fill('0');await panel.getByLabel('Egyéb díjak lefedettsége',{exact:true}).selectOption('complete');
  await panel.getByRole('button',{name:'Díjszakasz hozzáadása',exact:true}).click();
  await panel.getByLabel('Szakasz 1 import egységára',{exact:true}).fill('40');await panel.getByLabel('Szakasz 1 export egységára',{exact:true}).fill('10');
  await panel.getByLabel('Ármódosítás indoka',{exact:true}).fill('Szintetikus böngészős referencia');
  const save=panel.getByRole('button',{name:'Új árverzió mentése',exact:true}),estimate=panel.getByRole('button',{name:'Költségbecslés számítása',exact:true});
  await save.click();await panel.getByText('A(z) 1. árverzió mentve.',{exact:true}).waitFor();
  await panel.getByLabel('P1-adatforrás',{exact:true}).selectOption('esp-p1-1');await panel.getByLabel('Mérési adatútvonal',{exact:true}).selectOption('raw_p1');
  const result=panel.getByRole('region',{name:'Költségbecslés eredménye'});
  await estimate.click();await result.getByText('75,00 HUF',{exact:true}).first().waitFor();
  await result.screenshot({path:`/output/gross-${width}.png`});
  await panel.getByLabel('Szakasz 1 import egységára',{exact:true}).fill('42');assert.equal(await result.count(),0);assert.equal(await estimate.isDisabled(),true);
  let response=await page.request.get(path),state=await response.json();const doc=structuredClone(state.latest.document);doc.revision=2;doc.settlement_mode='net_period';doc.fixed_charge='5';
  response=await page.request.post(path,{headers:{Origin:base,'X-HC-Cost-Editor':'1'},data:{expected_revision:1,document:doc,reason:'Párhuzamos szintetikus változat',request_id:uuid()}});assert.equal(response.status(),200);
  await panel.getByLabel('Ármódosítás indoka',{exact:true}).fill('Helyi ütközési próba');await save.click();
  await panel.getByRole('alert').filter({hasText:'közben megváltozott'}).waitFor();assert.equal(await panel.getByLabel('Szakasz 1 import egységára',{exact:true}).inputValue(),'42');
  page.once('dialog',d=>d.dismiss());await panel.getByRole('button',{name:'Árverziók újratöltése',exact:true}).click();assert.equal(await panel.getByLabel('Szakasz 1 import egységára',{exact:true}).inputValue(),'42');
  page.once('dialog',d=>d.accept());await panel.getByRole('button',{name:'Árverziók újratöltése',exact:true}).click();
  await page.waitForFunction(()=>document.querySelector('input[aria-label="Teljes időszak fix díja"]')?.value==='5');
  assert.equal(await panel.getByLabel('Elszámolási mód',{exact:true}).inputValue(),'net_period');
  await panel.getByLabel('Teljes időszak fix díja',{exact:true}).fill('10');await panel.getByLabel('Ármódosítás indoka',{exact:true}).fill('Elveszett válasz próbája');
  let lost=false,requestId;
  const lostReply=async route=>{
   if(route.request().method()==='POST'&&!lost){lost=true;requestId=route.request().postDataJSON().request_id;const actual=await route.fetch();assert.equal(actual.status(),200);return route.abort();}
   return route.continue();
  };
  await page.route(path,lostReply);await save.click();await panel.getByRole('alert').waitFor();await page.unroute(path,lostReply);await save.click();
  await panel.getByText('A(z) 3. árverzió mentve.',{exact:true}).waitFor();
  state=await (await page.request.get(path)).json();assert.equal(state.history.snapshots.length,3);assert.equal(state.latest.request_id,requestId);
  await estimate.click();await result.getByText('70,00 HUF',{exact:true}).first().waitFor();
  await panel.getByLabel('Mérési adatútvonal',{exact:true}).selectOption('daily_artifacts');assert.equal(await result.count(),0);
  const catalogue=page.waitForResponse(r=>new URL(r.url()).pathname===C+'/p1-days/catalogue');
  await panel.getByRole('button',{name:'Napi adatváltozatok betöltése',exact:true}).click();const choices=(await (await catalogue).json()).catalogue.artifacts;
  const daily=panel.getByLabel('Napi adat 2026-12-02',{exact:true});await daily.waitFor();assert.equal(await daily.inputValue(),'');assert.equal(choices.length,2);
  await estimate.click();await result.getByRole('heading',{name:'Részleges / hiányos költségbecslés',exact:true}).waitFor();
  assert.equal(await result.getByText('70,00 HUF',{exact:true}).count(),0);await result.screenshot({path:`/output/partial-${width}.png`});
  const archiveTools=panel.getByRole('region',{name:'Költségbecslések archívuma',exact:true});
  const archiveSave=archiveTools.getByRole('button',{name:'Költségbecslés archiválása',exact:true});
  await archiveTools.getByLabel('Archiválás indoka',{exact:true}).fill('Hiányos napi referencia');
  await archiveSave.click();await archiveTools.getByText('A költségbecslés archiválva. Az előnézet ettől külön marad.',{exact:true}).waitFor();
  const archived=archiveTools.getByRole('region',{name:'Archivált költségbecslés',exact:true});
  await archived.getByText('Nincs adat',{exact:true}).first().waitFor();assert.equal(await archived.getByText('70,00 HUF',{exact:true}).count(),0);
  await daily.selectOption(choices[0].sha256);assert.equal(await result.count(),0);await estimate.click();await result.getByText('70,00 HUF',{exact:true}).first().waitFor();
  await result.screenshot({path:`/output/net-daily-${width}.png`});
  // Save through the UI, deliberately lose the successful HTTP reply, retry
  // the same UUID, then assert a single complete archive plus the partial one.
  await archiveTools.getByLabel('Archiválás indoka',{exact:true}).fill('Teljes napi referencia');
  let archiveLost=false,archiveRequestId;
  const archiveLostReply=async route=>{
   if(route.request().method()==='POST'&&!archiveLost){archiveLost=true;archiveRequestId=route.request().postDataJSON().request_id;const actual=await route.fetch();assert.equal(actual.status(),200);return route.abort();}
   return route.continue();
  };
  await page.route(path+'/archives',archiveLostReply);await archiveSave.click();await archiveTools.getByRole('alert').waitFor();
  await page.unroute(path+'/archives',archiveLostReply);await archiveSave.click();
  await archived.getByText('70,00 HUF',{exact:true}).first().waitFor();
  await archived.getByText(/Archiválva:/).waitFor();assert.equal(await archived.getByText(/Nincs archiválva/).count(),0);
  const headers={Origin:base,'X-HC-Cost-Editor':'1'};
  let archiveHistory=(await (await page.request.post(path+'/archives/history',{headers,data:{limit:100,before:null}})).json()).history;
  assert.equal(archiveHistory.records.length,2);
  const completeMeta=archiveHistory.records.find(r=>r.reason==='Teljes napi referencia');
  const complete=(await (await page.request.get(path+'/archives/'+completeMeta.result_id)).json()).archive;
  assert.equal(complete.request_id,archiveRequestId);
  await archived.getByRole('button',{name:'Mentett eredmény visszaellenőrzése',exact:true}).click();
  await archived.getByText(/A visszaellenőrzés egyezik/).waitFor();
  await archived.screenshot({path:`/output/archive-${width}.png`});
  // More than one history page, seeded via the actual API (no response fixture).
  for(let i=0;i<23;i++){
   const payload={preview_request:complete.document.request,expected_fingerprint:complete.document.fingerprint,request_id:uuid(),reason:'Lapozási referencia '+i};
   assert.equal((await page.request.post(path+'/archives',{headers,data:payload})).status(),200);
  }
  await page.clock.fastForward(61001);await result.getByText('70,00 HUF',{exact:true}).first().waitFor();
  await page.evaluate(()=>document.documentElement.setAttribute('data-theme','light'));
  await result.screenshot({path:`/output/net-light-${width}.png`});
  await panel.getByLabel('Számítás árverziója',{exact:true}).selectOption('1');await panel.getByLabel('Mérési adatútvonal',{exact:true}).selectOption('raw_p1');
  await estimate.click();await result.getByText('75,00 HUF',{exact:true}).first().waitFor();
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),false);
  await panel.getByRole('heading',{name:'Árverziók · '+id,exact:true}).scrollIntoViewIfNeeded();await page.screenshot({path:`/output/editor-${width}.png`});
  await page.clock.fastForward(61001);await panel.getByText('A P1-előnézet elavult; számold újra.',{exact:true}).waitFor();assert.equal(await result.count(),0);
  // Saved result survives current raw-preview expiry and a complete browser reload.
  await archived.getByText('70,00 HUF',{exact:true}).first().waitFor();
  await page.reload({waitUntil:'domcontentloaded'});await panel.locator(':scope > summary').click();
  await panel.getByLabel('Szerződés azonosítója',{exact:true}).fill(id);
  await panel.getByRole('button',{name:'Szerződés betöltése',exact:true}).click();
  await panel.getByRole('heading',{name:'Árverziók · '+id,exact:true}).waitFor();
  await archiveTools.getByRole('button',{name:'Archívum frissítése',exact:true}).click();
  await archiveTools.getByRole('button',{name:'Korábbi mentett eredmények',exact:true}).waitFor();
  assert.equal(await archiveTools.getByRole('button',{name:/Mentett eredmény megnyitása:/}).count(),20);
  await archiveTools.getByRole('button',{name:'Korábbi mentett eredmények',exact:true}).click();
  await archiveTools.getByRole('button',{name:'Mentett eredmény megnyitása: Teljes napi referencia',exact:true}).waitFor();
  assert.equal(await archiveTools.getByRole('button',{name:/Mentett eredmény megnyitása:/}).count(),25);
  await archiveTools.getByRole('button',{name:'Mentett eredmény megnyitása: Teljes napi referencia',exact:true}).click();
  await archived.getByText('70,00 HUF',{exact:true}).first().waitFor();
  await archived.getByRole('button',{name:'Mentett eredmény visszaellenőrzése',exact:true}).click();
  await archived.getByText(/A visszaellenőrzés egyezik/).waitFor();
  await archived.screenshot({path:`/output/archive-restored-${width}.png`});
  // An archive reason draft participates in the existing contract discard prompt.
  await archiveTools.getByLabel('Archiválás indoka',{exact:true}).fill('Félbehagyott archiválás');
  await panel.getByLabel('Szerződés azonosítója',{exact:true}).fill(id+'-other');
  page.once('dialog',d=>d.dismiss());await panel.getByRole('button',{name:'Szerződés betöltése',exact:true}).click();
  await panel.getByRole('heading',{name:'Árverziók · '+id,exact:true}).waitFor();
  page.once('dialog',d=>d.accept());await panel.getByRole('button',{name:'Szerződés betöltése',exact:true}).click();
  await panel.getByRole('heading',{name:'Árverziók · '+id+'-other',exact:true}).waitFor();
  await archiveTools.getByRole('button',{name:'Archívum frissítése',exact:true}).click();
  await archiveTools.getByText('Még nincs archivált költségbecslés ehhez a szerződéshez.',{exact:true}).waitFor();
  assert.deepEqual(errors,[]);assert.deepEqual(blockedWrites.filter(p=>p!=='/api/page-usage/event'),[]);
  assert.deepEqual(httpErrors.filter(e=>e.path!=='/api/ai/status'&&!(e.path===C+'/contracts/'+id&&e.status===409)),[]);
  response=await page.request.post(path,{data:{}});assert.equal(response.status(),403);
  report.viewports.push({width,lazy_capability:true,no_price_defaults:true,save:true,gross_75:true,net_70:true,
   conflict_preserves_local:true,reload_cancel_and_accept:true,lost_reply_idempotent:true,history_versions:3,
   explicit_day_selection:true,missing_total_not_zero:true,archive_ui_partial_save:true,archive_ui_lost_reply_idempotent:true,archive_ui_history_pages:2,archive_ui_history_records:25,archive_ui_read_verify_reload:true,archive_draft_discard_prompt:true,archive_contract_scope:true,old_version_gross_reproducible:true,raw_expiry_clears:true,pinned_daily_not_time_expired:true,no_overflow:true,javascript_errors:errors,http_errors:httpErrors,shutdown_http_errors:shutdownHttpErrors});
  phaseEnded=true;await page.unrouteAll({behavior:'ignoreErrors'});await context.close();
 }
 report.ok=true;
}catch(error){report.error=error.stack;process.exitCode=1;}
finally{await browser.close();fs.writeFileSync('/output/browser.json',JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify({ok:report.ok,error:report.error,viewports:report.viewports.map(v=>v.width)}));}
})();
