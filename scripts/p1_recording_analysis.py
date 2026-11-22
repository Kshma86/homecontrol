#!/usr/bin/env python3
"""Read-only P1 change report; never changes recording, policies or stored data.

Run on the HC host. Only this script is streamed into the existing ingest
container; credentials and individual snapshots never leave that container.
"""
import argparse
from collections import Counter
import csv
from datetime import datetime, timedelta, timezone
from decimal import Decimal, DecimalException, localcontext
import json
import io
import math
from pathlib import Path
import subprocess
import sys
from zoneinfo import ZoneInfo


def distribution(values):
    """Nearest-rank percentiles; Decimals stay strings without float rounding."""
    ordered = sorted(values)
    if not ordered:
        return dict(count=0, min=None, p50=None, p95=None, max=None)

    def value(index):
        item = ordered[index]
        return str(item) if isinstance(item, Decimal) else round(item, 6)

    return dict(count=len(ordered), min=value(0),
                p50=value(math.ceil(len(ordered) * .5) - 1),
                p95=value(math.ceil(len(ordered) * .95) - 1), max=value(-1))


def as_time(value):
    if value is None:
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError('Timestamps must include a timezone')
    return value.astimezone(timezone.utc)


def cadence_summary(intervals):
    """Observed receipt rate, including bursts/gaps; a projection is not a count."""
    span = sum(intervals)
    return dict(mean_seconds=round(span / len(intervals), 6) if intervals else None,
                projected_messages_per_24h=round(86400 * len(intervals) / span, 1) if span > 0 else None,
                interval_histogram_rounded_seconds=[dict(seconds=key, pairs=value)
                    for key, value in sorted(Counter(math.floor(item + .5) for item in intervals).items())])


def field_value(spec, raw, invalid):
    if invalid:
        return 'invalid', None
    if raw is None:
        return 'missing', None
    if not isinstance(raw, str) or len(raw) > 160:
        return 'invalid', None
    if spec['value_type'] == 'number':
        try:
            number = Decimal(raw)
            if len(raw) > 48 or not number.is_finite():
                return 'invalid', None
            return 'valid', number
        except DecimalException:
            return 'invalid', None
    if spec['value_type'] == 'boolean' and raw not in ('true', 'false'):
        return 'invalid', None
    return 'valid', raw


class FieldStats:
    def __init__(self, spec):
        self.spec = spec
        self.valid = self.missing = self.invalid = self.comparable = self.changes = 0
        self.previous = self.run_start = self.last_change = self.last_source_change = None
        self.longest_unchanged = 0
        self.intervals, self.source_intervals, self.deltas = [], [], []
        self.minimum = self.maximum = None
        self.run_last = None
        self.unchanged_runs = []
        self.not_selected = 0

    def finish_run(self):
        if self.run_start is not None:
            self.unchanged_runs.append((self.run_last - self.run_start).total_seconds())

    def reset(self):
        self.finish_run()
        self.previous = self.run_start = self.last_change = self.last_source_change = None
        self.run_last = None

    def add(self, at, raw, invalid, continuous, source_at=None):
        status, value = field_value(self.spec, raw, invalid)
        setattr(self, status, getattr(self, status) + 1)
        if not continuous or status != 'valid':
            self.reset()
        if status != 'valid':
            return
        if source_at is None:
            self.last_source_change = None
        if isinstance(value, Decimal):
            self.minimum = value if self.minimum is None else min(self.minimum, value)
            self.maximum = value if self.maximum is None else max(self.maximum, value)
        if self.previous is not None:
            self.comparable += 1
            if value != self.previous:
                self.finish_run()
                self.changes += 1
                if self.last_change is not None:
                    self.intervals.append((at - self.last_change).total_seconds())
                if self.last_source_change is not None and source_at is not None:
                    source_delta = (source_at - self.last_source_change).total_seconds()
                    if source_delta > 0:
                        self.source_intervals.append(source_delta)
                self.last_change = at
                self.last_source_change = source_at
                self.run_start = at
                if isinstance(value, Decimal):
                    try:
                        with localcontext() as context:
                            context.prec = 100
                            self.deltas.append(abs(value - self.previous))
                    except DecimalException:
                        # Extreme exponents may still be valid in the stored
                        # display contract. Count the change without a delta.
                        pass
            else:
                self.longest_unchanged = max(self.longest_unchanged, (at - self.run_start).total_seconds())
        else:
            self.run_start = at
        self.run_last = at
        self.previous = value

    def report(self):
        runs = self.unchanged_runs + ([(self.run_last - self.run_start).total_seconds()]
                                     if self.run_start is not None else [])
        return dict(**self.spec, valid=self.valid, missing=self.missing, invalid=self.invalid,
                    not_selected_by_policy=self.not_selected,
                    comparable_pairs=self.comparable, changed_pairs=self.changes,
                    unchanged_pairs=self.comparable - self.changes,
                    changed_percent=round(100 * self.changes / self.comparable, 3) if self.comparable else None,
                    between_observed_changes_seconds=distribution(self.intervals),
                    between_observed_changes_source_seconds=distribution(self.source_intervals),
                    longest_observed_unchanged_run_seconds=round(self.longest_unchanged, 6),
                    observed_constant_run_span_seconds=distribution(runs),
                    numeric_min=str(self.minimum) if self.minimum is not None else None,
                    numeric_max=str(self.maximum) if self.maximum is not None else None,
                    absolute_change_in_field_unit=distribution(self.deltas))


def analyze_samples(catalog, samples, gap_seconds=40):
    """Consume ascending, bounded snapshots; split comparisons at discontinuities.

    Changes are observations at receipt time, not the exact instant a physical
    value changed. Identical numeric spellings (1.0 / 1.00) compare as equal.
    Contract versions stay separate; text/identity values are never output.
    """
    stats = {(spec['contract_version'], spec['field_key']): FieldStats(spec) for spec in catalog}
    versions = {}
    for (version, key), state in stats.items():
        versions.setdefault(version, {})[key] = state
    count = gaps = continuity_breaks = identity_changes = version_changes = 0
    source_missing = source_repeated = source_backwards = source_gaps = ties = 0
    first = last = previous = None
    receipts, sources = [], []
    truncated = False
    modes = Counter()
    for sample in samples:
        at, source = as_time(sample['received_at']), as_time(sample['source_time'])
        version = sample['contract_version']
        if version not in versions:
            raise ValueError('Stored contract has no field catalog')
        values = sample['field_values']
        mode = sample.get('recording_mode', 'full')
        modes[mode] += 1
        invalid = set(sample['invalid_fields'])
        identity = (values.get('meter_serial_number'), values.get('cosem_logical_device_name'))
        continuous = False
        if previous:
            delta = (at - previous['at']).total_seconds()
            if delta < 0:
                raise ValueError('Samples must be in receipt order')
            receipts.append(delta)
            gaps += delta > gap_seconds
            ties += delta == 0
            identity_changed = identity != previous['identity']
            version_changed = version != previous['version']
            identity_changes += identity_changed
            version_changes += version_changed
            source_break = False
            if source is not None and previous['source'] is not None:
                source_delta = (source - previous['source']).total_seconds()
                source_repeated += source_delta == 0
                source_backwards += source_delta < 0
                source_gaps += source_delta > gap_seconds
                if source_delta > 0:
                    sources.append(source_delta)
                source_break = source_delta < 0 or source_delta > gap_seconds
            continuous = 0 < delta <= gap_seconds and not (identity_changed or version_changed or source_break or sample.get('continuity_break', False))
            continuity_breaks += not continuous
        if not continuous:
            for state in stats.values():
                state.reset()
        for key, state in versions[version].items():
            if mode == 'thinned' and key not in values:
                state.not_selected += 1
                continue
            state.add(at, values.get(key), key in invalid, continuous, source)
        count += 1
        source_missing += source is None
        first = first or at
        last = at
        truncated = truncated or sample.get('truncated', False)
        previous = dict(at=at, source=source, identity=identity, version=version)
    full_capture = not any(mode != 'full' for mode in modes)
    cadence = cadence_summary(receipts)
    if not full_capture:
        cadence['projected_messages_per_24h'] = None
    return dict(report_version=3, recording_changes_applied=False, samples=count,
                recording_mode_samples=dict(modes), is_full_mqtt_capture=full_capture,
                sample_limit_reached=truncated,
                first_received_at=first.isoformat() if first else None,
                last_received_at=last.isoformat() if last else None,
                observed_span_seconds=(last - first).total_seconds() if first else 0,
                receipt_interval_seconds=distribution(receipts),
                receipt_cadence=cadence,
                positive_source_interval_seconds=distribution(sources),
                source_cadence=cadence_summary(sources),
                continuity=dict(gap_threshold_seconds=gap_seconds, receipt_gaps=gaps,
                                same_receipt_time_pairs=ties, breaks=continuity_breaks,
                                meter_identity_changes=identity_changes, contract_changes=version_changes,
                                source_time_missing_samples=source_missing,
                                repeated_source_time_pairs=source_repeated,
                                backwards_source_time_pairs=source_backwards, source_gaps=source_gaps),
                fields=[state.report() for state in stats.values()],
                interpretation=[
                    'A change is detected between received samples; its physical time is unknown.',
                    'Zero observed changes does not prove that a field never changes.',
                    'Missing/invalid values and continuity breaks reset field comparisons.',
                    'Between-change intervals exclude the partial first and last intervals.',
                    'Constant run spans cover first to last equal sample only; isolated values have span zero.',
                    'Constant runs can be clipped by query boundaries, missing values and continuity breaks.',
                    'Daily message projections assume the observed receipt rate continues; they are not measured daily counts.',
                    'Thinned/checkpoint rows are stored observations, not a complete MQTT publication count; absent patch keys are not missing measurements.',
                    'Gap threshold only affects this report; recording remains unchanged.',
                    'Percentiles use nearest rank. No thinning rules are selected automatically.',
                ])


# Only the existing runtime role is used, inside an explicitly read-only
# transaction. The query reads at most limit+1 newest samples using the adapter
# receipt index; no raw payload or credentials are returned by this script.
SAMPLES_SQL = '''
WITH recent AS MATERIALIZED (
 SELECT sample_id,received_at,source_time,contract_version,field_values,invalid_fields,
        coalesce(to_jsonb(s)->>'recording_mode','full') recording_mode,
        coalesce((to_jsonb(s)->>'continuity_break')::boolean,false) continuity_break
 FROM hc.utility_p1_sample s
 WHERE adapter_key=%s AND received_at >= %s AND received_at <= %s
 ORDER BY received_at DESC,sample_id DESC LIMIT %s
), selected AS (
 SELECT * FROM recent ORDER BY received_at DESC,sample_id DESC LIMIT %s
)
SELECT received_at,source_time,contract_version,field_values,invalid_fields,recording_mode,continuity_break,
       (SELECT count(*) FROM recent)>%s AS truncated
FROM selected ORDER BY received_at,sample_id
'''


def read_database(hours, limit, gap_seconds):
    import os
    import psycopg2
    from psycopg2.extras import RealDictCursor

    conn = psycopg2.connect(host=os.getenv('PG_HOST', 'pgbouncer'), port=os.getenv('PG_PORT', '5432'),
                            dbname=os.getenv('PG_DB', 'homecontrol'), user=os.environ['PG_USER'],
                            password=os.getenv('PG_PASSWORD', ''), connect_timeout=5,
                            application_name='p1_read_only_analysis')
    try:
        conn.set_session(readonly=True, isolation_level='REPEATABLE READ')
        with conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SET LOCAL statement_timeout='15s'")
                cur.execute("SET LOCAL lock_timeout='2s'")
                cur.execute('SHOW transaction_read_only')
                if cur.fetchone()['transaction_read_only'] != 'on':
                    raise ValueError('Analysis must be read-only')
                cur.execute('SELECT current_user AS role, transaction_timestamp() AS until')
                context = cur.fetchone()
                if context['role'] not in ('hc_app', 'hc_lab'):
                    raise ValueError('Analysis requires an existing restricted HC runtime role')
                cur.execute('''SELECT contract_version,field_key,label,unit,obis,field_group,value_type
                               FROM hc.utility_p1_field ORDER BY contract_version,field_key''')
                catalog = [dict(row) for row in cur]
            until = context['until']
            since = until - timedelta(hours=hours)
            with conn.cursor(name='p1_read_only_samples', cursor_factory=RealDictCursor) as cur:
                cur.itersize = 256
                cur.execute(SAMPLES_SQL, ('ada-1', since, until, limit + 1, limit, limit))
                result = analyze_samples(catalog, cur, gap_seconds)
            result['query'] = dict(adapter_key='ada-1', hours=hours, sample_limit=limit,
                                   since=since.isoformat(), until=until.isoformat(),
                                   transaction_read_only=True)
            return result
    finally:
        conn.close()


def report_rows(result):
    """Flat export: units and observation bounds travel with every field."""
    for field in result['fields']:
        delta = field['absolute_change_in_field_unit']
        runs = field['observed_constant_run_span_seconds']
        yield dict(contract_version=field['contract_version'], field_key=field['field_key'],
                   label=field['label'], unit=field['unit'], obis=field['obis'],
                   first_received_at=result['first_received_at'], last_received_at=result['last_received_at'],
                   samples=result['samples'], sample_limit_reached=result['sample_limit_reached'],
                   valid=field['valid'], missing=field['missing'], invalid=field['invalid'],
                   not_selected_by_policy=field['not_selected_by_policy'],
                   comparable_pairs=field['comparable_pairs'], changes=field['changed_pairs'],
                   changed_percent=field['changed_percent'], numeric_min=field['numeric_min'], numeric_max=field['numeric_max'],
                   smallest_absolute_change=delta['min'], largest_absolute_change=delta['max'],
                   constant_runs=runs['count'], median_observed_constant_span_seconds=runs['p50'],
                   longest_observed_constant_span_seconds=field['longest_observed_unchanged_run_seconds'],
                   median_between_changes_seconds=field['between_observed_changes_seconds']['p50'])


def format_report(result, output_format='json'):
    if output_format == 'json':
        return json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False)
    rows = list(report_rows(result))
    if output_format == 'csv':
        stream = io.StringIO(newline='')
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]) if rows else [], delimiter=';')
        writer.writeheader()
        writer.writerows(rows)
        return stream.getvalue().rstrip('\r\n')

    def cell(value):
        return '—' if value is None else str(value).replace('|', '\\|').replace('\n', ' ')

    def local(stamp):
        return as_time(stamp).astimezone(ZoneInfo('Europe/Budapest')).strftime('%Y-%m-%d %H:%M:%S') if stamp else '—'

    cadence = result['receipt_cadence']
    intervals = result['receipt_interval_seconds']
    lines = ['# ADA P1 – mezőszintű változásstatisztika', '',
             f"Kért ablak: {result.get('query', {}).get('hours', '—')} óra. Tényleges megfigyelés: "
             f"{local(result['first_received_at'])} → {local(result['last_received_at'])} (budapesti idő).",
             f"Minták: **{result['samples']}**; megfigyelt időtartam: **{result['observed_span_seconds'] / 3600:.3f} óra**.", '',
             f"Csomagok átlagos fogadási időköze: **{cell(cadence['mean_seconds'])} s**; "
             f"medián: {cell(intervals['p50'])} s; p95: {cell(intervals['p95'])} s; "
             f"minimum/maximum: {cell(intervals['min'])} / {cell(intervals['max'])} s.",
             f"Változatlan üzenetütemet feltételezve: **{cell(cadence['projected_messages_per_24h'])} üzenet/nap**. "
             'Ez becslés, nem megmért napi darabszám.', '',
             'Fogadási időközök, a legközelebbi másodpercre kerekítve:', '',
             '| Időköz (s) | Mintapár |', '| ---: | ---: |']
    lines.extend(f"| {entry['seconds']} | {entry['pairs']} |" for entry in cadence['interval_histogram_rounded_seconds'])
    lines += ['', f"Mintakorlát elérve: {'igen – csak a legújabb minták szerepelnek' if result['sample_limit_reached'] else 'nem'}; "
              f"fogadási kimaradások: {result['continuity']['receipt_gaps']}; "
              f"folytonossági megszakítások: {result['continuity']['breaks']}.", '',
              'A változásnagyság abszolút érték, a mező saját egységében. A változatlan időszak első és utolsó '
              'azonos értékű megfigyelés közötti idő; egyetlen minta időtartama 0 s. Az ablakhatár, '
              'hiány, hibás adat és kimaradás elvághatja az időszakot. A változások között eltelt idő '
              'nem a fizikai változás pontos ideje. Szöveges/azonosító értékek nem kerülnek a riportba.', '',
              '| Mező | Egység | Érvényes / hiányzó / hibás | Változás | Változás % | Legkisebb Δ | Legnagyobb Δ | Leghosszabb változatlan (s) | Medián változatlan (s) |',
              '| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
    for row in rows:
        lines.append('| ' + ' | '.join(cell(value) for value in [
            f"{row['label']} (`{row['field_key']}`, v{row['contract_version']})", row['unit'],
            f"{row['valid']} / {row['missing']} / {row['invalid']}", row['changes'], row['changed_percent'],
            row['smallest_absolute_change'], row['largest_absolute_change'],
            row['longest_observed_constant_span_seconds'], row['median_observed_constant_span_seconds']]) + ' |')
    lines += ['', 'A riport csak olvas. Minden új élő P1-minta teljes mentése továbbra is bekapcsolva marad.']
    if not result.get('is_full_mqtt_capture', True):
        lines[1:1] = ['', '**Ritkított/határponti mintákat is tartalmazó adatsor. Ez nem teljes MQTT-változásstatisztika; a tárolt mintaszám nem üzenetszám.**']
        lines[-1] = 'A riport csak olvas. A mentési módot nem változtatja meg. A ritkítás miatt ki nem választott mezők nem hiányzó mérések.'
    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description='P1 mezőnkénti változások, kizárólag olvasó riport; a mentést nem módosítja.')
    parser.add_argument('--hours', type=float, default=24, help='Visszatekintés órában (0–168, alap: 24).')
    parser.add_argument('--limit', type=int, default=20000, help='Legújabb minták felső korlátja (1–50000).')
    parser.add_argument('--gap-seconds', type=float, default=40,
                        help='Ennél nagyobb időköznél megszakad az összehasonlítás (alap: 40 s). Csak elemzési beállítás.')
    parser.add_argument('--inside-container', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--format', choices=('json', 'markdown', 'csv'), default='json',
                        help='Riportformátum: json (alap), markdown vagy pontosvesszős csv.')
    args = parser.parse_args(argv)
    if not 0 < args.hours <= 168 or not 1 <= args.limit <= 50000 or not 0 < args.gap_seconds <= 3600:
        parser.error('hours: 0 < x <= 168; limit: 1..50000; gap-seconds: 0 < x <= 3600')
    try:
        if args.inside_container:
            result = read_database(args.hours, args.limit, args.gap_seconds)
            print(format_report(result, args.format))
        else:
            # No mounts, writes or restarts; execute the analysis source once.
            command = ['docker', 'exec', '-i', 'homecontrol-ingest', 'python', '-', '--inside-container',
                       '--hours', str(args.hours), '--limit', str(args.limit), '--gap-seconds', str(args.gap_seconds)]
            completed = subprocess.run(command, input=Path(__file__).read_text(), text=True,
                                       capture_output=True, timeout=55)
            if completed.returncode:
                raise RuntimeError('Container analysis failed')
            result = json.loads(completed.stdout)
            print(format_report(result, args.format))
    except Exception:
        # Driver errors can contain connection details; do not echo stderr/DSNs.
        print('A P1-riport nem készült el. Ellenőrizd a Docker-elérést és az ingest/DB állapotát; a mentéshez nem nyúltunk.', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
