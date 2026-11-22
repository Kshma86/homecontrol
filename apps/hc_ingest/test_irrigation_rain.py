import unittest
from irrigation_rain_ingest import persist_rain,RAIN_TOPIC


def sample():
    return dict(measurement_protocol=1,gateway_boot_id='12345678',segment_id='1234567812345678',sample_id=1,uptime_ms=1000,sample_age_ms=0,stale_after_ms=40000,gpio=25,
        raw_count=7,accepted_count=4,filtered_count=3,calibration_nm_per_tip=356500,debounce_ms=300,enabled=True,overflow=False,valid=True,state='measuring',amount_mm=1.426,
        settings_persisted=True,counter_scope='segment_ram',restart_gap_possible=True)


class Cursor:
    def __init__(self):self.calls=[]
    def execute(self,*args):self.calls.append(args)


class RainIngestTests(unittest.TestCase):
    def test_valid_rain_uses_dedicated_segment_upsert(self):
        cur=Cursor();self.assertTrue(persist_rain(cur,RAIN_TOPIC,sample(),False,1000));sql,values=cur.calls[0]
        self.assertIn('on conflict(device_id,segment_id)',sql);self.assertIn('excluded.sample_id>',sql);self.assertIn('excluded.accepted_count>=',sql);self.assertIn('excluded.gateway_boot_id=',sql)
        self.assertEqual(values[0],'1234567812345678');self.assertEqual(values[-1],1000)
    def test_retained_invalid_and_other_sources_never_store_rain(self):
        for topic,p,retained in [(RAIN_TOPIC,sample(),True),(RAIN_TOPIC,{},False),('zigbee/rain',sample(),False),('homecontrol/tele/irrigation/other/rain',sample(),False)]:
            cur=Cursor();persist_rain(cur,topic,p,retained,1000);self.assertFalse(cur.calls)
    def test_disabled_has_null_rain_and_cannot_forge_valid_zero(self):
        p=sample();p.update(enabled=False,valid=False,state='disabled',amount_mm=None);cur=Cursor();persist_rain(cur,RAIN_TOPIC,p,False,1000);self.assertTrue(cur.calls)
        p['amount_mm']=0;cur=Cursor();persist_rain(cur,RAIN_TOPIC,p,False,1000);self.assertFalse(cur.calls)
