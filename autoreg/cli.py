import argparse, json, os, stat, ssl, hmac, time, threading, signal, random, subprocess, urllib.request
from http.server import HTTPServer, BaseHTTPRequestHandler
from .core import Registrar, models, Conflict

def load(path):
    if stat.S_IMODE(os.stat(path).st_mode)&0o077: raise ValueError('configuration must have mode 0600')
    with open(path) as f: return json.load(f)
def token(path):
    if stat.S_IMODE(os.stat(path).st_mode)&0o077: raise ValueError('token must have mode 0600')
    with open(path) as f: value=f.read().strip()
    if len(value)<32: raise ValueError('token too short')
    return value

def serve(cfg):
    secret=token(cfg['token_file']); r=Registrar(cfg)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*a): pass
        def setup(self):
            super().setup(); self.connection.settimeout(5)
        def reply(self,status,data):
            raw=json.dumps(data).encode(); self.send_response(status); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(raw))); self.end_headers(); self.wfile.write(raw)
        def auth(self): return hmac.compare_digest(self.headers.get('Authorization','').encode(),('Bearer '+secret).encode())
        def do_GET(self):
            if self.path=='/healthz': return self.reply(200,{'ok':True})
            if not self.auth(): return self.reply(401,{'error':'unauthorized'})
            if self.path!='/api/v1/status': return self.reply(404,{})
            with r.lock: self.reply(200,r.state)
        def do_POST(self):
            if not self.auth(): return self.reply(401,{'error':'unauthorized'})
            now=time.monotonic()
            if now-self.server.last_request<1: return self.reply(429,{'error':'rate limit'})
            self.server.last_request=now
            if self.path not in ['/api/v1/'+a for a in ('register','heartbeat','deregister')]: return self.reply(404,{})
            try:
                if self.headers.get('Transfer-Encoding'): raise ValueError()
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=8192: raise ValueError()
                body=json.loads(self.rfile.read(n)); r.request(self.path.rsplit('/',1)[1],body)
                self.reply(200,{'ok':True,'ttl':cfg['ttl']})
            except Conflict: self.reply(409,{'error':'ownership conflict'})
            except (ValueError,KeyError,TypeError): self.reply(400,{'error':'invalid request'})
            except Exception:
                with r.lock: r.state['errors']+=1; r.save()
                self.reply(503,{'error':'upstream unavailable'})
    def monitor():
        while True: r.tick(); time.sleep(cfg['health_interval'])
    threading.Thread(target=monitor,daemon=True).start()
    server=HTTPServer((cfg['listen'],cfg['port']),Handler); server.last_request=0
    context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); context.minimum_version=ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cfg['tls_cert'],cfg['tls_key']); server.socket=context.wrap_socket(server.socket,server_side=True)
    server.serve_forever()

def address(cfg):
    routes=json.loads(subprocess.check_output(['ip','-j','route','get',cfg['nas_lan_ipv4']],text=True))
    route=routes[0]
    if route['dev']!=cfg['lan_interface']: raise ValueError('route is not on configured LAN interface')
    return route['prefsrc']

def agent(cfg):
    secret=token(cfg['token_file']); stop=threading.Event()
    for sig in (signal.SIGTERM,signal.SIGINT): signal.signal(sig,lambda *a:stop.set())
    if not cfg['registrar'].startswith('https://'): raise ValueError('HTTPS required')
    context=ssl.create_default_context(cafile=cfg.get('ca_file'))
    from .core import NoRedirect
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=context))
    def send(action):
        body=dict(version=1,installation=cfg['installation'],ipv4=address(cfg),port=cfg['model_port'],capabilities=cfg['capabilities'])
        req=urllib.request.Request(cfg['registrar']+'/api/v1/'+action,data=json.dumps(body).encode(),headers={'Authorization':'Bearer '+secret,'Content-Type':'application/json'})
        with opener.open(req,timeout=10) as response: response.read(8192)
    attempt=0
    while not stop.is_set():
        try:
            models('127.0.0.1',cfg['model_port']); send('register' if attempt else 'heartbeat'); attempt=0
            stop.wait(cfg['heartbeat'])
        except Exception:
            attempt+=1; print('registration unavailable; retrying',flush=True)
            stop.wait(random.uniform(1,min(30,2**min(attempt,5))))
    try: send('deregister')
    except Exception: print('deregistration unavailable; lease will expire',flush=True)

def main():
    p=argparse.ArgumentParser(); p.add_argument('role',choices=['agent','registrar']); p.add_argument('action',choices=['run','start','stop','status','doctor']); p.add_argument('--config',required=True); a=p.parse_args()
    if a.action in ('start','stop','status'):
        raise SystemExit(subprocess.call(['systemctl',a.action,'llama-node-agent' if a.role=='agent' else 'openclaw-llama-registrar']))
    cfg=load(a.config)
    if a.action=='doctor':
        token(cfg['token_file'])
        if a.role=='agent': print(address(cfg)); print(models('127.0.0.1',cfg['model_port']))
        else:
            from .core import command
            print(command(['--version'])); command(['config','validate']); print('configuration validated; verify RPC permissions and TLS before deployment')
        return
    os.umask(0o077)
    (agent if a.role=='agent' else serve)(cfg)
if __name__=='__main__': main()
