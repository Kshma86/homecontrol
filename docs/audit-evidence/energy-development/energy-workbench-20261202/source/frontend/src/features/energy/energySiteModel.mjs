import { energyBalance } from './energyBalance.mjs';

export function energySiteModel(data) {
  const empty = {house:energyBalance(null),grid:energyBalance(null),housePeriod:null,gridPeriod:null};
  if (data?.schema !== 'hc.energy.site.balance.v1' || !data?.configuration) return empty;
  const requestStart = Date.parse(data.requested?.start)/1000, requestEnd = Date.parse(data.requested?.end)/1000;
  function section(key) {
    const part=data[key], input=part?.input, config=data.configuration;
    if (!Number.isFinite(requestStart) || !Number.isFinite(requestEnd) || requestStart >= requestEnd
      || !input || input.start !== part.start || input.end !== part.end || input.start < requestStart || input.end > requestEnd
      || input.boundary_id !== config.boundary_id || input.configuration_version !== config.revision || input.topology !== config.topology
      || part.coverage_seconds !== input.end-input.start) return {balance:energyBalance(null),period:null};
    const balance=energyBalance(input);
    const period={start:part.start,end:part.end,seconds:part.coverage_seconds,
      partial:part.start !== requestStart || part.end !== requestEnd,commonRunCount:part.common_run_count};
    return {balance,period};
  }
  const house=section('house'),grid=section('grid');
  return {house:house.balance,grid:grid.balance,housePeriod:house.period,gridPeriod:grid.period};
}

export function ratioText(value) {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= 1
    ? `${(value*100).toLocaleString('hu-HU',{maximumFractionDigits:1})}%` : 'Nincs adat';
}
