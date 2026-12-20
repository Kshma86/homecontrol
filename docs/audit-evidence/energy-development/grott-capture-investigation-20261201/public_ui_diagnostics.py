"""Bounded follow-up of actual static module references, public GET only."""
import concurrent.futures,datetime,gzip,hashlib,io,json,re,urllib.parse,urllib.request
from pathlib import Path
WORK=Path('/tmp/hc-grott-capture-investigation-20261201');MAX=2500000
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*a,**kw):return None
opener=urllib.request.build_opener(NoRedirect())
bootstrap=(WORK/'8d47d4b71173.txt').read_text()
refs=sorted(set(re.findall(r'["\x27]([A-Za-z0-9_./-]+\.(?:js|json))["\x27]',bootstrap)))
refs=['./index-f9EoLXZ-.js','./index-Bfd0h-Nz.js','./index-DMI2fq4s.js']
def fetch(ref):
 path=urllib.parse.urljoin('/webpages/js/index-BZEGZPiQ.js',ref);row={'path':path}
 try:
  with opener.open('http://192.168.1.1'+path,timeout=5) as res:
   data=res.read(MAX+1)
   if len(data)>MAX:raise ValueError('size_limit')
   row.update(status=res.status,wire_bytes=len(data),wire_sha256=hashlib.sha256(data).hexdigest())
   if res.headers.get('Content-Encoding','').lower()=='gzip' or data[:2]==b'\x1f\x8b':data=gzip.GzipFile(fileobj=io.BytesIO(data)).read(MAX+1)
   if len(data)>MAX:raise ValueError('decoded_size_limit')
   text=data.decode('utf-8','replace');name=hashlib.sha256(path.encode()).hexdigest()[:12]+'.txt';(WORK/name).write_text(text)
   row.update(bytes=len(data),sha256=hashlib.sha256(data).hexdigest(),scratch_file=name)
   row['capture_keyword_matches']=sorted(set(x.group(0) for x in re.finditer(r'port.?mirror(?:ing)?|packet.?capture|traffic.?capture|tcpdump|pcap|capture',text,re.I)))[:25]
   row['javascript_dependencies']=sorted(set(re.findall(r'["\x27]([A-Za-z0-9_./-]+\.js)["\x27]',text)))[:160]
   row['interesting_ui_strings']=sorted(set(re.findall(r'["\x27]([A-Za-z0-9_./-]*(?:mirror|capture|diagnos|firmware|system.log|traffic|statistic)[A-Za-z0-9_./-]*)["\x27]',text,re.I)))[:45]
 except Exception as e:row['error_type']=type(e).__name__
 return row
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:rows=list(pool.map(fetch,refs))
r={'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'source':'actual_diagnostics_network_map_system_log_route_modules','files':rows,'login_attempted':False,'router_configuration_changed':False};(WORK/'public-ui-diagnostics.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
