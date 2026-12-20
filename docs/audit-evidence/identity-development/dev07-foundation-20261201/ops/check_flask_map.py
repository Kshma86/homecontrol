"""Validate rule syntax/implicit methods with empty handlers; never import HC app."""
import json
from pathlib import Path
from flask import Flask
r=json.loads(Path('/input/routes-final.json').read_text());app=Flask('identity_inventory')
for i,row in enumerate(r['routes']):
 if row['kind']=='flask_default_static':continue
 app.add_url_rule(row['path'],endpoint='inventory_'+str(i),view_func=lambda **kw:{'synthetic':True},methods=row['methods'],websocket=row['transport']=='websocket')
rules=list(app.url_map.iter_rules());assert len(rules)==193
endpoint,_=app.url_map.bind('localhost').match('/static/admin.js',method='GET');assert endpoint=='static'
summary={'ok':True,'reconstructed_flask_rules':len(rules),'head_rules':sum('HEAD' in v.methods for v in rules),'options_rules':sum('OPTIONS' in v.methods for v in rules),'websocket_rules':sum(v.websocket for v in rules),'static_overlap_matches_framework_handler_in_reconstruction':True,'actual_hc_app_imported':False,'actual_runtime_url_map_verified':False,'production_changed':False};print(json.dumps(summary))
