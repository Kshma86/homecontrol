import { historyEnergyBalance } from "../energy/energyBalance.mjs";
export const energyColors = ['#56b4e9','#e76f91','#80c791','#b39df3','#f19c65','#54c5c2','#df81cf','#9cc35b','#6e98ee','#dc8068','#8cd7dc','#baac70','#b784c3','#67b899','#dca7c0','#8dadd1','#c4c67c','#a792df','#e0b68c','#a0c8af'];
export const energyLineColors = {production:'#f4c95d',grid_import:'#45d5ef',grid_export:'#c5a0ff'};
export function energyBuckets(data, hidden = new Set()) {
  const series = data?.series || [];
  const consumers = series.filter(s => s.role === 'consumption' && !hidden.has(s.id));
  const production = series.filter(s => s.role === 'production' && !hidden.has(s.id));
  const number = value => typeof value === 'number' && Number.isFinite(value) && value >= 0;
  const future = index => Boolean(data?.window === 'day' && Date.parse(data.hours[index]) > Date.parse(data.current_hour));
  const aggregate = (items, index) => {
    if (future(index)) return {value:null, partial:false, missing:0};
    const known = items.filter(s => number(s.values_kwh?.[index]));
    return {value:known.length ? known.reduce((sum,s)=>sum+s.values_kwh[index],0) : null,
      partial:known.length !== items.length || known.some(s=>(s.coverage?.[index] || 0)<.99),
      missing:items.length-known.length};
  };
  const gridImport = series.filter(s => s.role === 'grid_import' && !hidden.has(s.id));
  const gridExport = series.filter(s => s.role === 'grid_export' && !hidden.has(s.id));
  return (data?.hours || []).map((ts,index)=>({ts,index,future:future(index),
    end:data?.hour_ends?.[index] || (Number.isFinite(Date.parse(ts)) ? new Date(Date.parse(ts)+3600000).toISOString() : null),
    in_progress:Boolean(data?.includes_current_hour && ts===data?.current_hour),
    consumption:aggregate(consumers,index),production:aggregate(production,index),
    grid_import:aggregate(gridImport,index),grid_export:aggregate(gridExport,index),
    segments:consumers.map(s=>({series:s,value:!future(index)&&number(s.values_kwh?.[index])?s.values_kwh[index]:null,coverage:s.coverage?.[index] || 0}))}));
}
export function energyLinePath(buckets, x, y, key = 'production') {
  let connected=false;
  return buckets.map((b,i)=>{
    if(b[key].value===null){connected=false;return '';}
    const command=connected?'L':'M';connected=true;
    return `${command}${x(i).toFixed(2)},${y(b[key].value).toFixed(2)}`;
  }).filter(Boolean).join(' ');
}

// Curve visibility belongs to energyBuckets. Physical totals use the immutable
// server period input and never accept a hidden-series set.
export function energyHistorySummary(data) {
  const observed = energyBuckets(data);
  const totals = Object.fromEntries(['production','grid_import','grid_export'].map(key =>
    [key, observed.some(b => b[key].value !== null) ? observed.reduce((n,b) => n+(b[key].value ?? 0),0) : null]));
  return {totals, balance:historyEnergyBalance(data)};
}
