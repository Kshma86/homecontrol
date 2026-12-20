const {chromium}=require('/tools/node_modules/playwright-core');
const fs=require('fs'),path=require('path');
(async()=>{
 const fixture=JSON.parse(fs.readFileSync('/kit/inventory-snapshot.json','utf8'));
 const report={read_only:true,static_injection:true,profile_api_injection:true,
   profile_data_source:'actual PostgreSQL read-only inventory snapshot',production_changed:false,
   viewports:[],page_errors:[],http_errors:[],blocked_writes:[]};
 const browser=await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,
   env:{...process.env,XDG_CONFIG_HOME:'/tmp/xdg-config',XDG_CACHE_HOME:'/tmp/xdg-cache'},
   args:['--no-sandbox','--disable-dev-shm-usage']});
 try{
  for(const viewport of [{width:1440,height:1100},{width:390,height:844}]){
   let mode='normal',profileRequests=0;
   const context=await browser.newContext({viewport,timezoneId:'Europe/Budapest',serviceWorkers:'block'});
   await context.route('**/*',async route=>{
    const request=route.request(),url=new URL(request.url());
    if(!['127.0.0.1','localhost'].includes(url.hostname))return route.abort();
    if(!['GET','HEAD'].includes(request.method())){report.blocked_writes.push(url.pathname);return route.abort();}
    if(url.pathname==='/api/power-wall/consumer-profiles'){
     profileRequests++;
     if(mode==='error')return route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({ok:false,error:'preview_unavailable'})});
     const data=mode==='empty'?{...fixture,profiles:[]}:fixture;
     return route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(data)});
    }
    if(!url.pathname.startsWith('/api/')){
     const file=path.resolve('/kit/checks-final/dist',url.pathname==='/'?'index.html':'.'+url.pathname);
     if(file.startsWith('/kit/checks-final/dist/')&&fs.existsSync(file)&&fs.statSync(file).isFile()){
      const types={'.html':'text/html','.js':'text/javascript','.css':'text/css','.svg':'image/svg+xml','.json':'application/json','.png':'image/png','.woff2':'font/woff2'};
      return route.fulfill({contentType:types[path.extname(file)]||'application/octet-stream',body:fs.readFileSync(file)});
     }
    }
    return route.continue();
   });
   const page=await context.newPage();
   page.on('pageerror',e=>report.page_errors.push(e.message));
   page.on('response',r=>{if(r.status()>=400)report.http_errors.push({path:new URL(r.url()).pathname,status:r.status(),expected:mode==='error'&&r.url().includes('/consumer-profiles')});});
   await page.goto('http://127.0.0.1:3000/#power-wall',{waitUntil:'domcontentloaded'});
   const details=page.locator('details.consumer-profiles');
   await details.locator('summary').waitFor({timeout:30000});
   if(profileRequests!==0)throw Error('inventory_loaded_before_open');
   await details.locator('summary').click();
   const cards=details.locator('article.consumer-profile');
   await page.waitForFunction(()=>document.querySelectorAll('article.consumer-profile').length===19);
   if(await details.getByRole('checkbox').count())throw Error('unexpected_profile_control');
   const meter=details.getByRole('article',{name:'Kazán fogyasztásmérő',exact:true});
   if(!(await meter.innerText()).includes('Csak mérés'))throw Error('meter_not_measurement_only');
   if(!(await meter.innerText()).includes('Energiaütemezéshez nincs jóváhagyva'))throw Error('missing_approval_state');
   if(await meter.getByRole('button').count())throw Error('meter_profile_has_commands');
   await details.getByLabel('Eszköztípus',{exact:true}).selectOption('measurement_only');
   if(await cards.count()!==2)throw Error('meter_filter_failed');
   await details.getByLabel('Keresés név vagy hely szerint',{exact:true}).fill('KAZÁN');
   if(await cards.count()!==1)throw Error('search_failed');
   await details.screenshot({path:`/output/profiles-meter-${viewport.width}.png`});
   await details.getByLabel('Keresés név vagy hely szerint',{exact:true}).fill('');
   await details.getByLabel('Eszköztípus',{exact:true}).selectOption('switch_candidate');
   if(await cards.count()!==17)throw Error('switch_filter_failed');
   await details.getByLabel('Eszköztípus',{exact:true}).selectOption('all');
   const refresh=details.getByRole('button',{name:'Profilok frissítése',exact:true});
   mode='error';await refresh.click();
   await details.getByText('A profillista most nem érhető el. Próbáld újra a frissítést.',{exact:true}).waitFor();
   if(await cards.count())throw Error('stale_cards_survive_error');
   mode='normal';await refresh.click();
   await page.waitForFunction(()=>document.querySelectorAll('article.consumer-profile').length===19);
   mode='empty';await refresh.click();
   await details.getByText('Még nincs fogyasztóprofil a leltárban.',{exact:true}).waitFor();
   mode='normal';await refresh.click();
   await page.waitForFunction(()=>document.querySelectorAll('article.consumer-profile').length===19);
   if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1))throw Error('page_overflow');
   await details.screenshot({path:`/output/profiles-all-${viewport.width}.png`});
   const text=await meter.innerText();
   await details.locator('summary').click();
   await page.waitForFunction(()=>document.querySelectorAll('article.consumer-profile').length===0);
   await context.close();
   report.viewports.push({viewport,profiles:19,measurement_only:2,switch_candidates:17,
      lazy_load:true,filters:true,search:true,error_hides_previous:true,recovery:true,
      empty_state:true,collapsed_reader_unmounted:true,overflow:false,meter_text:text,profile_requests:profileRequests});
  }
  if(report.page_errors.length||report.blocked_writes.some(path=>path!=='/api/page-usage/event')||report.http_errors.some(e=>!e.expected&&e.path!=='/api/ai/status'))throw Error('browser_errors');
  report.ok=true;
 }catch(error){report.ok=false;report.error=error.message;process.exitCode=1;}
 finally{await browser.close();fs.writeFileSync('/output/browser-result.json',JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report));}
})();
