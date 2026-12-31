"""Exercise registrar ownership against a disposable, real OpenClaw Gateway.

Run only where `openclaw` points to a staging Gateway with separate state.
The model probe is simulated; all config.get/config.patch calls are real.
"""

import argparse
import tempfile
import time
import uuid
from pathlib import Path

from autoreg.core import OpenClaw, Registrar, command


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--disposable-gateway', action='store_true', required=True)
    parser.parse_args()

    gateway = OpenClaw()
    snapshot = gateway.snapshot()
    assert snapshot['hash'] and isinstance(snapshot['config'], dict)
    before = snapshot['config']
    existing = before.get('models', {}).get('providers', {})
    default_model = before.get('agents', {}).get('defaults', {}).get('model')
    provider = 'autoreg-e2e-' + uuid.uuid4().hex[:8]
    obliterated_id = '/srv/llm/models/qwen4-obliterated-00001-of-00003.gguf'
    catalog = {('192.168.65.10', 8001): [obliterated_id]}
    now = [0]

    def probe(ip, port):
        if (ip, port) not in catalog:
            raise ConnectionRefusedError('simulated laptop offline')
        return catalog[(ip, port)]

    def unchanged():
        after = gateway.snapshot()['config']
        providers = dict(after.get('models', {}).get('providers', {}))
        providers.pop(provider, None)
        assert providers == existing
        assert after.get('agents', {}).get('defaults', {}).get('model') == default_model

    def runtime_models(expected):
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            reply = command(['gateway', 'call', 'models.list', '--params', '{}', '--json'])
            ids = {m['id'] for m in reply['models'] if m.get('provider') == provider}
            if ids == expected:
                return
            time.sleep(2)
        raise AssertionError(f'models.list did not converge: {ids!r}, expected {expected!r}')

    with tempfile.TemporaryDirectory() as work:
        cfg = {'database': str(Path(work) / 'state.db'), 'provider': provider, 'installation': 'staging',
               'allowed_cidrs': ['192.168.65.0/24'], 'allowed_ports': [8000, 8001],
               'ttl': 30, 'failure_threshold': 3,
               'models': {'qwen4-original': {'name': 'Original', 'context': 163840, 'max_tokens': 4096},
                          obliterated_id: {'name': 'Obliterated', 'context': 131072, 'max_tokens': 4096}}}
        r = Registrar(cfg, backend=gateway, probe=probe, clock=lambda: now[0])
        body = {'version': 1, 'installation': 'staging', 'ipv4': '192.168.65.10', 'port': 8001}
        r.request('register', body)
        assert gateway.read(provider)['models'][0]['contextWindow'] == 131072
        unchanged()
        runtime_models({obliterated_id})
        print('register + models.list OK', flush=True)

        catalog.clear()
        catalog['192.168.65.11', 8000] = ['qwen4-original']
        body.update(ipv4='192.168.65.11', port=8000)
        r.request('heartbeat', body)
        current = gateway.read(provider)
        assert current['baseUrl'] == 'http://192.168.65.11:8000/v1'
        assert [m['id'] for m in current['models']] == ['qwen4-original']
        unchanged()
        runtime_models({'qwen4-original'})
        print('model + DHCP change + models.list OK', flush=True)

        catalog.clear()
        for _ in range(2):
            r.tick()
            assert gateway.read(provider) is not None
        r.tick()
        assert gateway.read(provider) is None
        unchanged()
        runtime_models(set())
        print('offline removal + models.list OK', flush=True)

        catalog['192.168.65.11', 8000] = ['qwen4-original']
        r.request('register', body)
        assert gateway.read(provider) is not None
        now[0] = 31
        r.tick()
        assert gateway.read(provider) is None
        unchanged()
        runtime_models(set())
        print('TTL expiry despite healthy HTTP OK', flush=True)

        r.request('register', body)
        r.request('deregister', {'version': 1, 'installation': 'staging'})
        assert gateway.read(provider) is None
        unchanged()
        runtime_models(set())
        print('graceful deregistration OK', flush=True)
        r.db.close()


if __name__ == '__main__':
    main()
