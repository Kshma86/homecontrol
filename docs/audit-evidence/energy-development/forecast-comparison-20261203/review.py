"""Offline score of a prior capture against a later saved history snapshot."""
import argparse
import json
from pathlib import Path
from comparison import score_record

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--record',required=True,type=Path)
    parser.add_argument('--evidence',required=True,type=Path)
    args=parser.parse_args()
    record=json.loads(args.record.read_text())
    evidence=json.loads(args.evidence.read_text())
    sample=evidence['sample']['dataset']
    print(json.dumps(score_record(record,sample['history'],observed_at=sample['issued_at']),
                     indent=2,allow_nan=False))
