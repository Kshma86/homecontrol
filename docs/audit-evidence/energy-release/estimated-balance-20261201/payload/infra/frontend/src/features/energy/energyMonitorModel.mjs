// Observation estimates are intentionally separate from the strict physical model.
export function energyMonitorModel(data, now=Date.now()) {
  const numeric=v=>typeof v==='number'&&Number.isFinite(v);
  const generated=Date.parse(data?.generated_at), start=Date.parse(data?.requested_start);
  const p=data?.period, c=data?.channels_kwh, config=data?.configuration;
  if(data?.schema!=='hc.energy.monitor.balance.v1'||data.estimated!==true||data.partial!==true
      ||data.physical_balance_verified!==false||data.time_basis!=='common_receipt_observation_intervals'
      ||data.window!=='day'||!data.available||data.state!=='available'
      ||config?.topology!=='grid_pv_no_storage'||!config?.revision||!config?.boundary_id
      ||!Number.isFinite(generated)||!Number.isFinite(start)||generated>now+5000||now-generated>180000
      ||!p||p.partial!==true||!numeric(p.start)||!numeric(p.end)||p.start*1000<start||p.end<=p.start
      ||p.end*1000>generated||!numeric(p.covered_seconds)||Math.abs(p.covered_seconds-(p.end-p.start))>.001
      ||!c||!['production','grid_import','grid_export'].every(k=>numeric(c[k])&&c[k]>=0)
      ||!numeric(data.house_kwh)||data.house_kwh<0
      ||Math.abs(data.house_kwh-(c.production+c.grid_import-c.grid_export))>1e-6
      ||!numeric(data.grid_balance_kwh)||Math.abs(data.grid_balance_kwh-(c.grid_export-c.grid_import))>1e-6)return null;
  const own=c.production-c.grid_export;
  const validOwn=own>=0&&own<=data.house_kwh;
  return {house:data.house_kwh, grid:data.grid_balance_kwh, channels:c,
    own:validOwn?own:null, consumptionRatio:validOwn&&c.production>0?own/c.production:null,
    sufficiencyRatio:validOwn&&data.house_kwh>0?own/data.house_kwh:null,
    period:p, stale:generated-p.end*1000>7200000, generated, requestedStart:start};
}
