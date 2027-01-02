import unittest,tempfile,copy,json
from unittest.mock import patch
from autoreg.core import Registrar,Conflict,OpenClaw
class Backend:
    def __init__(self): self.values={'llama-laptop-other':{'keep':True}}; self.reject=False
    def read(self,p): return copy.deepcopy(self.values.get(p))
    def replace(self,p,old,new):
        if self.reject: raise RuntimeError('invalid config')
        if self.read(p)!=old: raise Conflict()
        if new is None: self.values.pop(p,None)
        else: self.values[p]=copy.deepcopy(new)
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.now=0; self.up=True; self.backend=Backend()
        self.cfg=dict(database=self.tmp.name+'/state.db',provider='llama-laptop',installation='test',ttl=120,failure_threshold=3,allowed_cidrs=['192.168.1.0/24'],allowed_ports=[8000],models={'qwen':dict(name='Qwen',context=32768,max_tokens=4096,vision_confirmed=True)})
        self.r=self.new(); self.body=dict(version=1,installation='test',ipv4='192.168.1.8',port=8000)
    def probe(self,*a):
        if not self.up: raise OSError()
        return ['qwen']
    def new(self): return Registrar(self.cfg,self.backend,self.probe,lambda:self.now)
    def register(self): self.r.request('register',self.body)
    def test_registration_idempotence_and_vision(self):
        self.register(); self.register(); self.assertEqual(len(self.backend.values),2); self.assertEqual(self.backend.read('llama-laptop')['models'][0]['input'],['text','image'])
    def test_ip_change(self):
        self.register(); self.body['ipv4']='192.168.1.9'; self.register(); self.assertIn('.9:',self.backend.read('llama-laptop')['baseUrl'])
    def test_switch_port_and_model_for_same_provider(self):
        self.cfg['allowed_ports'].append(8001)
        self.cfg['models']['looped']=dict(name='Qwen Looped',context=131072,max_tokens=4096)
        self.r.probe=lambda _ip,port: ['looped' if port==8001 else 'qwen']
        self.register()
        self.body.update(ipv4='192.168.1.112',port=8001)
        self.r.request('heartbeat',self.body)
        provider=self.backend.read('llama-laptop')
        self.assertEqual(provider['baseUrl'],'http://192.168.1.112:8001/v1')
        self.assertEqual([m['id'] for m in provider['models']],['looped'])
        self.assertEqual(provider['models'][0]['contextWindow'],131072)
        self.assertEqual(self.backend.read('llama-laptop-other'),{'keep':True})
    def test_health_loss_recovery(self):
        self.register(); self.up=False; self.r.tick(); self.assertIsNotNone(self.backend.read('llama-laptop')); self.r.tick(); self.r.tick(); self.assertIsNone(self.backend.read('llama-laptop')); self.up=True; self.r.tick(); self.assertIsNotNone(self.backend.read('llama-laptop'))
    def test_expiry_return_restart(self):
        self.register(); self.r=self.new(); self.now=121; self.r.tick(); self.assertIsNone(self.backend.read('llama-laptop')); self.register(); self.assertIsNotNone(self.backend.read('llama-laptop-other'))
    def test_rejection_preserves(self):
        self.register(); old=self.backend.read('llama-laptop'); self.backend.reject=True; self.body['ipv4']='192.168.1.9'
        with self.assertRaises(RuntimeError): self.register()
        self.assertEqual(old,self.backend.read('llama-laptop'))
    def test_manual_conflict(self):
        self.register(); self.backend.values['llama-laptop']['manual']=True
        with self.assertRaises(Conflict): self.r.request('deregister',self.body)
    def test_policy_identity_version(self):
        for k,v in [('ipv4','127.0.0.1'),('ipv4','169.254.169.254'),('port',80),('installation','evil'),('version',2)]:
            b=dict(self.body); b[k]=v
            with self.assertRaises(ValueError): self.r.request('register',b)
    def test_concurrency(self):
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(8) as pool: list(pool.map(lambda _:self.register(),range(20)))
        self.assertEqual(len(self.backend.values),2)
    def test_provider_is_one_path_component(self):
        for name in ('', 'models.providers.other', 'llama[0]', 'llama/remote', None):
            with self.subTest(name=name), self.assertRaises(ValueError):
                Registrar({**self.cfg,'provider':name},self.backend)


class GatewayPatchTests(unittest.TestCase):
    def test_exact_model_array_replacement_and_provider_deletion(self):
        backend=OpenClaw()
        original={'models':[{'id':'original'}]}
        replacement={'models':[{'id':'looped'}]}
        snapshot={'hash':'current','config':{'models':{'providers':{'llama-laptop':original}}}}
        for new in (replacement,None):
            with self.subTest(new=new), patch.object(backend,'snapshot',return_value=snapshot), patch.object(backend,'read',return_value=new), patch('autoreg.core.command') as cli:
                backend.replace('llama-laptop',original,new)
                dry,rpc,_=cli.call_args_list
                exact='models.providers.llama-laptop.models'
                dry_path=exact if new is not None else 'models.providers.llama-laptop'
                self.assertEqual(dry.args[0][-2:],['--replace-path',dry_path])
                raw=json.loads(rpc.args[0][4])
                self.assertEqual(raw['replacePaths'],[exact])
                self.assertEqual(raw['baseHash'],'current')
if __name__=='__main__': unittest.main()
