import json,tempfile,unittest
from pathlib import Path
from inventory import inventory

class InventoryTests(unittest.TestCase):
 def collect(self,app,module=''):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);backend=root/'infra/backend';backend.mkdir(parents=True)
   (backend/'app.py').write_text(app)
   if module:(backend/'routes.py').write_text(module)
   return inventory(root)
 def test_direct_decorator_and_default_get(self):
  r=self.collect("@app.route('/x')\ndef read():pass\n")
  self.assertEqual([(x['path'],x['methods']) for x in r['routes']],[('/x',['GET'])])
 def test_alias_registration_is_resolved(self):
  r=self.collect('from routes import install_routes as bind\nbind(app)\n',"def install_routes(app):\n @app.get('/x')\n def view():pass\n")
  self.assertEqual(r['routes'][0]['path'],'/x');self.assertEqual(r['summary']['unresolved'],0)
 def test_unregistered_module_is_not_claimed_active(self):
  r=self.collect('x=1\n',"def register_old(app):\n @app.get('/old')\n def old():pass\n")
  self.assertEqual(r['routes'],[]);self.assertEqual(len(r['unregistered_route_definitions']),1)
 def test_blueprint_prefix_and_multiple_methods(self):
  r=self.collect('from routes import register_it\nregister_it(app)\n',"def register_it(app):\n bp=Blueprint('x',__name__,url_prefix='/v1')\n @bp.route('/x',methods=['POST','DELETE'])\n def x():pass\n")
  self.assertEqual(r['routes'][0]['path'],'/v1/x');self.assertEqual(r['routes'][0]['methods'],['DELETE','POST'])
 def test_add_url_rule_is_included(self):
  r=self.collect("app.add_url_rule('/x','command',lambda:None,methods=['POST'])\n")
  self.assertEqual(r['routes'][0]['handler'],'command');self.assertEqual(r['routes'][0]['methods'],['POST'])
 def test_sock_and_native_websocket_are_both_included(self):
  r=self.collect("@sock.route('/a')\ndef a():pass\n@app.route('/b',websocket=True)\ndef b():pass\n")
  self.assertEqual(r['summary']['websocket_routes'],2)
 def test_dynamic_route_is_an_unresolved_gate(self):
  r=self.collect('@app.get(PATH)\ndef a():pass\n')
  self.assertEqual(len(r['unresolved']),1);self.assertEqual(r['routes'],[])
 def test_unknown_route_receiver_is_not_silently_ignored(self):
  r=self.collect("@other.get('/x')\ndef a():pass\n")
  self.assertEqual(r['unresolved'][0]['kind'],'unknown_route_receiver')
 def test_flask_implicit_static_and_shape_overlap_are_preserved(self):
  r=self.collect("app=Flask(__name__)\n@app.get('/static/<path:path>')\ndef custom(path):pass\n")
  self.assertEqual(r['summary']['framework_implicit_static_routes'],1)
  self.assertEqual(r['summary']['path_shape_overlaps'],1)
 def test_disabling_framework_static_is_respected(self):
  r=self.collect('app=Flask(__name__,static_folder=None)\n')
  self.assertEqual(r['routes'],[])
 def test_duplicate_explicit_method_is_reported(self):
  r=self.collect("@app.get('/x')\ndef a():pass\n@app.get('/x')\ndef b():pass\n")
  self.assertEqual(r['summary']['duplicates'],1)
 def test_request_hooks_are_not_routes(self):
  r=self.collect('@app.before_request\ndef guard():pass\n')
  self.assertEqual(r['routes'],[]);self.assertEqual(r['hooks'][0]['hook'],'before_request')

if __name__=='__main__':unittest.main(verbosity=2)
