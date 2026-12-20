'use strict';
const $=id=>document.getElementById(id),fmt=n=>new Intl.NumberFormat('hu-HU',{maximumFractionDigits:2}).format(n);
const date=new Intl.DateTimeFormat('hu-HU',{timeZone:'Europe/Budapest',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'});
const time=t=>date.format(new Date(t*1000));
const labels={baseline:'Mentett szabályok',immediate:'Azonnali ablakreakció',higher_threshold:'25%-kal magasabb küszöbök'};
const key='hc-playground.daily.pending.v1';let pending=null,busy=false,summary=null,lastRun=null,generation;
try{const p=JSON.parse(sessionStorage.getItem(key)||'null');if(p&&p.scenario==='daily'&&/^[a-f0-9]{32}$/.test(p.request_id)&&Object.keys(p).length===2)pending=p;}catch{}
function error(text){$('error').hidden=!text;$('error').textContent=text;}
function svg(kind,attrs,text){const e=document.createElementNS('http://www.w3.org/2000/svg',kind);for(const[k,v]of Object.entries(attrs))e.setAttribute(k,String(v));if(text!==undefined)e.textContent=text;return e;}
function draw(c){
 const chart=$('daily-chart');chart.replaceChildren();const W=Math.max(280,Math.round(chart.parentElement.clientWidth)),L=W<500?92:145,R=W-8;
 const openings=Object.keys(c.openings),lanes=1+openings.length+3,H=lanes*43+50;chart.setAttribute('viewBox',`0 0 ${W} ${H}`);
 const x=t=>L+(Math.max(c.start,Math.min(c.end,t))-c.start)/(c.end-c.start)*(R-L);
 const power=c.timeline.filter(p=>p.channel==='extractor'),max=Math.max(1,...power.filter(p=>p.trusted).map(p=>p.value));
 function line(points,color){chart.append(svg('polyline',{points:points.map(p=>p.join(',')).join(' '),fill:'none',stroke:color,'stroke-width':1.5}));}
 function lane(label,n){const y=n*43+31;chart.append(svg('text',{x:0,y:y-8,fill:'#a7b9b0','font-size':W<500?9:11},label));chart.append(svg('line',{x1:L,x2:R,y1:y,y2:y,stroke:'#35474d'}));return y;}
 let y=lane('Elszívó · W',0),previous=null;
 for(const p of power){if(!p.trusted||p.value<0){previous=null;continue;}const at=Date.parse(new Date(p.at*1000).toISOString())/1000;
  if(at>=c.start){chart.append(svg('circle',{cx:x(at),cy:y-p.value/max*26,r:1.6,fill:'#8cb9ed'}));if(previous&&at-previous.at<=315)line([[x(previous.at),y-previous.value/max*26],[x(at),y-p.value/max*26]],'#8cb9ed');}previous=p;}
 function binary(events,base,color,initial){let state=initial,at=c.start;
  for(const p of [...events,{at:c.end,state:null,terminal:true}]){if(p.at<c.start){state=p.state;continue;}
   const yy=base-(state===true?16:0);if(state===null)line([[x(at),base-8],[x(p.at),base-8]],'#687b82');else line([[x(at),yy],[x(p.at),yy]],color);
   if(!p.terminal&&state!==null&&p.state!==null)line([[x(p.at),yy],[x(p.at),base-(p.state?16:0)]],color);at=p.at;state=p.state;}
 }
 openings.forEach((channel,i)=>{y=lane(`Ablak ${i+1}${c.openings[channel]==='primary'?' · elsődleges':''}`,i+1);binary(c.timeline.filter(p=>p.channel===channel).map(p=>({at:p.at,state:p.trusted?Boolean(p.value):null})),y,'#8cb9ed',null);});
 Object.entries(labels).forEach(([v,label],i)=>{y=lane(({baseline:'Mentett',immediate:'Azonnali',higher_threshold:'+25% küszöb'})[v],openings.length+1+i);binary(c.changes.filter(r=>r.profile===v+'_climate').map(r=>({at:r.at,state:r.desired})),y,['#b9e6cd','#f0bc7f','#c6a9ec'][i],false);});
 for(const[t,a]of [[c.start,'start'],[c.end,'end']])chart.append(svg('text',{x:x(t),y:H-8,'text-anchor':a,fill:'#a7b9b0','font-size':10},time(t).slice(-8)));
}
function show(s){summary=s;const c=s.comparison;$('result').hidden=false;
 $('totals').textContent=`${s.replayed_measurements} eredeti bemenet · ${c.opening_count} nyílászáró · ${s.commands} visszaigazolt virtuális parancs · 3 változat · ${time(c.start)} – ${time(c.end)}.`;
 $('cards').replaceChildren();for(const[v,label]of Object.entries(labels)){const card=document.createElement('article'),title=document.createElement('h3'),strong=document.createElement('strong'),detail=document.createElement('p');title.textContent=label;
  const climate=c.policies[v+'_climate'],fan=c.policies[v+'_fan'];strong.textContent=`${fmt(climate.on_seconds/60)} perc klíma bekapcsolva`;
  detail.textContent=`${climate.transitions} klíma-állapotváltás · ${fmt(fan.on_seconds/60)} perc virtuális elszívó.`;detail.className='muted';card.append(title,strong,detail);$('cards').append(card);}
 $('coverage').textContent=`Közösen ismert bemeneti idő: ${fmt(c.coverage_percent)}%. Ismeretlen szakasz: ${fmt(c.unknown_seconds/60)} perc. Teljesítmény: ${fmt(c.power_coverage_percent)}%; az összes kontakt együtt: ${fmt(c.contact_coverage_percent)}%.`;
 const base=c.configs.baseline,higher=c.configs.higher_threshold;
 $('configuration').textContent=`Mentett küszöbök: ${fmt(base.fan.fan_on_w)}/${fmt(base.fan.fan_off_w)} W; megerősítés: ${base.fan.fan_on_seconds}/${base.fan.fan_off_seconds} s. Magasabb küszöbök: ${fmt(higher.fan.fan_on_w)}/${fmt(higher.fan.fan_off_w)} W. Ablaknyitás utáni leállítás/zárás utáni újraengedés: ${base.window.open_delay_seconds}/${base.window.close_delay_seconds} s; az azonnali változatban 0/0 s. ${c.retained_points} retained, ${c.unknown_metadata_points} hiányos metaadatú bemenet ismeretlenként kezelve.`;
 $('rows').replaceChildren();const names=Object.fromEntries(Object.keys(c.openings).map((v,i)=>[v,`Ablak ${i+1}`]));
 const rows=c.timeline.map(p=>({at:p.at,cells:[time(p.at)+(p.seed?' · kezdőadat':''),p.channel==='extractor'?'Elszívómérés':names[p.channel],p.metric==='power'?fmt(p.value)+' W':p.value?'Zárva':'Nyitva',p.trusted?'Eredeti, megőrzött időbélyeg':'Ismeretlen metaadat / retained']}));
 for(const r of c.changes){const v=r.profile.replace(/_(fan|climate)$/,'');rows.push({at:r.at,cells:[time(r.at),labels[v]+(r.profile.endsWith('_fan')?' · elszívó':' · klíma'),r.desired?'Bekapcsolás':'Kikapcsolás','Visszaigazolt · '+(r.primary_exempt?'elsődleges levegőbevezető-kivétel':r.reason==='power_unknown_lab_guard'?'elévült / ismeretlen teljesítmény':'HC kapcsolási döntés')]});}
 rows.sort((a,b)=>a.at-b.at);for(const row of rows){const tr=document.createElement('tr');for(const text of row.cells){const td=document.createElement('td');td.textContent=text;tr.append(td);}$('rows').append(tr);}
 $('run-id').textContent='Futás: '+s.run_id;$('hash').textContent='SHA256: '+s.journal_sha256;draw(c);
}
async function status(){try{
 const response=await fetch('/playground/api/status',{cache:'no-store'});if(!response.ok)throw Error('Az állapot nem olvasható.');const data=await response.json();
 if(generation!==undefined&&generation!==data.session_generation){summary=null;lastRun=null;$('result').hidden=true;}generation=data.session_generation;
 const c=data.daily_catalog;if(!c)throw Error('A napi adatváltozat még nem elérhető.');
 $('dataset').textContent=`Mentés: ${c.archive_label} · ${time(c.default_start)} – ${time(c.default_end)} · ${c.samples} eredeti bemenet, ${c.opening_count} nyílászáró.`;
 const row=data.latest;if(pending&&(row?.request_id===pending.request_id||data.history.some(r=>r.request_id===pending.request_id))){pending=null;sessionStorage.removeItem(key);}
 if(row?.state==='complete'&&row.summary?.scenario==='daily'){
  if(lastRun!==row.summary.run_id){show(row.summary);lastRun=row.summary.run_id;}
  $('status').textContent='A napi gyakorlat sikeres. A napló és minden végrehajtás ellenőrzött.';
 }else if(data.running)$('status').textContent='Gyakorlat folyamatban. Az eredmény elkészültéig várj; a böngésző frissíthető.';
 else if(row?.state==='failed'||row?.state==='interrupted')$('status').textContent='Az előző gyakorlat nem fejeződött be. Nincs automatikus ismétlés; a napló megmaradt.';
 else $('status').textContent='Az előkészített teljes nap indítható. A korábbi gyakorlatok naplói megmaradnak.';
 $('start').disabled=busy||data.running;$('start').textContent=pending?'Korábbi indítás ellenőrzése':'Új napi gyakorlat indítása';
 }catch(e){error(e.message);$('start').disabled=true;}}
$('start').addEventListener('click',async()=>{if(busy)return;busy=true;$('start').disabled=true;error('');
 if(!pending){pending={scenario:'daily',request_id:crypto.randomUUID().replaceAll('-','')};sessionStorage.setItem(key,JSON.stringify(pending));}
 try{const response=await fetch('/playground/api/run',{method:'POST',headers:{'Content-Type':'application/json','X-HC-Playground-Token':document.querySelector('meta[name="hc-playground-token"]').content},body:JSON.stringify(pending)});
  if(!response.ok)throw Error(response.status===409?'Másik gyakorlat fut, vagy a napló megtelt.':response.status===403?'A munkamenet lejárt. Frissítsd az oldalt.':'Az indítás nem igazolható. Az ismételt gombnyomás ugyanazt a kérést ellenőrzi.');
 }catch(e){error(e.message);}finally{busy=false;await status();}});
window.addEventListener('resize',()=>{if(summary)draw(summary.comparison);});status();setInterval(status,2500);
