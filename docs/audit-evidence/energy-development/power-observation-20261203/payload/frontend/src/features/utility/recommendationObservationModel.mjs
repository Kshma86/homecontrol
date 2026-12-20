export const observationStates={pending:'Az időszakra vár',no_data:'Nincs használható adat',partial:'Részleges',complete:'Teljes időlefedettség'};
const metrics={energy_kwh:['device_counter',false],energy_calc_kwh:['hc_power_integration',true],power_w_integrated_kwh:['saved_power_samples',true]};
const number=v=>typeof v==='number'&&Number.isFinite(v)&&v>=0;
export function checkedObservation(data,entity,sha){
 const r=data?.report,duration=(Date.parse(r?.period?.end)-Date.parse(r?.period?.start))/1000;
 if(data?.ok!==true||data.available!==true||r?.schema!=='hc.energy.recommendation.observation.v1'||r.entity_id!==entity||r.recommendation_sha256!==sha||!(duration>0&&duration<=21600)||typeof r.period_complete!=='boolean'||!Array.isArray(r.channels)||![2,3].includes(r.channels.length)||r.read_only!==true||r.can_issue_energy_commands!==false||r.task_execution_verified!==false||r.actual_savings_kwh!==null||r.actual_savings_huf!==null||r.expected_task_energy_kwh!==null&&!number(r.expected_task_energy_kwh))throw new Error('A megfigyelés nem ellenőrizhető.');
 const seen=new Set();for(const c of r.channels){
  const metric=metrics[c.metric_key];
  if(!metric||seen.has(c.metric_key)||c.basis!==metric[0]||c.estimated!==metric[1]||!Object.hasOwn(observationStates,c.state)||!number(c.covered_seconds)||c.covered_seconds>duration||!number(c.coverage_ratio)||Math.abs(c.coverage_ratio-c.covered_seconds/duration)>1e-10||!Number.isInteger(c.rows)||c.rows<0||c.rows>40000||!Array.isArray(c.issues)||!c.issues.every(v=>typeof v==='string')||c.physical_time_verified!==false||c.causal_savings_verified!==false)throw new Error('Hibás megfigyelési adat.');
  if(c.state==='pending'&&r.period_complete||c.state!=='pending'&&!r.period_complete)throw new Error('Hibás időszakállapot.');
  if(['pending','no_data'].includes(c.state)?c.known_energy_kwh!==null||c.covered_seconds!==0:!number(c.known_energy_kwh)||c.covered_seconds<=0||c.state==='complete'&&c.covered_seconds!==duration||c.state==='partial'&&c.covered_seconds>=duration)throw new Error('Hibás lefedettség.');
  seen.add(c.metric_key);
 }if(!seen.has('energy_kwh')||!seen.has('energy_calc_kwh'))throw new Error('Hiányzó számlálócsatorna.');return r;
}
export function observationLabel(metric){return ({energy_kwh:'Eszköz energiaszámlálója',energy_calc_kwh:'HC mentett energiaszámlálója · becsült',power_w_integrated_kwh:'Teljesítménymintákból számolt fogyasztás · becsült'})[metric]||'Ismeretlen forrás';}
export function observationIssue(key){return ({duplicate_timestamp:'Azonos időpontú minták',unverified_or_retained_row:'Nem igazolt vagy korábbi állapotot ismétlő minta',invalid_counter:'Hibás számláló',source_changed:'Változó mérési forrás',counter_gap_or_duplicate:'Mérési rés',counter_reset:'Számláló-visszaállás',invalid_power:'Hibás teljesítményminta',power_sample_gap:'Egy percnél nagyobb mintaköz'})[key]||'További adatminőségi jelzés';}
