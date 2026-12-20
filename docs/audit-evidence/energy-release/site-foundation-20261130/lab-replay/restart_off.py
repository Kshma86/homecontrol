import json,time,urllib.request,urllib.error
for _ in range(100):
 try:
  with urllib.request.urlopen('http://127.0.0.1:5000/health/ready',timeout=5) as r:
   if r.status==200:break
 except (OSError,urllib.error.HTTPError):pass
 time.sleep(.1)
else:raise AssertionError('Off restart unready')
with urllib.request.urlopen('http://127.0.0.1:5000/api/power-wall/energy-balance',timeout=5) as r:assert json.load(r)['state']=='disabled'
print(json.dumps({'ok':True,'site_stays_disabled':True}))
