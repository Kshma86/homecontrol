"""Inspect an existing passive-copy PCAP. Offline only; nothing is published."""
import argparse
from collections import Counter
from datetime import datetime,timezone
import json
from pathlib import Path
import os
from grott_shadow import Binding,ShadowError,decode_frame,validate_wire_frame,require
from capture_reader import read_frames,MAX_FILE
from shadow_compare import compare_records


def json_lines(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size<=MAX_FILE,'invalid_reference_file')
    with path.open() as stream:
        for i in range(10001):
            line=stream.readline(16385)
            if not line:return
            require(i<10000 and len(line)<=16384,'jsonl_input_limit')
            yield json.loads(line)


def inspect_capture(capture,config,references=None):
    require(config.get('mode')=='offline_shadow' and config.get('no_cutover') is True,'offline_shadow_required')
    require(capture.is_file() and not capture.is_symlink() and capture.stat().st_size<=MAX_FILE,'invalid_capture_file')
    binding=Binding(**config['binding']);stats={};errors=Counter();events=[];seen=set();duplicates=ignored=0
    with capture.open('rb') as stream:
        for receipt,frame in read_frames(stream,logger_ip=config['logger_ip'],stats=stats):
            try:
                validate_wire_frame(frame)
                if frame[7] not in (0x04,0x50):
                    ignored+=1
                    continue
                event=decode_frame(frame,binding=binding,received_at=receipt)
            except ShadowError as exc:errors[str(exc)]+=1;continue
            if event['wire_sha256'] in seen:duplicates+=1;continue
            require(len(events)<10000,'decoded_record_limit')
            seen.add(event['wire_sha256']);events.append(event)
    clean=bool(events) and not errors and not stats['transport_errors'] and not stats['incomplete_streams']
    comparison=compare_records(events,list(json_lines(references))) if references else None
    return dict(schema='hc.grott.shadow.inspection.v1',checked_at=datetime.now(timezone.utc).isoformat(),
                capture_kind='operator_supplied_file_unverified',input_origin_verified=False,live_capture_performed=False,production_changed=False,
                profile=binding.profile,decoded_records=len(events),duplicate_records=duplicates,ignored_non_measurement_records=ignored,inspection_ok=clean,
                frame_errors=dict(errors),transport=stats,comparison=comparison,
                observation_started=bool(events),physical_balance_verified=False,cutover_allowed=False,
                status='offline_records_decoded_unverified' if clean else 'records_with_gaps_or_errors' if events else 'no_supported_records',events=events)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--config',type=Path,required=True)
    p.add_argument('--capture',type=Path,required=True);p.add_argument('--reference',type=Path)
    p.add_argument('--output',type=Path,required=True);args=p.parse_args()
    try:
        require(not args.output.exists() and not args.output.is_symlink(),'output_exists')
        require(args.config.stat().st_size<=4096,'config_size_limit')
        config=json.loads(args.config.read_text());result=inspect_capture(args.capture,config,args.reference)
        # Private output: no raw bytes, credentials, serials, MACs or destination IPs.
        fd=os.open(args.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'w') as stream:stream.write(json.dumps(result,indent=2,allow_nan=False)+'\n')
        print(json.dumps({k:result[k] for k in ('schema','status','decoded_records','cutover_allowed','production_changed')}))
        return 0 if result['inspection_ok'] else 2
    except Exception as exc:
        code=str(exc) if isinstance(exc,ShadowError) else type(exc).__name__
        print(json.dumps(dict(ok=False,error=code,cutover_allowed=False,production_changed=False)));return 2
if __name__=='__main__':raise SystemExit(main())
