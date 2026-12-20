"""Run ONLY against a disposable database via P1_SOURCE_TEST_DSN."""
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import json
import os
import sys
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'apps/hc_ingest'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from p1_ingest import SelectedP1Recorder
from p1_contract import ADA_TOPIC, ESP_TOPIC
from p1_source_service import P1SourceSettings, SourceError


@unittest.skipUnless(os.getenv('P1_SOURCE_TEST_DSN'), 'Disposable PostgreSQL DSN required')
class SourcePostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import psycopg2
        from psycopg2.extras import RealDictCursor
        cls.psycopg2, cls.dict_cursor = psycopg2, RealDictCursor
        cls.dsn = os.environ['P1_SOURCE_TEST_DSN']
        with psycopg2.connect(cls.dsn) as conn, conn.cursor() as cur:
            cur.execute('create schema hc; create role hc_app; create role hc_lab; grant usage on schema hc to hc_app,hc_lab')
            root = Path(__file__).resolve().parents[3]
            for name in ('068_utility_p1_recording.sql', '069_utility_p1_thinning.sql', '070_utility_p1_source.sql', '071_utility_p1_reader_units.sql'):
                cur.execute((root / 'infra/db' / name).read_text())

    def setUp(self):
        self.conn = self.psycopg2.connect(self.dsn)
        self.conn.autocommit = True
        self.cur = self.conn.cursor()
        self.cur.execute('truncate hc.utility_p1_sample')
        self.cur.execute("update hc.utility_p1_source set source_id='ada-1',revision=1,updated_at='1970-01-01'")
        self.cur.execute('set role hc_app')
        self.recorder = SelectedP1Recorder()
        self.settings = P1SourceSettings(self.settings_connection)

    def tearDown(self):
        self.conn.close()

    @contextmanager
    def settings_connection(self):
        conn = self.psycopg2.connect(self.dsn, cursor_factory=self.dict_cursor)
        with conn.cursor() as cur: cur.execute('set role hc_app')
        try:
            yield conn
        finally:
            conn.close()

    def send(self, topic, at=None, retained=False):
        payload = {'voltage_phase_l1':'230', 'active_import_energy_total':'100', 'timestamp':'261122120000W'}
        if topic == ESP_TOPIC:
            payload = dict(schema='hc.p1.v1', device_id='esp-p1-1', metrics={},
                           obis={'32.7.0':'231.1234*V','1.8.0':'100.001*kWh','96.1.0':'meter-A'},
                           meter_time='261122120010W')
        return self.recorder.persist_selected(self.cur, topic, json.dumps(payload).encode(), retained,
                                             at if at is not None else datetime.now(timezone.utc).timestamp())

    def test_only_selected_source_is_stored_and_rollback_stays_available(self):
        self.assertEqual(self.send(ADA_TOPIC), 'stored')
        self.assertEqual(self.send(ESP_TOPIC), 'source_skipped')
        before_switch = datetime.now(timezone.utc).timestamp()
        self.settings.update(dict(source_id='esp-p1-1', revision=1))
        self.assertEqual(self.send(ADA_TOPIC), 'source_skipped')
        self.assertEqual(self.send(ESP_TOPIC, at=before_switch), 'source_skipped')
        self.assertEqual(self.send(ESP_TOPIC, retained=True), 'retained_skipped')
        self.assertEqual(self.send(ESP_TOPIC), 'stored')
        self.cur.execute('select topic,continuity_break,field_values from hc.utility_p1_sample order by received_at')
        rows = self.cur.fetchall()
        self.assertEqual([row[0] for row in rows], [ADA_TOPIC, ESP_TOPIC])
        self.assertTrue(all(row[1] for row in rows))
        self.assertEqual(rows[1][2]['voltage_phase_l1'], '231.1234')
        self.settings.update(dict(source_id='ada-1', revision=2))
        self.assertEqual(self.send(ADA_TOPIC), 'stored')
        with self.assertRaises(SourceError): self.settings.update(dict(source_id='esp-p1-1', revision=1))

    def test_selection_update_waits_for_the_recording_transaction(self):
        self.cur.execute('BEGIN')
        self.cur.execute('select source_id from hc.utility_p1_source where singleton for share')
        entered, finished = threading.Event(), threading.Event()
        errors = []
        def switch():
            entered.set()
            try: self.settings.update(dict(source_id='esp-p1-1', revision=1))
            except Exception as exc: errors.append(exc)
            finally: finished.set()
        thread = threading.Thread(target=switch)
        thread.start()
        try:
            self.assertTrue(entered.wait(2))
            self.assertFalse(finished.wait(.2))
            unlocked_at = datetime.now(timezone.utc)
            self.cur.execute('COMMIT')
            self.assertTrue(finished.wait(3))
            self.assertEqual(errors, [])
            self.assertGreaterEqual(datetime.fromisoformat(self.settings.snapshot()['updated_at']), unlocked_at)
        finally:
            self.conn.rollback()
            thread.join(4)

    def test_insert_failure_rolls_back_and_releases_source_lock(self):
        with self.psycopg2.connect(self.dsn) as conn, conn.cursor() as cur:
            cur.execute('revoke insert on hc.utility_p1_sample from hc_app')
        try:
            with self.assertRaises(self.psycopg2.Error): self.send(ADA_TOPIC)
            self.assertIsNone(self.recorder.source_revision)
            self.settings.update(dict(source_id='esp-p1-1', revision=1))
        finally:
            with self.psycopg2.connect(self.dsn) as conn, conn.cursor() as cur:
                cur.execute('grant insert on hc.utility_p1_sample to hc_app')
        self.assertEqual(self.send(ESP_TOPIC), 'stored')

    def test_generated_data_is_stored_on_the_selected_normal_source(self):
        payload=json.dumps(dict(schema='hc.p1.v1',device_id='esp-p1-1',simulated=True,
            source='simulator',data_origin='simulation',crc_validated=False,
            metrics={'power_import_kw':1.2},obis={'96.1.0':'SIMULATED-METER'})).encode()
        now=datetime.now(timezone.utc).timestamp()
        self.assertEqual(self.recorder.persist_selected(self.cur,ESP_TOPIC,payload,False,now),'source_skipped')
        self.settings.update(dict(source_id='esp-p1-1',revision=1))
        now=datetime.now(timezone.utc).timestamp()
        self.assertEqual(self.recorder.persist_selected(self.cur,ESP_TOPIC,payload,True,now),'retained_skipped')
        self.assertEqual(self.recorder.persist_selected(self.cur,ESP_TOPIC,payload,False,now),'stored')
        self.cur.execute('select topic,field_values,continuity_break from hc.utility_p1_sample')
        rows=self.cur.fetchall()
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0][0],ESP_TOPIC)
        self.assertEqual(rows[0][1]['instantaneous_power_import'],'1.2')
        self.assertEqual(rows[0][1]['meter_serial_number'],'SIMULATED-METER')
        self.assertTrue(rows[0][2])


if __name__ == '__main__': unittest.main()
