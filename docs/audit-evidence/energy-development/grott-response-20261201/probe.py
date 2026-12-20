"""Bounded TCP handshake only: two existing candidates, no application writes."""
import concurrent.futures,datetime,errno,json,os,socket,subprocess,time
from pathlib import Path
TARGETS=('192.168.1.47','192.168.1.132')
PORTS=(80,5279)
def probe(pair):
 ip,port=pair;start=time.monotonic()
 result=dict(ip=ip,port=port,application_bytes_sent=0)
 try:
  with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as s:
   s.settimeout(4);s.connect((ip,port))
   result.update(status='tcp_connected',tcp_handshake_succeeded=True)
 except socket.timeout:result.update(status='timeout',tcp_handshake_succeeded=False)
 except OSError as e:
  result.update(status='connection_refused' if e.errno==errno.ECONNREFUSED else 'host_unreachable' if e.errno in (errno.EHOSTUNREACH,errno.ENETUNREACH) else 'os_error',tcp_handshake_succeeded=False,errno=e.errno)
 result['elapsed_seconds']=round(time.monotonic()-start,3);return result
started=datetime.datetime.now(datetime.timezone.utc).isoformat()
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(probe,[(ip,port) for ip in TARGETS for port in PORTS]))
try:
 rows=json.loads(subprocess.check_output(['ip','-j','neigh','show'],text=True,timeout=5))
 neighbours=[dict(ip=r['dst'],mac_prefix=r.get('lladdr','')[:8],state=r.get('state',[])) for r in rows if r.get('dst') in TARGETS]
except Exception as e:neighbours=[]
r=dict(schema='hc.grott.candidate.connectivity.v1',started_at=started,completed_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),scope='two_named_candidates_four_tcp_handshakes',attempts=results,neighbours_after_probe=neighbours,application_payload_sent=False,grott_protocol_exchange_performed=False,logger_identity_verified=False,logger_grott_compatibility_verified=False,configuration_changed=False,production_changed=False,cutover_allowed=False)
out=Path('/tmp/hc-grott-response-20261201/connectivity.json');fd=os.open(out,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
with os.fdopen(fd,'w') as stream:stream.write(json.dumps(r,indent=2)+'\n')
print(json.dumps(r))
