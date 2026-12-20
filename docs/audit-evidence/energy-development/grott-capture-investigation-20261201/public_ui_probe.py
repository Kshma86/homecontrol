"""Read public router UI files and existing HC capabilities; never authenticate or write router state."""
import concurrent.futures,datetime,gzip,hashlib,io,json,re,urllib.parse,urllib.request
from html.parser import HTMLParser
from pathlib import Path
WORK=Path('/tmp/hc-grott-capture-investigation-20261201');BASE='http://192.168.1.1';MAX=2500000
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*a,**kw):return None
opener=urllib.request.build_opener(NoRedirect())
def fetch(path):
 url=urllib.parse.urljoin(BASE+'/webpages/index.html',path)
 if urllib.parse.urlsplit(url).netloc!='192.168.1.1':return None
 row={'path':urllib.parse.urlsplit(url).path}
 try:
  with opener.open(url,timeout=5) as res:
   data=res.read(MAX+1)
   if len(data)>MAX:raise ValueError('size_limit')
   row['wire_bytes']=len(data);row['wire_sha256']=hashlib.sha256(data).hexdigest()
   if res.headers.get('Content-Encoding','').lower()=='gzip' or data[:2]==b'\x1f\x8b':
    data=gzip.GzipFile(fileobj=io.BytesIO(data)).read(MAX+1)
    if len(data)>MAX:raise ValueError('decoded_size_limit')
    row['decoded_gzip']=True
   row.update(status=res.status,bytes=len(data),sha256=hashlib.sha256(data).hexdigest());text=data.decode('utf-8','replace')
   name=hashlib.sha256(row['path'].encode()).hexdigest()[:12]+'.txt';(WORK/name).write_text(text)
   row['scratch_file']=name;return row,text
 except Exception as e:row['error_type']=type(e).__name__;return row,''
class Scripts(HTMLParser):
 def __init__(self):super().__init__();self.paths=[]
 def handle_starttag(self,tag,attrs):
  attrs=dict(attrs)
  if tag=='script' and attrs.get('src'):self.paths.append(attrs['src'])
index,body=fetch('/webpages/index.html');parser=Scripts();parser.feed(body)
assets=[]
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
 for result in pool.map(fetch,list(dict.fromkeys(parser.paths))[:8]):
  if result:assets.append(result)
pattern=re.compile(r'port.?mirror|packet.?capture|traffic.?capture|tcpdump|pcap|port.?mirroring',re.I)
rows=[]
for row,text in [(index,body)]+assets:
 row['capture_keyword_matches']=sorted(set(x.group(0) for x in pattern.finditer(text)))
 row['ui_resource_candidates']=sorted(set(re.findall(r'[A-Za-z0-9_./-]*(?:menu|device_config|locale|region|diagnos|mirror|capture)[A-Za-z0-9_./-]*\.(?:json|js|html)',text,re.I)))[:60]
 rows.append(row)
with urllib.request.urlopen('http://127.0.0.1:5000/api/debug/network',timeout=15) as res:hc=json.load(res)
cap=[];metadata=[]
def visit(v,path):
 if isinstance(v,dict):
  for key,value in v.items():
   here=path+[str(key)]
   if re.search(r'mirror|capture|traffic|packet',str(key),re.I):
    cap.append({'field':'.'.join(here),'value':value if type(value) in (str,int,bool,type(None)) and len(str(value))<160 else type(value).__name__})
   if re.fullmatch(r'(?:model|hw_ver|sw_ver|hardware_version|firmware_version)',str(key),re.I) and type(value) in (str,int):metadata.append({'field':'.'.join(here),'value':str(value)[:100]})
   visit(value,here)
 elif isinstance(v,list):
  for i,value in enumerate(v):visit(value,path+[str(i)])
for device in hc.get('devices',[]):
 if device.get('id')=='router':
  for q in device.get('queries',[]):
   if q.get('id') in ('capabilities','firmware'):visit(q.get('data',{}),[q['id']])
result={'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'source':'public_router_web_ui_and_existing_hc_snapshot','router_metadata':metadata,'capture_related_capabilities':cap,'files':rows,'only_public_gets':True,'login_attempted':False,'router_configuration_changed':False,'capture_started':False}
(WORK/'public-ui-probe.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
