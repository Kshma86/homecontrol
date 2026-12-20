const number=v=>typeof v==='number'&&Number.isFinite(v)&&v>=0;
export function checkedJoint(data,ids,forecastSha){
 const r=data?.simulation,expected=[...ids].sort((a,b)=>a-b);
 if(data?.ok!==true||r?.schema!=='hc.energy.joint.optimizer.v1'||JSON.stringify(r.entity_ids)!==JSON.stringify(expected)||r.forecast_sha256!==forecastSha||r.planning_only!==true||r.can_create_session!==false||r.can_issue_energy_commands!==false||r.execution_eligible!==false||r.physical_balance_verified!==false||r.actual_savings_kwh!==null||r.actual_savings_huf!==null||!['ready','insufficient_data','no_feasible_plan'].includes(r.status)||!Array.isArray(r.consumers)||r.consumers.length!==2)throw new Error('Hibás közös tervezési válasz.');
 if(r.status!=='ready')return r;
 if(!Number.isInteger(r.scenarios_checked)||r.scenarios_checked<1||r.scenarios_checked>9216||!/^[a-f0-9]{64}$/.test(r.recommendation_sha256))throw new Error('Hibás keresési eredmény.');
 for(const plan of [r.baseline,r.recommended]){
  if(!plan||!Array.isArray(plan.runs)||plan.runs.length!==2||JSON.stringify(plan.runs.map(x=>x.entity_id))!==JSON.stringify(expected))throw new Error('Hiányos fogyasztói terv.');
  for(const key of ['additional_import_kwh','lost_export_kwh','load_kwh','high_power_additional_import_kwh','peak_additional_w','high_power_peak_additional_w'])if(!number(plan[key]))throw new Error('Hibás közös energiaadat.');
  let load=0;for(const run of plan.runs){const duration=(Date.parse(run.end)-Date.parse(run.start))/1000;
   if(!(duration>0&&duration<=21600)||!number(run.watts)||run.watts===0||run.watts>1e6||!number(run.uncertainty_w)||run.uncertainty_w>1e6)throw new Error('Hibás feladatadat.');
   load+=run.watts*duration/3600000;
  }
  if(Math.abs(load-plan.load_kwh)>1e-8||Math.abs(plan.load_kwh-plan.additional_import_kwh-plan.lost_export_kwh)>1e-8||plan.high_power_additional_import_kwh+1e-8<plan.additional_import_kwh||plan.high_power_peak_additional_w<plan.peak_additional_w)throw new Error('Ellentmondó közös mérleg.');
 }
 if(!number(r.estimated_import_reduction_kwh)||Math.abs(r.baseline.load_kwh-r.recommended.load_kwh)>1e-8||Math.abs(r.estimated_import_reduction_kwh-r.baseline.additional_import_kwh+r.recommended.additional_import_kwh)>1e-8)throw new Error('Nem azonos feladatok összevetése.');
 return r;
}
