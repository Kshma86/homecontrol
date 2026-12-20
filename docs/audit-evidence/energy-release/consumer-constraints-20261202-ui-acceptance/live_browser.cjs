const {chromium}=require('/tools/node_modules/playwright-core');
const fs=require('fs'),assert=require('assert/strict');
const base='http://127.0.0.1:3000';
const report={ok:false,live:true,read_only:true,api_injection:false,static_injection:false,proxy:false,production_changed:false,viewports:[],page_errors:[],http_errors:[],blocked_writes:[]};
(async()=>{
const browser=await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,env:{...process.env,XDG_CONFIG_HOME:'/tmp/xdg-config',XDG_CACHE_HOME:'/tmp/xdg-cache'},args:['--no-sandbox','--disable-dev-shm-usage']});
try{
 for(const width of [1440,390]){
  const context=await browser.newContext({viewport:{width,height:1000},timezoneId:'Europe/Budapest',serviceWorkers:'block'});
  let inventoryRequests=0,editorGets=0;
  await context.route('**/*',route=>{
   const r=route.request(),u=new URL(r.url());
   if(u.origin!==base)return route.abort();
   if(!['GET','HEAD'].includes(r.method())){report.blocked_writes.push({path:u.pathname,method:r.method()});return route.abort();}
   if(u.pathname==='/api/power-wall/consumer-profiles')inventoryRequests++;
   if(/^\/api\/power-wall\/consumer-profiles\/\d+\/constraints$/.test(u.pathname))editorGets++;
   return route.continue();
  });
  const page=await context.newPage();page.on('pageerror',e=>report.page_errors.push(e.message));
  page.on('response',r=>{if(r.status()>=400)report.http_errors.push({path:new URL(r.url()).pathname,status:r.status()});});
  await page.goto(base+'/#power-wall',{waitUntil:'domcontentloaded'});
  const list=page.locator('details.consumer-profiles');await list.locator(':scope > summary').waitFor({timeout:30000});
  assert.equal(inventoryRequests,0);assert.equal(editorGets,0);
  const inv=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/power-wall/consumer-profiles');
  await list.locator(':scope > summary').click();const resp=await inv;assert.equal(resp.status(),200);
  const data=await resp.json();assert.equal(data.profiles.length,19);assert.equal(data.constraint_editor.mode,'legacy_shared');
  await page.waitForFunction(()=>document.querySelectorAll('article.consumer-profile').length===19);
  assert.equal(editorGets,0);await list.getByText('Közös HC-kezelői mód:',{exact:false}).waitFor();
  const rows=[];
  for(let i=0;i<19;i++){
   const card=list.locator('article.consumer-profile').nth(i),name=await card.getAttribute('aria-label');
   const next=page.waitForResponse(r=>/^\/api\/power-wall\/consumer-profiles\/\d+\/constraints$/.test(new URL(r.url()).pathname));
   await card.locator(':scope > details > summary').click();const response=await next;
   assert.equal(response.status(),200);assert.equal(response.headers()['cache-control'],'no-store');
   const body=await response.json();assert.equal(body.latest,null);
   const editor=card.getByRole('region',{name:'Fogyasztói korláttervezet'});
   await editor.getByText('Mentett verzió: még nincs',{exact:true}).waitFor();
   assert.equal(await editor.getByRole('button',{name:'Tervezet mentése',exact:true}).isDisabled(),true);
   assert.equal(await editor.getByRole('button',{name:'Időzítés ellenőrzése',exact:true}).isDisabled(),true);
   assert.equal(await editor.getByLabel('Indítható',{exact:true}).inputValue(),'');
   assert.equal(await editor.getByRole('alert').count(),0);
   if(i===0){
    const priority=editor.getByLabel('Prioritás (0–100)',{exact:true});await priority.fill('12');
    await editor.getByLabel('Módosítás indoka',{exact:true}).fill('Helyi megjelenítési próba – nem mentett');
    assert.equal(await editor.getByRole('button',{name:'Tervezet mentése',exact:true}).isEnabled(),true);
    assert.equal(await editor.getByRole('button',{name:'Időzítés ellenőrzése',exact:true}).isDisabled(),true);
    await editor.screenshot({path:`/output/editor-local-${width}.png`});
    page.once('dialog',d=>d.dismiss());await editor.getByRole('button',{name:'Tervezet újratöltése',exact:true}).click();
    assert.equal(await priority.inputValue(),'12');
    const reload=page.waitForResponse(r=>new URL(r.url()).pathname===new URL(response.url()).pathname);
    page.once('dialog',d=>d.accept());await editor.getByRole('button',{name:'Tervezet újratöltése',exact:true}).click();await reload;
    await page.waitForFunction(()=>[...document.querySelectorAll('input[aria-label="Prioritás (0–100)"]')].every(e=>e.value===''));
    await editor.screenshot({path:`/output/editor-empty-${width}.png`});
   }
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),false);
   rows.push({name,editor_status:response.status(),latest:null,save_requires_changes_and_reason:true,simulation_requires_saved_draft:true});
   await card.locator(':scope > details > summary').click();
  }
  await list.getByLabel('Eszköztípus',{exact:true}).selectOption('measurement_only');
  await page.waitForFunction(()=>document.querySelectorAll('article.consumer-profile').length===2);
  await list.getByLabel('Keresés név vagy hely szerint',{exact:true}).fill('KAZÁN');
  await page.waitForFunction(()=>document.querySelectorAll('article.consumer-profile').length===1);
  await list.screenshot({path:`/output/meter-${width}.png`});
  await list.getByLabel('Keresés név vagy hely szerint',{exact:true}).fill('');
  await list.getByLabel('Eszköztípus',{exact:true}).selectOption('switch_candidate');
  await page.waitForFunction(()=>document.querySelectorAll('article.consumer-profile').length===17);
  await list.getByLabel('Eszköztípus',{exact:true}).selectOption('all');
  const refresh=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/power-wall/consumer-profiles');
  await list.getByRole('button',{name:'Profilok frissítése',exact:true}).click();assert.equal((await refresh).status(),200);
  report.viewports.push({width,profiles:rows,lazy_inventory:true,lazy_editors:true,local_edit_and_cancel_reload:true,confirmed_reload_discards_local_values:true,filters:true,search:true,refresh:true,overflow:false});
  await context.close();
 }
 assert.equal(report.page_errors.length,0);
 assert.equal(report.http_errors.filter(e=>e.path!=='/api/ai/status').length,0);
 assert.equal(report.blocked_writes.filter(e=>e.path!=='/api/page-usage/event').length,0);
 report.ok=true;
}catch(e){report.error=e.stack;process.exitCode=1;}
finally{await browser.close();fs.writeFileSync('/output/browser-result.json',JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify({ok:report.ok,error:report.error,viewports:report.viewports.map(v=>v.width),http_errors:report.http_errors,page_errors:report.page_errors}));}
})();
