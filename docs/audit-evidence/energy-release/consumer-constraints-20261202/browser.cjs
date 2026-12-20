const {chromium}=require('/tools/node_modules/playwright-core');
const fs=require('fs');const assert=require('assert/strict');
const base=process.env.LAB_URL;
const report={ok:false,lab_only:true,synthetic_devices:true,fixed_clock:true,
  api_injection:false,static_injection:false,non_editor_gets_proxied_to_live:true,full_candidate_frontend:true,network_failure_injected:true,
  production_changed:false,viewports:[]};
const browserMain=async()=>{
 const browser=await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,
  env:{...process.env,XDG_CONFIG_HOME:'/tmp/xdg-config',XDG_CACHE_HOME:'/tmp/xdg-cache'},
  args:['--no-sandbox','--disable-dev-shm-usage']});
 try {
  for(const [width,id,meter] of [[1440,1,866],[390,2,867]]) {
   const page=await browser.newPage({viewport:{width,height:1000},serviceWorkers:'block',timezoneId:'Europe/Budapest'});const errors=[];const writes=[];
   await page.clock.install();
   page.on('pageerror',error=>errors.push(String(error)));
   page.on('dialog',dialog=>dialog.accept());
   await page.route('**/*',route=>{
    const r=route.request(),u=new URL(r.url());
    if(u.origin!==new URL(base).origin)return route.abort();
    if(['GET','HEAD'].includes(r.method()) && u.pathname.startsWith('/api/') && !u.pathname.startsWith('/api/power-wall/consumer-profiles')) return (async()=>{const response=await route.fetch({url:'http://127.0.0.1:3000'+u.pathname+u.search});return route.fulfill({response});})();
    if(!['GET','HEAD'].includes(r.method())) {
     if(u.pathname==='/api/page-usage/event')return route.abort();
     assert.equal(r.method(),'POST');assert.match(u.pathname,/^\/api\/power-wall\/consumer-profiles\/\d+\/constraints(\/simulate)?$/);
     writes.push(u.pathname);
    }
    return route.continue();
   });
   await page.goto(base+'/#power-wall',{waitUntil:'domcontentloaded'});
   const profiles=page.locator('details.consumer-profiles');await profiles.locator(':scope > summary').click();
   const card=page.getByRole('article',{name:`Labor aljzat ${width}`,exact:true});
   await card.locator('summary').click();
   const editor=card.getByRole('region',{name:'Fogyasztói korláttervezet'});
   async function fill(panel) {
    const fields={
     'Minimális bekapcsolási idő (mp)':'60','Maximális bekapcsolási idő (mp)':'3600',
     'Minimális kikapcsolási idő (mp)':'60','Maximális kikapcsolási idő (mp)':'7200',
     'Szükséges futásidő (mp)':'600','Legkorábbi indítás (ISO idő, időzónával)':'2026-12-02T10:00:00Z',
     'Befejezési határidő (ISO idő, időzónával)':'2026-12-02T12:00:00Z',
     'Visszaigazolás időkorlátja (mp)':'10','Módosítás indoka':'Böngészős laborpróba',
    };
    for(const [label,value] of Object.entries(fields))await panel.getByLabel(label,{exact:true}).fill(value);
    for(const [label,value]of [['Indítható','true'],['Leállítható','true'],['Megszakítható','false']])
      await panel.getByLabel(label,{exact:true}).selectOption(value);
   }
   const save=editor.getByRole('button',{name:'Tervezet mentése',exact:true});
   const check=editor.getByRole('button',{name:'Időzítés ellenőrzése',exact:true});
   await fill(editor);await save.click();
   await editor.getByText('A(z) 1. tervezetverzió mentve.',{exact:true}).waitFor();
   const path=`${base}/api/power-wall/consumer-profiles/${id}/constraints`;
   await editor.getByLabel('Tervezett indítás',{exact:true}).fill('2026-12-02T10:01:00Z');
   await editor.getByLabel('Tervezett futásidő',{exact:true}).fill('600');
   await check.click();await editor.getByText('Az időzítés a vizsgált korlátokkal teljesíthető.',{exact:true}).waitFor();
   await editor.getByLabel('Prioritás (0–100)',{exact:true}).fill('5');
   assert.equal(await check.isDisabled(),true);
   assert.equal(await editor.getByText('Az időzítés a vizsgált korlátokkal teljesíthető.',{exact:true}).count(),0);
   await editor.getByLabel('Módosítás indoka',{exact:true}).fill('Második verzió');await save.click();
   await editor.getByText('A(z) 2. tervezetverzió mentve.',{exact:true}).waitFor();
   let state=await (await page.request.get(path)).json();const document=structuredClone(state.latest.document);
   document.priority=15;
   let response=await page.request.post(path,{headers:{'X-HC-Constraint-Editor':'1','Origin':base},data:{expected_revision:2,
    document,reason:'Párhuzamos másik szerkesztő',request_id:crypto.randomUUID()}});
   assert.equal(response.status(),200);
   await editor.getByLabel('Prioritás (0–100)',{exact:true}).fill('8');
   await editor.getByLabel('Módosítás indoka',{exact:true}).fill('Helyi változtatás');await save.click();
   await editor.getByRole('alert').filter({hasText:'közben megváltozott'}).waitFor();
   assert.equal(await editor.getByLabel('Prioritás (0–100)',{exact:true}).inputValue(),'8');
   await editor.getByRole('button',{name:'Tervezet újratöltése',exact:true}).click();
   await page.waitForFunction(()=>[...document.querySelectorAll('input')].some(e=>e.value==='15'));
   assert.equal(await editor.getByLabel('Prioritás (0–100)',{exact:true}).inputValue(),'15');
   // Real server commits, but the client loses the reply. Retry must not append twice.
   await editor.getByLabel('Prioritás (0–100)',{exact:true}).fill('20');
   await editor.getByLabel('Módosítás indoka',{exact:true}).fill('Elveszett válasz próbája');
   let intercepted=false,requestId;
   const lostReply=async route=>{
    if(route.request().method()==='POST'&&!intercepted) {
     intercepted=true;requestId=route.request().postDataJSON().request_id;
     const committed=await route.fetch();assert.equal(committed.status(),200);return route.abort();
    }
    return route.continue();
   };
   await page.route(path,lostReply);await save.click();await editor.getByRole('alert').waitFor();
   await page.unroute(path,lostReply);await save.click();
   await editor.getByText('A(z) 4. tervezetverzió mentve.',{exact:true}).waitFor();
   state=await (await page.request.get(path)).json();assert.equal(state.history.revisions.length,4);
   assert.equal(state.latest.request_id,requestId);assert.equal(state.latest.energy_control_approved,false);
   assert.equal(state.latest.can_issue_energy_commands,false);
   await check.click();await editor.getByText('Az időzítés a vizsgált korlátokkal teljesíthető.',{exact:true}).waitFor();
   await editor.screenshot({path:`/output/editor-${width}.png`});
   await page.clock.fastForward(31001);
   await editor.getByText('Az ellenőrzés elévült; futtasd újra a szimulációt.',{exact:true}).waitFor();
   const meterCard=page.getByRole('article',{name:`Kazán labor ${width}`,exact:true});
   await meterCard.locator('summary').click();
   const meterEditor=meterCard.getByRole('region',{name:'Fogyasztói korláttervezet'});
   await fill(meterEditor);await meterEditor.getByRole('button',{name:'Tervezet mentése',exact:true}).click();
   await meterEditor.getByText('A(z) 1. tervezetverzió mentve.',{exact:true}).waitFor();
   await meterEditor.getByLabel('Tervezett indítás',{exact:true}).fill('2026-12-02T10:01:00Z');
   await meterEditor.getByLabel('Tervezett futásidő',{exact:true}).fill('600');
   await meterEditor.getByRole('button',{name:'Időzítés ellenőrzése',exact:true}).click();
   await meterEditor.getByText('A terv nem teljesíthető.',{exact:true}).waitFor();
   await meterEditor.getByText('Az eszköz nem kapcsolható; csak mérésre használható.',{exact:true}).waitFor();
   await meterEditor.screenshot({path:`/output/meter-${width}.png`});
   await page.evaluate(()=>document.documentElement.setAttribute('data-theme','light'));
   await editor.screenshot({path:`/output/editor-light-${width}.png`});
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
   assert.deepEqual(errors,[]);
   response=await page.request.post(path,{data:{}});assert.equal(response.status(),403);
   report.viewports.push({width,save:true,simulation:true,stale_result_cleared:true,
    conflict_preserved_local_values:true,lost_reply_idempotent:true,meter_blocked:true,expired_result_cleared:true,
    no_overflow:true,theme_screenshots:['dark','light'],javascript_errors:errors,lab_writes:writes.length});
   await page.close();
  }
  report.ok=true;
 } finally {await browser.close();fs.writeFileSync('/output/browser.json',JSON.stringify(report,null,2)+'\n');}
};
browserMain().catch(error=>{console.error(error);process.exit(1);});
