"""Explicit, checksum-pinned additive schema subset for a blank HC-38 installation.

Historical, household-specific migrations are deliberately outside this allowlist.
This is not a complete current-release schema installer.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re

import psycopg

from migrate_hc38 import VERSION as BASELINE_VERSION, SQL_SHA256 as BASELINE_SHA256
from migrate_hc39 import CHECKSUM as HC39_SHA256, POLICY as HC39_POLICY
from startup_schema_contract import StartupSchemaError
from startup_schema_manifest import MIGRATIONS
from portable_schema_manifest import SCRIPTS


JOURNAL = 'public.hc_portable_schema_migration'
LOCK_KEY = 721950082
DATA_TABLES = ('device', 'entity', 'measurement', 'scheduler_job', 'climate_schedule_rule',
               'utility_meter', 'utility_reading', 'utility_p1_sample', 'irrigation_rain_segment',
               'radiator_monitor', 'radiator_monitor_event', 'radiator_manual_command',
               'energy_tariff_snapshot', 'energy_tariff_p1_day', 'energy_tariff_cost_result',
               'energy_consumer_constraint_revision', 'energy_joint_plan',
               'energy_workbench_event', 'energy_workbench_pilot')


class PortableSchemaError(RuntimeError):
    pass


def load_scripts(sql_dir):
    loaded = {}
    for version, filename, checksum in SCRIPTS:
        try:
            data = (Path(sql_dir) / filename).read_bytes()
        except OSError as exc:
            raise PortableSchemaError('Missing portable SQL file: ' + filename) from exc
        if hashlib.sha256(data).hexdigest() != checksum:
            raise PortableSchemaError('Portable SQL checksum mismatch: ' + filename)
        body = data.decode('utf-8')
        # All listed historical scripts are explicitly reviewed as transaction-safe.
        # The runner owns the transaction and journal insert atomically.
        body = re.sub(r'(?im)^[ \t]*(?:BEGIN|COMMIT)[ \t]*;[ \t]*(?:\n|$)', '', body)
        no_comments = re.sub(r'--[^\n]*', '', body)
        if re.search(r'(?im)^\s*(?:BEGIN|COMMIT|ROLLBACK)\s*;|\bCONCURRENTLY\b', no_comments):
            raise PortableSchemaError('Transaction control or CONCURRENTLY not allowed: ' + filename)
        loaded[version] = body
    return loaded


def prerequisites(conn):
    if conn.info.server_version // 10000 != 16:
        raise PortableSchemaError('Portable schema proof is validated on PostgreSQL 16 only')
    baseline = conn.execute('select version,checksum from hc.schema_baseline').fetchall()
    if baseline != [(BASELINE_VERSION, BASELINE_SHA256)]:
        raise PortableSchemaError('Recorded HC-38 baseline required')
    rows = dict(conn.execute('select version,checksum from hc.startup_schema_migration').fetchall())
    expected = {version: checksum for version, _, checksum in MIGRATIONS}
    if set(rows) != {'059', '060', 'hc07-blank-v1'} or any(rows[k] != expected[k] for k in rows):
        raise PortableSchemaError('Recorded blank HC-07 installation required')
    acl = conn.execute('select version,checksum,policy from hc.db_privilege_migration').fetchall()
    if acl != [('061', HC39_SHA256, HC39_POLICY)]:
        raise PortableSchemaError('Recorded HC-39 provisioning required')


def recorded(conn):
    if not conn.execute('select to_regclass(%s)', (JOURNAL,)).fetchone()[0]:
        return {}
    rows = dict(conn.execute('select version,checksum from ' + JOURNAL).fetchall())
    known = {version: checksum for version, _, checksum in SCRIPTS}
    if any(known.get(version) != checksum for version, checksum in rows.items()):
        raise PortableSchemaError('Unknown or changed portable migration journal')
    return rows


def ensure_no_household_data(conn):
    for table in DATA_TABLES:
        if conn.execute('select to_regclass(%s)', ('hc.' + table,)).fetchone()[0]:
            if conn.execute('select 1 from hc.' + table + ' limit 1').fetchone():
                raise PortableSchemaError('Pending blank-install migrations refused after household data: ' + table)
    if conn.execute("select to_regclass('hc.play_light_channel')").fetchone()[0]:
        if conn.execute('select 1 from hc.play_light_channel where entity_id is not null or enabled limit 1').fetchone():
            raise PortableSchemaError('Pending blank-install migrations refused after household data: play_light_channel')


def migrate(conn, sql_dir, *, apply=False):
    scripts = load_scripts(sql_dir)
    with conn.transaction():
        if not apply:
            conn.execute('set transaction read only')
        else:
            conn.execute("set local lock_timeout='5s'")
            conn.execute('select pg_advisory_xact_lock(%s)', (LOCK_KEY,))
        prerequisites(conn)
        existing = recorded(conn)
        pending = [version for version, _, _ in SCRIPTS if version not in existing]
        if not apply:
            return dict(action='plan', pending=pending, applied=[], complete=not pending)
        if pending:
            ensure_no_household_data(conn)
            conn.execute('''create table if not exists public.hc_portable_schema_migration (
                version text primary key, checksum text not null check(length(checksum)=64),
                applied_at timestamptz not null default now(), applied_by text not null default current_user)''')
            conn.execute('revoke all on public.hc_portable_schema_migration from public')
    applied = []
    for version, _, checksum in SCRIPTS:
        if version not in pending:
            continue
        with conn.transaction():
            conn.execute("set local lock_timeout='5s'")
            conn.execute("set local statement_timeout='180s'")
            conn.execute('select pg_advisory_xact_lock(%s)', (LOCK_KEY,))
            prerequisites(conn)
            if version in recorded(conn):
                continue
            ensure_no_household_data(conn)
            conn.execute(scripts[version], prepare=False)
            if version == '067':
                # The historical migration granted app access only. Keep the
                # blank-install SQL Lab reader consistent with HC-39 policy.
                conn.execute('grant select on hc.irrigation_rain_segment to hc_lab')
            conn.execute('insert into ' + JOURNAL + '(version,checksum) values(%s,%s)', (version, checksum))
        applied.append(version)
    with conn.transaction():
        complete = set(recorded(conn)) == {version for version, _, _ in SCRIPTS}
    return dict(action='apply', applied=applied, pending=[] if complete else pending, complete=complete)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--sql-dir', type=Path, default=Path(__file__).resolve().parents[1] / 'db')
    args = parser.parse_args()
    url = os.environ.get('HC_PORTABLE_ADMIN_DATABASE_URL', '')
    if not url:
        parser.error('HC_PORTABLE_ADMIN_DATABASE_URL is required')
    try:
        with psycopg.connect(url, autocommit=True) as conn:
            result = migrate(conn, args.sql_dir, apply=args.apply)
        print(json.dumps(result, indent=2))
    except (PortableSchemaError, StartupSchemaError) as exc:
        parser.exit(1, str(exc) + '\n')
    except psycopg.Error as exc:
        parser.exit(1, 'Portable migration failed; inspect journal before retrying. SQLSTATE: ' + str(exc.sqlstate) + '\n')


if __name__ == '__main__':
    main()
