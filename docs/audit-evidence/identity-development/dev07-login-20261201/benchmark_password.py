"""Synthetic, offline KDF measurement; never accesses PostgreSQL or credentials."""
import importlib.metadata
import json
from pathlib import Path
import resource
import statistics
import sys
import time
sys.path.insert(0,'/src/infra/backend')
from identity_login_store import encode_password, PASSWORD_METHOD
from werkzeug.security import check_password_hash
password='Synthetic benchmark password only!'
before_rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
start=time.perf_counter();cpu_start=time.process_time()
hashed=encode_password(password)
hash_wall=time.perf_counter()-start;hash_cpu=time.process_time()-cpu_start
samples=[];cpu=[]
for _ in range(10):
 start=time.perf_counter();cpu_start=time.process_time()
 assert check_password_hash(hashed,password)
 samples.append(time.perf_counter()-start);cpu.append(time.process_time()-cpu_start)
peak=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
print(json.dumps({'ok':True,'scope':'isolated_serial_kdf_not_full_auth_load_acceptance','method':PASSWORD_METHOD,
 'werkzeug':importlib.metadata.version('Werkzeug'),'verification_samples':len(samples),
 'hash_wall_seconds':round(hash_wall,6),'hash_cpu_seconds':round(hash_cpu,6),
 'verify_wall_median_seconds':round(statistics.median(samples),6),'verify_wall_max_seconds':round(max(samples),6),
 'verify_cpu_median_seconds':round(statistics.median(cpu),6),'process_peak_rss_kib':peak,
 'peak_rss_before_kdf_kib':before_rss,'peak_rss_increase_kib':peak-before_rss,
 'container_cpu_limit':1,'container_memory_limit_mib':512,'production_changed':False},indent=2))
