const {chromium}=require('/tools/node_modules/playwright-core');
const assert=require('assert/strict'),fs=require('fs');const base='http://127.0.0.1:3000';
const report={ok:false,live_readonly:true,static_injection:false,api_injection:false,viewports:[]};
(async()=>{const browser=await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,
 env:{...process.env,XDG_CONFIG_HOME:'/tmp/xdg-config',XDG_CACHE_HOME:'/tmp/xdg-cache'},args:['--no-sandbox','--disable-dev-shm-usage']});
try{for(const width of [1440,390]){
 const context=await browser.newContext({viewport:{width,height:1000},timezoneId:'Europe/Budapest',serviceWorkers:'block'}),page=await context.newPage();
 const errors=[],blocked=[];page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/*',route=>{const req=route.request(),u=new URL(req.url());
  if(u.origin!==base)return route.abort();
  if(['GET','HEAD'].includes(req.method()))return route.continue();
  blocked.push(u.pathname);return route.abort();
 });
 await page.goto(base+'/#utility',{waitUntil:'domcontentloaded'});
 const panel=page.locator('section.energy-workbench');await panel.getByRole('heading',{name:'Energiatervező',exact:true}).waitFor({timeout:30000});
 await panel.getByText('Mentett napi P1-adatok és lefedettség',{exact:true}).click();
 const table=panel.getByRole('table',{name:'Mentett napok lefedettsége',exact:true});await table.waitFor();
 assert.equal(await table.locator('tbody tr').count(),7);
 const response=await page.request.get(base+'/api/energy-workbench/daily-coverage?days=7');assert.equal(response.status(),200);assert.equal(response.headers()['cache-control'],'no-store');
 const d=(await response.json()).report;assert.equal(d.period.timezone,'UTC');assert.equal(d.can_collect,false);assert.equal(d.can_issue_energy_commands,false);
 assert.equal(d.summary.partial,2);assert.equal(d.summary.missing,5);assert.equal(d.summary.invalid,0);assert.equal(d.summary.ambiguous,0);
 const text=await table.innerText();assert.match(text,/Részleges/);assert.match(text,/Nincs mentett nap/);
 for(const row of d.days.filter(row=>row.state==='partial'))assert.match(text,new RegExp(row.day));
 await panel.getByLabel('Vizsgált napok',{exact:true}).selectOption('31');await page.waitForFunction(()=>document.querySelector('table[aria-label="Mentett napok lefedettsége"] tbody').children.length===31);
 await panel.getByLabel('Vizsgált napok',{exact:true}).selectOption('7');await page.waitForFunction(()=>document.querySelector('table[aria-label="Mentett napok lefedettsége"] tbody').children.length===7);
 await panel.getByRole('button',{name:'Mentett napok frissítése',exact:true}).click();await page.waitForTimeout(300);
 await panel.getByLabel('Tervezett fogyasztó',{exact:true}).selectOption('123');
 const consumer=(await(await page.request.get(base+'/api/energy-workbench/consumers/123')).json());assert.equal(consumer.ok,true);
 await panel.getByText(/^Csak energiatervezés:/).waitFor();
 await panel.getByText('Fogyasztói teljesítmény, időablak és korlátok beállítása',{exact:true}).click();
 await panel.getByRole('heading',{name:'Energiatervezési adatok',exact:true}).waitFor();
 await panel.getByLabel('Teljesítmény alapja',{exact:true}).waitFor();
 assert.equal(await panel.getByLabel('Indítható',{exact:true}).count(),0);assert.equal(await panel.getByLabel('Leállítható',{exact:true}).count(),0);
 assert.equal(await panel.getByLabel('Minimális kikapcsolási idő (mp)',{exact:true}).count(),0);
 const capabilities=(await(await page.request.get(base+'/api/energy-workbench/capabilities')).json());assert.equal(capabilities.planning_only,true);assert.equal(capabilities.can_issue_energy_commands,false);assert.equal(capabilities.can_create_control_session,false);

 const status=await(await page.request.get(base+'/api/energy-workbench/pilot')).json();assert.equal(status.pilot.entity_id,867);assert.equal(status.pilot.channel.manual_value,false);assert.equal(status.pilot.channel.enabled,false);
 const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1);assert.equal(overflow,false);assert.deepEqual(errors,[]);assert.deepEqual(blocked.filter(path=>path!=='/api/page-usage/event'),[]);
 await panel.screenshot({path:'/output/live-planner-'+width+'.png'});
 report.viewports.push({width,daily_summary:d.summary,consumer_readonly_loaded:true,pc_selected:true,planning_only:true,control_fields_absent:true,draft_present:consumer.draft!==null,comparison_live_not_exercised_without_user_draft:true,utc_days:7,day_selection_31_and_7:true,no_collect_or_commands:true,pilot_state:status.pilot.session?.state,pilot_manual_off:true,no_overflow:true,javascript_errors:errors,blocked_telemetry:blocked});
 await page.unrouteAll({behavior:'ignoreErrors'});await context.close();
}report.ok=true;}catch(error){report.error=error.stack;process.exitCode=1;}
finally{await browser.close();fs.writeFileSync('/output/browser.json',JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify({ok:report.ok,error:report.error}));}
})();
