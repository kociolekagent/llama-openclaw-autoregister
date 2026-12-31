import shutil
import socket
import ssl
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler
from pathlib import Path

from autoreg.cli import TLSHTTPServer, listener


@unittest.skipUnless(shutil.which('openssl'), 'requires openssl for an ephemeral test certificate')
class RegistrarTLS(unittest.TestCase):
    def test_https_with_verified_certificate_and_bounded_handshake(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(204)
                self.end_headers()

            def log_message(self, *_):
                pass

        with tempfile.TemporaryDirectory() as work:
            cert = str(Path(work) / 'cert.pem')
            key = str(Path(work) / 'key.pem')
            subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes',
                            '-keyout', key, '-out', cert, '-days', '1', '-subj', '/CN=localhost',
                            '-addext', 'subjectAltName=DNS:localhost'],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(cert, key)
            timeouts = []

            class TrackingContext:
                def wrap_socket(self, conn, **kwargs):
                    timeouts.append(conn.gettimeout())
                    return context.wrap_socket(conn, **kwargs)

            with TLSHTTPServer(('127.0.0.1', 0), Handler, TrackingContext()) as server:
                thread = threading.Thread(target=server.serve_forever)
                thread.start()
                try:
                    url = f'https://localhost:{server.server_address[1]}/healthz'
                    untrusted = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                                           urllib.request.HTTPSHandler(context=ssl.create_default_context()))
                    with self.assertRaises(urllib.error.URLError):
                        untrusted.open(url, timeout=3)
                    trusted = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                                         urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=cert)))
                    with trusted.open(url, timeout=3) as response:
                        self.assertEqual(response.status, 204)
                    self.assertEqual(timeouts, [5.0, 5.0])
                finally:
                    server.shutdown()
                    thread.join()

            unix_path = str(Path(work) / 'registrar.sock')
            with listener({'listen_unix': unix_path}, Handler, context) as server:
                self.assertEqual(Path(unix_path).stat().st_mode & 0o777, 0o600)
                thread = threading.Thread(target=server.serve_forever)
                thread.start()
                try:
                    client_context = ssl.create_default_context(cafile=cert)
                    raw = socket.socket(socket.AF_UNIX)
                    raw.settimeout(3)
                    raw.connect(unix_path)
                    with client_context.wrap_socket(raw, server_hostname='localhost') as client:
                        client.sendall(b'GET /healthz HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n')
                        with client.makefile('rb') as response:
                            self.assertIn(b'204', response.readline())
                finally:
                    server.shutdown()
                    thread.join()
            self.assertFalse(Path(unix_path).exists())
