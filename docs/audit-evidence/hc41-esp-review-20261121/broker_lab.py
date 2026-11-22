"""Verify generated ESP ACLs in one disposable, offline Mosquitto container."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import uuid

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
IMAGE = 'sha256:888af343ab81912c1f4a88cda46c687a2ce607ed3732754c36d8b8879d17a8b4'

SCRIPT = r'''
set -eu
cp -R /fixture /tmp/lab
mosquitto_passwd -U /tmp/lab/credentials/passwords
sed -e 's/persistence true/persistence false/' -e 's@/mosquitto/config@/tmp/lab@g' /tmp/lab/mosquitto.conf > /tmp/broker.conf
echo 'log_type all' >> /tmp/broker.conf
mosquitto -c /tmp/broker.conf > /tmp/broker.log 2>&1 &
broker=$!
trap 'kill "$broker" 2>/dev/null || true' EXIT
esp=$(cat /tmp/lab/credentials/esp_irrigation.password)
backend=$(cat /tmp/lab/credentials/backend.password)
ingest=$(cat /tmp/lab/credentials/ingest.password)
base=homecontrol/tele/irrigation/esp-irrigation-1
stat=homecontrol/stat/irrigation/esp-irrigation-1
cmd=homecontrol/cmd/irrigation/esp-irrigation-1
ok() {
  name=$1; shift
  if "$@" > /tmp/case.out 2>&1; then echo "PASS $name";
  else echo "FAIL $name"; cat /tmp/case.out; cat /tmp/broker.log; exit 1; fi
}
denied() {
  name=$1; shift
  before=$(wc -l < /tmp/broker.log)
  status=0
  "$@" > /tmp/case.out 2>&1 || status=$?
  tail -n +$((before+1)) /tmp/broker.log > /tmp/new-broker.log
  # MQTT 5 PUBACK failures can be printed as warnings with CLI exit 0.
  # Require the explicit protocol error, plus a denied broker publication
  # when the CLI did not itself fail. Never accept timeout/connection failure.
  if grep -qiE 'not authori[sz]ed|bad user name|bad username|connection refused.*authori|access denied' /tmp/case.out &&
     { [ "$status" -ne 0 ] || grep -q 'Denied PUBLISH' /tmp/new-broker.log; }; then
    echo "PASS $name"
  else
    echo "FAIL $name missing explicit denial"; cat /tmp/case.out; cat /tmp/new-broker.log; exit 1
  fi
}
attempt=0
until mosquitto_pub -h 127.0.0.1 -p 1884 -V mqttv5 -q 1 -u hc_esp_irrigation -P "$esp" -t "$base/diag" -m fixture-ready >/tmp/ready.out 2>&1; do
  attempt=$((attempt+1)); [ "$attempt" -lt 30 ] || { cat /tmp/broker.log; exit 1; }
  sleep 0.1
done
ok esp_telemetry_publish mosquitto_pub -h 127.0.0.1 -p 1884 -V mqttv5 -q 1 -u hc_esp_irrigation -P "$esp" -t "$base/rain" -m fixture-rain -r
ok ingest_rain_receive mosquitto_sub -h 127.0.0.1 -p 1884 -u hc_ingest -P "$ingest" -t "$base/rain" -C 1 -W 2
[ "$(cat /tmp/case.out)" = fixture-rain ]
ok backend_telemetry_receive mosquitto_sub -h 127.0.0.1 -p 1884 -u hc_backend -P "$backend" -t "$base/rain" -C 1 -W 2
[ "$(cat /tmp/case.out)" = fixture-rain ]
ok esp_availability_publish mosquitto_pub -h 127.0.0.1 -p 1884 -V mqttv5 -q 1 -u hc_esp_irrigation -P "$esp" -t "$stat/availability" -m online -r
ok backend_retained_availability_receive mosquitto_sub -h 127.0.0.1 -p 1884 -u hc_backend -P "$backend" -t "$stat/availability" -C 1 -W 2 -F '%r:%p'
[ "$(cat /tmp/case.out)" = '1:online' ]
mosquitto_sub -h 127.0.0.1 -p 1884 -i fixture-esp-command-sub -u hc_esp_irrigation -P "$esp" -t "$cmd/valve" -C 1 -W 8 > /tmp/command.out 2>&1 &
subscriber=$!
attempt=0
until grep -q 'Sending SUBACK to fixture-esp-command-sub' /tmp/broker.log; do
  attempt=$((attempt+1)); [ "$attempt" -lt 50 ] || { cat /tmp/command.out; cat /tmp/broker.log; exit 1; }; sleep 0.1
done
ok backend_command_publish mosquitto_pub -h 127.0.0.1 -p 1884 -V mqttv5 -q 1 -u hc_backend -P "$backend" -t "$cmd/valve" -m fixture-stop
wait "$subscriber"
grep -q fixture-stop /tmp/command.out
echo 'PASS esp_own_command_receive'
ok esp_reconnect_session_one mosquitto_pub -h 127.0.0.1 -p 1884 -i fixture-esp-reconnect -V mqttv5 -q 1 -u hc_esp_irrigation -P "$esp" -t "$base/diag" -m fixture-one
ok esp_reconnect_session_two mosquitto_pub -h 127.0.0.1 -p 1884 -i fixture-esp-reconnect -V mqttv5 -q 1 -u hc_esp_irrigation -P "$esp" -t "$base/diag" -m fixture-two
denied anonymous_authenticated_listener mosquitto_pub -h 127.0.0.1 -p 1884 -V mqttv5 -q 1 -t "$base/diag" -m fixture
denied wrong_password mosquitto_pub -h 127.0.0.1 -p 1884 -V mqttv5 -q 1 -u hc_esp_irrigation -P wrong-fixture-password -t "$base/diag" -m fixture
denied esp_command_publish mosquitto_pub -h 127.0.0.1 -p 1884 -V mqttv5 -q 1 -u hc_esp_irrigation -P "$esp" -t "$cmd/valve" -m fixture
denied esp_other_device_publish mosquitto_pub -h 127.0.0.1 -p 1884 -V mqttv5 -q 1 -u hc_esp_irrigation -P "$esp" -t homecontrol/tele/irrigation/other-device/diag -m fixture
denied esp_zigbee_publish mosquitto_pub -h 127.0.0.1 -p 1884 -V mqttv5 -q 1 -u hc_esp_irrigation -P "$esp" -t zigbee/fixture/set -m fixture
ok legacy_telemetry_compatibility mosquitto_pub -h 127.0.0.1 -p 1883 -V mqttv5 -q 1 -t "$base/nano_status" -m fixture
denied legacy_command_publish mosquitto_pub -h 127.0.0.1 -p 1883 -V mqttv5 -q 1 -t "$cmd/valve" -m fixture
'''


def main():
    spec = importlib.util.spec_from_file_location('prepare', ROOT/'scripts/prepare_mqtt_access.py')
    prepare = importlib.util.module_from_spec(spec); spec.loader.exec_module(prepare)
    with tempfile.TemporaryDirectory(prefix='hc41-esp-acl-') as folder:
        fixture = Path(folder)/'candidate'
        prepare.prepare(fixture, prepare_esp_identity=True)
        name = 'hc41-esp-acl-'+uuid.uuid4().hex[:12]
        command = ['docker', 'run', '--rm', '--pull', 'never', '--name', name,
                   '--label', 'hc.audit=hc41-esp-20261121', '--network', 'none',
                   '--read-only', '--user', '1000:1000', '--cap-drop', 'ALL',
                   '--security-opt', 'no-new-privileges', '--memory', '128m',
                   '--cpus', '1', '--pids-limit', '64', '--tmpfs', '/tmp:rw,nosuid,nodev,size=16m',
                   '--mount', f'type=bind,src={fixture},dst=/fixture,readonly',
                   '--entrypoint', 'sh', IMAGE, '-c', SCRIPT]
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=45)
            (OUT/'broker-lab.log').write_text(result.stdout+result.stderr)
            cases = [line[5:] for line in result.stdout.splitlines() if line.startswith('PASS ')]
            summary = dict(ok=result.returncode == 0, checks=len(cases), passed=cases,
                           returncode=result.returncode, image=IMAGE,
                           network='none', production_changed=False, credentials='synthetic_only')
            (OUT/'broker-lab.json').write_text(json.dumps(summary, indent=2)+'\n')
            print(json.dumps(summary))
            if result.returncode: raise SystemExit(result.returncode)
        finally:
            subprocess.run(['docker', 'rm', '-f', name], capture_output=True)


if __name__ == '__main__': main()
