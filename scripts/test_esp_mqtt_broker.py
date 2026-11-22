#!/usr/bin/env python3
"""Offline broker migration checks using synthetic credentials only."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import uuid
from prepare_esp_mqtt import ROOT, build_files

SCRIPT = r'''
set -eu
cp -R /fixture /tmp/lab
for phase in stage final; do
 mosquitto_passwd -U /tmp/lab/$phase/passwords
 cp /tmp/lab/esp-password-to-hash /tmp/lab/$phase/hc41-esp.passwords
 mosquitto_passwd -U /tmp/lab/$phase/hc41-esp.passwords
done
base=homecontrol/tele/irrigation/esp-irrigation-1
stat=homecontrol/stat/irrigation/esp-irrigation-1
cmd=homecontrol/cmd/irrigation/esp-irrigation-1
esp=$(cat /tmp/lab/esp.password)
backend=synthetic-backend-password
ingest=synthetic-ingest-password
ok() {
 name=$1; shift
 if "$@" >/tmp/case.out 2>&1; then echo "PASS $name";
 else echo "FAIL $name"; cat /tmp/case.out; cat /tmp/broker.log; exit 1; fi
}
denied() {
 name=$1; shift
 before=$(wc -l </tmp/broker.log); status=0
 "$@" >/tmp/case.out 2>&1 || status=$?
 tail -n +$((before+1)) /tmp/broker.log >/tmp/new.log
 if grep -qiE 'not authori[sz]ed|bad user name|bad username|access denied' /tmp/case.out &&
    { [ "$status" -ne 0 ] || grep -q 'Denied PUBLISH' /tmp/new.log; }; then echo "PASS $name";
 else echo "FAIL $name missing explicit denial"; cat /tmp/case.out; cat /tmp/new.log; exit 1; fi
}
start() {
 phase=$1
 sed -e 's/persistence true/persistence false/' -e "s@/mosquitto/config@/tmp/lab/$phase@g" /tmp/lab/$phase/mosquitto.conf >/tmp/broker.conf
 echo 'log_type all' >>/tmp/broker.conf
 mosquitto -c /tmp/broker.conf >/tmp/broker.log 2>&1 & broker=$!
 attempt=0
 until grep -q 'mosquitto version .* running' /tmp/broker.log; do
  attempt=$((attempt+1)); [ "$attempt" -lt 40 ] || { cat /tmp/broker.log; exit 1; }; sleep .1
 done
}
trap 'kill "$broker" 2>/dev/null || true' EXIT
start stage
ok stage_legacy_telemetry mosquitto_pub -h 127.0.0.1 -p 1883 -V mqttv5 -q 1 -t "$base/diag" -m fixture
ok stage_authenticated_esp mosquitto_pub -h 127.0.0.1 -p 1883 -V mqttv5 -q 1 -u hc_esp_irrigation -P "$esp" -t "$base/diag" -m fixture
denied stage_wrong_password mosquitto_pub -h 127.0.0.1 -p 1883 -V mqttv5 -q 1 -u hc_esp_irrigation -P invalid-fixture -t "$base/diag" -m fixture
denied stage_anonymous_command mosquitto_pub -h 127.0.0.1 -p 1883 -V mqttv5 -q 1 -t "$cmd/pump" -m fixture
kill "$broker"; wait "$broker"
start final
ok final_esp_rain mosquitto_pub -h 127.0.0.1 -p 1883 -V mqttv5 -q 1 -u hc_esp_irrigation -P "$esp" -t "$base/rain" -m fixture-rain -r
ok ingest_rain mosquitto_sub -h 127.0.0.1 -p 1884 -u hc_ingest -P "$ingest" -t "$base/rain" -C 1 -W 3
[ "$(cat /tmp/case.out)" = fixture-rain ]
ok backend_telemetry mosquitto_sub -h 127.0.0.1 -p 1884 -u hc_backend -P "$backend" -t "$base/rain" -C 1 -W 3
[ "$(cat /tmp/case.out)" = fixture-rain ]
mosquitto_sub -h 127.0.0.1 -p 1883 -i fixture-esp-command -u hc_esp_irrigation -P "$esp" -t "$cmd/pump" -C 1 -W 8 >/tmp/command.out 2>&1 & subscriber=$!
attempt=0
until grep -q 'Sending SUBACK to fixture-esp-command' /tmp/broker.log; do
 attempt=$((attempt+1)); [ "$attempt" -lt 50 ] || exit 1; sleep .1
done
ok backend_stop_transport mosquitto_pub -h 127.0.0.1 -p 1884 -V mqttv5 -q 1 -u hc_backend -P "$backend" -t "$cmd/pump" -m '{"cmd":"set","value":"off"}'
wait "$subscriber"; grep -q '"value":"off"' /tmp/command.out
echo 'PASS esp_stop_receive'
mosquitto_sub -h 127.0.0.1 -p 1883 -i fixture-esp-lwt -u hc_esp_irrigation -P "$esp" -t "$cmd/valve" --will-topic "$stat/availability" --will-payload offline --will-retain >/tmp/lwt.out 2>&1 & willclient=$!
attempt=0
until grep -q 'Sending SUBACK to fixture-esp-lwt' /tmp/broker.log; do
 attempt=$((attempt+1)); [ "$attempt" -lt 50 ] || exit 1; sleep .1
done
kill -9 "$willclient"; wait "$willclient" 2>/dev/null || true
ok lwt_offline_retained mosquitto_sub -h 127.0.0.1 -p 1884 -u hc_backend -P "$backend" -t "$stat/availability" -C 1 -W 3 -F '%p'
[ "$(cat /tmp/case.out)" = offline ]
ok esp_reconnect_online mosquitto_pub -h 127.0.0.1 -p 1883 -i fixture-esp-lwt -u hc_esp_irrigation -P "$esp" -t "$stat/availability" -m online -r
ok retained_online mosquitto_sub -h 127.0.0.1 -p 1884 -u hc_backend -P "$backend" -t "$stat/availability" -C 1 -W 3 -F '%r:%p'
[ "$(cat /tmp/case.out)" = '1:online' ]
denied final_anonymous_esp mosquitto_pub -h 127.0.0.1 -p 1883 -V mqttv5 -q 1 -t "$base/diag" -m fixture
denied final_anonymous_hc mosquitto_pub -h 127.0.0.1 -p 1884 -V mqttv5 -q 1 -t "$base/diag" -m fixture
denied final_wrong_password mosquitto_pub -h 127.0.0.1 -p 1883 -V mqttv5 -q 1 -u hc_esp_irrigation -P invalid-fixture -t "$base/diag" -m fixture
denied esp_cannot_command mosquitto_pub -h 127.0.0.1 -p 1883 -V mqttv5 -q 1 -u hc_esp_irrigation -P "$esp" -t "$cmd/pump" -m fixture
denied esp_cannot_other_device mosquitto_pub -h 127.0.0.1 -p 1883 -V mqttv5 -q 1 -u hc_esp_irrigation -P "$esp" -t homecontrol/tele/irrigation/other/diag -m fixture
denied esp_cannot_zigbee mosquitto_pub -h 127.0.0.1 -p 1883 -V mqttv5 -q 1 -u hc_esp_irrigation -P "$esp" -t zigbee/fixture/set -m fixture
denied esp_cannot_hc_listener mosquitto_pub -h 127.0.0.1 -p 1884 -V mqttv5 -q 1 -u hc_esp_irrigation -P "$esp" -t "$base/diag" -m fixture
denied hc_identity_cannot_esp_listener mosquitto_pub -h 127.0.0.1 -p 1883 -V mqttv5 -q 1 -u hc_backend -P "$backend" -t "$base/diag" -m fixture
ok p1_scoped_telemetry mosquitto_pub -h 127.0.0.1 -p 1882 -V mqttv5 -q 1 -t fixture -m fixture-p1 -r
ok backend_p1_receive mosquitto_sub -h 127.0.0.1 -p 1884 -u hc_backend -P "$backend" -t homecontrol/tele/p1/ada-1/fixture -C 1 -W 3
[ "$(cat /tmp/case.out)" = fixture-p1 ]
ok p1_command_is_namespaced mosquitto_pub -h 127.0.0.1 -p 1882 -V mqttv5 -q 1 -t "$cmd/pump" -m fixture -r
ok p1_command_remains_under_p1 mosquitto_sub -h 127.0.0.1 -p 1884 -u hc_backend -P "$backend" -t "homecontrol/tele/p1/ada-1/$cmd/pump" -C 1 -W 3
[ "$(cat /tmp/case.out)" = fixture ]
'''

def main(package, output):
    os.umask(0o077)
    if output.exists():
        raise ValueError('Choose a new evidence directory')
    output.mkdir(parents=True)
    manifest = json.loads((package/'manifest.json').read_text())
    with tempfile.TemporaryDirectory(prefix='hc41-migration-lab-') as temporary:
        fixture = Path(temporary)/'fixture'
        fixture.mkdir(mode=0o700)
        original = fixture/'original'
        shutil.copytree(package/'original', original)
        (original/'passwords').write_text('hc_backend:synthetic-backend-password\nhc_ingest:synthetic-ingest-password\n')
        build_files(fixture, original, (ROOT/'firmware/irrigation/esp/esp.ino').read_text(), 's'*48)
        name = 'hc41-migration-lab-'+uuid.uuid4().hex[:12]
        try:
            result = subprocess.run(['docker', 'run', '--rm', '--pull', 'never', '--name', name,
                '--network', 'none', '--read-only', '--user', str(os.getuid())+':'+str(os.getgid()),
                '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--memory', '128m',
                '--cpus', '1', '--pids-limit', '64', '--tmpfs', '/tmp:rw,nosuid,nodev,size=16m',
                '--mount', 'type=bind,src='+str(fixture)+',dst=/fixture,readonly',
                '--entrypoint', 'sh', manifest['image'], '-c', SCRIPT],
                capture_output=True, text=True, timeout=60)
            (output/'broker.log').write_text(result.stdout+result.stderr)
            cases = [line[5:] for line in result.stdout.splitlines() if line.startswith('PASS ')]
            summary = dict(ok=result.returncode == 0, checks=len(cases), passed=cases,
                           image=manifest['image'], network='none', synthetic_credentials=True,
                           production_changed=False, physical_stop_verified=False)
            (output/'broker.json').write_text(json.dumps(summary, indent=2)+'\n')
            print(json.dumps(summary))
            if result.returncode: raise SystemExit(result.returncode)
        finally:
            subprocess.run(['docker', 'rm', '-f', name], capture_output=True, timeout=20)

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    main(args.package, args.output)

