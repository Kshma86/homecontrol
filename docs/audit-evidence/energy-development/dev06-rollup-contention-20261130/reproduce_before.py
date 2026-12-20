import json,time
from tests.test_energy_site_aggregate_postgres import EnergySiteAggregatePostgresTests as Case

Case.setUpClass()
case=Case('test_retry_does_not_double_energy_or_coverage');case.setUp()
try:
    case.conn.execute("set statement_timeout='300ms'")
    with case.psycopg.connect(case.dsn,autocommit=True) as holder:
        with holder.transaction():
            holder.execute('select pg_advisory_xact_lock(721950081)')
            start=time.monotonic()
            try:case.append([case.sample('grid_import',0,0)])
            except case.psycopg.errors.QueryCanceled:
                result={'ok':True,'existing_blocking_bug_reproduced':True,'sqlstate':'57014','guard_timeout_ms':300,'elapsed_seconds':round(time.monotonic()-start,3),'raw_samples_preserved':case.conn.execute('select count(*) from hc.energy_site_sample').fetchone()[0],'production_changed':False}
            else:raise AssertionError('Expected old writer to block on the held aggregate lock')
    assert result['raw_samples_preserved']==0
    print(json.dumps(result))
finally:case.doCleanups()
