import json,time,urllib.request,urllib.error
def get(path):
    try:r=urllib.request.urlopen('http://127.0.0.1:5000'+path,timeout=8)
    except urllib.error.HTTPError as exc:r=exc
    with r:return r.status,json.load(r)
for _ in range(100):
    try:
        if get('/health/live')[0]==200:break
    except OSError:pass
    time.sleep(.1)
else:raise AssertionError('Restart did not become live')
status,body=get('/health/ready');assert status==503 and not body.get('ok') and (body.get('reason')=='starting' or body.get('bootstrap_ready') is False),body
status,diag=get('/api/power-wall/energy-readiness');assert status==200 and diag['state']=='inspected'
assert not diag['summary']['physical_acceptance_verified'] and not diag['summary']['release_verified']
for _ in range(100):
    status,body=get('/health/ready')
    if status==200:break
    time.sleep(.1)
assert status==200,body
status,workers=get('/health/workers');assert status==200 and workers['bootstrap_ready'] and not workers['missing_workers'] and not workers['stalled_or_dead_workers'],workers
status,power=get('/api/power-wall/energy-power');assert status==200 and power['balance']['house_w'] is None
assert power['balance']['house_reason']=='unverified_origin',power
print(json.dumps(dict(ok=True,ready=body,workers=workers,bad_latest_not_reused_after_restart=True)))
