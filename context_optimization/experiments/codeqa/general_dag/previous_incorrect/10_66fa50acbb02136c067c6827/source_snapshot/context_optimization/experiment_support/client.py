"""Shared model client and provider usage recording."""
import json
import time
import urllib.request
import urllib.error

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise RuntimeError('HTTP redirects are disabled in this API-only preflight')

def write(path,obj):path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

class Client:
    def __init__(self,key,config,out):self.key=key;self.config=config;self.out=out;self.calls=[]
    def call(self,payload,label):
        start=time.monotonic()
        if self.config['base_url'] != 'https://llmapi.paratera.com/v1':
            raise ValueError('Only the user-authorized Paratera endpoint is allowed')
        req=urllib.request.Request(self.config['base_url']+'/chat/completions',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json','Authorization':'Bearer '+self.key})
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({"https": urllib.request.getproxies()["https"]} if urllib.request.getproxies().get("https") else {}),NoRedirect).open(req,timeout=100) as r:response=json.load(r)
        except urllib.error.HTTPError as error:
            write(self.out/(label+'_error.json'),{'http_status':error.code,'body':error.read().decode(errors='replace')[:2000]})
            raise RuntimeError(f'HTTP {error.code}') from None
        record={'request':payload,'response':response,'elapsed_seconds':time.monotonic()-start}
        write(self.out/(label+'.json'),record)
        self.calls.append({'label':label,'model':response.get('model'),'usage':response.get('usage'), 'finish_reason':response['choices'][0].get('finish_reason'),'elapsed_seconds':record['elapsed_seconds']})
        write(self.out/'usage.json',self.calls)
        print(json.dumps(self.calls[-1]),flush=True)
        return response['choices'][0]
