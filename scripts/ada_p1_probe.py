#!/usr/bin/env python3
"""Read one ADA P1 /json sample; never publish or write to HomeControl."""
import argparse
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, localcontext
import ipaddress
import json
import os
from pathlib import Path
import re
import sys
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener

MAX_BYTES = 128 * 1024
# Units: GreenHESS adap1meter/custom_components/greenhess/product_config.py.
# Provisional until compared with the delivered firmware and physical meter.
FIELDS = {
    'active_import_energy_total': ('import_energy_kwh', 'kWh', Decimal(1)),
    'active_export_energy_total': ('export_energy_kwh', 'kWh', Decimal(1)),
    'instantaneous_power_import': ('import_power_w', 'W', Decimal(1000)),
    'instantaneous_power_export': ('export_power_w', 'W', Decimal(1000)),
    **{f'{source}_phase_l{phase}': (f'{target}_l{phase}_{unit.lower()}', unit, Decimal(1))
       for phase in (1, 2, 3)
       for source, target, unit in (('voltage', 'voltage', 'V'), ('current', 'current', 'A'))},
    'frequency': ('frequency_hz', 'Hz', Decimal(1)),
}
REQUIRED = tuple(FIELDS)[:4]
NUMBER = re.compile(r'[0-9]{1,20}(?:\.[0-9]{1,12})?\Z')


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON key.')
        result[key] = value
    return result


def decode_sample(raw):
    if len(raw) > MAX_BYTES:
        raise ValueError('Sample exceeds 128 KiB.')
    try:
        value = json.loads(raw, parse_float=Decimal, object_pairs_hook=unique_object,
                           parse_constant=lambda _: None)
    except (ValueError, UnicodeError, RecursionError):
        raise ValueError('Invalid JSON sample.') from None
    if not isinstance(value, dict):
        raise ValueError('Expected a JSON object.')
    return value


def number(value):
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        raise ValueError('Invalid measurement.')
    text = str(value).strip()
    if not NUMBER.fullmatch(text):
        raise ValueError('Expected a nonnegative decimal measurement.')
    try:
        return Decimal(text)
    except InvalidOperation:
        raise ValueError('Invalid measurement.') from None


def inspect_sample(payload):
    metrics, missing, invalid = {}, [], []
    for source, (target, unit, scale) in FIELDS.items():
        if source not in payload or payload[source] is None or payload[source] == '':
            if source in REQUIRED:
                missing.append(source)
            continue
        try:
            with localcontext() as context:
                context.prec = 40  # All 20 integer + 12 fractional digits, plus kW scaling.
                value = number(payload[source]) * scale
        except ValueError:
            invalid.append(source)
            continue
        metrics[target] = {'value': format(value, 'f'), 'unit': unit}
    if 'import_power_w' in metrics and 'export_power_w' in metrics:
        with localcontext() as context:
            context.prec = 40
            net = Decimal(metrics['import_power_w']['value']) - Decimal(metrics['export_power_w']['value'])
        metrics['net_grid_power_w'] = {'value': format(net, 'f'), 'unit': 'W'}
    return {
        'sample_valid': not missing and not invalid,
        'mapping': 'greenhess-ada-p1-provisional-v1',
        'freshness': 'unverified',
        'meter_identity': 'unverified',
        'source_timestamp_present': bool(payload.get('timestamp')),
        'meter_serial_present': bool(payload.get('meter_serial_number')),
        'metrics': metrics,
        'missing_required_fields': missing,
        'invalid_fields': invalid,
    }


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch_sample(host):
    try:
        address = ipaddress.IPv4Address(host)
    except ipaddress.AddressValueError:
        raise ValueError('Use the confirmed private IPv4 address of the ADA meter.') from None
    networks = ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')
    if not any(address in ipaddress.IPv4Network(net) for net in networks):
        raise ValueError('Use a private LAN IPv4 address.')
    # Do not pass device data through environment-configured proxies or redirects.
    opener = build_opener(ProxyHandler({}), NoRedirect())
    try:
        with opener.open(f'http://{address}:8989/json', timeout=5) as response:
            if response.status != 200:
                raise ValueError('ADA HTTP request failed.')
            return response.read(MAX_BYTES + 1)
    except (URLError, OSError):
        raise ValueError('ADA /json unavailable; check address, Wi-Fi and port 8989.') from None


def save_raw(path, raw):
    # Raw ADA JSON can contain account details/password hashes. Never overwrite.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(raw)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--file', type=Path, help='Inspect a saved JSON sample offline.')
    source.add_argument('--host', help='Read confirmed ADA LAN IPv4, port 8989, GET /json.')
    parser.add_argument('--save-raw', type=Path, help='Save sensitive raw JSON as a NEW private 0600 file.')
    args = parser.parse_args(argv)
    try:
        if args.file:
            with args.file.open('rb') as stream:
                raw = stream.read(MAX_BYTES + 1)
        else:
            raw = fetch_sample(args.host)
        report = inspect_sample(decode_sample(raw))
        if args.save_raw:
            save_raw(args.save_raw, raw)
    except (ValueError, OSError) as exc:
        # Do not print exception contents from OS/HTTP or the raw input.
        message = str(exc) if isinstance(exc, ValueError) else 'Cannot read/write sample file (existing files are not overwritten).'
        print(message, file=sys.stderr)
        return 2
    report['inspected_at_utc'] = datetime.now(timezone.utc).isoformat()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report['sample_valid'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
