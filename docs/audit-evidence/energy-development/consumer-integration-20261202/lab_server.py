"""LAB: actual route registrar/provider/binding resolver, synthetic SQL fixtures."""
import os
from datetime import datetime
from types import SimpleNamespace
import psycopg
from psycopg.rows import dict_row
from flask import Flask, send_from_directory
from api_route_modules import register_energy_routes
from energy_consumer_integration import install_consumer_integration
from process_binding_service import ProcessBindingService
from power_wall_service import PowerWallService

app=Flask(__name__);app.config['MAX_CONTENT_LENGTH']=20000
def connection(factory=dict_row):return psycopg.connect(os.environ['LAB_DSN'],row_factory=factory)
def all_rows(sql,args=()):
    with connection() as conn:
        conn.execute('SET TRANSACTION READ ONLY')
        return conn.execute(sql,args).fetchall()
def one_row(sql,args=()):
    rows=all_rows(sql,args);return rows[0] if rows else None
def forbidden(*args,**kwargs):raise RuntimeError('No domain writes or commands in integration lab')
bindings=ProcessBindingService(fetch_all=all_rows,fetch_one=one_row,execute_one=forbidden,
    execute_sql=lambda sql:all_rows(sql),normalize_text=lambda value:str(value or '').strip(),
    api_cache_delete_prefix=forbidden,invalidate_context=forbidden)
power=PowerWallService(fetch_all=all_rows,fetch_one=one_row,execute_one=forbidden,publish_mqtt=forbidden,
    ensure_schema=forbidden,api_cache_get=forbidden,api_cache_set=forbidden,api_cache_delete_prefix=forbidden,
    normalize_text=str,guard_repeat_seconds=1)
register_energy_routes(app,get_context_service=forbidden,get_power_wall_service=lambda:power,
    invalidate_context_sections=forbidden,context_command_meta=forbidden,normalize_text=str,json_ready=lambda x:x)
install_consumer_integration(app,db=SimpleNamespace(conn=connection),get_bindings=lambda:bindings,
    enabled=True,operator_mode='legacy_shared',clock=lambda:datetime.fromisoformat('2026-12-02T10:00:00+00:00'))
@app.get('/')
def index():return send_from_directory('/preview','index.html')
@app.get('/<path:name>')
def assets(name):
    if name not in ('app.js','app.css'):return '',404
    return send_from_directory('/preview',name)
