import argparse, json, os, stat, ssl, hmac, time, threading, signal, random, socket, socketserver, subprocess, urllib.request
from contextlib import contextmanager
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

class TLSHTTPServer(HTTPServer):
    def __init__(self,address,handler,context):
        self.tls_context=context
        super().__init__(address,handler)

    def get_request(self):
        conn,addr=super().get_request()
        try:
            conn.settimeout(5)
            # Set the timeout before wrap_socket starts the TLS handshake.
            return self.tls_context.wrap_socket(conn,server_side=True),addr
        except OSError:
            conn.close()
            raise

class TLSUnixHTTPServer(TLSHTTPServer):
    address_family=socket.AF_UNIX

    def server_bind(self):
        socketserver.TCPServer.server_bind(self)
        self.server_name='localhost'
        self.server_port=0

@contextmanager
def listener(cfg,handler,context):
    path=cfg.get('listen_unix')
    if path is None:
        with TLSHTTPServer((cfg['listen'],cfg['port']),handler,context) as server:
            yield server
        return
    import fcntl
    if not os.path.isabs(path) or 'listen' in cfg or 'port' in cfg:
        raise ValueError('listen_unix must be absolute and replaces listen/port')
    flags=os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW
    with os.fdopen(os.open(path+'.lock',flags,0o600),'r+b') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        if os.path.lexists(path):
            if not stat.S_ISSOCK(os.lstat(path).st_mode): raise ValueError('refusing to remove non-socket path')
            os.unlink(path)
        with TLSUnixHTTPServer(path,handler,context) as server:
            os.chmod(path,0o600)
            try: yield server
            finally: os.unlink(path)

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
    context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); context.minimum_version=ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cfg['tls_cert'],cfg['tls_key'])
    with listener(cfg,Handler,context) as server:
        server.last_request=0
        threading.Thread(target=monitor,daemon=True).start()
        server.serve_forever()

def address(cfg):
    routes=json.loads(subprocess.check_output(['ip','-j','route','get',cfg['nas_lan_ipv4']],text=True))
    route=routes[0]
    if route['dev']!=cfg['lan_interface']: raise ValueError('route is not on configured LAN interface')
    return route['prefsrc']

def model_endpoints(cfg):
    configured=cfg.get('endpoints')
    if 'endpoints' in cfg:
        if 'model_port' in cfg or 'probe_port' in cfg:
            raise ValueError('use endpoints or model_port/probe_port, not both')
        if not isinstance(configured,list) or not configured:
            raise ValueError('endpoints must be a non-empty list')
    else:
        configured=[{'model_port':cfg.get('model_port'),'probe_port':cfg.get('probe_port',cfg.get('model_port'))}]
    result=[]
    for endpoint in configured:
        if not isinstance(endpoint,dict): raise ValueError('invalid endpoint')
        port=endpoint.get('model_port')
        probe_port=endpoint.get('probe_port',port)
        if any(type(p) is not int or not 1<=p<=65535 for p in (port,probe_port)):
            raise ValueError('model_port and probe_port must be TCP ports')
        result.append((port,probe_port))
    return result

def active_endpoint(endpoints,probe=models):
    for port,probe_port in endpoints:
        try: return port,probe_port,probe('127.0.0.1',probe_port)
        except (OSError,ValueError,TypeError,KeyError): pass
    raise OSError('no active local model endpoint')

def registration_body(cfg,action,port=None):
    body=dict(version=1,installation=cfg['installation'])
    if action!='deregister':
        body.update(ipv4=address(cfg),port=port)
        if 'capabilities' in cfg: body['capabilities']=cfg['capabilities']
    return body

def agent(cfg):
    endpoints=model_endpoints(cfg)
    secret=token(cfg['token_file']); stop=threading.Event()
    for sig in (signal.SIGTERM,signal.SIGINT): signal.signal(sig,lambda *a:stop.set())
    if not cfg['registrar'].startswith('https://'): raise ValueError('HTTPS required')
    context=ssl.create_default_context(cafile=cfg.get('ca_file'))
    from .core import NoRedirect
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=context))
    def send(action,port=None):
        body=registration_body(cfg,action,port)
        req=urllib.request.Request(cfg['registrar']+'/api/v1/'+action,data=json.dumps(body).encode(),headers={'Authorization':'Bearer '+secret,'Content-Type':'application/json'})
        with opener.open(req,timeout=10) as response: response.read(8192)
    attempt=0
    while not stop.is_set():
        try:
            port,_,_=active_endpoint(endpoints)
            send('register' if attempt else 'heartbeat',port); attempt=0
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
        if a.role=='agent':
            port,probe_port,ids=active_endpoint(model_endpoints(cfg))
            print(json.dumps(dict(ipv4=address(cfg),model_port=port,probe_port=probe_port,models=ids)))
        else:
            from .core import command
            print(command(['--version'])); command(['config','validate']); print('configuration validated; verify RPC permissions and TLS before deployment')
        return
    os.umask(0o077)
    (agent if a.role=='agent' else serve)(cfg)
if __name__=='__main__': main()
