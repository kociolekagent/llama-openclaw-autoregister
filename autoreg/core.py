import json, re, subprocess, sqlite3, threading, time, ipaddress, urllib.request

class Conflict(Exception): pass

def command(args, data=None):
    p = subprocess.run(['openclaw', *args], input=data, text=True, capture_output=True, timeout=45)
    if p.returncode: raise RuntimeError('OpenClaw rejected operation')
    return json.loads(p.stdout) if p.stdout.strip().startswith('{') else p.stdout

class OpenClaw:
    def snapshot(self):
        return command(['gateway','call','config.get','--params','{}','--json'])
    def read(self, provider):
        return self.snapshot()['config'].get('models',{}).get('providers',{}).get(provider)
    def replace(self, provider, old, new):
        snap = self.snapshot()
        if snap['config'].get('models',{}).get('providers',{}).get(provider) != old: raise Conflict('provider changed')
        path = 'models.providers.'+provider
        # OpenClaw requires the exact array path, even when deleting its provider.
        replace_path = path+'.models'
        patch = {'models':{'providers':{provider:new}}}
        # The CLI dry-run requires the replace path to exist in the patch itself;
        # for removal, the provider is null, so it has no nested models field.
        dry_path = path if new is None else replace_path
        command(['config','patch','--stdin','--dry-run','--replace-path',dry_path],json.dumps(patch))
        command(['gateway','call','config.patch','--params',json.dumps({'raw':json.dumps(patch),'baseHash':snap['hash'],'replacePaths':[replace_path],'response':'summary'}),'--json'])
        command(['config','validate'])
        if self.read(provider) != new: raise Conflict('verification failed')

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): raise ValueError('redirect forbidden')

def models(ip, port):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    with opener.open(f'http://{ip}:{port}/v1/models',timeout=3) as r:
        raw=r.read(65537)
    if len(raw)>65536: raise ValueError('response too large')
    ids=[m['id'] for m in json.loads(raw)['data']]
    if not ids or len(ids)>32 or any(not isinstance(i,str) or not 0<len(i)<=200 for i in ids): raise ValueError('invalid models')
    return ids

class Registrar:
    def __init__(self,cfg,backend=None,probe=models,clock=time.time):
        if not isinstance(cfg.get('provider'),str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}',cfg['provider']):
            raise ValueError('provider must be a simple identifier')
        self.cfg,self.backend,self.probe,self.clock=cfg,backend or OpenClaw(),probe,clock
        self.lock=threading.RLock()
        self.db=sqlite3.connect(cfg['database'],check_same_thread=False)
        self.db.execute('CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY, body TEXT)')
        row=self.db.execute('SELECT body FROM state WHERE id=1').fetchone()
        self.state=json.loads(row[0]) if row else {'owned':None,'pending':None,'lease':None,'errors':0,'failures':0,'last_success':None}
    def save(self):
        self.db.execute('INSERT OR REPLACE INTO state VALUES(1,?)',(json.dumps(self.state),)); self.db.commit()
    def sync(self,value):
        p=self.cfg['provider']; current=self.backend.read(p)
        pending=self.state['pending']
        if pending is not None:
            if current==pending['value']: self.state['owned']=current
            elif current!=self.state['owned']: raise Conflict('pending conflict')
            self.state['pending']=None; self.save()
        if current!=self.state['owned']: raise Conflict('manual provider edit; refusing overwrite')
        if current==value: return
        self.state['pending']={'value':value}; self.save()
        self.backend.replace(p,current,value)
        self.state['owned']=value; self.state['pending']=None; self.save()
    def request(self,action,body):
        with self.lock:
            if body.get('version')!=1 or body.get('installation')!=self.cfg['installation']: raise ValueError('identity or version')
            if action=='deregister':
                self.sync(None); self.state['lease']=None; self.save(); return
            if action not in ('register','heartbeat'): raise ValueError('action')
            ip=ipaddress.IPv4Address(body['ipv4'])
            if ip.is_loopback or ip.is_multicast or ip.is_unspecified or ip.is_link_local or not any(ip in ipaddress.ip_network(n) for n in self.cfg['allowed_cidrs']): raise ValueError('network policy')
            if type(body['port']) is not int or body['port'] not in self.cfg['allowed_ports']: raise ValueError('port policy')
            ids=self.probe(str(ip),body['port'])
            limits=self.cfg['models']
            if any(i not in limits for i in ids): raise ValueError('unknown model')
            entries=[]
            api='openai-completions'
            for i in ids:
                m=limits[i]
                # OpenClaw materializes these defaults in config.get. Include them
                # explicitly so the ownership check still compares the complete provider.
                entries.append(dict(id=i,name=m['name'],contextWindow=m['context'],maxTokens=m['max_tokens'],api=api,reasoning=m.get('reasoning',False),input=['text','image'] if m.get('vision_confirmed',False) else ['text'],cost=dict(input=0,output=0,cacheRead=0,cacheWrite=0)))
            value=dict(baseUrl=f'http://{ip}:{body["port"]}/v1',api=api,models=entries)
            self.sync(value)
            self.state.update(lease={'expires':self.clock()+self.cfg['ttl'],'ipv4':str(ip),'port':body['port'],'value':value},failures=0,last_success=self.clock()); self.save()
    def tick(self):
        with self.lock:
            try:
                lease=self.state['lease']
                if not lease:
                    if self.state['pending'] is not None: self.sync(None)
                    return
                if self.clock()>=lease['expires']:
                    self.sync(None); self.state['lease']=None
                else:
                    try:
                        ids=self.probe(lease['ipv4'],lease['port'])
                        if set(ids)!=set(m['id'] for m in lease['value']['models']): raise ValueError('catalog changed')
                    except Exception:
                        self.state['failures']+=1
                        if self.state['failures']>=self.cfg['failure_threshold']: self.sync(None)
                    else:
                        self.state.update(failures=0,last_success=self.clock()); self.sync(lease['value'])
            except Exception: self.state['errors']+=1
            self.save()
