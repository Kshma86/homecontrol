"""Bounded classic Ethernet/IPv4/TCP PCAP reader; no live capture or networking."""
from dataclasses import dataclass,field
from datetime import datetime,timezone
import ipaddress
import struct
from grott_shadow import ShadowError,require,MAX_FRAME

MAX_FILE=32*1024*1024
MAX_RECORDS=100000
MAX_FLOWS=16
WINDOW=65536


def pcap_records(stream):
    raw=stream.read(24);require(len(raw)==24,'pcap_header_truncated')
    formats={b'\xd4\xc3\xb2\xa1':('<',1000000),b'\xa1\xb2\xc3\xd4':('>',1000000),
             b'\x4d\x3c\xb2\xa1':('<',1000000000),b'\xa1\xb2\x3c\x4d':('>',1000000000)}
    require(raw[:4] in formats,'unsupported_capture_format')
    order,resolution=formats[raw[:4]]
    major,minor,_,_,snaplen,linktype=struct.unpack(order+'HHIIII',raw[4:])
    require((major,minor)==(2,4) and linktype==1 and 54<=snaplen<=65535,'unsupported_pcap_link_or_snaplen')
    consumed=24
    for _ in range(MAX_RECORDS):
        header=stream.read(16)
        if not header:return
        require(len(header)==16,'pcap_record_truncated')
        seconds,fraction,size,original=struct.unpack(order+'IIII',header)
        require(0<=fraction<resolution and size==original and size<=snaplen,'truncated_or_invalid_pcap_packet')
        consumed+=16+size;require(consumed<=MAX_FILE,'capture_size_limit')
        data=stream.read(size);require(len(data)==size,'pcap_packet_truncated')
        yield datetime.fromtimestamp(seconds+fraction/resolution,timezone.utc),data
    require(not stream.read(1),'capture_record_limit')


def tcp_packet(raw,logger_ip):
    """Return only logger-origin TCP. VLANs supported; IP fragments rejected."""
    require(len(raw)>=14,'ethernet_truncated')
    pos=14;kind=int.from_bytes(raw[12:14],'big')
    for _ in range(2):
        if kind not in (0x8100,0x88a8):break
        require(len(raw)>=pos+4,'vlan_truncated')
        kind=int.from_bytes(raw[pos+2:pos+4],'big');pos+=4
    if kind!=0x0800:return None
    ip=raw[pos:];require(len(ip)>=20 and ip[0]>>4==4,'ipv4_invalid')
    if str(ipaddress.IPv4Address(ip[12:16]))!=logger_ip:return None
    ihl=(ip[0]&15)*4;total=int.from_bytes(ip[2:4],'big')
    require(20<=ihl<=60 and ihl<=total<=len(ip),'ipv4_truncated')
    require(int.from_bytes(ip[6:8],'big')&0x3fff==0,'fragmented_logger_packet')
    if ip[9]!=6:return None
    tcp=ip[ihl:total];require(len(tcp)>=20,'tcp_truncated')
    thl=(tcp[12]>>4)*4;require(20<=thl<=len(tcp),'tcp_header_invalid')
    source,destination,sequence=struct.unpack('!HHI',tcp[:8])
    key=(source,str(ipaddress.IPv4Address(ip[16:20])),destination)
    return key,sequence,tcp[13],tcp[thl:]


def distance(sequence,expected):
    v=(sequence-expected)&0xffffffff
    return v if v<0x80000000 else v-0x100000000

@dataclass
class Flow:
    expected:int
    history:bytes=b''
    pending:dict=field(default_factory=dict)
    buffer:bytes=b''
    latest:object=None
    poisoned:bool=False

    def append(self,sequence,data,stamp):
        self.latest=max(stamp,self.latest) if self.latest else stamp
        delta=distance(sequence,self.expected)
        require(abs(delta)<=WINDOW,'tcp_sequence_window')
        if delta>0:
            old=self.pending.get(sequence)
            if old:
                require(old[:min(len(old),len(data))]==data[:min(len(old),len(data))],'tcp_overlap_conflict')
                if len(data)<=len(old):return []
            self.pending[sequence]=data
            require(len(self.pending)<=128 and sum(map(len,self.pending.values()))<=WINDOW,'tcp_pending_limit')
            return []
        if delta<0:
            old_bytes=min(-delta,len(data))
            require(-delta<=len(self.history),'tcp_retransmission_outside_window')
            start=len(self.history)+delta
            require(self.history[start:start+old_bytes]==data[:old_bytes],'tcp_overlap_conflict')
            data=data[old_bytes:]
            if not data:return []
        self.expected=(self.expected+len(data))&0xffffffff
        self.history=(self.history+data)[-WINDOW:]
        self.buffer+=data
        records=[]
        while len(self.buffer)>=8:
            require(self.buffer[2:4]==b'\x00\x06','unsupported_stream_protocol')
            size=int.from_bytes(self.buffer[4:6],'big')+8
            require(10<=size<=MAX_FRAME,'stream_frame_length_invalid')
            if len(self.buffer)<size:break
            records.append((self.latest,self.buffer[:size]));self.buffer=self.buffer[size:]
        require(len(self.buffer)<=MAX_FRAME,'stream_buffer_limit')
        while self.pending:
            nextseq=min(self.pending,key=lambda v:distance(v,self.expected))
            if distance(nextseq,self.expected)>0:break
            records.extend(self.append(nextseq,self.pending.pop(nextseq),self.latest))
        return records


def read_frames(stream,*,logger_ip,stats):
    logger_ip=str(ipaddress.IPv4Address(logger_ip));flows={}
    stats.update(packets=0,logger_tcp_packets=0,complete_frames=0,transport_errors={},incomplete_streams=0)
    for stamp,raw in pcap_records(stream):
        stats['packets']+=1
        try:parsed=tcp_packet(raw,logger_ip)
        except ShadowError as exc:
            stats['transport_errors'][str(exc)]=stats['transport_errors'].get(str(exc),0)+1
            # A dropped logger fragment could hide any flow's next sequence.
            for flow in flows.values():flow.poisoned=True
            continue
        if parsed is None:continue
        key,sequence,flags,payload=parsed;stats['logger_tcp_packets']+=1
        if flags&0x04:
            old=flows.pop(key,None)
            stats['incomplete_streams']+=int(bool(old and (old.buffer or old.pending)))
            continue
        if flags&0x02:
            old=flows.pop(key,None)
            stats['incomplete_streams']+=int(bool(old and (old.buffer or old.pending)))
            if len(flows)>=MAX_FLOWS:raise ShadowError('tcp_flow_limit')
            flows[key]=Flow((sequence+1)&0xffffffff)
            sequence=(sequence+1)&0xffffffff
        if payload and key not in flows:
            require(len(flows)<MAX_FLOWS,'tcp_flow_limit');flows[key]=Flow(sequence)
        flow=flows.get(key)
        if flow and payload and not flow.poisoned:
            try:
                for receipt,frame in flow.append(sequence,payload,stamp):
                    stats['complete_frames']+=1
                    yield receipt,frame
            except ShadowError as exc:
                flow.poisoned=True
                stats['transport_errors'][str(exc)]=stats['transport_errors'].get(str(exc),0)+1
        if flags&0x01:
            old=flows.pop(key,None)
            stats['incomplete_streams']+=int(bool(old and (old.buffer or old.pending)))
    stats['incomplete_streams']+=sum(bool(f.buffer or f.pending) for f in flows.values())
