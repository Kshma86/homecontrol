const {chromium}=require('/tools/node_modules/playwright-core');
const fs=require('fs');
(async()=>{
 const report={checked_at:new Date().toISOString(),read_only:true,viewports:[],page_errors:[],http_errors:[],blocked_writes:[],api_gets:{}};
 const browser=await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,env:{...process.env,XDG_CONFIG_HOME:'/tmp/xdg-config',XDG_CACHE_HOME:'/tmp/xdg-cache'},args:['--no-sandbox','--disable-dev-shm-usage']});
 try {
 for (const viewport of [{width:1440,height:1100},{width:390,height:844}]) {
  const context=await browser.newContext({viewport,serviceWorkers:'block'});
  await context.route('**/*',async route=>{
   const request=route.request(),url=new URL(request.url());
   if(!['127.0.0.1','localhost'].includes(url.hostname))return route.abort();
   if(!['GET','HEAD'].includes(request.method())){report.blocked_writes.push({path:url.pathname,method:request.method()});return route.abort();}
   await route.continue();
  });
  const page=await context.newPage();
  page.on('pageerror',error=>report.page_errors.push({viewport,message:error.message.slice(0,200)}));
  page.on('response',response=>{const url=new URL(response.url());if(response.status()>=400)report.http_errors.push({path:url.pathname,status:response.status()});if(url.pathname.startsWith('/api/'))report.api_gets[url.pathname]=(report.api_gets[url.pathname]||0)+1;});
  await page.goto('http://127.0.0.1/#utility',{waitUntil:'domcontentloaded',timeout:30000});
  await page.waitForFunction(()=>{const e=document.querySelector('.energy-history-balance');return e?.innerText.includes('Mai P1-szaldó')&&e?.innerText.includes('kWh')},{timeout:45000});
  await page.locator('.utility-phase-stats').waitFor({timeout:30000});
  await page.waitForFunction(()=>document.querySelector('.utility-phase-stats')?.innerText.includes('Mért lefedettség'),{timeout:30000});
  await page.waitForTimeout(2000);
  const data=await page.evaluate(()=>{
   const panel=[...document.querySelectorAll('section')].find(x=>x.querySelector('h2')?.textContent?.toLocaleLowerCase('hu').includes('fogyasztás és termelés'));
   const card=panel.querySelector('.energy-history-balance');
   return {card_text:card?.innerText,phase_coverage:document.querySelector('.utility-phase-coverage')?.innerText,clock_notice:document.body.innerText.includes('A mérő és a szerver órája eltér'),energy_svg_count:panel.querySelectorAll('svg').length,horizontal_overflow:document.documentElement.scrollWidth>innerWidth+1,house_missing_input:panel.innerText.includes('Nincs adat'),saldo_present:!!document.querySelector('.utility-saldo')};
  });
  if(!data.card_text||data.card_text.includes('Nincs adat')||!data.card_text.includes('kWh'))throw new Error('Daily P1 card missing numeric value');
  if(!data.phase_coverage||!data.energy_svg_count||!data.clock_notice)throw new Error('Missing phase coverage, chart or clock notice');
  report.viewports.push({viewport,...data});
  await page.screenshot({path:`/evidence/utility-after-clock-${viewport.width}.png`,fullPage:true});
  await context.close();
 }
 report.unrelated_background_http_errors=report.http_errors.filter(x=>x.path==='/api/ai/status');report.scoped_http_errors=report.http_errors.filter(x=>x.path!=='/api/ai/status');report.ok=report.page_errors.length===0&&report.scoped_http_errors.length===0;
 }catch(error){report.ok=false;report.failure=error.message;}finally{await browser.close();fs.writeFileSync('/evidence/utility-browser-after-clock.json',JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report));}
 if(!report.ok)process.exitCode=1;
})();
