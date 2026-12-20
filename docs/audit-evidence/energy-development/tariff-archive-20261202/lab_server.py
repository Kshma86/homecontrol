"""LAB ONLY: complete built frontend, real isolated cost API/SQL, no product workers."""
import os,copy,ast
from pathlib import Path
from db_runtime import DatabaseRuntime
import psycopg
from psycopg.rows import dict_row
from flask import Flask,request,send_from_directory
from energy_tariff_store import TariffSnapshots
from energy_tariff_p1_provider import P1TariffProvider
from energy_tariff_annual_store import P1DayArtifacts,P1DayCollector
from energy_tariff_service import CostService,DayCatalogue
from energy_tariff_api import cost_workflow
from energy_tariff_model import _hash
app=Flask(__name__);app.config['MAX_CONTENT_LENGTH']=1_000_000
connection=lambda:psycopg.connect(os.environ['LAB_DSN'],row_factory=dict_row)
artifacts=P1DayArtifacts(connection)
report=P1DayCollector(connection).snapshot('esp-p1-1','2026-12-02T00:00:00Z')
artifacts.put(report);other=copy.deepcopy(report);other['input_sha256']=_hash('synthetic-alternate-day');artifacts.put(other)
# Execute the actual candidate app's top-level tariff import/install nodes;
# no original product worker or startup side effects are imported into this lab.
DB_RUNTIME=DatabaseRuntime(os.environ['LAB_RUNTIME_DSN'])
os.environ['ENERGY_TARIFF_EDITOR_ENABLED']='1'
os.environ['ENERGY_TARIFF_OPERATOR_MODE']='legacy_shared'
tree=ast.parse(Path('/candidate/app.py').read_text())
nodes=[n for n in tree.body if (isinstance(n,ast.ImportFrom) and n.module=='energy_tariff_integration')
       or (isinstance(n,ast.Expr) and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Name)
           and n.value.func.id=='install_tariff_editor')]
assert len(nodes)==2
exec(compile(ast.Module(body=nodes,type_ignores=[]),'<candidate-app-tariff-hook>','exec'),globals())
@app.get('/')
def index():return send_from_directory('/dist','index.html')
@app.get('/<path:name>')
def assets(name):
 if name.startswith('api/'):return '',404
 return send_from_directory('/dist',name)
