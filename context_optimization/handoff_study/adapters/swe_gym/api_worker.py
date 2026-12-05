"""Single-request, standard-library-only API worker with explicit egress checks.

The credential arrives on stdin, is never written to disk, and is sent only to
llmapi.paratera.com through the existing managed HTTPS proxy. No subprocesses,
project imports, telemetry libraries, or redirects are used in this worker.
"""
import json
import socket
import sys
import urllib.error
import urllib.request
from urllib.parse import urlparse

URL='https://llmapi.paratera.com/v1/chat/completions'

def main():
    spec=json.load(sys.stdin)
    proxy=spec.get('https_proxy')
    if not proxy:raise ValueError('The managed HTTPS proxy must be supplied')
    parsed=urlparse(proxy)
    if parsed.hostname not in ('127.0.0.1','::1','localhost'):raise ValueError('Only the existing local managed proxy is supported')
    port=parsed.port or 80
    addresses={entry[4][0] for entry in socket.getaddrinfo(parsed.hostname,port,type=socket.SOCK_STREAM)}
    events=[]
    def audit(event,args):
        if event=='subprocess.Popen' or event in ('os.system','os.startfile'):raise PermissionError('API worker cannot launch processes')
        if event=='socket.getaddrinfo' and args[0]!=parsed.hostname:raise PermissionError('Unapproved DNS lookup')
        if event=='socket.connect':
            address=args[1]
            if not isinstance(address,tuple) or address[0] not in addresses or address[1]!=port:raise PermissionError('Unapproved outbound route')
            events.append({'event':'proxy_connect','host':address[0],'port':address[1]})
        if event=='urllib.Request':
            if args[0]!=URL:raise PermissionError('Unapproved HTTP target')
            events.append({'event':'https_request','url':URL})
        if event=='http.client.connect':
            if getattr(args[0],'_tunnel_host',None)!='llmapi.paratera.com':raise PermissionError('Unapproved CONNECT target')
        if event=='http.client.send' and isinstance(args[1],bytes) and args[1].startswith(b'CONNECT '):
            if not args[1].startswith(b'CONNECT llmapi.paratera.com:443 '):raise PermissionError('Unapproved proxy tunnel')
            events.append({'event':'proxy_tunnel','host':'llmapi.paratera.com','port':443})
    sys.addaudithook(audit)
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):raise PermissionError('Redirects are disabled')
    request=urllib.request.Request(URL,data=json.dumps(spec['payload']).encode('utf-8'),headers={'Content-Type':'application/json','Authorization':'Bearer '+spec['api_key']})
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({'https':proxy}),NoRedirect)
    try:
        with opener.open(request,timeout=60) as response:data=json.load(response)
        print(json.dumps({'response':data,'egress_events':events},ensure_ascii=False))
    except urllib.error.HTTPError as e:
        print(json.dumps({'error':'HTTP '+str(e.code),'body':e.read().decode('utf-8',errors='replace')[:1500],'egress_events':events}));sys.exit(1)
    except Exception as e:
        print(json.dumps({'error':type(e).__name__+': '+str(e),'egress_events':events}));sys.exit(1)

if __name__=='__main__':main()
