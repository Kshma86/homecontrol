"""Synthetic historical restore fixture; no backdating permission is granted to apps."""
import setup_db
import json
from datetime import datetime,timedelta,timezone
from decimal import Decimal
from pathlib import Path
import psycopg
from energy_sample_contract import EnergySample
from energy_site_storage import store_site_samples
from tests.test_energy_site import point
from tests.test_energy_power import power_configuration
ADMIN='postgresql://postgres@127.0.0.1:5432/hc_energy_e2e_test';APP='postgresql://hc_app@127.0.0.1:5432/hc_energy_e2e_test'
start=datetime.now(timezone.utc).replace(minute=0,second=0,microsecond=0)-timedelta(hours=3)
config=power_configuration(revision='e2e-history-r1',effective_from=start.isoformat());doc=config.document
with psycopg.connect(ADMIN,autocommit=True) as conn:
    # Only the disposable restore fixture imports a historical configuration.
    # Disable the named INSERT guard in this admin transaction, restore it before
    # commit, then prove it rejects backdating again. No application role changes.
    with conn.transaction():
        conn.execute('alter table hc.energy_site_revision disable trigger energy_site_revision_guard')
        conn.execute('insert into hc.energy_site_revision(revision,configuration_sha256,boundary_id,effective_from,configuration) values(%s,%s,%s,%s,%s::jsonb)',(doc['revision'],config.digest,doc['boundary_id'],start,config.canonical))
        conn.execute('alter table hc.energy_site_revision enable trigger energy_site_revision_guard')
    assert conn.execute("select tgenabled from pg_trigger where tgname='energy_site_revision_guard'").fetchone()[0]=='O'
    try:
        with conn.transaction():
            conn.execute('insert into hc.energy_site_revision(revision,configuration_sha256,boundary_id,effective_from,configuration) values(%s,%s,%s,%s,%s::jsonb)',(doc['revision'],config.digest,doc['boundary_id'],start,config.canonical))
    except psycopg.errors.RaiseException as exc:assert 'cannot be backdated' in str(exc)
    else:raise AssertionError('Guard was not restored')
with psycopg.connect(APP,autocommit=True) as conn,conn.transaction(),conn.cursor() as cur:
    samples=[EnergySample(**point(role,second,str(Decimal(second)*rate/Decimal(3600)),configuration_version=doc['revision'],measured_at=start+timedelta(seconds=second),received_at=start+timedelta(seconds=second+1)))
        for second in range(0,7201,60) for role,rate in [('production',Decimal(2)),('grid_import',Decimal(1)),('grid_export',Decimal('.5'))]]
    ids=store_site_samples(cur,config,samples,aggregate=False);assert len(ids)==363
print(json.dumps(dict(ok=True,synthetic_historical_restore_fixture=True,rows=len(ids),normal_configuration_backdating_still_rejected=True,production_changed=False)))
