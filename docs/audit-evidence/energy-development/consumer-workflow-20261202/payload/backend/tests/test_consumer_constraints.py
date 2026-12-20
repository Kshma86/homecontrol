import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row

from energy_consumer_constraints import (
    ConsumerConstraintDrafts, ConstraintError, SCHEMA, validate_draft,
)


def draft():
    return {'schema': SCHEMA, 'power': {'basis': 'unknown', 'watts': None, 'uncertainty_w': None},
            'timing': dict.fromkeys(('min_on_seconds', 'max_on_seconds', 'min_off_seconds',
                'max_off_seconds', 'required_run_seconds', 'earliest_start', 'deadline')),
            'control': dict.fromkeys(('can_start', 'can_stop', 'interruptible', 'ack_timeout_seconds')),
            'priority': None, 'comfort_note': None, 'safety_note': None}


class ValidationTests(unittest.TestCase):
    def reject(self, doc, code):
        with self.assertRaises(ConstraintError) as error:
            validate_draft(doc)
        self.assertEqual(error.exception.code, code)

    def test_explicit_unknowns_remain_unknown(self):
        value = draft()
        self.assertEqual(validate_draft(value), value)
        self.assertIsNot(validate_draft(value), value)

    def test_cannot_inject_approval_or_command(self):
        for key in ('energy_control_approved', 'can_issue_energy_commands', 'state'):
            value = draft(); value[key] = True
            self.reject(value, 'document:fields')

    def test_missing_field_rejected(self):
        value = draft(); del value['control']['can_stop']
        self.reject(value, 'control:fields')

    def test_bool_is_not_duration(self):
        value = draft(); value['timing']['max_on_seconds'] = True
        self.reject(value, 'timing.max_on_seconds:integer_range')

    def test_nonfinite_and_non_numeric_power(self):
        for number in (float('nan'), float('inf'), -1, True, '100', 1000001, 10**1000, []):
            value = draft(); value['power'] = dict(basis='estimated', watts=number, uncertainty_w=10)
            self.reject(value, 'power.watts:range')

    def test_power_requires_uncertainty(self):
        value = draft(); value['power'] = dict(basis='measured', watts=120, uncertainty_w=None)
        self.reject(value, 'power:missing_value_or_uncertainty')

    def test_unknown_power_cannot_hold_measurement(self):
        value = draft(); value['power']['watts'] = 1
        self.reject(value, 'power:unknown_has_value')

    def test_measured_power_is_only_draft_metadata(self):
        value = draft(); value['power'] = dict(basis='measured', watts=120.5, uncertainty_w=10)
        self.assertEqual(validate_draft(value)['power'], value['power'])

    def test_duration_bounds(self):
        for key, number in (('min_on_seconds', -1), ('max_on_seconds', 0),
                            ('required_run_seconds', 604801)):
            value = draft(); value['timing'][key] = number
            self.reject(value, 'timing.' + key + ':integer_range')

    def test_min_cannot_exceed_max(self):
        for mode in ('on', 'off'):
            value = draft(); value['timing'][f'min_{mode}_seconds'] = 20
            value['timing'][f'max_{mode}_seconds'] = 10
            self.reject(value, 'timing:' + mode + '_min_exceeds_max')

    def test_local_time_and_bad_timestamp_rejected(self):
        for stamp in ('2026-12-02T10:00:00', 'tomorrow', '2026-99-02T10:00:00Z', 42):
            value = draft(); value['timing']['deadline'] = stamp
            self.reject(value, 'timing.deadline:timestamp')

    def test_offset_window_and_canonicalization(self):
        value = draft(); value['timing'].update(earliest_start='2026-12-02T10:00:00+01:00',
            deadline='2026-12-02T09:30:00Z', required_run_seconds=1800)
        result = validate_draft(value)
        self.assertEqual(result['timing']['earliest_start'], '2026-12-02T09:00:00+00:00')
        self.assertEqual(value['timing']['earliest_start'], '2026-12-02T10:00:00+01:00')

    def test_reversed_window(self):
        value = draft(); value['timing'].update(earliest_start='2026-12-02T10:00:00Z', deadline='2026-12-02T09:00:00Z')
        self.reject(value, 'timing:invalid_window')

    def test_impossible_run_window(self):
        value = draft(); value['timing'].update(earliest_start='2026-12-02T10:00:00Z',
            deadline='2026-12-02T10:01:00Z', required_run_seconds=61)
        self.reject(value, 'timing:run_exceeds_window')

    def test_control_bool_strict(self):
        value = draft(); value['control']['can_start'] = 1
        self.reject(value, 'control.can_start:boolean')

    def test_interruptible_requires_explicit_stop(self):
        value = draft(); value['control']['interruptible'] = True
        self.reject(value, 'control:interruptible_requires_stop')

    def test_uninterruptible_run_limit(self):
        value = draft(); value['control']['interruptible'] = False
        value['timing'].update(max_on_seconds=60, required_run_seconds=120)
        self.reject(value, 'timing:uninterruptible_run_exceeds_max')

    def test_timeout_limit(self):
        value = draft(); value['control']['ack_timeout_seconds'] = 301
        self.reject(value, 'control.ack_timeout_seconds:integer_range')

    def test_priority_and_notes(self):
        value = draft(); value['priority'] = True
        self.reject(value, 'priority:integer_range')
        for note in (' ', 'x'*2001, 'hidden\x00text', '\nline', '\ud800'):
            value = draft(); value['safety_note'] = note
            self.reject(value, 'safety_note:text')


class PostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Required, never silently skipped; runner provides ONLY an isolated database.
        cls.dsn = os.environ['LAB_DSN']
        cls.connection = staticmethod(lambda: psycopg.connect(cls.dsn, row_factory=dict_row))
        cls.store = ConsumerConstraintDrafts(cls.connection)

    def setUp(self):
        with self.connection() as conn:
            self.entity = conn.execute('insert into hc.entity default values returning id').fetchone()['id']

    def save(self, revision=0, document=None, **extra):
        args = dict(actor='operator:lab', reason='Ellenőrzött tervezet', request_id=str(uuid4()))
        args.update(extra)
        return self.store.save(self.entity, revision, document or draft(), **args)

    def test_first_revision_and_draft_flags(self):
        result = self.save()
        self.assertEqual(result['revision'], 1)
        self.assertEqual(result['base_revision'], 0)
        self.assertEqual(result['state'], 'draft')
        self.assertFalse(result['energy_control_approved'])
        self.assertFalse(result['can_issue_energy_commands'])
        self.assertEqual(len(result['document_sha256']), 64)
        self.assertEqual(self.store.history(self.entity)['revisions'], [result])

    def test_history_retains_old_content_and_reason(self):
        first = self.save()
        value = draft(); value['priority'] = 10
        second = self.save(1, value, reason='Új prioritás')
        self.assertEqual([r['revision'] for r in self.store.history(self.entity)['revisions']], [2, 1])
        self.assertNotEqual(first['document_sha256'], second['document_sha256'])
        self.assertIsNone(self.store.history(self.entity)['revisions'][1]['document']['priority'])

    def test_stale_write_does_not_append(self):
        self.save()
        with self.assertRaisesRegex(ConstraintError, 'revision_conflict'):
            self.save()
        self.assertEqual(len(self.store.history(self.entity)['revisions']), 1)

    def test_idempotent_retry_even_after_newer_revision(self):
        key = str(uuid4()); original = self.save(request_id=key)
        self.save(1)
        self.assertEqual(self.save(request_id=key), original)
        self.assertEqual(len(self.store.history(self.entity)['revisions']), 2)

    def test_idempotency_cannot_change_payload_actor_reason_or_base(self):
        key = str(uuid4()); self.save(request_id=key)
        value = draft(); value['priority'] = 1
        for args in (dict(document=value), dict(actor='someone'), dict(reason='different'), dict(revision=1)):
            with self.assertRaisesRegex(ConstraintError, 'request_id_reused'):
                self.save(request_id=key, **args)

    def test_unknown_entity_no_write(self):
        self.entity = 99999999
        with self.assertRaisesRegex(ConstraintError, 'entity_not_found'):
            self.save()
        self.assertEqual(self.store.history(self.entity)['revisions'], [])

    def test_invalid_input_never_opens_connection(self):
        def forbidden():
            self.fail('validation opened a connection')
        store = ConsumerConstraintDrafts(forbidden)
        for key, val in (('entity_id', True), ('expected_revision', -1), ('actor', ''),
                         ('reason', ' '), ('request_id', 'bad')):
            args = dict(entity_id=self.entity, expected_revision=0, document=draft(),
                        actor='a', reason='r', request_id=str(uuid4()))
            args[key] = val
            with self.assertRaises(ConstraintError): store.save(**args)

    def test_concurrent_first_writers_only_one_wins(self):
        barrier = Barrier(2)
        def writer(_):
            barrier.wait()
            try: return self.save()['revision']
            except ConstraintError as error: return error.code
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(writer, range(2)))
        self.assertCountEqual(results, [1, 'revision_conflict'])
        self.assertEqual(len(self.store.history(self.entity)['revisions']), 1)

    def test_concurrent_identical_retry_creates_one_revision(self):
        barrier = Barrier(2); key = str(uuid4())
        def writer(_):
            barrier.wait(); return self.save(request_id=key)
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(writer, range(2)))
        self.assertEqual(results[0], results[1])
        self.assertEqual(len(self.store.history(self.entity)['revisions']), 1)

    def test_keyset_history_has_no_duplicate_or_omission(self):
        for version in range(5): self.save(version)
        first = self.store.history(self.entity, limit=2)
        second = self.store.history(self.entity, limit=2, before_revision=first['next_before_revision'])
        third = self.store.history(self.entity, limit=2, before_revision=second['next_before_revision'])
        self.assertEqual([r['revision'] for page in (first, second, third) for r in page['revisions']], [5,4,3,2,1])
        self.assertIsNone(third['next_before_revision'])

    def test_append_only_guards(self):
        self.save()
        for sql in ('update hc.energy_consumer_constraint_revision set reason=reason',
                    'delete from hc.energy_consumer_constraint_revision where entity_id=-1',
                    'truncate hc.energy_consumer_constraint_revision'):
            with self.assertRaises(psycopg.Error) as error:
                with self.connection() as conn: conn.execute(sql)
            self.assertEqual(error.exception.sqlstate, '55000')

    def test_entity_delete_does_not_erase_history(self):
        self.save()
        with self.assertRaises(psycopg.errors.ForeignKeyViolation):
            with self.connection() as conn: conn.execute('delete from hc.entity where id=%s', (self.entity,))
        self.assertEqual(len(self.store.history(self.entity)['revisions']), 1)

    def test_database_rejects_missing_null_and_wrong_schema(self):
        from psycopg.types.json import Jsonb
        for document in ({}, {'schema': None}, {'schema': 'other'}, []):
            with self.assertRaises(psycopg.errors.CheckViolation):
                with self.connection() as conn:
                    conn.execute('''insert into hc.energy_consumer_constraint_revision
                        (entity_id,revision,base_revision,document,document_sha256,actor,reason,request_id)
                        values (%s,1,0,%s,%s,'a','r',%s)''',
                        (self.entity, Jsonb(document), '0'*64, str(uuid4())))
        self.assertEqual(self.store.history(self.entity)['revisions'], [])

    def test_transaction_failure_rolls_back_insert(self):
        def failing_connection():
            conn = self.connection()
            conn.execute("set local application_name='constraint_rollback_test'")
            return conn
        # Real database constraint failure, not a mocked store.
        with self.connection() as conn:
            conn.execute('''create function hc.lab_fail_commit() returns trigger language plpgsql as $$
                begin if current_setting('application_name') = 'constraint_rollback_test' then
                raise exception 'lab_commit_failure'; end if; return new; end $$''')
            conn.execute('''create constraint trigger lab_fail_commit after insert on
                hc.energy_consumer_constraint_revision deferrable initially deferred
                for each row execute function hc.lab_fail_commit()''')
        try:
            store = ConsumerConstraintDrafts(failing_connection)
            with self.assertRaisesRegex(psycopg.Error, 'lab_commit_failure'):
                store.save(self.entity, 0, draft(), actor='a', reason='r', request_id=str(uuid4()))
            self.assertEqual(self.store.history(self.entity)['revisions'], [])
        finally:
            with self.connection() as conn:
                conn.execute('drop trigger lab_fail_commit on hc.energy_consumer_constraint_revision')
                conn.execute('drop function hc.lab_fail_commit()')
        self.assertEqual(self.save()['revision'], 1)

    def test_readonly_role_cannot_save(self):
        reader = ConsumerConstraintDrafts(lambda: psycopg.connect(self.dsn.replace('user=postgres', 'user=constraint_reader'), row_factory=dict_row))
        self.save()
        self.assertEqual(len(reader.history(self.entity)['revisions']), 1)
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            reader.save(self.entity, 1, draft(), actor='a', reason='r', request_id=str(uuid4()))

    def test_autocommit_rejected(self):
        store = ConsumerConstraintDrafts(lambda: psycopg.connect(self.dsn, autocommit=True, row_factory=dict_row))
        with self.assertRaisesRegex(ConstraintError, 'transaction_required'):
            store.save(self.entity, 0, draft(), actor='a', reason='r', request_id=str(uuid4()))


if __name__ == '__main__':
    unittest.main(verbosity=2)
