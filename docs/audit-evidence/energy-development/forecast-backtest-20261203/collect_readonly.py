"""Run in a separate Python process inside the running backend; no app import.

All queries use one hc_app REPEATABLE READ READ ONLY snapshot. Capture the
unmodified production provider's project() boundary locally in this process.
No module/file/worker in the application process is changed.
"""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import time
from db_runtime import DatabaseRuntime
from psycopg.rows import dict_row
import energy_workbench_provider as provider
from backtest import evaluate


def collect(source_hashes):
    for name, expected in source_hashes.items():
        if hashlib.sha256((Path('/app')/name).read_bytes()).hexdigest() != expected:
            raise ValueError('runtime_source_changed')
    audit = []
    db = DatabaseRuntime(os.environ['DATABASE_URL'])
    with db.conn(dict_row) as conn:
        conn.execute('set transaction isolation level repeatable read read only')
        conn.execute("set local statement_timeout='3s'")
        conn.execute("set local idle_in_transaction_session_timeout='15s'")
        conn.execute("set local lock_timeout='1s'")
        safety = conn.execute("select current_user role, current_setting('transaction_read_only') ro, "
                              "current_setting('transaction_isolation') isolation, clock_timestamp() now").fetchone()
        if (safety['role'], safety['ro'], safety['isolation']) != ('hc_app', 'on', 'repeatable read'):
            raise ValueError('readonly_snapshot_required')
        now = safety['now'].astimezone(timezone.utc)
        anchor = now.replace(minute=0, second=0, microsecond=0)
        started = time.monotonic()
        captured = []
        original = provider.project

        def capture(history, *, now):
            captured.append(history)
            return original(history, now=now)

        class Cursor:
            def __init__(self, cutoff):
                self.cutoff = cutoff
                self.cursor = conn.cursor()

            def __enter__(self):
                self.cursor.__enter__()
                return self

            def __exit__(self, *args):
                return self.cursor.__exit__(*args)

            def execute(self, sql, params=()):
                if time.monotonic()-started > 45:
                    raise ValueError('backtest_deadline')
                normal = ' '.join(sql.lower().split())
                if not normal.startswith('select '):
                    raise ValueError('select_only')
                if 'from hc.measurement' in normal:
                    table = 'measurement'
                elif 'from hc.utility_p1_sample_with_provenance' in normal:
                    table = 'utility_p1_sample_with_provenance'
                elif 'from hc.entity e join hc.device' in normal:
                    table = 'current_inventory'
                else:
                    raise ValueError('unexpected_history_query')
                upper = None
                if table != 'current_inventory':
                    upper = params[-1]
                    if not isinstance(upper, datetime) or upper.utcoffset() is None or upper > self.cutoff:
                        raise ValueError('receipt_query_lookahead')
                audit.append(dict(table=table, receipt_ceiling=self.cutoff.isoformat(),
                                  query_upper=upper.isoformat() if upper else None))
                self.cursor.execute(sql, params)

            def fetchmany(self, size):
                if size != 40001:
                    raise ValueError('bounded_read_required')
                return self.cursor.fetchmany(size)

        class Borrowed:
            def __init__(self, cutoff):
                self.cutoff = cutoff

            def execute(self, sql):
                # Already enforced on this one snapshot before the first SELECT.
                # PostgreSQL refuses resetting the isolation level after reads.
                if sql not in ('set transaction isolation level repeatable read read only',
                               "set local statement_timeout='3s'"):
                    raise ValueError('unexpected_provider_configuration')

            def cursor(self):
                return Cursor(self.cutoff)

        def sample(cutoff):
            @contextmanager
            def borrowed():
                yield Borrowed(cutoff)
            result = provider.ForecastProvider(borrowed, clock=lambda:cutoff)()
            if len(captured) != 1:
                raise ValueError('one_history_capture_required')
            history = captured.pop()
            # history_window is provider metadata, not part of project() output.
            projected = dict(result)
            projected.pop('history_window', None)
            return history, projected

        provider.project = capture
        try:
            cases = []
            for age in (3, 2, 1):
                issued = anchor-timedelta(days=age)
                history, forecast = sample(issued)
                cases.append(dict(issued_at=issued.isoformat(), history=history, forecast=forecast))
            truth, _ = sample(now)
        finally:
            provider.project = original
        dataset = dict(cases=cases, truth=truth, observed_at=now.isoformat())
        report = evaluate(**dataset)
        report['collection'] = dict(snapshot_role=safety['role'], read_only=True,
            isolation=safety['isolation'], query_count=len(audit), query_audit=audit,
            duration_seconds=time.monotonic()-started, source_hashes=source_hashes,
            max_rows_per_query=40000, statement_timeout_seconds=3,
            measurement_time_is_receipt_time=True,
            current_inventory_reconstruction_not_historical_inventory=True)
        conn.rollback()
    return dict(ok=True, dataset=dataset, report=report)
