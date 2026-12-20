from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
import json
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ada_p1_service import FIELDS, rows_from_payload
from p1_contract import ADA_TOPIC, ESP_TOPIC, ESP_AVAILABILITY, decode, normalize_esp
from p1_source_service import P1SourceMonitor, P1SourceSettings, SourceError, register_p1_source_routes


def esp(**extra):
    return dict(schema='hc.p1.v1', device_id='esp-p1-1', metrics={'power_import_kw': 1.234},
                obis={'1.8.0': '012345.6789*kWh', '1.7.0': '1.234*kW', '33.7.0': '-0.950',
                      '14.7.0': '50.000*Hz', '96.1.0': 'meter-A'}, meter_time='261122120000W', **extra)


class ContractTests(unittest.TestCase):
    def test_generated_data_uses_the_normal_contract(self):
        payload=dict(esp(),simulated=True,data_origin='simulation',source='simulator',crc_validated=False)
        self.assertEqual(normalize_esp(payload,FIELDS)['frequency'],'50.000')

    def test_rejects_incomplete_or_inconsistent_simulation_markers(self):
        for marker in ({'simulated':True}, {'data_origin':'simulation'}, {'source':'simulator'},
                       {'crc_validated':False}, {'simulated':'false'},
                       {'simulated':True,'data_origin':'simulation','source':'simulator','crc_validated':True}):
            with self.assertRaises(ValueError): normalize_esp(dict(esp(),**marker), FIELDS)

    def test_real_unit_precision_and_extra_obis_are_preserved(self):
        result = normalize_esp(esp(), FIELDS)
        self.assertEqual(result['active_import_energy_total'], '012345.6789')
        self.assertEqual(result['power_factor_l1'], '-0.950')
        self.assertEqual(result['frequency'], '50.000')
        self.assertEqual(result['timestamp'], '261122120000W')
        self.assertEqual(result['meter_serial_number'], 'meter-A')
        self.assertNotIn('active_export_energy_total', result)

    def test_reject_units_nonfinite_duplicates_and_wrong_device(self):
        for code, value in [('1.7.0', '12*W'), ('1.7.0', 'NaN*kW'), ('33.7.0', 'bad')]:
            payload = esp(); payload['obis'][code] = value
            rows = rows_from_payload(normalize_esp(payload, FIELDS))
            self.assertTrue(any(row['status'] == 'invalid' for row in rows))
            self.assertEqual(next(row for row in rows if row['key']=='active_import_energy_total')['status'], 'received')
        for raw in (b'{"x":1,"x":2}', b'{"x":NaN}', b'[]'):
            with self.assertRaises(ValueError): decode(raw)
        payload = esp(); payload['device_id'] = 'foreign'
        with self.assertRaises(ValueError): normalize_esp(payload, FIELDS)

    def test_contract_is_identical_in_both_images(self):
        root = Path(__file__).resolve().parents[3]
        self.assertEqual((root/'infra/backend/p1_contract.py').read_bytes(),
                         (root/'apps/hc_ingest/p1_contract.py').read_bytes())


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.selection = dict(source_id='ada-1', revision=1, updated_at='1970-01-01T00:00:00+00:00')
        self.settings = Mock(); self.settings.snapshot.side_effect = lambda: dict(self.selection)
        self.monitor = P1SourceMonitor('localhost', 1884, self.settings)
        self.monitor._on_connect(Mock(), None, {}, 0)

    def send(self, topic, payload, retain=False):
        raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.monitor._on_message(None, None, SimpleNamespace(topic=topic, payload=raw, retain=retain))

    def test_two_sources_stay_separate_and_cursor_resets_on_switch(self):
        self.send(ADA_TOPIC, {'voltage_phase_l1': '230'})
        self.send(ESP_TOPIC, esp())
        old = self.monitor.snapshot()
        self.assertEqual(old['source_id'], 'ada-1')
        self.assertEqual(next(row for row in old['rows'] if row['key']=='voltage_phase_l1')['value'], '230')
        self.selection.update(source_id='esp-p1-1', revision=2,
                              updated_at=datetime.now(timezone.utc).isoformat())
        waiting = self.monitor.snapshot(epoch=old['live_history']['epoch'], after=old['live_history']['after'])
        self.assertEqual(waiting['rows'], [])
        self.assertEqual(waiting['status'], 'waiting')
        self.assertTrue(waiting['live_history']['reset'])
        self.assertEqual(waiting['live_history']['samples'], [])
        self.send(ESP_TOPIC, esp())
        new = self.monitor.snapshot()
        self.assertEqual(new['status'], 'received')
        self.assertEqual(len(new['live_history']['samples']), 1)
        self.assertNotEqual(old['live_history']['epoch'], new['live_history']['epoch'])
        self.selection.update(source_id='ada-1', revision=3, updated_at=datetime.now(timezone.utc).isoformat())
        self.assertEqual(self.monitor.snapshot()['rows'], [])
        self.send(ADA_TOPIC, {'voltage_phase_l1': '229'})
        self.assertEqual(self.monitor.snapshot()['status'], 'received')

    def test_offline_and_retained_never_become_live(self):
        self.selection.update(source_id='esp-p1-1')
        self.send(ESP_TOPIC, esp(), retain=True)
        result = self.monitor.snapshot()
        self.assertEqual(result['status'], 'retained')
        self.assertEqual(result['live_history']['samples'], [])
        self.send(ESP_AVAILABILITY, b'offline', retain=True)
        self.assertEqual(self.monitor.snapshot()['status'], 'unavailable')
        self.monitor._on_disconnect(None, None, 1)
        self.monitor._on_connect(Mock(), None, {}, 0)
        self.assertEqual(self.monitor.snapshot()['status'], 'retained')

    def test_api_validation_and_conflict(self):
        from flask import Flask
        app = Flask(__name__)
        register_p1_source_routes(app, self.settings, self.monitor)
        client = app.test_client()
        self.assertEqual(client.get('/api/utility/p1?after=-1').status_code, 400)
        self.settings.update.side_effect = SourceError('conflict', 409)
        self.assertEqual(client.put('/api/utility/p1/source', json={'source_id':'esp-p1-1', 'revision':1}).status_code, 409)
        self.settings.snapshot.side_effect = RuntimeError('private database credentials')
        response = client.get('/api/utility/p1')
        self.assertEqual(response.status_code, 503)
        self.assertNotIn(b'credentials', response.data)

    def test_settings_reject_unknown_and_bool_revision_before_db(self):
        connection = Mock()
        settings = P1SourceSettings(connection)
        for payload in ({'source_id':'foreign','revision':1}, {'source_id':'ada-1','revision':True},
                        {'source_id':[], 'revision':1}):
            with self.assertRaises(SourceError): settings.update(payload)
        connection.assert_not_called()

    def test_generated_and_meter_data_share_the_normal_source(self):
        payload=dict(esp(),simulated=True,data_origin='simulation',source='simulator',crc_validated=False)
        self.send(ADA_TOPIC, {'voltage_phase_l1':'230'})
        self.send(ESP_TOPIC,payload)
        self.assertEqual(self.monitor.snapshot()['source_id'],'ada-1')
        self.selection.update(source_id='esp-p1-1')
        generated=self.monitor.snapshot()
        self.assertEqual(generated['status'],'received')
        self.assertEqual(generated['topic'],ESP_TOPIC)
        self.send(ESP_TOPIC,esp())
        actual=self.monitor.snapshot()
        self.assertEqual(actual['source_id'],'esp-p1-1')
        self.assertEqual(actual['status'],'received')
        self.assertEqual(len(actual['live_history']['samples']),2)
        self.settings.update.assert_not_called()


if __name__ == '__main__': unittest.main()
