"""Current runtime-column prerequisite for the historical HC39 test fixture."""
import os,secrets
from pathlib import Path
import psycopg
from migrate_hc38 import install
from migrate_hc07 import migrate
from migrate_hc39 import provision
with psycopg.connect(os.environ['HC39_TEST_DATABASE_URL'],autocommit=True) as conn:
 sql=Path('/src/infra/db');install(conn,sql,apply=True)
 conn.execute((sql/'058_combustion_safety_runtime.sql').read_text())
 migrate(conn,sql,apply=True,seed_initial=True)
 provision(conn,sql,apply=True,passwords={r:secrets.token_hex(24) for r in ('hc_app','hc_lab')})
 conn.execute((sql/'075_power_wall_window.sql').read_text())
 print('HC39 synthetic fixture includes the current runtime scheduler_mode column')
