"""Isolated real-route harness: no product workers or device command access."""
import os
import psycopg
from psycopg.rows import dict_row
from flask import Flask, request
from api_route_modules import register_energy_routes
from power_wall_service import PowerWallService

def denied(*args, **kwargs): raise AssertionError('Lab command/schema access denied')
def fetch(sql, params):
    with psycopg.connect(os.environ['LAB_DSN'], row_factory=dict_row) as conn:
        conn.read_only = True
        with conn.cursor() as cur:
            cur.execute("set local statement_timeout = '3000ms'")
            cur.execute(sql, params)
            return cur.fetchall()

service = PowerWallService(fetch_all=fetch, fetch_one=denied, execute_one=denied,
    publish_mqtt=denied, ensure_schema=denied, api_cache_get=denied,
    api_cache_set=denied, api_cache_delete_prefix=denied, normalize_text=str,
    guard_repeat_seconds=30)
app = Flask(__name__)

@app.before_request
def read_only_boundary():
    if request.method not in ('GET', 'HEAD', 'OPTIONS'):
        return {'ok': False, 'error': 'lab_read_only'}, 405

@app.get('/health')
@app.get('/health/ready')
@app.get('/health/workers')
def health(): return {'ok': True, 'scope': 'isolated_route_harness'}

register_energy_routes(app, get_context_service=denied,
    get_power_wall_service=lambda: service, invalidate_context_sections=denied,
    context_command_meta=denied, normalize_text=str, json_ready=lambda v: v)
