"""LAB ONLY: synthetic devices/state, fixed clock, isolated DB, no production auth."""
import os
import psycopg
from psycopg.rows import dict_row
from flask import Flask, jsonify, request, send_from_directory
from energy_consumer_constraints import ConsumerConstraintDrafts
from energy_consumer_profiles import build_consumer_profiles
from energy_consumer_workflow import constraint_workflow

app=Flask(__name__)
app.config['MAX_CONTENT_LENGTH']=20000
connection=lambda:psycopg.connect(os.environ['LAB_DSN'],row_factory=dict_row)
def fetch_all(sql,args):
    with connection() as conn:return conn.execute(sql,args).fetchall()
def inventory():return build_consumer_profiles(fetch_all,lambda _:False)
def context(entity):
    profiles=inventory()['profiles']
    with connection() as conn:
        row=conn.execute('select * from hc.lab_observation where entity_id=%s',(entity,)).fetchone()
    if row:
        row['observed_at']=row['observed_at'].isoformat();row['last_changed_at']=row['last_changed_at'].isoformat()
    return {'profile':next((p for p in profiles if p['entity_id']==entity),None),'observation':row}
def authorize(entity,action):
    if action!='read' and request.headers.get('X-HC-Constraint-Editor')!='1':return None
    return 'lab:operator'
app.register_blueprint(constraint_workflow(ConsumerConstraintDrafts(connection),context,authorize,
    lambda:'2026-12-02T10:00:00+00:00'))
@app.get('/api/power-wall/consumer-profiles')
def profiles():
    response=jsonify(inventory());response.headers['Cache-Control']='no-store';return response
@app.get('/')
def index():return send_from_directory('/preview','index.html')
@app.get('/<path:name>')
def assets(name):
    if name not in ('app.js','app.css'):return '',404
    return send_from_directory('/preview',name)
