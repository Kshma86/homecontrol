#!/usr/bin/env python3
"""Prepare a private, live-config-preserving HC-41 ESP migration. Never deploys."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import uuid

ROOT = Path(__file__).resolve().parents[1]
USER = 'hc_esp_irrigation'
VERSION = '2.9.2-S14'
EXTRA = ('hc41-esp.passwords', 'hc41-esp.acl', 'hc41-esp-transition.acl')


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(argv, **kwargs):
    result = subprocess.run(argv, capture_output=True, timeout=60, **kwargs)
    if result.returncode:
        # docker errors / compiler source excerpts can contain private paths or data.
        raise RuntimeError('Command failed: ' + argv[0])
    return result.stdout


def private_write(path, content):
    with Path(path).open('x', encoding='utf-8') as stream:
        stream.write(content)
    Path(path).chmod(0o600)


def render_config(source, phase):
    if phase not in ('stage', 'final'):
        raise ValueError('Invalid phase')
    if re.search(r'^\s*(include_dir|plugin|auth_plugin)\s', source, re.M):
        raise ValueError('Review external authentication/configuration first')
    parts = re.split(r'(?m)(?=^listener\s)', source)
    matches = [i for i, part in enumerate(parts) if re.match(r'listener\s+1883(?:\s|$)', part)]
    if len(matches) != 1:
        raise ValueError('Expected exactly one existing ESP listener on 1883')
    index = matches[0]
    block = parts[index]
    if len(re.findall(r'^allow_anonymous true\s*$', block, re.M)) != 1:
        raise ValueError('Expected original anonymous ESP listener')
    if re.search(r'^(password_file|mount_point)\s', block, re.M):
        raise ValueError('Unexpected existing ESP listener security settings')
    if len(re.findall(r'^acl_file /mosquitto/config/legacy\.acl\s*$', block, re.M)) != 1:
        raise ValueError('Unexpected ESP legacy ACL path')
    block = re.sub(r'^allow_anonymous true\s*$',
                   'allow_anonymous ' + ('true' if phase == 'stage' else 'false'), block, flags=re.M)
    acl = 'hc41-esp-transition.acl' if phase == 'stage' else 'hc41-esp.acl'
    block = re.sub(r'^acl_file /mosquitto/config/legacy\.acl\s*$',
                   'password_file /mosquitto/config/hc41-esp.passwords\n'
                   'acl_file /mosquitto/config/' + acl + '\n', block, flags=re.M)
    parts[index] = block
    return ''.join(parts)


def provision_sketch(source, password):
    if not re.fullmatch(r'[A-Za-z0-9_-]{48}', password):
        raise ValueError('Invalid generated device password')
    if f'FIRMWARE_VERSION = "{VERSION}"' not in source:
        raise ValueError('Unexpected firmware version')
    marker = 'const char* MQTT_PASSWORD = "";'
    if source.count(marker) != 1 or 'const uint16_t MQTT_PORT = 1883;' not in source:
        raise ValueError('Expected unprovisioned authenticated sketch')
    return source.replace(marker, 'const char* MQTT_PASSWORD = "' + password + '";')


def build_files(output, broker_source, sketch_source, password):
    """Pure file preparation; hashing and firmware compilation are separate steps."""
    output = Path(output)
    broker_source = Path(broker_source)
    baseline = {}
    for item in broker_source.iterdir():
        if item.is_symlink() or not item.is_file() or item.name in EXTRA:
            raise ValueError('Unexpected entry in original broker directory')
        baseline[item.name] = digest(item)
    required = {'mosquitto.conf', 'passwords', 'authenticated.acl', 'legacy.acl', 'ada-p1.acl'}
    if not required.issubset(baseline):
        raise ValueError('Expected current HC/P1 broker configuration')
    config = (broker_source/'mosquitto.conf').read_text()
    legacy = (broker_source/'legacy.acl').read_text()
    expected = ('topic write homecontrol/tele/irrigation/esp-irrigation-1/#\n'
                'topic write homecontrol/stat/irrigation/esp-irrigation-1/#\n'
                'topic read homecontrol/cmd/irrigation/esp-irrigation-1/#\n')
    if legacy.strip() != expected.strip():
        raise ValueError('Legacy permissions changed; review device topic inventory')
    for phase in ('stage', 'final'):
        folder = output/phase
        folder.mkdir(mode=0o700)
        for item in broker_source.iterdir():
            shutil.copyfile(item, folder/item.name)
            (folder/item.name).chmod(0o600)
        (folder/'mosquitto.conf').write_text(render_config(config, phase))
        private_write(folder/'hc41-esp.acl', 'user ' + USER + '\n' + expected)
        private_write(folder/'hc41-esp-transition.acl', expected + '\nuser ' + USER + '\n' + expected)
    private_write(output/'esp.password', password+'\n')
    private_write(output/'esp-password-to-hash', USER+':'+password+'\n')
    sketch = output/'esp'
    sketch.mkdir(mode=0o700)
    private_write(sketch/'esp.ino', provision_sketch(sketch_source, password))
    return baseline


def prepare(output, container='homecontrol-mqtt'):
    os.umask(0o077)
    output = Path(output).absolute()
    # Credentials and the provisioned sketch must never enter public source exports.
    if output.parent.resolve() != (ROOT/'backups/mqtt-access').resolve() or output.exists() or output.is_symlink():
        raise ValueError('Choose a NEW direct child of backups/mqtt-access')
    record = json.loads(run(['docker', 'inspect', '--format',
        '{"id":{{json .Id}},"image":{{json .Image}},"mounts":{{json .Mounts}},"ports":{{json .HostConfig.PortBindings}}}',
        container], text=True))
    mounts = [item for item in record['mounts'] if item['Destination'] == '/mosquitto/config']
    if len(mounts) != 1 or mounts[0]['Type'] != 'bind':
        raise ValueError('Expected an existing bind-mounted broker configuration')
    output.mkdir(mode=0o700)
    baseline_dir = output/'original'
    baseline_dir.mkdir(mode=0o700)
    run(['docker', 'cp', container+':/mosquitto/config/.', str(baseline_dir)])
    baseline = build_files(output, baseline_dir,
                           (ROOT/'firmware/irrigation/esp/esp.ino').read_text(), secrets.token_urlsafe(36))
    helper = 'hc41-password-hash-'+uuid.uuid4().hex[:12]
    try:
        run(['docker', 'run', '--rm', '--pull', 'never', '--name', helper,
             '--network', 'none', '--read-only', '--user', str(os.getuid())+':'+str(os.getgid()),
             '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
             '--tmpfs', '/tmp:rw,nosuid,nodev,size=4m',
             '--mount', 'type=bind,src='+str(output)+',dst=/private',
             '--entrypoint', 'mosquitto_passwd', record['image'], '-U', '/private/esp-password-to-hash'])
    finally:
        subprocess.run(['docker', 'rm', '-f', helper], capture_output=True, timeout=20)
    hashed = (output/'esp-password-to-hash').read_text()
    if not hashed.startswith(USER+':$7$') or len(hashed.splitlines()) != 1:
        raise ValueError('Expected a hashed device password database')
    for phase in ('stage', 'final'):
        private_write(output/phase/'hc41-esp.passwords', hashed)
    (output/'esp-password-to-hash').unlink()
    manifest = dict(finding='HC-41', prepared_at=datetime.now(timezone.utc).isoformat(),
                    state='prepared_not_deployed', firmware=VERSION, device='esp-irrigation-1',
                    container=container, container_id=record['id'], image=record['image'],
                    broker_source=mounts[0]['Source'], ports=record['ports'], original=baseline,
                    firmware_source_sha256=digest(ROOT/'firmware/irrigation/esp/esp.ino'),
                    unchanged_listener_ports=[1884, 1882], authenticated_esp_port=1883,
                    production_changed=False, firmware_uploaded=False)
    manifest['files'] = {item.relative_to(output).as_posix(): digest(item)
                         for item in sorted(output.rglob('*')) if item.is_file()}
    private_write(output/'manifest.json', json.dumps(manifest, indent=2)+'\n')
    print(json.dumps(dict(package=str(output), state=manifest['state'], firmware=VERSION,
                          password_printed=False, production_changed=False)))
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--container', default='homecontrol-mqtt')
    args = parser.parse_args()
    prepare(args.output, args.container)
