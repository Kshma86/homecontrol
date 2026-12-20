"""Synthetic wire/PCAP fixtures, never evidence of this installation's logger."""
from datetime import datetime,timezone
import json,struct,ipaddress
from pathlib import Path
from grott_shadow import Binding,crc16
BASE=datetime(2026,12,1,11,tzinfo=timezone.utc)
BINDING=Binding('T06NNNNXMOD','LABINV0001','LABLOG0001')
IP='192.0.2.10'

def frame(profile='T06NNNNXMOD',code=4,wall=(26,12,1,12,0,0),**values):
    layout=json.loads(Path(__file__).parents[1].joinpath('layouts.json').read_text())['layouts'][profile]
    plain=bytearray(840);plain[:8]=struct.pack('!HHHBB',7,6,834,1,code)
    wanted=dict(datalogserial='LABLOG0001',pvserial='LABINV0001',pvstatus=1,pvpowerout=12505,pvenergytoday=67,pvenergytotal=265378)
    wanted.update(values)
    for key,v in wanted.items():
        spec=layout[key];pos=spec['value']//2;length=spec['length']
        encoded=v.encode('ascii') if spec['type']=='text' else v.to_bytes(length,'big',signed=spec['type']=='numx')
        plain[pos:pos+length]=encoded
    pos=layout['date']['value']//2;plain[pos:pos+6]=bytes(wall)
    mask=b'Growatt';wire=bytes(plain[:8])+bytes(v^mask[i%7] for i,v in enumerate(plain[8:]))
    return wire+crc16(wire).to_bytes(2,'big')

def recalc(data):
    return bytes(data[:-2])+crc16(data[:-2]).to_bytes(2,'big')

def tcp(payload,seq=101,flags=0x18,src=IP,port=5279,vlan=False,fragment=0):
    t=struct.pack('!HHIIBBHHH',40000,port,seq,0,5<<4,flags,65535,0,0)+payload
    ip=struct.pack('!BBHHHBBH4s4s',0x45,0,20+len(t),1,fragment,64,6,0,ipaddress.IPv4Address(src).packed,ipaddress.IPv4Address('198.51.100.10').packed)+t
    eth=bytes(12)+(b'\x81\x00\x00\x01\x08\x00' if vlan else b'\x08\x00')
    return eth+ip

def pcap(packets,order='<',nano=False,linktype=1):
    magic=(b'\x4d\x3c\xb2\xa1' if nano else b'\xd4\xc3\xb2\xa1') if order=='<' else (b'\xa1\xb2\x3c\x4d' if nano else b'\xa1\xb2\xc3\xd4')
    data=magic+struct.pack(order+'HHIIII',2,4,0,0,65535,linktype)
    for i,packet in enumerate(packets):data+=struct.pack(order+'IIII',int(BASE.timestamp())+i,0,len(packet),len(packet))+packet
    return data
