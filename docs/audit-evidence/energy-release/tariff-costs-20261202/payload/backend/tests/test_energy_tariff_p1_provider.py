import unittest
from uuid import uuid4
from psycopg.types.json import Jsonb
from energy_tariff_p1_provider import P1TariffProvider
from energy_tariff_p1 import P1TariffError,KEYS,SOURCES
from energy_tariff_store import TariffSnapshots,TariffStoreError
from test_energy_tariff_store import connection
from test_energy_tariff_p1 import row,at,SOURCE,short_tariff


def insert_row(value):
    fields={key:value.get(key) for key in ('meter_serial_number','cosem_logical_device_name')}
    for flag,key in zip(('import_stored','export_stored'),KEYS):
        if value.get(flag):fields[key]=value.get(key)
    columns=['sample_id','received_at','source_time','source_timestamp','contract_version','invalid_fields',
        'recording_mode','continuity_break','topic','provenance_version','origin','source_id','configuration_version',
        'authentication','principal_id','channel_id','adapter_id','device_id','measurement_point','topology',
        'origin_evidence','crc_validated','crc_evidence','data_path','retained','replayed']
    values=[value.get(k) for k in columns]+[Jsonb(fields)]
    with connection('postgres') as conn:
        conn.execute('insert into hc.tariff_p1_fixture ('+','.join(columns)+',field_values) values ('+','.join(['%s']*len(values))+')',values)


class P1ProviderTests(unittest.TestCase):
    def setUp(self):
        with connection('postgres') as conn:conn.execute('truncate hc.tariff_p1_fixture')
        self.provider=P1TariffProvider(lambda:connection('tariff_reader'))

    def test_real_query_readonly_guard_and_decimal_extraction(self):
        insert_row(row(0,'00000100.000','00000020.000'));insert_row(row(20,'00000102.000','00000020.500'))
        data=self.provider.snapshot(SOURCE,at(0),at(20))
        self.assertEqual(data['diagnostics']['rows_examined'],2)
        self.assertEqual(data['energy_input']['intervals'][0]['import_kwh'],'2')
        self.assertTrue(data['diagnostics']['full_receipt_coverage'])

    def test_source_and_period_filter_do_not_mix_other_rows(self):
        for value in [row(-10),row(0),row(20),row(21),row(10,topic=SOURCES['ada-1'],source_id='ada-1')]:insert_row(value)
        data=self.provider.snapshot(SOURCE,at(0),at(20));self.assertEqual(data['diagnostics']['rows_examined'],2)

    def test_sparse_flags_are_read_from_actual_json_key_presence(self):
        insert_row(row(0,recording_mode='checkpoint'))
        insert_row(row(10,'101',None,recording_mode='thinned',export_stored=False))
        insert_row(row(20,'102','20.5',recording_mode='checkpoint'))
        data=self.provider.snapshot(SOURCE,at(0),at(20));self.assertEqual(data['diagnostics']['known_intervals'],1)
        self.assertEqual(data['energy_input']['intervals'][0]['start'],at(0))

    def test_empty_snapshot_yields_unknown_period(self):
        data=self.provider.snapshot(SOURCE,at(0),at(20));self.assertEqual(data['diagnostics']['unknown_intervals'],1)

    def test_no_connection_for_invalid_request(self):
        def forbidden():raise AssertionError('must validate before opening connection')
        provider=P1TariffProvider(forbidden)
        with self.assertRaises(P1TariffError):provider.snapshot("' or 1=1 --",at(0),at(20))
        with self.assertRaises(P1TariffError):provider.snapshot(SOURCE,at(0),at(7*86400+1))

    def test_query_limit_raises_instead_of_truncated_complete(self):
        # Lower the module's actual bound for this integration test; SQL must
        # retrieve N+1 and refuse the truncated snapshot, not price it.
        import energy_tariff_p1_provider as module
        original=module.MAX_ROWS;module.MAX_ROWS=1
        try:
            insert_row(row(0));insert_row(row(20))
            with self.assertRaises(P1TariffError):self.provider.snapshot(SOURCE,at(0),at(20))
        finally:module.MAX_ROWS=original

    def test_p1_to_pinned_tariff_snapshot_end_to_end(self):
        insert_row(row(0));insert_row(row(20,'102','20.5'))
        data=self.provider.snapshot(SOURCE,at(0),at(20));store=TariffSnapshots(connection)
        t=short_tariff();t['contract_id']='synthetic-p1-'+uuid4().hex
        saved=store.save(0,t,actor='synthetic-server-operator',reason='Laboratory reference',request_id=str(uuid4()))
        result=store.estimate(t['contract_id'],t['start'],t['end'],data['energy_input'],revision=1,expected_sha256=saved['document_sha256'])
        self.assertEqual(result['estimate']['model_total'],'75.00')
        self.assertEqual(result['snapshot_ref']['document_sha256'],result['estimate']['tariff_sha256'])
        self.assertTrue(result['estimate']['energy_estimated']);self.assertFalse(result['estimate']['supplier_invoice'])

    def test_readonly_connection_closed_after_snapshot(self):
        opened=[]
        def tracked():c=connection('tariff_reader');opened.append(c);return c
        P1TariffProvider(tracked).snapshot(SOURCE,at(0),at(20));self.assertTrue(opened[0].closed)


if __name__=='__main__':unittest.main()
