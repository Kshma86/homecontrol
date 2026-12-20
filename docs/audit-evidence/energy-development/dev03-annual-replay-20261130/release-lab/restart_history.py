import json,time,urllib.request,urllib.error

def get(path):
    try:r=urllib.request.urlopen('http://127.0.0.1:5000'+path,timeout=8)
    except urllib.error.HTTPError as exc:r=exc
    with r:return r.status,json.load(r)
for _ in range(100):
    try:
        if get('/health/ready')[0]==200:break
    except OSError:pass
    time.sleep(.1)
else:raise AssertionError('Restart failed to become ready')
results={}
for window in ('month','year'):
    status,body=get('/api/power-wall/energy-balance?window='+window)
    assert status==200 and body['state']=='available' and body['house']['balance']['house_kwh']==5 and body['house']['coverage_seconds']==7200,body
    results[window]={'house_kwh':5,'coverage_seconds':7200}
status,body=get('/health/workers');assert status==200 and body['bootstrap_ready'] and not body['missing_workers'] and not body['stalled_or_dead_workers']
print(json.dumps(dict(ok=True,closed_hours_retained_after_restart=results,workers=body)))
