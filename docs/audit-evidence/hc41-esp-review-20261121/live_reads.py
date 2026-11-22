"""Read-only HC-41 evidence. Never reads passwords or publishes MQTT messages."""
import json
from pathlib import Path
import socket
import subprocess

OUT = Path(__file__).resolve().parent


def docker(*args):
    return subprocess.check_output(['docker', *args], text=True, timeout=20)


def main():
    template = ('{"name":{{json .Name}},"image":{{json .Image}},'
                '"ports":{{json .HostConfig.PortBindings}}}')
    containers = [json.loads(docker('inspect', '--format', template, name))
                  for name in ('homecontrol-mqtt', 'homecontrol-backend', 'homecontrol-ingest')]
    files = {}
    for name in ('mosquitto.conf', 'authenticated.acl', 'legacy.acl', 'ada-p1.acl'):
        content = docker('exec', 'homecontrol-mqtt', 'cat', '/mosquitto/config/'+name)
        (OUT/('live-'+name)).write_text(content)
        files[name] = content
    client_environment = {}
    code = ('import json,os; print(json.dumps({key:os.environ.get(key) for key in '
            '("MQTT_HOST","MQTT_PORT","MQTT_USERNAME","MQTT_AUTH_REQUIRED")}))')
    for name in ('homecontrol-backend', 'homecontrol-ingest'):
        client_environment[name] = json.loads(docker('exec', name, 'python', '-B', '-c', code))
    code = '''import json,urllib.request
payload=json.load(urllib.request.urlopen('http://127.0.0.1:5000/api/context/irrigation',timeout=8))
live=payload.get('live') or {}
topic=(live.get('topics') or {}).get('esp_diag') or {}
diag=topic.get('json') or {}
keys=('firmware_version','boot_id','nano_firmware_version','uptime_sec')
evidence={key:diag.get(key) for key in keys}
meta=('topic','ts','timestamp','received_at','age_seconds','age_sec','retain','retained','connection_generation','mqtt_generation')
evidence['message']={key:topic[key] for key in meta if key in topic}
evidence['api_ok']=payload.get('ok')
evidence['mqtt_connected']=live.get('mqtt_connected')
evidence['current_topics']={}
for name in ('solar','rain','esp_nano_status'):
    item=(live.get('topics') or {}).get(name) or {}
    data=item.get('json') or {}
    evidence['current_topics'][name]={key:item[key] for key in meta if key in item}
    evidence['current_topics'][name]['gateway_boot_id']=data.get('gateway_boot_id')
print(json.dumps(evidence))
'''
    identity = json.loads(docker('exec', 'homecontrol-backend', 'python', '-B', '-c', code))
    legacy_connections = []
    for row in docker('exec', 'homecontrol-mqtt', 'cat', '/proc/net/tcp').splitlines()[1:]:
        fields = row.split()
        local, remote, state = fields[1:4]
        if int(local.split(':')[1], 16) == 1883 and state == '01':
            address, port = remote.split(':')
            legacy_connections.append(dict(peer=socket.inet_ntoa(bytes.fromhex(address)[::-1]),
                                           port=int(port, 16)))
    result = dict(containers=containers, client_environment=client_environment,
                  esp_reported_identity=identity,
                  established_ipv4_legacy_connections=legacy_connections,
                  authenticated_users=[line.split(' ', 1)[1] for line in files['authenticated.acl'].splitlines()
                                       if line.startswith('user ')],
                  production_changed=False, mqtt_published=False, password_files_read=False)
    (OUT/'live-state.json').write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__': main()
