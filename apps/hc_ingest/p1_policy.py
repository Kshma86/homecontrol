"""ADA P1 test thresholds v1; applied only with an explicitly enabled switch."""
from decimal import Decimal, DecimalException, localcontext

POLICY_VERSION = 1
# Unlisted fields preserve every observed change. Context is attached to stored
# patches without generating writes merely because the clock advanced.
CONTEXT_FIELDS = {'timestamp', 'time_hm', 'quarter_hour.elapsed_seconds'}
RULES = [
    dict(label='Mért fázisáram · minden változás', fields=[f'current_phase_l{p}' for p in (1,2,3)], threshold='0', unit='A', seconds=20),
    dict(label='Feszültség', fields=[f'voltage_phase_l{p}' for p in (1,2,3)], threshold='0.5', unit='V', seconds=60),
    dict(label='Frekvencia', fields=['frequency'], threshold='0.02', unit='Hz', seconds=60),
    dict(label='Pillanatnyi teljesítmény', fields=['instantaneous_power_import','instantaneous_power_export'] +
         [f'instantaneous_power_{d}_l{p}' for d in ('import','export') for p in (1,2,3)], threshold='0.05', unit='kW', seconds=30),
    dict(label='ADA számított áram', fields=[f'current_phase_Bl{p}' for p in (1,2,3)], threshold='0.1', unit='A', seconds=30),
    dict(label='Teljesítménytényező', fields=['power_factor']+[f'power_factor_l{p}' for p in (1,2,3)], threshold='0.02', unit='', seconds=60),
    dict(label='Energiaregiszterek', fields=['active_import_energy_total','active_export_energy_total','total_active_energy']+
         [f'active_{d}_energy_tariff_{t}' for d in ('import','export') for t in range(1,5)], threshold='0.01', unit='kWh', seconds=300),
    dict(label='Meddő teljesítmény', fields=[f'instantaneous_reactive_power_{q}' for q in ('qi','qii','qiii','qiv')], threshold='0.05', unit='kvar', seconds=60),
    dict(label='Negyedórás energia', fields=[f'quarter_hour.{d}.energy_kwh' for d in ('import','export')], threshold='0.01', unit='kWh', seconds=None),
]
BY_FIELD = {key: rule for rule in RULES for key in rule['fields']}
STATE_FIELDS = {'meter_serial_number','cosem_logical_device_name','current_tariff','circuit_breaker_status',
                'limiter_threshold','current_limit_l1','current_limit_l2','current_limit_l3',
                'quarter_hour.valid','quarter_hour.invalid_reason','quarter_hour.import.valid','quarter_hour.export.valid',
                'license_valid','rules_global_enabled','os_version'}


def numeric(raw):
    try:
        value = Decimal(raw) if isinstance(raw, str) else None
        return value if value is not None and value.is_finite() else None
    except DecimalException:
        return None


def same(left, right):
    a, b = numeric(left), numeric(right)
    return a == b if a is not None and b is not None else left == right


def select_fields(values, invalid, saved, at):
    selected = set()
    for key, value in values.items():
        if key in CONTEXT_FIELDS:
            continue
        if key not in saved:
            selected.add(key)
            continue
        before, was_invalid, stored_at = saved[key]
        if (key in invalid) != was_invalid or (value is None) != (before is None):
            selected.add(key)
            continue
        rule = BY_FIELD.get(key)
        if not rule:
            if not same(value, before):
                selected.add(key)
            continue
        # Unknown phase currents are not heartbeat measurements. A real zero is.
        if key in ('current_phase_l1','current_phase_l2','current_phase_l3') and value is None and before is None:
            continue
        if rule['seconds'] is not None and at - stored_at >= rule['seconds']:
            selected.add(key)
            continue
        if same(value, before):
            continue
        a, b = numeric(value), numeric(before)
        if a is None or b is None:
            if not same(value, before):
                selected.add(key)
            continue
        try:
            with localcontext() as context:
                context.prec = 100
                # Counter resets must never be hidden by the ordinary threshold.
                reset = rule['unit']=='kWh' and a < b
                if reset or abs(a-b) >= Decimal(rule['threshold']):
                    selected.add(key)
        except DecimalException:
            # An unrepresentable subtraction must preserve the observation.
            selected.add(key)
    return selected
