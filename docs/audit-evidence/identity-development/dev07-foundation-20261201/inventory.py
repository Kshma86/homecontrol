"""AST-only HTTP/WebSocket inventory. Does not import or execute the HC app."""
import argparse,ast,hashlib,json
from collections import Counter
from pathlib import Path

VERBS={'get':'GET','post':'POST','put':'PUT','patch':'PATCH','delete':'DELETE','options':'OPTIONS','head':'HEAD'}
def literal(node):return ast.literal_eval(node)
def inventory(source):
 backend=Path(source)/'infra/backend';rows=[];unresolved=[];inputs={};hooks=[];root=ast.parse((backend/'app.py').read_text())
 imports={alias.asname or alias.name:(node.module,alias.name) for node in ast.walk(root) if isinstance(node,ast.ImportFrom) for alias in node.names}
 registered=set()
 for call in ast.walk(root):
  if isinstance(call,ast.Call) and call.args and isinstance(call.args[0],ast.Name) and call.args[0].id=='app' and isinstance(call.func,ast.Name) and call.func.id in imports:
   registered.add(imports[call.func.id])
 for path in sorted(backend.glob('*.py')):
  tree=ast.parse(path.read_text());prefixes={};scopes=[];before=len(rows);filehooks=[]
  for n in ast.walk(tree):
   if isinstance(n,ast.Assign) and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Name) and n.value.func.id=='Blueprint':
    try:
     prefix=next((literal(k.value) for k in n.value.keywords if k.arg=='url_prefix'),'')
     for target in n.targets:
      if isinstance(target,ast.Name):prefixes[target.id]=prefix
    except (ValueError,TypeError):unresolved.append({'source':path.name,'line':n.lineno,'kind':'blueprint_prefix'})
  def emit(call,handler,line,owner,kind):
   try:
    receiver=call.func.value.id;route=literal(call.args[0]);assert isinstance(route,str)
    prefix=prefixes.get(receiver,'');assert isinstance(prefix,str)
    kw={k.arg:k.value for k in call.keywords};verb=call.func.attr
    methods=literal(kw['methods']) if 'methods' in kw else [VERBS.get(verb,'GET')]
    assert isinstance(methods,(list,tuple)) and methods and all(isinstance(m,str) and m.upper() in set(VERBS.values()) for m in methods)
    websocket=receiver=='sock' or ('websocket' in kw and literal(kw['websocket']) is True)
    if verb=='add_url_rule' and len(call.args)>1:handler=str(literal(call.args[1]))
    rows.append({'source':str(path.relative_to(Path(source))),'line':line,'handler':handler,'registration_function':owner,
      'registration_called_from_app':path.name=='app.py' or (path.stem,owner) in registered,'path':prefix+route,
      'methods':sorted(set(m.upper() for m in methods)),'transport':'websocket' if websocket else 'http','kind':kind})
   except (ValueError,TypeError,AssertionError,IndexError,AttributeError):unresolved.append({'source':path.name,'line':line,'kind':kind})
  class Visitor(ast.NodeVisitor):
   def visit_FunctionDef(self,node):
    owner=scopes[0] if scopes else None
    for deco in node.decorator_list:
     if isinstance(deco,ast.Call) and isinstance(deco.func,ast.Attribute) and isinstance(deco.func.value,ast.Name):
      receiver=deco.func.value.id
      if deco.func.attr in set(VERBS)|{'route'}:
       if receiver in {'app','sock'}|set(prefixes):emit(deco,node.name,deco.lineno,owner,'decorator')
       else:unresolved.append({'source':path.name,'line':deco.lineno,'kind':'unknown_route_receiver','receiver':receiver})
     if isinstance(deco,ast.Attribute) and isinstance(deco.value,ast.Name) and deco.attr in ('before_request','after_request','teardown_request'):
      filehooks.append({'source':str(path.relative_to(Path(source))),'line':deco.lineno,'handler':node.name,'hook':deco.attr,'receiver':deco.value.id,'registration_function':owner})
    scopes.append(node.name);self.generic_visit(node);scopes.pop()
   visit_AsyncFunctionDef=visit_FunctionDef
   def visit_Call(self,node):
    if isinstance(node.func,ast.Attribute) and node.func.attr=='add_url_rule':
     if isinstance(node.func.value,ast.Name) and node.func.value.id in {'app'}|set(prefixes):emit(node,'<dynamic>',node.lineno,scopes[0] if scopes else None,'add_url_rule')
     else:unresolved.append({'source':path.name,'line':node.lineno,'kind':'add_url_rule_receiver'})
    if isinstance(node.func,ast.Name) and node.func.id=='Blueprint' and not any(isinstance(v,ast.Assign) and v.value is node for v in ast.walk(tree)):
     unresolved.append({'source':path.name,'line':node.lineno,'kind':'unassigned_blueprint'})
    self.generic_visit(node)
  Visitor().visit(tree)
  if len(rows)>before or filehooks or path.name in ('mower_operator_auth.py','deployment_policy.py'):
   inputs[str(path.relative_to(Path(source)))]=hashlib.sha256(path.read_bytes()).hexdigest()
   hooks.extend(filehooks)
 for node in ast.walk(root):
  if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='app' for t in node.targets) and isinstance(node.value,ast.Call) and isinstance(node.value.func,ast.Name) and node.value.func.id=='Flask':
   kw={v.arg:v.value for v in node.value.keywords}
   try:
    folder=literal(kw['static_folder']) if 'static_folder' in kw else 'static'
    if folder is not None:
     url=literal(kw['static_url_path']) if 'static_url_path' in kw else '/'+Path(folder).name
     rows.append({'source':'infra/backend/app.py','line':node.lineno,'handler':'static','registration_function':None,'registration_called_from_app':True,'path':url+'/<path:filename>','methods':['GET'],'transport':'http','kind':'flask_default_static'})
   except (ValueError,TypeError):unresolved.append({'source':'app.py','line':node.lineno,'kind':'flask_static_configuration'})
 selected=[r for r in rows if r['registration_called_from_app']];inactive=[r for r in rows if not r['registration_called_from_app']]
 shapes=Counter((r['transport'],__import__('re').sub(r'<(?:(\w+):)?[^>]+>',lambda m:'<'+(m[1] or 'string')+':*>',r['path']),m) for r in selected for m in r['methods'])
 overlaps=[{'transport':k[0],'path_shape':k[1],'method':k[2]} for k,n in shapes.items() if n>1]
 keys=[(r['transport'],r['path'],m) for r in selected for m in r['methods']];duplicates=[{'transport':k[0],'path':k[1],'method':k[2]} for k,n in Counter(keys).items() if n>1]
 return {'schema':'hc.identity.route_inventory.v1','method':'AST only; registration calls from app.py; not a live runtime url_map','routes':sorted(selected,key=lambda r:(r['path'],r['methods'])),'unregistered_route_definitions':inactive,'unresolved':unresolved,'duplicate_explicit_rules':duplicates,'path_shape_overlaps':overlaps,'hooks':hooks,'input_sha256':inputs,'summary':{'route_definitions':len(selected),'explicit_method_rules':len(keys),'websocket_routes':sum(r['transport']=='websocket' for r in selected),'source_files':len(inputs),'unresolved':len(unresolved),'duplicates':len(duplicates),'path_shape_overlaps':len(overlaps),'framework_implicit_static_routes':sum(r['kind']=='flask_default_static' for r in selected)},'production_changed':False}

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
 if a.output.exists():raise SystemExit('output exists')
 result=inventory(a.source);a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result['summary']))
 if result['unresolved'] or result['duplicate_explicit_rules']:raise SystemExit(2)
if __name__=='__main__':main()
