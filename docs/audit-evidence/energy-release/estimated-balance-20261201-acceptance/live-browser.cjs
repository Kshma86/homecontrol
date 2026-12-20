const {chromium}=require('/tools/node_modules/playwright-core');
const fs=require('fs');
(async()=>{
 const report={checked_at:new Date().toISOString(),read_only:true,candidate_preview:false,response_injection:false,viewports:[],page_errors:[],http_errors:[],blocked_writes:[],api_gets:{}};
 const browser=await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,env:{...process.env,XDG_CONFIG_HOME:'/tmp/xdg-config',XDG_CACHE_HOME:'/tmp/xdg-cache'},args:['--no-sandbox','--disable-dev-shm-usage']});
 try{
 for(const viewport of [{width:1440,height:1100},{width:390,height:844}]){
  const context=await browser.newContext({viewport,serviceWorkers:'block'});
  await context.route('**/*',async route=>{
   const request=route.request(),url=new URL(request.url());
   if(!['127.0.0.1','localhost'].includes(url.hostname))return route.abort();
   if(!['GET','HEAD'].includes(request.method())){report.blocked_writes.push({path:url.pathname,method:request.method()});return route.abort();}
   return route.continue();
  });
  const page=await context.newPage();page.on('pageerror',e=>report.page_errors.push(e.message));
  page.on('response',r=>{const url=new URL(r.url());if(r.status()>=400)report.http_errors.push({path:url.pathname,status:r.status()});if(url.pathname.startsWith('/api/'))report.api_gets[url.pathname]=(report.api_gets[url.pathname]||0)+1;});
  await page.goto('http://127.0.0.1/#utility',{waitUntil:'domcontentloaded',timeout:45000});
  await page.locator('.energy-monitor strong').first().waitFor({timeout:45000});
  const panel=page.locator('.energy-monitor'),text=await panel.innerText();
  if(!text.includes('≈')||!text.includes('becsült / részleges')||!text.includes('Megfigyelt időszak'))throw Error('missing_estimate_labels');
  const overflow=await panel.evaluate(e=>e.scrollWidth>e.clientWidth+1);
  if(overflow)throw Error('monitor_horizontal_overflow');
  const chart=page.locator('section.energy-history').filter({has:page.getByRole('heading',{name:'Fogyasztás és termelés',exact:true})});
  await page.waitForFunction(()=>[...document.querySelectorAll('.energy-history-summary span')].some(e=>e.textContent.includes('Ház becsült fogyasztása · közös részidőszak')&&e.textContent.includes('≈')),null,{timeout:30000});
  await page.waitForFunction(()=>{const e=document.querySelector('.energy-history-balance');return e?.innerText.includes('Mai P1-szaldó')&&e?.innerText.includes('kWh')},null,{timeout:45000});
  await page.waitForFunction(()=>document.querySelector('.utility-phase-stats')?.innerText.includes('Mért lefedettség'),null,{timeout:30000});
  const p1=await page.locator('.energy-history-balance').innerText();
  const phases=await page.locator('.utility-phase-coverage').innerText();
  if(p1.includes('Nincs adat')||!phases||!(await page.locator('.utility-saldo').count()))throw Error('utility_baseline_missing');
  const house=chart.locator('.energy-history-summary > span').filter({hasText:'Ház becsült fogyasztása · közös részidőszak'});
  const before=await house.innerText(),toggles=chart.locator('.energy-history-legend input');
  if(await toggles.count())await toggles.first().click();
  if(before!==await house.innerText())throw Error('legend_changes_balance');
  await panel.screenshot({path:`/evidence/live-monitor-${viewport.width}.png`});
  await chart.screenshot({path:`/evidence/live-chart-${viewport.width}.png`});
  await page.getByText('Igazolt fizikai mérleg és mérési diagnosztika',{exact:true}).click();
  await page.getByText('A közös mérési adatút még nincs bekapcsolva.',{exact:true}).waitFor();
  const pageOverflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1);
  if(pageOverflow)throw Error('page_horizontal_overflow');
  report.viewports.push({viewport,estimate_visible:true,own_period_visible:true,strict_diagnostics_retained:true,legend_balance_unchanged:true,monitor_horizontal_overflow:overflow,page_horizontal_overflow:pageOverflow,daily_p1_card:p1,phase_coverage:phases,house_card:before});
  await context.close();
 }
 if(report.page_errors.length)throw Error('browser_page_errors');
 report.unrelated_background_http_errors=report.http_errors.filter(e=>e.path==='/api/ai/status');
 report.scoped_http_errors=report.http_errors.filter(e=>e.path!=='/api/ai/status');
 if(report.scoped_http_errors.length)throw Error('unexpected_http_error');
 report.ok=true;
 }catch(e){report.ok=false;report.error=e.message;process.exitCode=1;}
 finally{await browser.close();fs.writeFileSync('/evidence/live-browser.json',JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report));}
})();
