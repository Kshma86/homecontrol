export function siteFixture() {
  const start=Date.parse('2026-11-30T00:00:00Z')/1000,end=start+3600;
  const input={schema:'hc.energy.balance.v1',unit:'kWh',start,end,topology:'grid_pv_no_storage',boundary_id:'site-ac',configuration_version:'c1',channels:{}};
  for (const [role,value] of [['production',2],['grid_import',1],['grid_export',.5]]) input.channels[role]={value,unit:'kWh',start,end,covered_seconds:3600,origin:'measured',time_basis:'physical',boundary_id:'site-ac',configuration_version:'c1'};
  const section={input,start,end,coverage_seconds:3600,partial:false,common_run_count:1};
  return {schema:'hc.energy.site.balance.v1',window:'day',state:'available',configuration:{boundary_id:'site-ac',revision:'c1',topology:'grid_pv_no_storage'},
    requested:{start:new Date(start*1000).toISOString(),end:new Date(end*1000).toISOString()},house:section,grid:structuredClone(section)};
}

