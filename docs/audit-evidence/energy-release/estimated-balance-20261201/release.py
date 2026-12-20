"""Explicit estimated monitor release; strict physical model stays disabled."""
import importlib.util
import json
import math
import time
from pathlib import Path
HERE=Path(__file__).resolve().parent
PARENT=HERE.with_name('utility-clock-20261201')
spec=importlib.util.spec_from_file_location('utility_monitor_release_engine',PARENT/'release.py')
engine=importlib.util.module_from_spec(spec);spec.loader.exec_module(engine)
engine.guard.seal(PARENT)
engine.HERE=HERE
engine.STATE=Path('/srv/docker/homecontrol/maintenance/estimated-balance-20261201-state')
original_probe=engine.semantic_probe


def acceptable_monitor(data, now=None):
    require=engine.require
    number=lambda v:type(v) in (float,int) and math.isfinite(v)
    require(data.get('schema')=='hc.energy.monitor.balance.v1' and data.get('available') is True
            and data.get('state')=='available', 'monitor_not_available')
    require(data.get('estimated') is True and data.get('partial') is True
            and data.get('physical_balance_verified') is False
            and data.get('time_basis')=='common_receipt_observation_intervals', 'monitor_evidence_promotion')
    p=data.get('period') or {};c=data.get('channels_kwh') or {};cfg=data.get('configuration') or {}
    require(cfg.get('topology')=='grid_pv_no_storage' and bool(cfg.get('revision')) and bool(cfg.get('boundary_id')),
            'monitor_configuration_invalid')
    from datetime import datetime
    try:
        generated=datetime.fromisoformat(data['generated_at']).timestamp()
        start=datetime.fromisoformat(data['requested_start']).timestamp()
    except (ValueError,TypeError,KeyError):
        require(False,'monitor_time_invalid')
    now=time.time() if now is None else now
    require(0<=now-generated<=180 and data.get('window')=='day','monitor_stale')
    require(all(number(p.get(k)) for k in ('start','end','covered_seconds')) and p.get('partial') is True
            and start<=p['start']<p['end']<=generated and abs(p['end']-p['start']-p['covered_seconds'])<.001,
            'monitor_period_invalid')
    require(all(number(c.get(k)) and c[k]>=0 for k in ('production','grid_import','grid_export')),
            'monitor_channels_invalid')
    require(number(data.get('house_kwh')) and data['house_kwh']>=0
            and abs(data['house_kwh']-(c['production']+c['grid_import']-c['grid_export']))<1e-6,
            'monitor_formula_invalid')
    return {k:data[k] for k in ('schema','estimated','partial','physical_balance_verified','time_basis',
            'period','channels_kwh','house_kwh','self_consumption_ratio','self_sufficiency_ratio')}


def probe(client):
    result=original_probe(client)
    code="import json,urllib.request;print(json.dumps(json.load(urllib.request.urlopen('http://127.0.0.1:5000/api/power-wall/energy-monitor',timeout=25))))"
    data=json.loads(engine.guard.command(['docker','exec','homecontrol-backend','python','-B','-c',code],timeout=35))
    result['estimated_monitor']=acceptable_monitor(data)
    return result

engine.semantic_probe=probe
if __name__=='__main__':raise SystemExit(engine.main())
