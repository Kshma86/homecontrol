#!/usr/bin/env python3
"""Local-only candidate owner bootstrap. NEVER invoked by an HTTP handler.

All secret input comes from private regular files / password prompt, not argv.
Requires a separately authorized schema-owner DSN; runtime role is insufficient.
"""
import argparse
import getpass
import json
import os
from pathlib import Path
import stat
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'infra/backend'))
import psycopg
from identity_login_store import LocalBootstrap
from identity_store import StoreUnavailable


def private_read(path):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or info.st_mode&0o077:
            raise ValueError('private_owned_regular_file_required')
        with os.fdopen(fd,'r',closefd=False) as handle:
            result=handle.read(4097)
        if len(result)>4096:raise ValueError('private_file_too_large')
        return result.strip()
    finally:os.close(fd)


def private_write(path,secret):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'w') as handle:
        handle.write(secret+'\n')
        handle.flush()
        os.fsync(handle.fileno())


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['prepare','complete'])
    parser.add_argument('--dsn-file',type=Path,required=True)
    parser.add_argument('--generation-file',type=Path,required=True)
    parser.add_argument('--installation-id',required=True)
    parser.add_argument('--bootstrap-file',type=Path,required=True)
    parser.add_argument('--username')
    args=parser.parse_args()
    try:
        dsn=private_read(args.dsn_file)
        store=LocalBootstrap(lambda:psycopg.connect(dsn,connect_timeout=2),
            private_read(args.generation_file),args.installation_id)
        if args.action=='prepare':
            # Refuse accidental overwrite before making the DB change.
            if args.bootstrap_file.exists() or args.bootstrap_file.is_symlink():
                raise ValueError('bootstrap_file_must_be_new')
            private_write(args.bootstrap_file,store.prepare())
        else:
            if not args.username:raise ValueError('username_required')
            token=private_read(args.bootstrap_file)
            password=getpass.getpass('Új tulajdonosi jelszó: ')
            if password!=getpass.getpass('Jelszó ismét: '):raise ValueError('password_confirmation_mismatch')
            store.complete(token,args.username,password)
            # Consumed token file remains private; DB refuses all reuse.
        print(json.dumps({'ok':True,'action':args.action,'scope':'local_operator_candidate'}))
    except (ValueError,OSError,StoreUnavailable):
        # No DSN/password/token/connection exception text in terminal logs.
        print(json.dumps({'ok':False,'error':'local_bootstrap_failed'}))
        return 1
    return 0


if __name__=='__main__':raise SystemExit(main())
