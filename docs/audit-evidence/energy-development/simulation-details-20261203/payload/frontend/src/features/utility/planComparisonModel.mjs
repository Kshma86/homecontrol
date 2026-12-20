function scenario(value){
 if(!value||!Number.isFinite(Date.parse(value.start))||!Number.isFinite(Date.parse(value.end))||Date.parse(value.end)<=Date.parse(value.start))return false;
 return ['additional_import_kwh','lost_export_kwh','load_kwh'].every(key=>typeof value[key]==='number'&&Number.isFinite(value[key])&&value[key]>=0);
}
export function planComparison(plan){
 if(plan?.schema!=='hc.energy.optimizer.v1'||plan.status!=='ready'||!scenario(plan.baseline)||!scenario(plan.recommended)||!Array.isArray(plan.candidates)||plan.candidates.length<1||plan.candidates.length>97||!plan.candidates.every(scenario))return null;
 const a=plan.baseline,b=plan.recommended;
 if(Math.abs(a.load_kwh-b.load_kwh)>1e-8*Math.max(1,a.load_kwh,b.load_kwh)||Math.abs((Date.parse(a.end)-Date.parse(a.start))-(Date.parse(b.end)-Date.parse(b.start)))>1)return null;
 if(!plan.candidates.some(row=>row.start===a.start&&row.end===a.end)||!plan.candidates.some(row=>row.start===b.start&&row.end===b.end))return null;
 return {baseline:a,recommended:b,candidates:plan.candidates,objective:plan.objective==='configured_gross_incremental_cost'?'A beállított bruttó díjak szerinti becsült többletköltség.':'A becsült hálózati többletvételezés.',sameStart:a.start===b.start&&a.end===b.end};
}
export function highPowerImport(row){return typeof row?.high_power_additional_import_kwh==='number'&&Number.isFinite(row.high_power_additional_import_kwh)&&row.high_power_additional_import_kwh>=row.additional_import_kwh?row.high_power_additional_import_kwh:null;}
