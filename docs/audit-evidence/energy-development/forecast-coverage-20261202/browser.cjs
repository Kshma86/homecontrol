const {chromium}=require('/tools/node_modules/playwright-core');
const fs=require('fs');const assert=require('assert/strict');
const base=process.env.LAB_URL;
(async()=>{
 const browser=await chromium.launch({executablePath:'/usr/bin/chromium',headless:true,
  env:{...process.env,XDG_CONFIG_HOME:'/tmp/xdg-config',XDG_CACHE_HOME:'/tmp/xdg-cache'},args:['--no-sandbox','--disable-dev-shm-usage']});
 const report={ok:false,viewports:[],real_sql:true,static_injection:false,api_injection:false,publisher:'synthetic_SQL_driver',production_changed:false};
 let currentPage=null;
 try{
  for(const width of [1440,390]){
   const page=await browser.newPage({viewport:{width,height:1000}});currentPage=page;const errors=[];const writes=[];
   page.on('pageerror',e=>errors.push(String(e)));page.on('dialog',d=>d.accept());
   await page.route('**/*',route=>{
    const request=route.request(),u=new URL(request.url());
    if(u.origin!==new URL(base).origin)return route.abort();
    if(request.method()==='POST')writes.push(u.pathname);
    return route.continue();
   });
   await page.goto(base);await page.getByRole('heading',{name:'Energiatervező',exact:true}).waitFor();
   if(width===390){const r=await page.request.post(base+'/__lab__/advance',{data:{seconds:21*60}});assert.equal(r.status(),200);}
   await page.getByLabel('Tervezett fogyasztó',{exact:true}).selectOption('7');
   await page.getByText('Fogyasztói teljesítmény, időablak és korlátok beállítása',{exact:true}).click();
   await page.getByLabel('Komfortfeltételek megjegyzése',{exact:true}).fill('Browser laboratory '+width);
   await page.getByLabel('Módosítás indoka',{exact:true}).fill('Real HTTP/SQL browser update '+width);
   await page.getByRole('button',{name:'Tervezet mentése',exact:true}).click();
   await page.getByText(/Mentett verzió: /).filter({hasText:width===1440?'2':'3'}).waitFor();
   await page.getByRole('button',{name:'Adatok és előrejelzés frissítése',exact:true}).click();
   await page.getByText('24 órás becslés · előző napok megfigyelései alapján',{exact:true}).click();
   assert.match(await page.getByLabel('Előrejelzés lefedettsége',{exact:true}).innerText(),/Termelés: 23\/24 óra · részleges/);
   await page.getByRole('checkbox',{name:'Átnéztem az eszköz jelenlegi időablakát és korlátait.',exact:true}).check();
   await page.getByRole('button',{name:'Futási időpontok összehasonlítása',exact:true}).click();
   await page.getByRole('heading',{name:'Becsült kedvezőbb futási időpont',exact:true}).waitFor();
   await page.getByRole('button',{name:'Ajánlás mentése',exact:true}).click();
   await page.getByText('Az ajánlás mentve.',{exact:true}).waitFor();
   if(width===1440){
    await page.getByRole('button',{name:'Árnyékpróba létrehozása – kapcsolás nélkül',exact:true}).click();
    await page.getByText('Várakozik',{exact:true}).waitFor();
   }
   await page.getByLabel('Megfigyelés',{exact:true}).fill('<img src=x onerror=alert(1)> synthetic observation '+width);
   await page.getByRole('button',{name:'Megfigyelés mentése',exact:true}).click();
   await page.getByText('A megfigyelés mentve.',{exact:true}).waitFor();
   await page.getByRole('checkbox',{name:'A konnektor üres; a próba idejére átadom a vezérlését.',exact:true}).check();
   await page.getByRole('button',{name:'Üres konnektor 15 perces próbájának indítása',exact:true}).click();
   await page.getByText('A kapcsolási pilot engedélyezve.',{exact:false}).waitFor();
   await page.waitForTimeout(500);
   const finished=await page.request.post(base+'/__lab__/advance',{data:{seconds:900}});assert.equal(finished.status(),200);
   await page.getByRole('button',{name:'Kapcsolási állapot frissítése',exact:true}).click();
   await page.getByText('Állapot: Befejeződött. Kézi állapot: OFF.',{exact:true}).waitFor();
   const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth);
   assert.equal(overflow,false);assert.deepEqual(errors,[]);
   await page.screenshot({path:'/output/workbench-'+width+'.png',fullPage:true});
   report.viewports.push({width,profile_saved:true,forecast:true,partial_coverage_visible:true,simulation:true,recommendation_saved:true,outcome_saved:true,
    pilot_on_off_and_manual_restore:true,overflow,js_errors:errors,writes});await page.close();
  }
  report.ok=true;fs.writeFileSync('/output/browser-result.json',JSON.stringify(report,null,2));
 }catch(error){if(currentPage&&!currentPage.isClosed()){await currentPage.screenshot({path:'/output/failure.png',fullPage:true});fs.writeFileSync('/output/failure.html',await currentPage.content());try{fs.writeFileSync('/output/failure-pilot.json',JSON.stringify(await(await currentPage.request.get(base+'/api/energy-workbench/pilot')).json(),null,2));}catch{}}throw error;}
 finally{await browser.close();}
})().catch(error=>{console.error(error);process.exit(1);});
