"""Private native benchmark process. Agent receives execute only, never evaluate/info routes."""
from appworld import AppWorld
from http.server import BaseHTTPRequestHandler,HTTPServer
from pathlib import Path
import json,os,traceback
task_id=os.environ['BENCH_TASK_ID']
world=AppWorld(task_id=task_id,experiment_name=os.environ.get('BENCH_EXPERIMENT','scope_handoff'))
class Handler(BaseHTTPRequestHandler):
 def log_message(self,*a):pass
 def do_POST(self):
  try:
   x=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
   if self.path=='/execute':result={'output':world.execute(x['code'])}
   elif self.path=='/evaluate':result=world.evaluate().to_dict()
   elif self.path=='/public':result=dict(task_id=task_id,instruction=world.task.instruction,supervisor=world.task.supervisor,app_descriptions=world.task.app_descriptions,api_docs=world.task.api_docs)
   else:raise ValueError('Unknown operation')
   raw=json.dumps(result,default=lambda z:z.dict() if hasattr(z,'dict') else str(z)).encode();self.send_response(200)
  except Exception as e:
   raw=json.dumps(dict(error=type(e).__name__+': '+str(e))).encode();self.send_response(500)
  self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(raw)
Path('/tmp/appworld-ready').touch()
HTTPServer(('127.0.0.1',8123),Handler).serve_forever()
