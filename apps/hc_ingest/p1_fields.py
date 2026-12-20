"""P1 recording contract v1: the 72 fields displayed by Utility on 2026-11-16.

Versioned snapshot; change contract version and migration when evolving this list.
"""
from decimal import Decimal, InvalidOperation

MAX_BYTES = 128 * 1024
ADA_PREFIX = 'homecontrol/tele/p1/ada-1/'


def field(key, label, unit, obis, group, numeric=True, value_type=None):
    result = dict(key=key, label=label, unit=unit, obis=obis, group=group, numeric=numeric)
    if value_type:
        result['value_type'] = value_type
    return result


# JSON keys/units from GreenHESS's ADA integration; OBIS from E.ON 2024-07-02.
FIELDS = [
    *[field(f'voltage_phase_l{p}', f'L{p} feszültség', 'V', f'{n}.7.0', 'Fázisadatok')
      for p, n in ((1, 32), (2, 52), (3, 72))],
    *[field(f'current_phase_l{p}', f'L{p} áram', 'A', f'{n}.7.0', 'Fázisadatok')
      for p, n in ((1, 31), (2, 51), (3, 71))],
    field('frequency', 'Frekvencia', 'Hz', '14.7.0', 'Fázisadatok'),
    field('active_import_energy_total', 'Vételezett energia', 'kWh', '1.8.0', 'Energia'),
    field('active_export_energy_total', 'Visszatáplált energia', 'kWh', '2.8.0', 'Energia'),
    field('total_active_energy', 'Kombinált hatásos energia', 'kWh', '15.8.0', 'Energia'),
    *[field(f'active_{direction}_energy_tariff_{t}', f'{label} · T{t}', 'kWh', f'{n}.8.{t}', 'Tarifák')
      for direction, label, n in (('import', 'Vételezés', 1), ('export', 'Visszatáplálás', 2)) for t in range(1, 5)],
    field('instantaneous_power_import', 'Vételezési teljesítmény', 'kW', '1.7.0', 'Teljesítmény'),
    field('instantaneous_power_export', 'Visszatáplálási teljesítmény', 'kW', '2.7.0', 'Teljesítmény'),
    field('power_factor', 'Összesített teljesítménytényező', '', '13.7.0', 'Teljesítménytényezők'),
    *[field(f'power_factor_l{p}', f'L{p} teljesítménytényező', '', f'{n}.7.0', 'Teljesítménytényezők')
      for p, n in ((1, 33), (2, 53), (3, 73))],
    field('reactive_import_energy', 'Meddő vételezett energia', 'kvarh', '3.8.0', 'Meddő adatok'),
    field('reactive_export_energy', 'Meddő visszatáplált energia', 'kvarh', '4.8.0', 'Meddő adatok'),
    *[field(f'reactive_energy_{q}', f'Meddő energia · {q.upper()}', 'kvarh', f'{n}.8.0', 'Meddő adatok')
      for q, n in (('qi', 5), ('qii', 6), ('qiii', 7), ('qiv', 8))],
    *[field(f'instantaneous_reactive_power_{q}', f'Meddő teljesítmény · {q.upper()}', 'kvar', f'{n}.7.0', 'Meddő adatok')
      for q, n in (('qi', 5), ('qii', 6), ('qiii', 7), ('qiv', 8))],
    # These are shown only when actually supplied; not guaranteed for SX631/S34U18.
    *[field(f'instantaneous_power_{direction}_l{p}', f'L{p} {label}', 'kW', f'{n}.7.0', 'További kapott adatok')
      for direction, label, values in (('import', 'vételezési teljesítmény', (21, 41, 61)),
                                       ('export', 'visszatáplálási teljesítmény', (22, 42, 62)))
      for p, n in enumerate(values, 1)],
    *[field(f'current_phase_Bl{p}', f'L{p} számított áram (ADA)', 'A', '', 'További kapott adatok')
      for p in (1, 2, 3)],
    field('timestamp', 'Mérő által küldött idő', '', '0-0:1.0.0.255', 'Azonosítás és állapot', False),
    field('meter_serial_number', 'Mérő gyári száma', '', '0-0:96.1.0.255', 'Azonosítás és állapot', False),
    field('current_tariff', 'Aktív tarifa', '', '0-0:96.14.0.255', 'Azonosítás és állapot', False),
    field('circuit_breaker_status', 'Megszakító állapota', '', '96.50.68 / 96.3.10', 'Azonosítás és állapot', False),
    field('cosem_logical_device_name', 'COSEM logikai készüléknév', '', '0-0:42.0.0.255', 'Azonosítás és állapot', False),
    # The gateway does not include the limiter unit; keep it explicitly unspecified.
    field('limiter_threshold', 'Limiter határérték (egység nem jelzett)', '', '0-0:17.0.0.255', 'Kiolvasott korlátok'),
    *[field(f'current_limit_l{p}', f'L{p} áramkorlátozási határérték', 'A', f'{n}.4.0', 'Kiolvasott korlátok')
      for p, n in ((1, 31), (2, 51), (3, 71))],
    field('quarter_hour.from', 'Negyedóra kezdete', '', '', 'ADA negyedórás adatok', False),
    field('quarter_hour.to', 'Negyedóra vége', '', '', 'ADA negyedórás adatok', False),
    field('quarter_hour.elapsed_seconds', 'Eltelt idő a negyedórából', 's', '', 'ADA negyedórás adatok'),
    field('quarter_hour.valid', 'Negyedórás adatok érvényesek', '', '', 'ADA negyedórás adatok', False, 'boolean'),
    field('quarter_hour.invalid_reason', 'Érvénytelenség oka', '', '', 'ADA negyedórás adatok', False),
    *[field(f'quarter_hour.{direction}.{key}', f'{label} · {description}', unit, '', 'ADA negyedórás adatok')
      for direction, label in (('import', 'Vételezés'), ('export', 'Visszatáplálás'))
      for key, description, unit in (('energy_kwh', 'negyedórás energia', 'kWh'),
                                     ('average_power_kw', 'átlagteljesítmény', 'kW'),
                                     ('projected_power_kw', 'előrevetített teljesítmény (ADA)', 'kW'))],
    *[field(f'quarter_hour.{direction}.valid', f'{label} · negyedórás adat érvényes', '', '',
            'ADA negyedórás adatok', False, 'boolean')
      for direction, label in (('import', 'Vételezés'), ('export', 'Visszatáplálás'))],
    field('client_id', 'Adapter azonosítója', '', '', 'Adapteradatok', False),
    field('os_version', 'ADA firmware-verzió', '', '', 'Adapteradatok', False),
    field('local_ip', 'Adapter helyi IP-címe', '', '', 'Adapteradatok', False),
    field('license_valid', 'ADA licenc érvényes', '', '', 'Adapteradatok', False, 'boolean'),
    field('rules_global_enabled', 'ADA szabálymotor engedélyezve', '', '', 'Adapteradatok', False, 'boolean'),
    field('time_hm', 'Adapter által küldött óra/perc', '', '', 'Adapteradatok', False),
    field('current_stock_price', 'Tőzsdei ár (ADA, egység nem jelzett)', '', '', 'Adapteradatok', False),
]

METADATA_KEYS = {'timestamp', 'meter_serial_number', 'current_tariff', 'circuit_breaker_status',
                 'cosem_logical_device_name'}
MEASUREMENT_KEYS = {spec['key'] for spec in FIELDS
                    if spec['group'] != 'Adapteradatok' and '.' not in spec['key'] and spec['key'] not in METADATA_KEYS}


def payload_value(payload, key):
    value = payload
    for part in key.split('.'):
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return value


def rows_from_payload(payload, fields=FIELDS):
    if not isinstance(payload, dict):
        raise ValueError('Expected ADA JSON object')
    rows = []
    for spec in fields:
        value = payload_value(payload, spec['key'])
        row = {k: v for k, v in spec.items() if k != 'numeric'}
        row.update(value=None, status='missing')
        if value is not None and value != '':
            if spec.get('value_type') == 'boolean':
                if type(value) is bool:
                    row.update(value='true' if value else 'false', status='received')
                else:
                    row['status'] = 'invalid'
            elif type(value) not in (str, int, float, Decimal) or len(str(value)) > 160:
                row['status'] = 'invalid'
            else:
                text = str(value).strip()
                try:
                    if spec['numeric']:
                        parsed = Decimal(text)
                        if not parsed.is_finite() or len(text) > 48:
                            raise ValueError('Invalid number')
                    row.update(value=text, status='received')
                except (InvalidOperation, ValueError):
                    row['status'] = 'invalid'
        rows.append(row)
    # A credential-only object or error JSON is not a measurement snapshot.
    if not any(row['status'] != 'missing' for row in rows if row['key'] in MEASUREMENT_KEYS):
        raise ValueError('No ADA measurement fields')
    return rows

