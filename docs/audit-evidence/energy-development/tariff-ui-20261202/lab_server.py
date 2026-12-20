"""LAB ONLY: complete built frontend, real isolated cost API/SQL, no product workers."""
import os,copy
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
service=CostService(TariffSnapshots(connection),P1TariffProvider(connection),artifacts,clock=lambda:'2026-12-02T12:00:00Z')
def authorize(contract,action):
 if request.method=='POST' and (request.headers.get('Origin')!=request.host_url.rstrip('/')
  or request.headers.get('X-HC-Cost-Editor')!='1' or request.headers.get('Sec-Fetch-Site') not in (None,'same-origin')):return None
 return 'lab:shared-operator'
app.register_blueprint(cost_workflow(service,DayCatalogue(connection),authorize))
@app.get('/')
def index():return send_from_directory('/dist','index.html')
@app.get('/<path:name>')
def assets(name):
 if name.startswith('api/'):return '',404
 return send_from_directory('/dist',name)
