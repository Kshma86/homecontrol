export const DAILY_STATES={complete:'Teljes',partial:'Részleges',empty:'Mentve, használható szakasz nélkül',missing:'Nincs mentett nap',awaiting_collection:'A gyűjtési időablakra vár',ambiguous:'Több változat – nincs kiválasztva',invalid:'Ellenőrzési hiba'};
export function checkedDailyCoverage(data){
 const r=data?.report;
 if(data?.ok!==true||data?.available!==true||r?.schema!=='hc.energy.daily.coverage.v1'||r.period?.timezone!=='UTC'||!Array.isArray(r.days)||!Number.isInteger(r.period.days)||r.period.days<1||r.period.days>31||r.days.length!==r.period.days||!Array.isArray(r.source_options)||!r.source_options.includes(r.source_id))throw new Error('A napi adatok nem olvashatók.');
 const seen=new Set();
 for(const row of r.days){
  if(!Object.hasOwn(DAILY_STATES,row.state)||typeof row.day!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(row.day)||seen.has(row.day))throw new Error('Hibás napi adat.');
  const date=new Date(row.day+'T00:00:00Z');if(!Number.isFinite(date.getTime())||date.toISOString().slice(0,10)!==row.day)throw new Error('Hibás nap.');seen.add(row.day);
  if(row.coverage_ratio!==null&&(!Number.isFinite(row.coverage_ratio)||row.coverage_ratio<0||row.coverage_ratio>1))throw new Error('Hibás lefedettség.');
  for(const key of ['known_import_kwh','known_export_kwh'])if(row[key]!==null&&(typeof row[key]!=='string'||!/^\d+(?:\.\d+)?$/.test(row[key])||!Number.isFinite(Number(row[key]))))throw new Error('Hibás energiaadat.');
 }
 return r;
}
export function dailyEnergy(value){return value!==null&&typeof value==='string'&&/^\d+(?:\.\d+)?$/.test(value)&&Number.isFinite(Number(value))?Number(value).toLocaleString('hu-HU',{maximumFractionDigits:3})+' kWh':'Nincs adat';}
export function dailyCoverageHours(row){return row.coverage_ratio!==null&&Number.isFinite(row.coverage_ratio)?(row.coverage_ratio*24).toLocaleString('hu-HU',{maximumFractionDigits:2})+' / 24 óra':'Nincs adat';}
export function dailyIssue(key){return ({duplicate_receipt_time:'Azonos fogadási időpont',counter_observation_gap:'Mérési rés',context_or_continuity_boundary:'Folytonossági határ'})[key]||'További adatminőségi jelzés';}
