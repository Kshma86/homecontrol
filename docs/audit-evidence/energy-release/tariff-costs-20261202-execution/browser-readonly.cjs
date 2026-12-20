const {chromium}=require('/tools/node_modules/playwright-core');const assert=require('assert/strict'),fs=require('fs');
const base='http://127.0.0.1:3000',root='/api/utility/energy-cost';
const report={ok:false,live_readonly:true,static_injection:false,api_injection:false,tariff_or_archive_written:false,viewports:[]};
(async()=>{const browser=await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,env:{...process.env,XDG_CONFIG_HOME:'/tmp/xdg-config',XDG_CACHE_HOME:'/tmp/xdg-cache'},args:['--no-sandbox','--disable-dev-shm-usage']});
try{for(const width of [1440,390]){
 const context=await browser.newContext({viewport:{width,height:1000},timezoneId:'Europe/Budapest',serviceWorkers:'block'}),page=await context.newPage();
 const errors=[],blocked=[];page.on('pageerror',e=>errors.push(e.message));
 const contract='__release_readonly_'+width,path=root+'/contracts/'+contract;
 await page.route('**/*',async route=>{const r=route.request(),u=new URL(r.url());
  if(u.origin!==base)return route.abort();
  if(['GET','HEAD'].includes(r.method()))return route.continue();
  if(r.method()==='POST'&&u.pathname===path+'/archives/history'){
   assert.deepEqual(r.postDataJSON(),{limit:20,before:null});return route.continue();
  }
  blocked.push(u.pathname);return route.abort();
 });
 await page.goto(base+'/#utility',{waitUntil:'domcontentloaded'});
 const panel=page.locator('details.energy-cost');await panel.locator(':scope > summary').waitFor({timeout:30000});
 await panel.locator(':scope > summary').click();await panel.getByLabel('Szerződés azonosítója',{exact:true}).waitFor();
 const cap=await (await page.request.get(base+root+'/capabilities')).json();assert.equal(cap.available,true);assert.equal(cap.archive_enabled,true);assert.equal(cap.collection_enabled,false);assert.equal(cap.mode,'legacy_shared');
 await panel.getByLabel('Szerződés azonosítója',{exact:true}).fill(contract);await panel.getByRole('button',{name:'Szerződés betöltése',exact:true}).click();
 await panel.getByText('Aktuális mentett verzió: még nincs.',{exact:false}).waitFor();
 for(const field of ['Pénznem','Teljes időszak fix díja','Időszak kezdete','Időszak vége'])assert.equal(await panel.getByLabel(field,{exact:true}).inputValue(),'');
 const archive=panel.getByRole('region',{name:'Költségbecslések archívuma',exact:true});
 assert.equal(await archive.getByRole('button',{name:'Költségbecslés archiválása',exact:true}).isDisabled(),true);
 await archive.getByRole('button',{name:'Archívum frissítése',exact:true}).click();await archive.getByText('Még nincs archivált költségbecslés ehhez a szerződéshez.',{exact:true}).waitFor();
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),false);
 await archive.screenshot({path:`/output/live-archive-${width}.png`});
 assert.deepEqual(errors,[]);assert.deepEqual(blocked.filter(p=>p!=='/api/page-usage/event'),[]);
 report.viewports.push({width,capability:true,contract_read:true,history_read:true,no_financial_defaults:true,archive_without_preview_disabled:true,no_overflow:true,javascript_errors:errors,blocked_telemetry:blocked});
 await page.unrouteAll({behavior:'ignoreErrors'});await context.close();
}report.ok=true;}catch(error){report.error=error.stack;process.exitCode=1;}
finally{await browser.close();fs.writeFileSync('/output/browser.json',JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify({ok:report.ok,error:report.error}));}
})();
