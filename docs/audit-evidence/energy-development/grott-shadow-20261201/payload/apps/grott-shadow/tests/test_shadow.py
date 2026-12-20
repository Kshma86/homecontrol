import copy,io,json,struct,tempfile,unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path
from unittest.mock import patch
from grott_shadow import Binding,ShadowError,crc16,decode_frame,device_time
from capture_reader import pcap_records,read_frames,tcp_packet
from shadow_cli import inspect_capture,main,json_lines
from shadow_compare import compare_records
from fixtures import BASE,BINDING,IP,frame,recalc,tcp,pcap

class DecoderTests(unittest.TestCase):
    def decode(self,wire=None,binding=BINDING):return decode_frame(frame() if wire is None else wire,binding=binding,received_at=BASE)
    def test_crc_known_modbus_vector(self):self.assertEqual(crc16(b'123456789'),0x4b37)
    def test_explicit_profiles_units_and_unknown_physical_evidence(self):
        for profile in ('T06NNNNXMOD','T06NNNNXTL3'):
            r=self.decode(frame(profile),Binding(profile,'LABINV0001','LABLOG0001'))
            self.assertEqual(r['metrics'],dict(output_power_w=1250.5,energy_today_kwh=6.7,lifetime_energy_kwh=26537.8))
            self.assertEqual(r['origin'],'unknown');self.assertIsNone(r['measured_at']);self.assertFalse(r['cutover_allowed'])
            self.assertEqual(r['candidate_record_utc'],BASE.isoformat());self.assertNotIn('LABINV0001',json.dumps(r))
    def test_corruption_length_and_protocol_are_rejected_without_fallback(self):
        f=frame()
        for value in [f[:10],f[:-1],f+bytes(1),f[:200]+bytes([f[200]^1])+f[201:]]:
            with self.assertRaises(ShadowError):self.decode(value)
        for v in (2,5,7):
            wire=bytearray(f);wire[3]=v
            with self.assertRaisesRegex(ShadowError,'unsupported_protocol'):self.decode(recalc(wire))
    def test_bindings_identity_and_unit_are_required(self):
        for bad in [frame(pvserial='OTHER00001'),frame(datalogserial='OTHER00001')]:
            with self.assertRaisesRegex(ShadowError,'identity_mismatch'):self.decode(bad)
        wire=bytearray(frame());wire[6]=2
        with self.assertRaisesRegex(ShadowError,'unexpected_unit_id'):self.decode(recalc(wire))
        with self.assertRaises(ShadowError):Binding('auto','LABINV0001','LABLOG0001')
        with self.assertRaises(ShadowError):Binding('T06NNNNXMOD','short','LABLOG0001')
        with self.assertRaises(ShadowError):Binding('T06NNNNXMOD','LABINV0001','LABLOG0001',unit_id=True)
    def test_negative_sentinel_and_impossible_power_or_counters_do_not_become_zero(self):
        for bad in [frame(pvpowerout=-1),frame(pvenergytoday=-1),frame(pvenergytotal=-1),frame(pvpowerout=65001),frame(pvenergytoday=300000)]:
            with self.assertRaises(ShadowError):self.decode(bad)
    def test_known_zero_is_real_zero_and_buffered_is_separate(self):
        r=self.decode(frame(pvpowerout=0,pvenergytoday=0));self.assertEqual(r['metrics']['output_power_w'],0)
        r=self.decode(frame(code=0x50));self.assertTrue(r['buffered']);self.assertIn('buffered_record',r['blockers'])
        with self.assertRaises(ShadowError):self.decode(frame(code=0x03))
    def test_bad_date_has_no_server_time_fallback(self):
        r=self.decode(frame(wall=(26,0,0,25,0,0)))
        self.assertIsNone(r['source_time_original']);self.assertIsNone(r['candidate_record_utc']);self.assertIsNone(r['measured_at'])
        self.assertIn('invalid_device_time',r['blockers'])
    def test_dst_fold_and_nonexistent_wall_time_are_not_guessed(self):
        for wall,reason in [((26,10,25,2,30,0),'ambiguous_device_time'),((26,3,29,2,30,0),'nonexistent_device_time')]:
            r=self.decode(frame(wall=wall));self.assertIsNone(r['candidate_record_utc']);self.assertIn(reason,r['blockers'])
    def test_future_and_old_device_clock_are_blockers(self):
        self.assertIn('device_time_ahead_of_receipt',self.decode(frame(wall=(26,12,1,12,0,5)))['blockers'])
        self.assertIn('old_device_record',self.decode(frame(wall=(26,12,1,10,0,0)))['blockers'])
    def test_naive_receipt_is_rejected(self):
        with self.assertRaises(ShadowError):decode_frame(frame(),binding=BINDING,received_at=BASE.replace(tzinfo=None))

class CaptureTests(unittest.TestCase):
    def read(self,packets):
        stats={};rows=list(read_frames(io.BytesIO(pcap(packets)),logger_ip=IP,stats=stats));return rows,stats
    def test_all_classic_pcap_byteorders_and_precisions(self):
        for order in ['<','>']:
            for nano in [False,True]:self.assertEqual(len(list(pcap_records(io.BytesIO(pcap([tcp(frame())],order,nano))))),1)
    def test_other_logger_ip_is_ignored_and_vlan_supported(self):
        self.assertEqual(len(self.read([tcp(frame(),src='192.0.2.11')])[0]),0)
        self.assertEqual(len(self.read([tcp(frame(),vlan=True)])[0]),1)
    def test_tcp_fragmentation_coalescing_and_retransmission(self):
        f=frame();rows,stats=self.read([tcp(b'',seq=100,flags=2),tcp(f[:100]),tcp(f[200:],seq=301),tcp(f[100:200],seq=201),tcp(f,seq=101)])
        self.assertEqual([r[1] for r in rows],[f]);self.assertEqual(stats['incomplete_streams'],0)
        self.assertEqual(len(self.read([tcp(f+f)])[0]),2)
    def test_tcp_sequence_wrap(self):
        f=frame();start=0xfffffff0;rows,_=self.read([tcp(f[:100],seq=start),tcp(f[100:],seq=(start+100)&0xffffffff)])
        self.assertEqual([r[1] for r in rows],[f])
    def test_gap_is_not_filled_and_partial_frame_is_reported(self):
        f=frame();rows,stats=self.read([tcp(f[:100]),tcp(f[200:],seq=301)])
        self.assertEqual(rows,[]);self.assertEqual(stats['incomplete_streams'],1)
    def test_conflicting_overlap_poisons_flow_until_new_syn(self):
        f=frame();bad=bytes([f[0]^1])+f[1:100]
        rows,stats=self.read([tcp(f[:100]),tcp(bad),tcp(f[100:],seq=201)])
        self.assertEqual(rows,[]);self.assertIn('tcp_overlap_conflict',stats['transport_errors'])
        rows,_=self.read([tcp(f[:100]),tcp(bad),tcp(b'',seq=900,flags=2),tcp(f,seq=901)])
        self.assertEqual(len(rows),1)
    def test_ipv4_fragments_and_tls_are_not_decoded_as_grott(self):
        rows,stats=self.read([tcp(frame(),fragment=0x2000)]);self.assertEqual(rows,[]);self.assertIn('fragmented_logger_packet',stats['transport_errors'])
        rows,stats=self.read([tcp(b'\x16\x03\x03'+bytes(50))]);self.assertEqual(rows,[]);self.assertIn('unsupported_stream_protocol',stats['transport_errors'])
    def test_truncated_oversized_and_unknown_capture_fail_closed(self):
        good=pcap([tcp(frame())])
        for bad in [b'',good[:30],good[:-1],b'\x0a\x0d\x0d\x0a'+good[4:],pcap([],linktype=113)]:
            with self.assertRaises(ShadowError):list(pcap_records(io.BytesIO(bad)))
        wire=bytearray(frame());wire[4:6]=(5000).to_bytes(2,'big');rows,stats=self.read([tcp(bytes(wire))])
        self.assertEqual(rows,[]);self.assertIn('stream_frame_length_invalid',stats['transport_errors'])
    def test_flow_limit(self):
        with self.assertRaisesRegex(ShadowError,'tcp_flow_limit'):
            self.read([tcp(frame()[:10],port=5200+i) for i in range(17)])
    def test_truncated_pcap_packet_is_not_accepted(self):
        raw=bytearray(pcap([tcp(frame())]));raw[36:40]=struct.pack('<I',1000)
        with self.assertRaisesRegex(ShadowError,'truncated_or_invalid_pcap_packet'):list(pcap_records(io.BytesIO(raw)))

class ComparisonTests(unittest.TestCase):
    def fixtures(self):
        s=decode_frame(frame(),binding=BINDING,received_at=BASE)
        r=dict(schema='hc.grott.reference.v1',source_time_original='2026-12-01 12:00:00',same_record_fields=True,expected_inverter_matched=True,metrics=dict(s['metrics']))
        return s,r
    def test_only_same_original_record_matches_and_no_cutover_even_on_success(self):
        s,r=self.fixtures();out=compare_records([s],[r]);self.assertTrue(out['numeric_pairs_passed']);self.assertFalse(out['cutover_allowed']);self.assertFalse(out['physical_balance_verified'])
        r['source_time_original']='2026-12-01 12:00:01';out=compare_records([s],[r]);self.assertEqual(out['matched_pairs'],0)
    def test_ha_update_time_is_not_a_device_record(self):
        s,r=self.fixtures();r.pop('source_time_original');r['last_updated']=BASE.isoformat()
        self.assertEqual(compare_records([s],[r])['matched_pairs'],0)
    def test_mismatched_unit_scale_and_energy_are_not_accepted(self):
        for key in ['output_power_w','energy_today_kwh','lifetime_energy_kwh']:
            s,r=self.fixtures();r['metrics'][key]*=10;self.assertFalse(compare_records([s],[r])['numeric_pairs_passed'])
    def test_rounding_tolerance_does_not_require_float_bitwise_equality(self):
        s,r=self.fixtures();r['metrics']['energy_today_kwh']+=.099999999
        self.assertTrue(compare_records([s],[r])['numeric_pairs_passed'])
    def test_duplicate_and_conflicting_records_cannot_pad_observation(self):
        s,r=self.fixtures();duplicate=dict(s,wire_sha256='1'*64)
        out=compare_records([s,s,duplicate],[r,r]);self.assertEqual(out['matched_pairs'],1);self.assertEqual(out['duplicate_records'],2)
        conflict=copy.deepcopy(r);conflict['metrics']['lifetime_energy_kwh']+=1
        self.assertFalse(compare_records([s],[r,conflict])['numeric_pairs_passed'])
        conflict=copy.deepcopy(s);conflict['wire_sha256']='2'*64;conflict['metrics']['lifetime_energy_kwh']+=1
        self.assertFalse(compare_records([s,conflict],[r])['numeric_pairs_passed'])
    def test_missing_nonfinite_buffered_and_wrong_inverter_do_not_match(self):
        for mutate in [lambda s,r:s.update(buffered=True),lambda s,r:r.update(expected_inverter_matched=False),lambda s,r:r['metrics'].update(output_power_w=float('nan')),lambda s,r:r.update(same_record_fields=False)]:
            s,r=self.fixtures();mutate(s,r);self.assertEqual(compare_records([s],[r])['matched_pairs'],0)

class CliTests(unittest.TestCase):
    def config(self):return dict(mode='offline_shadow',no_cutover=True,logger_ip=IP,binding=dict(profile='T06NNNNXMOD',inverter_serial='LABINV0001',logger_serial='LABLOG0001'))
    def test_end_to_end_file_has_no_serial_raw_bytes_or_cutover_and_is_private(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp);capture=path/'test.pcap';config=path/'config.json';output=path/'result.json'
            capture.write_bytes(pcap([tcp(frame())]));config.write_text(json.dumps(self.config()))
            with patch('sys.argv',['shadow_cli.py','--config',str(config),'--capture',str(capture),'--output',str(output)]),patch('sys.stdout',new_callable=io.StringIO):
                self.assertEqual(main(),0);self.assertEqual(main(),2)
            result=json.loads(output.read_text());self.assertEqual(result['decoded_records'],1);self.assertFalse(result['cutover_allowed'])
            self.assertNotIn('LABINV',output.read_text());self.assertNotIn('LABLOG',output.read_text());self.assertEqual(output.stat().st_mode&0o777,0o600)
    def test_control_records_are_crc_checked_and_never_treated_as_power(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'test.pcap';control=struct.pack('!HHHBB',7,6,2,1,0x16)
            control+=crc16(control).to_bytes(2,'big')
            path.write_bytes(pcap([tcp(control+frame())]))
            r=inspect_capture(path,self.config());self.assertEqual(r['decoded_records'],1);self.assertEqual(r['ignored_non_measurement_records'],1)
            self.assertTrue(r['inspection_ok']);self.assertFalse(r['cutover_allowed'])
    def test_partial_or_bad_capture_cannot_report_clean_inspection(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'test.pcap';path.write_bytes(pcap([tcp(frame()+frame()[:30])]))
            r=inspect_capture(path,self.config());self.assertEqual(r['decoded_records'],1);self.assertFalse(r['inspection_ok'])
            bad=bytearray(frame());bad[200]^=1;path.write_bytes(pcap([tcp(frame()+bytes(bad))]))
            r=inspect_capture(path,self.config());self.assertEqual(r['decoded_records'],1);self.assertFalse(r['inspection_ok'])

    def test_wrong_mode_cannot_open_an_active_proxy(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'test.pcap';path.write_bytes(pcap([tcp(frame())]));cfg=self.config();cfg['mode']='proxy'
            with self.assertRaisesRegex(ShadowError,'offline_shadow_required'):inspect_capture(path,cfg)
    def test_jsonl_bound_is_checked_before_large_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'bad.jsonl';path.write_text('x'*16385)
            with self.assertRaises(ShadowError):list(json_lines(path))
