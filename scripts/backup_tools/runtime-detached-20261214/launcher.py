#!/usr/bin/env python3
"""Versioned encrypted runtime configuration backup extension; activation is separate."""
from pathlib import Path
import runpy
import sys
sys.dont_write_bytecode=True
FROZEN_ROOT=Path('/srv/docker/homecontrol/scripts/backup_tools/runtime-detached-20261214/runtime')
sys.path.insert(0,str(FROZEN_ROOT/'infra/backend'))
runpy.run_path(str(FROZEN_ROOT/'scripts/hostops/backup_runner.py'),run_name='__main__')
