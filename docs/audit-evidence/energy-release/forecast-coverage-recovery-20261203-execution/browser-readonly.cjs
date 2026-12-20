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
 await panel.getByRole('button',{name:'Adatok és előrejelzés frissítése',exact:true}).click();
 await panel.getByText('24 órás becslés · előző napok megfigyelései alapján',{exact:true}).click();
 const coverage=panel.getByLabel('Előrejelzés lefedettsége',{exact:true});await coverage.waitFor();
 const text=await coverage.innerText();assert.equal((text.match(/24\/24 óra/g)||[]).length,4);
 assert.equal(await panel.locator('tbody tr').count(),24);
 const forecast=await(await page.request.get(base+'/api/energy-workbench/forecast')).json();assert.equal(forecast.ok,true);assert.equal(forecast.forecast.history_window.hours,72);assert.equal(forecast.forecast.stale,false);
 const status=await(await page.request.get(base+'/api/energy-workbench/pilot')).json();assert.equal(status.pilot.entity_id,867);assert.equal(status.pilot.channel.manual_value,false);assert.equal(status.pilot.channel.enabled,false);
 const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1);assert.equal(overflow,false);assert.deepEqual(errors,[]);assert.deepEqual(blocked.filter(path=>path!=='/api/page-usage/event'),[]);
 await panel.screenshot({path:'/output/live-forecast-'+width+'.png'});
 report.viewports.push({width,coverage_text:text,hour_rows:24,manual_readonly_refresh:true,forecast_stale:false,history_hours:72,pilot_state:status.pilot.session?.state,pilot_manual_off:true,no_overflow:true,javascript_errors:errors,blocked_telemetry:blocked});
 await page.unrouteAll({behavior:'ignoreErrors'});await context.close();
}report.ok=true;}catch(error){report.error=error.stack;process.exitCode=1;}
finally{await browser.close();fs.writeFileSync('/output/browser.json',JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify({ok:report.ok,error:report.error}));}
})();
