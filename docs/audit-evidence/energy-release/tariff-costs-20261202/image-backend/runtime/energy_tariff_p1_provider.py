"""Bounded repeatable-read P1 view reader; no app imports, writes or price lookup."""
from energy_tariff_p1 import adapt_p1, period, SOURCES, MAX_ROWS, P1TariffError
from energy_tariff_model import _dt
from energy_tariff_store import _transaction

COLUMNS = '''sample_id,received_at,source_time,source_timestamp,contract_version,invalid_fields,recording_mode,continuity_break,topic,
    provenance_version,origin,source_id,configuration_version,authentication,principal_id,channel_id,
    adapter_id,device_id,measurement_point,topology,origin_evidence,crc_validated,crc_evidence,data_path,retained,replayed,
    field_values ? 'active_import_energy_total' import_stored,
    field_values ? 'active_export_energy_total' export_stored,
    field_values->>'active_import_energy_total' active_import_energy_total,
    field_values->>'active_export_energy_total' active_export_energy_total,
    field_values->>'meter_serial_number' meter_serial_number,
    field_values->>'cosem_logical_device_name' cosem_logical_device_name'''


class P1TariffProvider:
    def __init__(self, connection):
        """Factory: new psycopg dict_row connection, autocommit=False."""
        self.connection=connection

    def snapshot(self, source_id, start, end):
        start,end=period(source_id,start,end)
        with _transaction(self.connection) as conn:
            with conn.cursor() as cur:
                cur.execute('set transaction isolation level repeatable read read only')
                cur.execute("set local statement_timeout='3s'")
                cur.execute(f'''select {COLUMNS} from hc.utility_p1_sample_with_provenance
                    where adapter_key='ada-1' and topic=%s and received_at>=%s and received_at<=%s
                    order by received_at,sample_id limit %s''',
                    (SOURCES[source_id],_dt(start),_dt(end),MAX_ROWS+1))
                rows=cur.fetchall()
        if len(rows)>MAX_ROWS:
            raise P1TariffError('row_limit')
        return adapt_p1(rows,source_id,start,end)
