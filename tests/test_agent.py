import json
from http.server import BaseHTTPRequestHandler, HTTPServer
import threading
import unittest
from unittest.mock import patch

from autoreg.cli import active_endpoint, model_endpoints, registration_body


class AgentEndpoints(unittest.TestCase):
    def test_legacy_and_split_port(self):
        self.assertEqual(model_endpoints({'model_port': 8000}), [(8000, 8000)])
        self.assertEqual(model_endpoints({'model_port': 8001, 'probe_port': 18001}), [(8001, 18001)])

    def test_invalid_configuration(self):
        for cfg in ({}, {'endpoints': []}, {'endpoints': None}, {'endpoints': [8000]},
                    {'model_port': True}, {'model_port': 0}, {'model_port': 65536},
                    {'model_port': 8000, 'probe_port': '18001'},
                    {'model_port': 8000, 'endpoints': [{'model_port': 8001}]}):
            with self.subTest(cfg=cfg), self.assertRaises(ValueError):
                model_endpoints(cfg)

    def test_endpoint_switch_probes_loopback_but_announces_lan(self):
        cfg = {'installation': 'laptop', 'endpoints': [
            {'model_port': 8001, 'probe_port': 18001}, {'model_port': 8000},
        ]}
        local = {18001: ['qwen4-obliterated']}
        calls = []

        def probe(host, port):
            calls.append((host, port))
            if port not in local:
                raise ConnectionRefusedError()
            return local[port]

        endpoints = model_endpoints(cfg)
        selection = active_endpoint(endpoints, probe)
        self.assertEqual(selection, (8001, 18001, ['qwen4-obliterated']))
        with patch('autoreg.cli.address', return_value='192.168.1.112'):
            self.assertEqual(registration_body(cfg, 'heartbeat', selection[0]),
                             {'version': 1, 'installation': 'laptop', 'ipv4': '192.168.1.112', 'port': 8001})

        local.clear()
        local[8000] = ['qwen4-original']
        self.assertEqual(active_endpoint(endpoints, probe), (8000, 8000, ['qwen4-original']))
        self.assertEqual(calls, [('127.0.0.1', 18001), ('127.0.0.1', 18001), ('127.0.0.1', 8000)])
        local.clear()
        with self.assertRaises(OSError):
            active_endpoint(endpoints, probe)

    def test_deregister_does_not_read_route_or_probe(self):
        with patch('autoreg.cli.address', side_effect=AssertionError('unexpected route lookup')):
            self.assertEqual(registration_body({'installation': 'laptop'}, 'deregister'),
                             {'version': 1, 'installation': 'laptop'})

    def test_real_http_local_probe(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path != '/v1/models':
                    self.send_error(404)
                    return
                body = json.dumps({'data': [{'id': 'qwen4-obliterated'}]}).encode()
                self.send_response(200)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass

        with HTTPServer(('127.0.0.1', 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                port = server.server_address[1]
                self.assertEqual(active_endpoint([(8001, port)]), (8001, port, ['qwen4-obliterated']))
            finally:
                server.shutdown()
                thread.join()
