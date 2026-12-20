const {chromium}=require('/tools/node_modules/playwright-core');
const fs=require('fs');
(async()=>{
 const port=Number(process.env.LAB_PORT),base=`http://127.0.0.1:${port}`;
 const report={static_injection:false,profile_api_injection:false,non_profile_gets_proxied_to_live:true,
   read_only:true,production_changed:false,viewports:[],page_errors:[],http_errors:[],blocked_writes:[]};
 const browser=await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,
  env:{...process.env,XDG_CONFIG_HOME:'/tmp/xdg-config',XDG_CACHE_HOME:'/tmp/xdg-cache'},args:['--no-sandbox','--disable-dev-shm-usage']});
 try{
  for(const viewport of [{width:1440,height:1100},{width:390,height:844}]){
   const context=await browser.newContext({viewport,timezoneId:'Europe/Budapest',serviceWorkers:'block'});
   let requests=0;
   await context.route('**/*',async route=>{
    const request=route.request(),url=new URL(request.url());
    if(url.hostname!=='127.0.0.1')return route.abort();
    if(!['GET','HEAD'].includes(request.method())){report.blocked_writes.push(url.pathname);return route.abort();}
    if(url.pathname==='/api/power-wall/consumer-profiles'){requests++;return route.continue();}
    if(url.pathname.startsWith('/api/')){
      const response=await route.fetch({url:'http://127.0.0.1:3000'+url.pathname+url.search});
      return route.fulfill({response});
    }
    return route.continue();
   });
   const page=await context.newPage();page.on('pageerror',e=>report.page_errors.push(e.message));
   page.on('response',r=>{if(r.status()>=400)report.http_errors.push({path:new URL(r.url()).pathname,status:r.status()});});
   await page.goto(base+'/#power-wall',{waitUntil:'domcontentloaded'});
   const details=page.locator('details.consumer-profiles');await details.locator('summary').waitFor({timeout:30000});
   if(requests!==0)throw Error('eager_profile_request');
   const response=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/power-wall/consumer-profiles');
   await details.locator('summary').click();
   const api=await response,data=await api.json();
   if(api.status()!==200||data.profiles.length!==19||api.headers()['cache-control']!=='no-store')throw Error('bad_real_api');
   await page.waitForFunction(()=>document.querySelectorAll('article.consumer-profile').length===19);
   await details.getByLabel('Eszköztípus',{exact:true}).selectOption('measurement_only');
   await page.waitForFunction(()=>document.querySelectorAll('article.consumer-profile').length===2);
   await details.getByLabel('Keresés név vagy hely szerint',{exact:true}).fill('KAZÁN');
   await page.waitForFunction(()=>document.querySelectorAll('article.consumer-profile').length===1);
   const meter=details.getByRole('article',{name:'Kazán fogyasztásmérő',exact:true});
   if(!(await meter.innerText()).includes('Csak mérés')||await meter.getByRole('button').count())throw Error('unsafe_meter');
   await details.screenshot({path:`/output/runtime-meter-${viewport.width}.png`});
   await details.getByLabel('Keresés név vagy hely szerint',{exact:true}).fill('');
   await details.getByLabel('Eszköztípus',{exact:true}).selectOption('switch_candidate');
   await page.waitForFunction(()=>document.querySelectorAll('article.consumer-profile').length===17);
   await details.getByLabel('Eszköztípus',{exact:true}).selectOption('all');
   const refreshResponse=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/power-wall/consumer-profiles');
   await details.getByRole('button',{name:'Profilok frissítése',exact:true}).click();
   if((await refreshResponse).status()!==200)throw Error('refresh_failed');
   if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1))throw Error('overflow');
   await details.screenshot({path:`/output/runtime-profiles-${viewport.width}.png`});
   report.viewports.push({viewport,real_http_profile_count:data.profiles.length,
     measurement_only:data.summary.measurement_only,switch_candidates:data.summary.switch_candidates,
     lazy_load:true,filters:true,search:true,refresh:true,overflow:false});
   await context.close();
  }
  if(report.page_errors.length||report.http_errors.some(e=>e.path!=='/api/ai/status')||report.blocked_writes.some(p=>p!=='/api/page-usage/event'))throw Error('browser_errors');
  report.ok=true;
 }catch(error){report.ok=false;report.error=error.message;process.exitCode=1;}
 finally{await browser.close();fs.writeFileSync('/output/runtime-browser.json',JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report));}
})();
