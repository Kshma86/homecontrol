"""Offline observation decoder. No network, publishers, DB or cutover operation.

Profiles are explicit upstream field offsets, never inferred from plausible values.
Even CRC-valid device packets remain unverified physical evidence in this lab.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo

MAX_FRAME = 4096

class ShadowError(ValueError):
    pass

def require(ok, code):
    if not ok:
        raise ShadowError(code)

def crc16(data):
    value = 0xffff
    for byte in data:
        value ^= byte
        for _ in range(8):
            value = (value >> 1) ^ (0xa001 if value & 1 else 0)
    return value

@dataclass(frozen=True)
class Binding:
    profile: str
    inverter_serial: str
    logger_serial: str
    timezone: str = 'Europe/Budapest'
    unit_id: int = 1
    max_ac_power_w: int = 6500

    def __post_init__(self):
        require(self.profile in ('T06NNNNXMOD','T06NNNNXTL3'),'unsupported_profile')
        for value in (self.inverter_serial,self.logger_serial):
            require(isinstance(value,str) and re.fullmatch(r'[A-Za-z0-9]{10}',value) is not None,'invalid_binding_identity')
        require(type(self.unit_id) is int and 1<=self.unit_id<=247,'invalid_unit_id')
        require(type(self.max_ac_power_w) is int and 0<self.max_ac_power_w<=100000,'invalid_power_limit')
        try:ZoneInfo(self.timezone)
        except (ValueError,TypeError,KeyError):raise ShadowError('invalid_timezone') from None


def layouts():
    return json.loads(Path(__file__).with_name('layouts.json').read_text())


def device_time(raw,zone):
    """Keep raw local time; ambiguous/missing wall times never get UTC guesses."""
    try:
        require(raw[0]<=99,'invalid_device_time')
        wall=datetime(2000+raw[0],*raw[1:])
    except (ValueError,TypeError,IndexError):
        return None,None,'invalid_device_time'
    candidates=set()
    for fold in (0,1):
        value=wall.replace(tzinfo=ZoneInfo(zone),fold=fold).astimezone(timezone.utc)
        if value.astimezone(ZoneInfo(zone)).replace(tzinfo=None)==wall:
            candidates.add(value)
    if len(candidates)!=1:
        return wall.isoformat(),None,'ambiguous_device_time' if candidates else 'nonexistent_device_time'
    return wall.isoformat(),candidates.pop(),None


def validate_wire_frame(frame):
    require(isinstance(frame,bytes) and 10<=len(frame)<=MAX_FRAME,'unsupported_frame_size')
    require(frame[2:4]==b'\x00\x06','unsupported_protocol')
    require(int.from_bytes(frame[4:6],'big')+8==len(frame),'frame_length_mismatch')
    require(crc16(frame[:-2])==int.from_bytes(frame[-2:],'big'),'frame_crc_mismatch')


def decode_frame(frame,*,binding,received_at):
    require(isinstance(binding,Binding),'explicit_binding_required')
    require(isinstance(received_at,datetime) and received_at.tzinfo is not None,'invalid_receipt_time')
    received_at=received_at.astimezone(timezone.utc)
    validate_wire_frame(frame)
    require(len(frame)>375,'unsupported_frame_size')
    require(frame[6]==binding.unit_id,'unexpected_unit_id')
    require(frame[7] in (0x04,0x50),'unsupported_record_type')
    # XOR applies only to payload; CRC is checked on the original wire bytes.
    mask=b'Growatt'
    plain=frame[:8]+bytes(v^mask[i%len(mask)] for i,v in enumerate(frame[8:-2]))
    profile=layouts()['layouts'][binding.profile]
    def field(name):
        spec=profile[name];offset=spec['value']//2;length=6 if name=='date' else spec['length']
        require(offset+length<=len(plain),'field_out_of_bounds')
        raw=plain[offset:offset+length]
        if name=='date':return raw
        if spec['type']=='text':
            try:return raw.decode('ascii')
            except UnicodeError:raise ShadowError('invalid_identity_encoding') from None
        value=int.from_bytes(raw,'big',signed=spec['type']=='numx')
        require(raw!=b'\xff'*length and value>=0,'invalid_counter_or_power')
        return Decimal(value)/Decimal(spec.get('divide',1))
    require(field('datalogserial')==binding.logger_serial,'logger_identity_mismatch')
    require(field('pvserial')==binding.inverter_serial,'inverter_identity_mismatch')
    power,today,total=(field(k) for k in ('pvpowerout','pvenergytoday','pvenergytotal'))
    require(power<=binding.max_ac_power_w,'power_outside_configured_bound')
    require(today<=total,'energy_counters_inconsistent')
    wall,candidate,time_error=device_time(field('date'),binding.timezone)
    blockers=['physical_origin_unverified','device_clock_and_timezone_unverified','profile_not_verified_on_this_logger']
    if time_error:blockers.append(time_error)
    if frame[7]==0x50:blockers.append('buffered_record')
    if candidate is not None:
        age=(received_at-candidate).total_seconds()
        if age<0:blockers.append('device_time_ahead_of_receipt')
        if age>900:blockers.append('old_device_record')
    if field('pvstatus') not in (0,1):blockers.append('inverter_status_not_ready')
    return dict(schema='hc.grott.shadow.v1',profile=binding.profile,upstream_commit=layouts()['upstream_commit'],
                wire_sha256=sha256(frame).hexdigest(),received_at=received_at.isoformat(),
                source_time_original=wall,source_timezone_assumption=binding.timezone,
                candidate_record_utc=candidate.isoformat() if candidate else None,
                measured_at=None,origin='unknown',authentication='unknown',data_path='local',
                crc_validated=True,crc_scope='wire_frame_modbus_crc16',buffered=frame[7]==0x50,
                inverter_identity_matches=True,logger_identity_matches=True,
                metrics=dict(output_power_w=float(power),energy_today_kwh=float(today),lifetime_energy_kwh=float(total)),
                blockers=blockers,physical_balance_verified=False,cutover_allowed=False)
