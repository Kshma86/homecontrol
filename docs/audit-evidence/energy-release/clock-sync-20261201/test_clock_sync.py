import copy
import json
from pathlib import Path
import struct
import tempfile
import unittest
import clock_sync as c

class FakeLive:
    def __init__(self,m):
        self.m=m;self.offset=22.8;self.disagree=False;self.sync=False;self.ready=True;self.restarts=0;self.timeout=False;self.concurrent=False;self.busy=False;self.container_drift=False
    def config_hash(self):return self.m['timesync_config_sha256']
    def synchronized(self):return self.sync
    def active(self):return True
    def healthy(self):pass
    def inspect(self,name):
        row=self.m['containers'][name]
        return {'Id':row['id']+('changed' if self.container_drift else ''),'Image':row['image'],'RestartCount':0,'State':{'Health':{'Status':'healthy'},'OOMKilled':False}}
    def quiet(self):return {'irrigation':int(self.busy),'solar_pump':0,'scheduler':0,'power_sessions':0}
    def probes(self,m):return [{'server':server,'ok':True,'offset_seconds':self.offset+(index if self.disagree else 0)} for index,server in enumerate(m['servers'])]
    def restart(self):self.restarts+=1
    def wait(self,seconds):
        if self.concurrent:Path(self.m['target']).write_bytes(b'[Time]\nNTP=operator.example\n')
        if self.timeout:return False
        self.sync=True;self.offset=0.01;return True

class ClockTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.m=json.loads(Path(__file__).with_name('clock-manifest.json').read_text())
        compose=self.root/'compose';compose.write_bytes(b'baseline')
        self.m.update(compose_file=str(compose),compose_sha256=c.digest(b'baseline'),target=str(self.root/'ntp.d/60-homecontrol-ntp.conf'))
        self.live=FakeLive(self.m);self.state=self.root/'state';self.state.mkdir()
    def tearDown(self):self.tmp.cleanup()
    def test_apply_and_verify_without_container_restart(self):
        result=c.apply(self.m,self.live,self.state)
        self.assertTrue(result['ok']);self.assertEqual(self.live.restarts,1)
        self.assertEqual(Path(self.m['target']).read_bytes(),c.PAYLOAD)
        self.assertFalse(result['application_restarted']);self.assertTrue(result['verification']['ntp_synchronized'])
        self.assertFalse(json.loads((self.state/'backup.json').read_text())['previously_present'])
    def test_active_control_cycle_blocks_clock_change(self):
        self.live.busy=True
        with self.assertRaisesRegex(c.Failure,'active_control_cycle'):c.apply(self.m,self.live,self.state)
        self.assertFalse(Path(self.m['target']).exists());self.assertEqual(self.live.restarts,0)
    def test_source_disagreement_blocks_clock_change(self):
        self.live.disagree=True
        with self.assertRaisesRegex(c.Failure,'ntp_sources_disagree'):c.apply(self.m,self.live,self.state)
        self.assertFalse(Path(self.m['target']).exists())
    def test_backward_or_large_step_is_rejected(self):
        for offset in [-1,61]:
            self.live.offset=offset
            with self.assertRaises(c.Failure):c.preflight(self.m,self.live)
    def test_compose_or_container_drift_blocks_clock_change(self):
        self.live.container_drift=True
        with self.assertRaisesRegex(c.Failure,'container_changed'):c.apply(self.m,self.live,self.state)
        self.live.container_drift=False;Path(self.m['compose_file']).write_bytes(b'changed')
        with self.assertRaisesRegex(c.Failure,'compose_changed'):c.apply(self.m,self.live,self.state)
    def test_timeout_removes_only_own_config_never_rewinds_clock(self):
        self.live.timeout=True;result=c.apply(self.m,self.live,self.state)
        self.assertFalse(result['ok']);self.assertTrue(result['configuration_rollback_completed'])
        self.assertFalse(result['clock_reverted']);self.assertFalse(Path(self.m['target']).exists());self.assertEqual(self.live.restarts,2)
    def test_rollback_preserves_concurrent_operator_change(self):
        self.live.timeout=True;self.live.concurrent=True;result=c.apply(self.m,self.live,self.state)
        self.assertFalse(result['configuration_rollback_completed']);self.assertIn(b'operator.example',Path(self.m['target']).read_bytes())
    def test_already_synchronized_is_not_reapplied(self):
        self.live.sync=True
        with self.assertRaisesRegex(c.Failure,'already_synchronized'):c.apply(self.m,self.live,self.state)
        self.assertEqual(self.live.restarts,0)
    def test_post_sync_requires_independent_small_offset(self):
        self.live.sync=True
        with self.assertRaisesRegex(c.Failure,'clock_offset_outside_limit'):c.verify(self.m,self.live)
    def test_existing_or_symlink_target_is_preserved(self):
        target=Path(self.m['target']);target.parent.mkdir();target.write_bytes(b'operator')
        with self.assertRaisesRegex(c.Failure,'already_exists'):c.apply(self.m,self.live,self.state)
        target.unlink();target.symlink_to(self.root/'compose')
        with self.assertRaisesRegex(c.Failure,'symlink_path'):c.apply(self.m,self.live,self.state)
        self.assertEqual((self.root/'compose').read_bytes(),b'baseline')
    def test_install_does_not_replace_concurrent_file(self):
        target=self.root/'target';target.write_bytes(b'operator')
        with self.assertRaises(FileExistsError):c.atomic(target,c.PAYLOAD,replace=False)
        self.assertEqual(target.read_bytes(),b'operator')
    def test_ntp_response_request_and_clock_validation(self):
        start=1796117724.0;end=start+0.04;token=b'12345678'
        def stamp(t):
            n=t+c.EPOCH;return struct.pack('!II',int(n),int((n-int(n))*2**32))
        packet=bytearray(48);packet[0]=0x24;packet[1]=2;packet[24:32]=token
        packet[32:40]=stamp(start+22.82);packet[40:48]=stamp(start+22.821)
        self.assertAlmostEqual(c.decode_response(packet,token,start,end)['offset_seconds'],22.8005,places=4)
        with self.assertRaisesRegex(c.Failure,'request_mismatch'):c.decode_response(packet,b'87654321',start,end)
        packet[0]=0xe4
        with self.assertRaisesRegex(c.Failure,'invalid_ntp_server'):c.decode_response(packet,token,start,end)
    def test_missing_source_is_not_silently_accepted(self):
        rows=self.live.probes(self.m);rows[0]['ok']=False
        with self.assertRaisesRegex(c.Failure,'ntp_sources_unavailable'):c.consensus(rows,self.m)
    def test_package_seal_detects_mutation(self):
        p=self.root/'package';p.mkdir();(p/'code').write_bytes(b'baseline')
        (p/'SHA256SUMS').write_text(c.digest(b'baseline')+'  code\n');c.seal(p)
        (p/'code').write_bytes(b'changed')
        with self.assertRaisesRegex(c.Failure,'package_changed'):c.seal(p)

if __name__=='__main__':unittest.main(verbosity=2)
