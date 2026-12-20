'use strict';
const labels={relay_on:'Kapcsoló bekapcsolása',duplicate:'Ismételt kérés egyszeri végrehajtással',request_id_conflict:'Ütköző kérésazonosító elutasítása',relay_off:'Kapcsoló kikapcsolása',climate_setpoint:'Klíma célhőmérsékletének beállítása',device_reject:'Eszköz általi elutasítás',device_offline:'Nem elérhető eszköz',expired_command:'Lejárt parancs elutasítása',future_command:'Jövőbeli parancs elutasítása',historical_command:'Történeti parancs elutasítása',ack_lost:'Elveszett válasz',ack_lost_retry_no_second_apply:'Ismétlés dupla kapcsolás nélkül',final_relay_off:'Kapcsoló végállapota: kikapcsolva',final_climate_off:'Klíma végállapota: kikapcsolva'};
const $=id=>document.getElementById(id);
const dateFormatter=new Intl.DateTimeFormat('hu-HU',{timeZone:'Europe/Budapest',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'});
const inputFormatter=new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Budapest',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'});
const fmt=n=>new Intl.NumberFormat('hu-HU',{maximumFractionDigits:2}).format(n);
function dateText(epoch){return dateFormatter.format(new Date(epoch*1000));}
function localInput(epoch){const p=Object.fromEntries(inputFormatter.formatToParts(new Date(epoch*1000)).map(v=>[v.type,v.value]));return `${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}:${p.second}`;}
function toEpoch(text){
 const m=/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?$/.exec(text);
 if(!m)throw new Error('Válassz érvényes kezdő és záró időpontot.');
 const canonical=`${m[1]}-${m[2]}-${m[3]}T${m[4]}:${m[5]}:${m[6]||'00'}`;
 const utc=Date.UTC(+m[1],+m[2]-1,+m[3],+m[4],+m[5],+(m[6]||0))/1000;
 const matches=[utc-3600,utc-7200].filter(v=>localInput(v)===canonical);
 if(matches.length!==1)throw new Error('Az óraátállítás miatt ez az időpont nem egyértelmű. Válassz másik időpontot.');
 return matches[0];
}
let submitting=false,timer=null,catalog=null,pending=null,chartKey=null;
const catalogs={};
try{pending=JSON.parse(sessionStorage.getItem('hc-playground.pending.v2')||'null');}catch{}
if(!pending||!/^[a-f0-9]{32}$/.test(pending.request_id||'')||!['standard','history','window','coupled','faults','refreshed'].includes(pending.scenario))pending=null;
const legacy=sessionStorage.getItem('hc-playground.pending');
if(!pending&&/^[a-f0-9]{32}$/.test(legacy||''))pending={scenario:'standard',request_id:legacy};
function clearPending(){pending=null;sessionStorage.removeItem('hc-playground.pending.v2');sessionStorage.removeItem('hc-playground.pending');}
function showError(message){$('error').textContent=message;$('error').hidden=!message;}
function setupMode(){const mode=$('scenario').value,historical=!['standard','faults','refreshed'].includes(mode);$('history-controls').hidden=!historical;
 const titles={refreshed:'Friss mentés · elszívó, ablak és klíma',faults:'Kapcsolatvesztés, elveszett válasz és megszakítás',coupled:'Elszívó, ablak és klíma együtt',window:'Ablaknyitás és klímavédelem',history:'Történeti visszajátszás',standard:'Kapcsolás és hibakezelés'};
 const descriptions={refreshed:'A december 15-i mentésből ellenőrzött, előkészített közös mintaszakasz. Eredeti mérési időkkel, virtuális végrehajtókkal.',faults:'Valódi helyi MQTT-kapcsolat bontása, válaszvesztés és egy futás szándékos leállítása. Csak virtuális eszközök.',coupled:'Kötött elszívómérés + elsődleges ablak → HC kapcsolási logika → virtuális elszívó és két klíma. Közös bemenet–döntés–végrehajtás idővonal.',window:'Eredeti ablak-események → HC ablakvédelem → két virtuális klíma. Mentett késleltetések és azonnali reakció összehasonlítása.',history:'Mérés → HC teljesítmény-hiszterézis → virtuális relék. Az alapbeállítást 25%-kal magasabb teljesítményküszöbökkel hasonlítjuk össze.',standard:'14 lépés: sikeres kapcsolás, elutasítás, kiesés, lejárt parancs és elveszett válasz.'};
 $('exercise-title').textContent=titles[mode];$('exercise-description').textContent=descriptions[mode];if(!$('start').disabled)$('start').textContent=pending?'Korábbi indítás ellenőrzése':historical?'Időszak visszajátszása':'Gyakorlat indítása';}
function preset(hours){if(!catalog)return;$('end-time').value=localInput(catalog.default_end);$('start-time').value=localInput(Math.max(catalog.min_start,catalog.default_end-hours*3600));}
function svgNode(kind,attrs,text){const e=document.createElementNS('http://www.w3.org/2000/svg',kind);for(const [k,v]of Object.entries(attrs))e.setAttribute(k,String(v));if(text!==undefined)e.textContent=text;return e;}
function drawHistory(c){
 const svg=$('history-chart');svg.replaceChildren();const W=Math.max(280,Math.round(svg.parentElement.clientWidth)),H=270,L=36,R=W-14;
 svg.setAttribute('viewBox',`0 0 ${W} ${H}`);const x=t=>L+(t-c.start)/(c.end-c.start)*(R-L),max=Math.max(1,...c.timeline.filter(v=>v.valid).map(v=>v.power_w));const y=v=>140-Math.max(0,v)/max*95;
 for(const row of [{at:50,text:fmt(max)+' W'},{at:140,text:'0 W'},{at:180,text:'Alap'},{at:230,text:'+25%'}]){svg.append(svgNode('line',{x1:L,x2:R,y1:row.at,y2:row.at,stroke:'#35474d','stroke-width':1}));svg.append(svgNode('text',{x:0,y:row.at-5,fill:'#a7b9b0','font-size':11},row.text));}
 const rows=c.timeline;for(let i=0;i<rows.length;i++){
  const row=rows[i],prev=rows[i-1];if(row.valid)svg.append(svgNode('circle',{cx:x(row.at),cy:y(row.power_w),r:2,fill:'#8cb9ed'}));
  if(!prev||!prev.valid||!row.valid||row.at-prev.at>315)continue;
  svg.append(svgNode('line',{x1:x(prev.at),y1:y(prev.power_w),x2:x(row.at),y2:y(row.power_w),stroke:'#8cb9ed','stroke-width':1.5}));
  for(const [key,base,color] of [['baseline',180,'#b9e6cd'],['higher_threshold',230,'#f0bc7f']]){
   const py=base-(prev[key]?18:0),ny=base-(row[key]?18:0);
   svg.append(svgNode('polyline',{points:`${x(prev.at)},${py} ${x(row.at)},${py} ${x(row.at)},${ny}`,fill:'none',stroke:color,'stroke-width':2}));
  }
 }
 for(const [at,anchor]of [[c.start,'start'],[c.end,'end']])svg.append(svgNode('text',{x:x(at),y:260,'text-anchor':anchor,fill:'#a7b9b0','font-size':11},dateText(at).slice(-8)));
 $('history-rows').replaceChildren();for(const row of c.timeline){const tr=document.createElement('tr');for(const value of [dateText(row.at),fmt(row.power_w),row.baseline===null?'Ismeretlen':row.baseline?'Be':'Ki',row.higher_threshold===null?'Ismeretlen':row.higher_threshold?'Be':'Ki']){const td=document.createElement('td');td.textContent=value;tr.append(td);}$('history-rows').append(tr);}
}
function render(data){
 $('reset').disabled=Boolean(data.running||submitting||pending);
 $('reset-status').textContent=data.session_generation?`Új munkamenet · ${data.preserved_jobs} korábbi napló megőrizve.`:'A korábbi naplók megmaradnak.';
 $('fault-result').hidden=true;


 if(pending&&data.history.some(row=>row.request_id===pending.request_id))clearPending();
 if(data.refreshed_catalog)catalogs.refreshed=data.refreshed_catalog;
 if(data.history_catalog)catalogs.history=data.history_catalog;if(data.window_catalog)catalogs.window=data.window_catalog;if(data.coupled_catalog)catalogs.coupled=data.coupled_catalog;
 const mode=$('scenario').value,nextCatalog=catalogs[mode]||null;
 if(catalog!==nextCatalog){catalog=nextCatalog;if(catalog&&!catalog.fixed_snapshot){preset(mode==='window'?6:1);$('start-time').min=localInput(catalog.min_start);$('start-time').max=localInput(catalog.max_end);$('end-time').min=localInput(catalog.min_start);$('end-time').max=localInput(catalog.max_end);$('available-history').textContent=`Visszaállított ${mode==='coupled'?'kötött elszívó és elsődleges ablak':mode==='window'?'ablak-esemény':'power_w'} történet: ${dateText(catalog.min_start)} – ${dateText(catalog.max_end)}. Budapesti idő, legfeljebb 6 óra.`;}}
 $('dataset-info').textContent=mode==='refreshed'?(data.refreshed_catalog?`Adatváltozat: ${data.refreshed_catalog.archive_label} mentés · Előkészített szakasz: ${dateText(data.refreshed_catalog.default_start)} – ${dateText(data.refreshed_catalog.default_end)}.`:'A friss adatváltozat még nem elérhető.'):'Adatváltozat: a december 14-i visszaállítás. A korábbi adatok és eredmények megmaradtak.';
 $('preset-label').textContent=mode==='coupled'?'Kiválasztott közös szakasz:':'Utolsó tárolt időszak:';
 if(data.latest?.state==='complete'&&data.latest.summary?.scenario==='daily'){
  for(const id of ['coupled-result','window-result','history-result','cases'])$(id).hidden=true;
  $('summary').textContent='A napi próba eredménye a fenti Teljes napi próba hivatkozáson nézhető meg.';
  $('status').textContent='A teljes napi gyakorlat sikeres; mind a hat virtuális végrehajtó kikapcsolva.';
  $('start').disabled=Boolean(data.running||submitting);$('start').textContent='Gyakorlat indítása';
  for(const id of ['relay','climate']){$(id+'-state').textContent='Kikapcsolva';$(id+'-detail').textContent='A napi próba végén leállított modell.';}
  $('verification').textContent='Ellenőrzött napi futás';return;
 }
 if(data.latest?.state==='complete'&&data.latest.summary?.scenario==='faults'){
  const s=data.latest.summary;
  for(const id of ['coupled-result','window-result','history-result','cases'])$(id).hidden=true;
  $('fault-result').hidden=false;$('fault-checks').replaceChildren();
  const texts=['Elveszett válasz: az első kapcsolás egyszer történt meg.','MQTT-kapcsolat bontva: az offline parancs nem hajtódott végre.','Újracsatlakozás: nem indult sorba állított visszajátszás.','Azonos kérés ismétlése: nincs második kapcsolás.','Normál futás vége: a virtuális modellek kikapcsolva.','Futás megszakítva az alkalmazás után, válasz előtt: napló megőrizve.','A megszakított futás magától nem folytatódik; új futás új modellekkel indul.'];
  for(const text of texts){const li=document.createElement('li');li.textContent=text;$('fault-checks').append(li);}
  $('summary').textContent=`${s.cases} ellenőrzés sikeres · 1 teljes és 1 szándékosan megszakított futás.`;
  $('status').textContent='A hibagyakorlat sikeres. A megszakítás megőrzött eredmény, nem sikertelenül újrapróbált parancs.';
  $('verification').textContent='Ellenőrzött hibagyakorlat';
  for(const id of ['relay','climate']){$(id+'-state').textContent='Leállított modell';$(id+'-detail').textContent='Új gyakorlat új, kikapcsolt modellből indul.';}
  $('start').disabled=Boolean(data.running||submitting);$('start').textContent='Új gyakorlat indítása';
  $('journal').hidden=false;$('run-id').textContent=`Futás: ${s.run_id}`;$('hash').textContent=s.checks.map(v=>`${v.interrupted?'Megszakított':'Teljes'} SHA256: ${v.journal_sha256}`).join(' · ');
  clearTimeout(timer);timer=setTimeout(refresh,5000);return;
 }

 if(data.latest?.state==='complete'&&['coupled','refreshed'].includes(data.latest.summary?.scenario)){renderCoupled(data);return;}
 $('coupled-result').hidden=true;
 if(data.latest?.state==='complete'&&data.latest.summary?.scenario==='window'){renderWindow(data);return;}
 $('window-result').hidden=true;
 const latest=data.latest,summary=latest?.state==='complete'?latest.summary:(!latest?data.baseline:null),historical=summary?.scenario==='history';
 const busy=data.running||submitting;$('start').disabled=busy||(!['standard','faults','refreshed'].includes($('scenario').value)&&!catalog);$('start').textContent=busy?'A gyakorlat fut…':pending?'Korábbi indítás ellenőrzése':$('scenario').value!=='standard'?'Időszak visszajátszása':'Gyakorlat indítása';
 if(data.running)$('status').textContent='A gyakorlat fut. Az eszközök szimuláltak; a befejezést itt jelezzük.';
 else if(latest?.state==='failed')$('status').textContent='A gyakorlat nem fejeződött be. Történeti módban válassz rövidebb vagy másik időszakot; hiányzó adatot nem pótolunk. Nem indítottuk újra automatikusan.';
 else if(latest?.state==='interrupted')$('status').textContent='A korábbi gyakorlat megszakadt. Új gyakorlat külön indítható.';
 else if(summary)$('status').textContent=historical?'A történeti visszajátszás sikeres. A döntések, virtuális parancsok és állapotok ellenőrzöttek.':'A gyakorlat sikeres. Mindkét virtuális eszköz kikapcsolt végállapotban van.';
 else $('status').textContent='Készen áll az első gyakorlatra.';
 $('relay-title').textContent=historical?'Virtuális relé · Alap':'Virtuális kapcsoló';$('climate-title').textContent=historical?'Virtuális relé · +25% küszöb':'Virtuális klíma';
 $('relay-state').textContent=summary?'Kikapcsolva':'—';$('climate-state').textContent=summary?'Kikapcsolva':'—';
 $('relay-detail').textContent=summary?(historical?'A gyakorlat végén leállított modell.':`${summary.states['sim-relay'].power_w} W · modell szerinti végállapot`):'Még nincs ellenőrzött végállapot.';
 $('climate-detail').textContent=summary?(historical?'A gyakorlat végén leállított modell.':`${summary.states['sim-climate'].setpoint_c} °C célérték · modell szerinti végállapot`):'Még nincs ellenőrzött végállapot.';
 $('verification').textContent=summary?'Ellenőrzött futás':data.running?'Folyamatban':'Nincs ellenőrzött eredmény';
 $('history-result').hidden=!historical;$('cases').hidden=historical;$('cases').replaceChildren();
 if(historical){const c=summary.comparison;$('summary').textContent=`${c.samples} eredeti mérés · ${summary.commands} visszaigazolt virtuális parancs · 2 összehasonlított változat.`;$('history-period').textContent=`${dateText(c.start)} – ${dateText(c.end)} · Gyorsított feldolgozás az eredeti minták idejével.`;
  $('baseline-on').textContent=fmt(c.policies.baseline.on_seconds/60)+' perc bekapcsolva';$('variant-on').textContent=fmt(c.policies.higher_threshold.on_seconds/60)+' perc bekapcsolva';
  $('baseline-stats').textContent=`${c.policies.baseline.transitions} állapotváltás · ${fmt(c.policies.baseline.model_energy_wh)} Wh modell`;$('variant-stats').textContent=`${c.policies.higher_threshold.transitions} állapotváltás · ${fmt(c.policies.higher_threshold.model_energy_wh)} Wh modell`;
  $('coverage').textContent=fmt(c.coverage_percent)+'%';$('coverage-detail').textContent=fmt(c.unknown_seconds/60)+' perc ismeretlen szakasz';
  $('history-quality').textContent=`${c.raw_rows} nyers sorból ${c.samples} valódi minta. ${c.retained_points} retained minta nem vezérelt modellt; ${c.unknown_metadata_points} mintánál hiányos az eredeti frissességi metaadat. Ez történeti laborértékelés. Küszöbök: alap ${fmt(c.configs.baseline.fan_on_w)}/${fmt(c.configs.baseline.fan_off_w)} W, változat ${fmt(c.configs.higher_threshold.fan_on_w)}/${fmt(c.configs.higher_threshold.fan_off_w)} W.`;
  if(chartKey!==summary.journal_sha256){drawHistory(c);chartKey=summary.journal_sha256;}
 }else{$('summary').textContent=summary?`${summary.cases.length} lépés sikeres · ${summary.replayed_measurements} történeti minta az eredeti mérési idővel.`:'Az eredmény a gyakorlat befejezése után jelenik meg.';if(summary){for(const item of summary.cases){const li=document.createElement('li');li.textContent=labels[item.name]||'Ellenőrzött lépés';$('cases').append(li);}}chartKey=null;}
 $('journal').hidden=!summary;$('run-id').textContent=summary?`Futás: ${summary.run_id}`:'';$('hash').textContent=summary?`SHA256: ${summary.journal_sha256}`:'';
 clearTimeout(timer);timer=setTimeout(refresh,data.running?750:5000);
}
async function refresh(){try{const response=await fetch('/playground/api/status',{cache:'no-store',signal:AbortSignal.timeout(15000)});if(!response.ok)throw new Error();render(await response.json());}catch{showError('Az állapot most nem olvasható. A kapcsolat helyreállásakor frissítjük.');$('start').disabled=true;clearTimeout(timer);timer=setTimeout(refresh,3000);}}
$('scenario').addEventListener('change',()=>{showError('');$('start').disabled=true;setupMode();if(!submitting)refresh();});
for(const button of document.querySelectorAll('[data-hours]'))button.addEventListener('click',()=>preset(Number(button.dataset.hours)));
$('start').addEventListener('click',async()=>{
 if(submitting)return;showError('');let request;
 try{request=pending||{scenario:$('scenario').value,request_id:crypto.randomUUID().replaceAll('-','')};if(!pending&&!['standard','faults','refreshed'].includes(request.scenario)){request.start=toEpoch($('start-time').value);request.end=toEpoch($('end-time').value);if(!catalog||request.start<catalog.min_start||request.end>catalog.max_end||request.end<=request.start||request.end-request.start>21600)throw new Error('Válassz legfeljebb 6 órás ablakot az elérhető történeten belül.');}}
 catch(error){showError(error.message);return;}
 pending=request;sessionStorage.setItem('hc-playground.pending.v2',JSON.stringify(request));submitting=true;$('start').disabled=true;
 try{const response=await fetch('/playground/api/run',{method:'POST',signal:AbortSignal.timeout(15000),headers:{'Content-Type':'application/json','X-HC-Playground-Token':document.querySelector('meta[name="hc-playground-token"]').content},body:JSON.stringify(request)});if(!response.ok){showError(response.status===409?'Már fut egy gyakorlat, vagy a napló megtelt.':'A gyakorlat nem indítható. Ellenőrizd az időszakot, majd frissítsd az oldalt.');if(response.status===400)clearPending();}else{const ack=await response.json();if(!ack.accepted||ack.job?.request_id!==request.request_id)throw new Error();clearPending();}}
 catch{showError('Az indítás visszaigazolása nem érkezett meg. Újrapróbáláskor ugyanazt a kérést ellenőrizzük.');}
 finally{submitting=false;await refresh();}
});
function renderWindow(data){
 const s=data.latest.summary,c=s.comparison,busy=data.running||submitting;
 $('start').disabled=busy||(!['standard','faults','refreshed'].includes($('scenario').value)&&!catalog);
 $('start').textContent=busy?'A gyakorlat fut…':pending?'Korábbi indítás ellenőrzése':$('scenario').value==='standard'?'Gyakorlat indítása':'Időszak visszajátszása';
 $('status').textContent='Az ablakvédelmi visszajátszás sikeres. A virtuális klímaparancsok és állapotok ellenőrzöttek.';
 $('relay-title').textContent='Virtuális klíma · Mentett késleltetés';$('climate-title').textContent='Virtuális klíma · Azonnali';
 for(const name of ['relay','climate']){$(name+'-state').textContent='Kikapcsolva';$(name+'-detail').textContent='22 °C célérték · a gyakorlat végén leállított modell.';}
 $('verification').textContent='Ellenőrzött futás';$('history-result').hidden=true;$('cases').hidden=true;$('cases').replaceChildren();$('window-result').hidden=false;
 $('summary').textContent=`${c.samples} eredeti ablak-esemény · ${s.commands} visszaigazolt virtuális klímaparancs · 2 változat.`;
 $('window-period').textContent=`${dateText(c.start)} – ${dateText(c.end)} · Eredeti eseményidők, gyorsított virtuális óra.`;
 for(const [name,id] of [['baseline','base'],['immediate','fast']]){$('window-'+id+'-on').textContent=fmt(c.policies[name].on_seconds/60)+' perc bekapcsolva';$('window-'+id+'-stats').textContent=c.policies[name].transitions+' állapotváltás';}
 $('window-coverage').textContent=fmt(c.coverage_percent)+'%';$('window-unknown').textContent=fmt(c.unknown_seconds/60)+' perc ismeretlen kontaktadat';
 $('window-quality').textContent=`Nyitás utáni leállítás: ${c.configs.baseline.open_delay_seconds} s; zárás utáni visszaindítás: ${c.configs.baseline.close_delay_seconds} s. Az azonnali változat mindkettőnél 0 s. ${c.retained_points} retained és ${c.unknown_metadata_points} hiányos metaadatú esemény ismeretlenként kezelve. Az időablak előtti utolsó esemény csak kezdő ablakállapotot ad; történeti klímaállapotot nem veszünk át.`;
 if(chartKey!==s.journal_sha256){
  const svg=$('window-chart');svg.replaceChildren();const W=Math.max(280,Math.round(svg.parentElement.clientWidth)),L=48,R=W-12;
  svg.setAttribute('viewBox',`0 0 ${W} 270`);const x=t=>L+Math.max(0,Math.min(1,(t-c.start)/(c.end-c.start)))*(R-L);
  const band=(values,base,color)=>{let previous=null;for(const row of values){if(previous&&previous.value!==null){const y=base-(previous.value?20:0),endY=row.value===null?y:base-(row.value?20:0);svg.append(svgNode('polyline',{points:`${x(previous.at)},${y} ${x(row.at)},${y} ${x(row.at)},${endY}`,stroke:color,fill:'none','stroke-width':2}));}previous=row;}};
  for(const [base,label]of [[80,'Ablak'],[160,'Mentett'],[220,'Azonnali']]){svg.append(svgNode('line',{x1:L,x2:R,y1:base,y2:base,stroke:'#35474d'}));svg.append(svgNode('text',{x:0,y:base-28,fill:'#a7b9b0','font-size':11},label));}
  const contact=c.timeline.map(r=>({at:Math.max(c.start,r.at),value:r.contact}));if(contact[0].at>c.start)contact.unshift({at:c.start,value:null});contact.push({at:c.end,value:contact.at(-1).value});band(contact,80,'#8cb9ed');
  for(const [name,base,color]of [['baseline',160,'#b9e6cd'],['immediate',220,'#f0bc7f']]){const rows=[{at:c.start,value:false},...c.changes.filter(r=>r.profile===name).map(r=>({at:r.at,value:r.desired}))];rows.push({at:c.end,value:rows.at(-1).value});band(rows,base,color);}
  for(const [at,anchor]of [[c.start,'start'],[c.end,'end']])svg.append(svgNode('text',{x:x(at),y:260,'text-anchor':anchor,fill:'#a7b9b0','font-size':11},dateText(at).slice(-8)));
  $('window-rows').replaceChildren();for(const row of c.timeline){const tr=document.createElement('tr');for(const text of [dateText(row.at)+(row.seed?' · kezdőállapot':''),row.contact===null?'Ismeretlen':row.contact?'Zárva':'Nyitva',row.baseline?'Be':'Ki',row.immediate?'Be':'Ki']){const td=document.createElement('td');td.textContent=text;tr.append(td);}$('window-rows').append(tr);}chartKey=s.journal_sha256;
 }
 $('journal').hidden=false;$('run-id').textContent=`Futás: ${s.run_id}`;$('hash').textContent=`SHA256: ${s.journal_sha256}`;
 clearTimeout(timer);timer=setTimeout(refresh,data.running?750:5000);
}
function renderCoupled(data){
 const s=data.latest.summary,c=s.comparison,busy=data.running||submitting;
 $('start').disabled=busy||(!['standard','faults','refreshed'].includes($('scenario').value)&&!catalog);$('start').textContent=busy?'A gyakorlat fut…':pending?'Korábbi indítás ellenőrzése':$('scenario').value==='standard'?'Gyakorlat indítása':'Időszak visszajátszása';
 $('status').textContent='A közös vezérlési próba sikeres. A bemenetek, HC-döntések és három virtuális végrehajtó állapotai ellenőrzöttek.';
 $('relay-title').textContent='Virtuális klíma · Összehangolt';$('climate-title').textContent='Virtuális klíma · Csak ablak';
 for(const name of ['relay','climate']){$(name+'-state').textContent='Kikapcsolva';$(name+'-detail').textContent='22 °C célérték · a gyakorlat végén leállított modell.';}
 $('verification').textContent='Ellenőrzött futás';$('history-result').hidden=true;$('window-result').hidden=true;$('cases').hidden=true;$('cases').replaceChildren();$('coupled-result').hidden=false;
 $('summary').textContent=`${c.power_samples} eredeti elszívómérés + ${c.contact_events} eredeti ablak-esemény · ${s.commands} visszaigazolt virtuális parancs.`;
 $('coupled-period').textContent=(s.scenario==='refreshed'?`Adatváltozat: ${s.dataset.archive_label} mentés · `:'Adatváltozat: december 14-i visszaállítás · ')+`${dateText(c.start)} – ${dateText(c.end)} · Eredeti eseményidők, gyorsított virtuális óra.`;
 $('coupled-binding').textContent='Eszközkötések ellenőrizve: a beállított elszívó teljesítménye és az elsődleges, klíma szempontjából releváns ablak. Általános helyettesítő mérés nincs.';
 for(const [name,id]of [['coordinated','main'],['window_only','reference']]){$('coupled-'+id+'-on').textContent=fmt(c.policies[name].on_seconds/60)+' perc bekapcsolva';$('coupled-'+id+'-stats').textContent=c.policies[name].transitions+' állapotváltás';}
 $('coupled-coverage').textContent=fmt(c.coverage_percent)+'%';$('coupled-unknown').textContent=fmt(c.unknown_seconds/60)+' perc részben ismeretlen bemenet';
 $('coupled-extractor').textContent=`Virtuális elszívó: ${fmt(c.policies.extractor.on_seconds/60)} perc aktív, ${c.policies.extractor.transitions} állapotváltás. Végállapot: kikapcsolva. Teljesítményadat-lefedettség: ${fmt(c.power_coverage_percent)}%; kontaktadat: ${fmt(c.contact_coverage_percent)}%.`;
 $('coupled-config').textContent=`Elszívóküszöbök: ${fmt(c.config.fan.fan_on_w)}/${fmt(c.config.fan.fan_off_w)} W, megerősítés ${c.config.fan.fan_on_seconds}/${c.config.fan.fan_off_seconds} s. Ablaknyitás utáni leállítás: ${c.config.window.open_delay_seconds} s; zárás/kivétel utáni visszaengedés: ${c.config.window.close_delay_seconds} s. ${c.retained_points} retained, ${c.unknown_metadata_points} hiányos metaadatú bemenet ismeretlenként kezelve.`;
 if(chartKey!==s.journal_sha256){
  const svg=$('coupled-chart');svg.replaceChildren();const W=Math.max(280,Math.round(svg.parentElement.clientWidth)),L=58,R=W-12;
  svg.setAttribute('viewBox',`0 0 ${W} 355`);const x=t=>L+Math.max(0,Math.min(1,(t-c.start)/(c.end-c.start)))*(R-L);
  const band=(values,base,color)=>{let previous=null;for(const row of values){if(previous&&previous.value!==null){const y=base-(previous.value?18:0),endY=row.value===null?y:base-(row.value?18:0);svg.append(svgNode('polyline',{points:`${x(previous.at)},${y} ${x(row.at)},${y} ${x(row.at)},${endY}`,stroke:color,fill:'none','stroke-width':2}));}previous=row;}};
  const power=c.timeline.filter(r=>r.metric==='power'),max=Math.max(1,...power.map(r=>Math.max(0,r.value))),y=v=>100-v/max*65;
  svg.append(svgNode('text',{x:0,y:25,fill:'#a7b9b0','font-size':11},fmt(max)+' W'));
  for(let i=0;i<power.length;i++){const row=power[i],prev=power[i-1];if(row.trusted&&row.value>=0){svg.append(svgNode('circle',{cx:x(row.at),cy:y(row.value),r:2,fill:'#8cb9ed'}));if(prev&&prev.trusted&&prev.value>=0&&row.at-prev.at<=315)svg.append(svgNode('line',{x1:x(prev.at),y1:y(prev.value),x2:x(row.at),y2:y(row.value),stroke:'#8cb9ed','stroke-width':1.5}));}}
  for(const [base,label]of [[100,'0 W'],[150,'Ablak'],[200,'Elszívó'],[250,'Közös'],[300,'Ablakos']]){svg.append(svgNode('line',{x1:L,x2:R,y1:base,y2:base,stroke:'#35474d'}));svg.append(svgNode('text',{x:0,y:base-22,fill:'#a7b9b0','font-size':11},label));}
  const contacts=c.timeline.filter(r=>r.metric==='contact').map(r=>({at:Math.max(c.start,r.at),value:r.contact}));if(contacts[0].at>c.start)contacts.unshift({at:c.start,value:null});contacts.push({at:c.end,value:contacts.at(-1).value});band(contacts,150,'#8cb9ed');
  for(const [name,base,color]of [['extractor',200,'#b9e6cd'],['coordinated',250,'#b9e6cd'],['window_only',300,'#f0bc7f']]){const rows=[{at:c.start,value:false},...c.changes.filter(r=>r.profile===name).map(r=>({at:r.at,value:r.desired}))];rows.push({at:c.end,value:rows.at(-1).value});band(rows,base,color);}
  for(const [at,anchor]of [[c.start,'start'],[c.end,'end']])svg.append(svgNode('text',{x:x(at),y:340,'text-anchor':anchor,fill:'#a7b9b0','font-size':11},dateText(at).slice(-8)));
  const names={extractor:'Elszívó',coordinated:'Összehangolt klíma',window_only:'Csak ablakos klíma'},reasons={hc_fan_hysteresis:'Teljesítményküszöb és megerősítési idő',power_unknown_lab_guard:'Nem friss teljesítmény: laborvédelmi leállítás',primary_air_exemption:'Elsődleges levegőbevezető: működő elszívó mellett engedett',window_unknown:'Nem igazolt ablakállapot',window_open:'Nyitott ablak: leállítási késleltetés letelt',window_closed:'Zárt ablak: visszaengedés',cleanup:'A gyakorlat végi leállítás'};
  const rows=c.timeline.map((r,i)=>({at:r.at,order:0,index:i,values:[dateText(r.at)+(r.seed?' · kezdőadat':''),r.metric==='power'?`Elszívómérés: ${fmt(r.value)} W`:`Ablak: ${r.contact===null?'ismeretlen':r.contact?'zárva':'nyitva'}`,!s.evaluations[i]?'Kezdőadatok betöltése':s.evaluations[i].primary_exempt?(s.evaluations[i].blocked?`Elsődleges kivétel megvan; visszaengedés ${s.evaluations[i].close_remaining_seconds} s múlva`:'Elsődleges levegőbevezető-kivétel aktív'):s.evaluations[i].blocked?'Ablakvédelem tilt / késleltet':'Ablakvédelem enged','A kapcsolási parancsok külön sorban láthatók']}));
  for(const r of s.execution){const actual=r.profile==='extractor'?r.actual_state.switch:r.actual_state.power;rows.push({at:r.at,order:1,index:r.sequence,values:[dateText(r.at),r.reason==='cleanup'?'Gyakorlat vége':r.profile==='extractor'?'Elszívó teljesítménybemenete':`Ablak: ${r.contact===null?'ismeretlen':r.contact?'zárva':'nyitva'} · elszívó ${r.power_known?(r.fan_active?'aktív':'inaktív'):'nem igazolt'}`,`${names[r.profile]} ${r.desired?'BE':'KI'} · ${reasons[r.reason]||'Ellenőrzött döntés'}`,`${r.acknowledgement==='applied'?'Visszaigazolt':'Nem igazolt'} · ${actual?'Be':'Ki'}${r.profile==='extractor'?'':' · 22 °C'}`]});}
  rows.sort((a,b)=>a.at-b.at||a.order-b.order||a.index-b.index);$('coupled-rows').replaceChildren();for(const row of rows){const tr=document.createElement('tr');for(const text of row.values){const td=document.createElement('td');td.textContent=text;tr.append(td);}$('coupled-rows').append(tr);}chartKey=s.journal_sha256;
 }
 $('journal').hidden=false;$('run-id').textContent=`Futás: ${s.run_id}`;$('hash').textContent=`SHA256: ${s.journal_sha256}`;
 clearTimeout(timer);timer=setTimeout(refresh,data.running?750:5000);
}
$('reset').addEventListener('click',async()=>{
 if(submitting||pending)return;
 let request;
 try{request=JSON.parse(sessionStorage.getItem('hc-playground.reset.v1')||'null');}catch{}
 if(!request||request.action!=='reset'||!/^[a-f0-9]{32}$/.test(request.request_id||''))request={action:'reset',request_id:crypto.randomUUID().replaceAll('-','')};
 sessionStorage.setItem('hc-playground.reset.v1',JSON.stringify(request));submitting=true;$('reset').disabled=true;showError('');
 try{
  const response=await fetch('/playground/api/reset',{method:'POST',signal:AbortSignal.timeout(15000),headers:{'Content-Type':'application/json','X-HC-Playground-Token':document.querySelector('meta[name="hc-playground-token"]').content},body:JSON.stringify(request)});
  if(!response.ok)throw new Error();
  const receipt=await response.json();if(!receipt.ok||receipt.request_id!==request.request_id)throw new Error();
  sessionStorage.removeItem('hc-playground.reset.v1');clearPending();chartKey=null;
 }catch{showError('Az alaphelyzet visszaigazolása nem érkezett meg, vagy gyakorlat fut. Az ismétlés ugyanazt a kérést ellenőrzi.');}
 finally{submitting=false;await refresh();}
});
setupMode();refresh();
