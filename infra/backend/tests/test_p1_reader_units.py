"""Reader units are explicit; historical/ADA unitless limiter values stay v1."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'apps/hc_ingest'))
from ada_p1_service import FIELDS,rows_from_payload
from p1_contract import ESP_TOPIC,ADA_TOPIC,esp_fields,normalize_esp
from p1_ingest import sample_from_message
from p1_source_service import P1SourceMonitor
from p1_fields import rows_from_payload as ingest_rows


def message(raw='90.000*kW'):
    return dict(schema='hc.p1.v1',device_id='esp-p1-1',crc_validated=True,
                metrics={},obis={'17.0.0':raw,'1.8.0':'100.000*kWh','2.8.0':'200.000*kWh',
                                 '96.1.0':'test-meter'},meter_time='261123120000W')


class ReaderUnitTests(unittest.TestCase):
    def test_only_limiter_changes_in_the_versioned_field_contract(self):
        changed=[(a,b) for a,b in zip(FIELDS,esp_fields(FIELDS)) if a!=b]
        self.assertEqual(len(FIELDS),72);self.assertEqual(len(changed),1)
        self.assertEqual(changed[0][1]['unit'],'kW')
        self.assertEqual(changed[0][0]['unit'],'')

    def test_limiter_precision_and_unit_reach_both_row_parsers(self):
        normalized=normalize_esp(message(),FIELDS)
        for parse in [rows_from_payload,ingest_rows]:
            row=next(r for r in parse(normalized,esp_fields(FIELDS)) if r['key']=='limiter_threshold')
            self.assertEqual((row['status'],row['value'],row['unit']),('received','90.000','kW'))
            self.assertEqual(row['label'],'Limiter határérték')

    def test_wrong_missing_units_and_nonfinite_are_rejected(self):
        for value in ['90.000','90000*W','90*A','NaN*kW','Infinity*kW','90*kW*bad']:
            rows=rows_from_payload(normalize_esp(message(value),FIELDS),esp_fields(FIELDS))
            self.assertEqual(next(r for r in rows if r['key']=='limiter_threshold')['status'],'invalid')

    def test_reader_stores_v2_and_ada_keeps_v1_without_invented_unit(self):
        sample=sample_from_message(ESP_TOPIC,json.dumps(message()).encode(),1000)
        self.assertEqual(sample['contract_version'],2)
        self.assertEqual(json.loads(sample['field_values'])['limiter_threshold'],'90.000')
        self.assertNotIn('limiter_threshold',sample['invalid_fields'])
        legacy={'limiter_threshold':'90.000'}
        self.assertEqual(sample_from_message(ADA_TOPIC,json.dumps(legacy).encode(),1000)['contract_version'],1)
        self.assertEqual(next(r for r in rows_from_payload(legacy) if r['key']=='limiter_threshold')['unit'],'')

    def test_monitor_exposes_correct_unit_to_existing_frontend(self):
        settings=Mock();settings.snapshot.return_value=dict(source_id='esp-p1-1',revision=1,updated_at='1970-01-01T00:00:00+00:00')
        monitor=P1SourceMonitor('localhost',1884,settings)
        monitor._on_connect(Mock(),None,{},0)
        monitor._on_message(None,None,SimpleNamespace(topic=ESP_TOPIC,payload=json.dumps(message()).encode(),retain=False))
        row=next(r for r in monitor.snapshot()['rows'] if r['key']=='limiter_threshold')
        self.assertEqual((row['status'],row['value'],row['unit']),('received','90.000','kW'))
