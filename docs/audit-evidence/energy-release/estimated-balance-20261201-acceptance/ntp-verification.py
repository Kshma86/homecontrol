import concurrent.futures,json,socket,struct,time
from pathlib import Path
EPOCH=2208988800

def probe(host):
 result={'server':host,'clock_changed':False}
 try:
  address=socket.getaddrinfo(host,123,socket.AF_INET,socket.SOCK_DGRAM)[0][4]
  with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
   sock.settimeout(4);sock.connect(address)
   start=time.time();stamp=start+EPOCH;sec=int(stamp);frac=int((stamp-sec)*2**32)
   token=struct.pack('!II',sec,frac);packet=bytes([0x23])+bytes(39)+token
   sock.send(packet);response=sock.recv(512);end=time.time()
  if len(response)<48 or response[0]&7!=4 or response[0]>>6==3 or not 1<=response[1]<=15 or response[24:32]!=token:raise ValueError('invalid_response')
  def ts(raw):
   a,b=struct.unpack('!II',raw);return a-EPOCH+b/2**32
  received,transmitted=ts(response[32:40]),ts(response[40:48]);offset=((received-start)+(transmitted-end))/2;delay=(end-start)-(transmitted-received)
  result.update(ok=True,offset_seconds=offset,roundtrip_seconds=delay,stratum=response[1],checked_at_epoch=end)
 except Exception as exc:result.update(ok=False,error_type=type(exc).__name__)
 return result
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:rows=list(pool.map(probe,['ntp.ubuntu.com','time.cloudflare.com']))
import subprocess
synchronized=subprocess.check_output(['timedatectl','show','-p','NTPSynchronized','--value'],text=True,timeout=5).strip()=='yes'
result=dict(ok=synchronized and all(r.get('ok') and abs(r['offset_seconds'])<.1 for r in rows),ntp_synchronized=synchronized,ntp_sources=rows,clock_changed=False)
Path('/tmp/hc-estimated-balance-acceptance-20261201/ntp-verification.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
