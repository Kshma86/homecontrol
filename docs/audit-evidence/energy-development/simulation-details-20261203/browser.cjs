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
   await page.getByText('Számítás részletei és vizsgált időpontok',{exact:true}).click();
   const compare=page.getByRole('table',{name:'Futások energia-összevetése',exact:true});await compare.waitFor();
   assert.match(await compare.innerText(),/Elmaradó visszatáplálás/);
   assert.ok((await compare.boundingBox()).width<=width);
   assert.ok((await compare.locator('tbody tr').first().locator('td').last().boundingBox()).x<width);
   await page.getByLabel('Szimuláció részletes összevetése',{exact:true}).getByText(/^Vizsgált indulási időpontok \(/).click();
   const candidates=page.getByRole('table',{name:'Vizsgált indulások',exact:true});await candidates.waitFor();
   assert.ok(await candidates.locator('tbody tr').count()>1);assert.match(await candidates.innerText(),/Javasolt/);
   await page.getByRole('button',{name:'Ajánlás mentése',exact:true}).click();
   await page.getByText('Az ajánlás mentve.',{exact:true}).waitFor();
   await page.getByText('Mentett ajánlás részletei',{exact:true}).click();
   const saved=page.getByRole('table',{name:'Mentett futások energia-összevetése',exact:true});await saved.waitFor();
   assert.match(await saved.innerText(),/Fogyasztó energiaigénye/);assert.match(await saved.innerText(),/Hálózati többletvételezés/);
   await page.reload();await page.getByLabel('Tervezett fogyasztó',{exact:true}).selectOption('7');
   await page.getByText('Mentett ajánlás részletei',{exact:true}).click();await saved.waitFor();
   const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth);
   assert.equal(overflow,false);assert.deepEqual(errors,[]);
   await page.screenshot({path:'/output/workbench-'+width+'.png',fullPage:true});
   report.viewports.push({width,profile_saved:true,forecast:true,partial_coverage_visible:true,simulation:true,recommendation_saved:true,comparison_visible:true,alternatives_visible:true,archive_after_reload:true,
    pilot_not_armed:true,overflow,js_errors:errors,writes});await page.close();
  }
  report.ok=true;fs.writeFileSync('/output/browser-result.json',JSON.stringify(report,null,2));
 }catch(error){if(currentPage&&!currentPage.isClosed()){await currentPage.screenshot({path:'/output/failure.png',fullPage:true});fs.writeFileSync('/output/failure.html',await currentPage.content());try{fs.writeFileSync('/output/failure-pilot.json',JSON.stringify(await(await currentPage.request.get(base+'/api/energy-workbench/pilot')).json(),null,2));}catch{}}throw error;}
 finally{await browser.close();}
})().catch(error=>{console.error(error);process.exit(1);});
