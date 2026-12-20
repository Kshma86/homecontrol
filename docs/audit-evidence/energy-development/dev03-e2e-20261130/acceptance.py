import json,time,urllib.request,urllib.error

def request(path):
    try:
        with urllib.request.urlopen('http://127.0.0.1:5000'+path,timeout=8) as r:return r.status,json.load(r)
    except urllib.error.HTTPError as e:return e.code,json.load(e)

for _ in range(60):
    try:
        status,body=request('/health/live')
        if status==200:break
    except OSError:pass
    time.sleep(.25)
else:raise RuntimeError('HTTP worker did not become live')
status,body=request('/api/power-wall/energy-readiness')
assert status==200,(status,body)
assert body['state']=='unconfigured',body
for _ in range(60):
    status,body=request('/health/ready')
    if status==200:break
    time.sleep(.25)
assert status==200,body
print(json.dumps({'ok':True,'ready':body}))
