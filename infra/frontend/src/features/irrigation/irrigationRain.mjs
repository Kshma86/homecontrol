export const rainStateLabels={unknown:'Nincs friss esőmérőadat',disabled:'Esőmérés kikapcsolva',measuring:'Mérés folyamatban',counter_overflow:'Számláló megtelt – új szakasz szükséges'};
export function readRain(live,nowMs=Date.now()){
 const i=live?.topics?.rain,p=i?.json,age=Number.isFinite(i?.timestamp)?nowMs/1000-i.timestamp:NaN;
 const unknown={known:false,valid:false,state:'unknown',amount_mm:null};
 const int=(v,lo,hi)=>Number.isInteger(v)&&v>=lo&&v<=hi;
 if(live?.mqtt_connected!==true || !live.connection_generation || i?.connection_generation!==live.connection_generation || i?.retain!==false || !Number.isFinite(age) || age<0 || age>40 ||
  p?.measurement_protocol!==1 || typeof p.gateway_boot_id!=='string' || !/^[0-9a-f]{8}$/.test(p.gateway_boot_id) || p.gateway_boot_id!==live.topics?.esp_diag?.json?.boot_id || typeof p.segment_id!=='string' || !/^[0-9a-f]{16}$/.test(p.segment_id) || p.counter_scope!=='segment_ram' || p.restart_gap_possible!==true ||
  !int(p.sample_id,1,0xffffffff)||!int(p.uptime_ms,0,Number.MAX_SAFE_INTEGER)||!int(p.sample_age_ms,0,40000)||p.stale_after_ms!==40000||p.gpio!==25||
  !int(p.raw_count,0,0xffffffff)||!int(p.accepted_count,0,p.raw_count)||p.filtered_count!==p.raw_count-p.accepted_count||!int(p.calibration_nm_per_tip,10000,2000000)||!int(p.debounce_ms,50,5000)||
  typeof p.enabled!=='boolean'||typeof p.overflow!=='boolean'||typeof p.valid!=='boolean'||typeof p.settings_persisted!=='boolean'||p.valid!==(p.enabled&&!p.overflow)||
  p.state!==(!p.enabled?'disabled':p.overflow?'counter_overflow':'measuring')||age+p.sample_age_ms/1000>40)return unknown;
 const amount=p.accepted_count*p.calibration_nm_per_tip/1e6;
 if(p.valid? !Number.isFinite(p.amount_mm)||Math.abs(p.amount_mm-amount)>Math.max(1e-6,amount*1e-6):p.amount_mm!==null)return unknown;
 return {...p,known:true,ageSec:age+p.sample_age_ms/1000};
}
