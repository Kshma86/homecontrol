const {chromium}=require('/tools/node_modules/playwright-core');
const fs=require('fs'),path=require('path');
(async()=>{
 const report={checked_at:new Date().toISOString(),candidate_preview:true,production_changed:false,monitor_from_read_only_candidate_query:true,baseline_other_api:true,viewports:[],page_errors:[],http_errors:[],blocked_writes:[]};
 const data=JSON.parse(fs.readFileSync('/evidence/candidate-real-observation.json','utf8'));
 const browser=await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,env:{...process.env,XDG_CONFIG_HOME:'/tmp/xdg-config',XDG_CACHE_HOME:'/tmp/xdg-cache'},args:['--no-sandbox','--disable-dev-shm-usage']});
 try{
 for(const viewport of [{width:1440,height:1100},{width:390,height:844}]){
  const context=await browser.newContext({viewport,serviceWorkers:'block'});
  await context.route('**/*',async route=>{
   const request=route.request(),url=new URL(request.url());
   if(!['127.0.0.1','localhost'].includes(url.hostname))return route.abort();
   if(!['GET','HEAD'].includes(request.method())){report.blocked_writes.push({path:url.pathname,method:request.method()});return route.abort();}
   if(url.pathname==='/api/power-wall/energy-monitor')return route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(data)});
   const file=path.resolve('/evidence/frontend-output/dist',url.pathname==='/'?'index.html':'.'+url.pathname);
   if(file.startsWith('/evidence/frontend-output/dist/')&&fs.existsSync(file)&&fs.statSync(file).isFile()){
    const ext=path.extname(file),types={'.html':'text/html','.js':'text/javascript','.css':'text/css','.svg':'image/svg+xml','.json':'application/json','.png':'image/png','.woff2':'font/woff2'};
    return route.fulfill({status:200,contentType:types[ext]||'application/octet-stream',body:fs.readFileSync(file)});
   }
   return route.continue();
  });
  const page=await context.newPage();page.on('pageerror',e=>report.page_errors.push(e.message));
  page.on('response',r=>{if(r.status()>=400)report.http_errors.push({path:new URL(r.url()).pathname,status:r.status()});});
  await page.goto('http://127.0.0.1/#utility',{waitUntil:'domcontentloaded',timeout:45000});
  await page.locator('.energy-monitor strong').first().waitFor({timeout:45000});
  const panel=page.locator('.energy-monitor'),text=await panel.innerText();
  if(!text.includes('≈')||!text.includes('becsült / részleges')||!text.includes('Megfigyelt időszak'))throw Error('missing_estimate_labels');
  const overflow=await panel.evaluate(e=>e.scrollWidth>e.clientWidth+1);
  if(overflow)throw Error('monitor_horizontal_overflow');
  const chart=page.locator('section.energy-history').filter({has:page.getByRole('heading',{name:'Fogyasztás és termelés',exact:true})});
  await page.waitForFunction(()=>[...document.querySelectorAll('.energy-history-summary span')].some(e=>e.textContent.includes('Ház becsült fogyasztása · közös részidőszak')&&e.textContent.includes('≈')),{timeout:30000});
  await panel.screenshot({path:`/evidence/candidate-monitor-${viewport.width}.png`});
  await page.getByText('Igazolt fizikai mérleg és mérési diagnosztika',{exact:true}).click();
  await page.getByText('A közös mérési adatút még nincs bekapcsolva.',{exact:true}).waitFor();
  const before=await chart.innerText(),toggles=chart.locator('.energy-history-legend input');
  if(await toggles.count())await toggles.first().click();
  const after=await chart.innerText();
  const houseLine=t=>(t.split('\n').filter(v=>v.includes('Ház becsült fogyasztása')||v.includes('≈'))).join('|');
  if(houseLine(before)!==houseLine(after))throw Error('legend_changes_balance');
  report.viewports.push({viewport,estimate_visible:true,own_period_visible:true,strict_diagnostics_retained:true,legend_balance_unchanged:true,monitor_horizontal_overflow:overflow});
  await context.close();
 }
 if(report.page_errors.length)throw Error('browser_page_errors');
 if(report.http_errors.some(e=>e.path!=='/api/ai/status'))throw Error('unexpected_http_error');
 report.ok=true;
 }catch(e){report.ok=false;report.error=e.message;process.exitCode=1;}
 finally{await browser.close();fs.writeFileSync('/evidence/candidate-browser.json',JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report));}
})();
