"""Mounted maintenance configuration selectors, without filesystem writes."""
from pathlib import Path, PurePosixPath

BASE=Path('/srv/docker/homecontrol')
DESTINATIONS={'/etc/homecontrol/installation.json','/etc/homecontrol/radiator.json',
              '/run/secrets/shelly-mqtt.json'}




def relative(source):
    raw=PurePosixPath(source)
    if '..' in raw.parts or not raw.is_absolute(): raise ValueError('Unsafe source path')
    try: result=raw.relative_to(BASE).as_posix()
    except ValueError: raise ValueError('Source outside project') from None
    if not result.startswith('maintenance/') or '\\' in result or '\x00' in result:
        raise ValueError('Only explicit maintenance files belong in this supplement')
    return result


def plan(inventory):
    if inventory.get('schema')!='hc.host.state.inventory.v1': raise ValueError('Unknown runtime inventory')
    selected={}
    for service in inventory['services']:
        for mount in service['mounts']:
            if mount['Type']!='bind' or mount['Destination'] not in DESTINATIONS: continue
            name=relative(mount['Source'])
            if mount['RW']: raise ValueError('Mutable mounted configuration requires a quiesced backup')
            row=selected.setdefault(name,dict(relative=name,consumers=[]))
            row['consumers'].append(dict(service=service['name'],destination=mount['Destination']))
    return sorted(selected.values(),key=lambda row:row['relative'])
