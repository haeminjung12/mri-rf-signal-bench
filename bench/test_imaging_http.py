"""Check the geometry accepted by the page's actual acquisition endpoint."""
import json
from http.server import ThreadingHTTPServer
from threading import Thread
from unittest import TestCase
from urllib.request import Request, urlopen

from serve import Bench
from test_imaging import fixture


class ImagingEndpointTests(TestCase):
    def test_phase_encoding_accepts_class_and_oblique_experiments(self):
        with ThreadingHTTPServer(('127.0.0.1', 0), Bench) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                for excitation in ('volume', 'slice'):
                    with self.subTest(excitation=excitation):
                        body = fixture('phaseEncoding', 'acquire')
                        body['spatial'].update(excitation=excitation, gx=3, gy=4, gz=0)
                        request = Request(f'http://127.0.0.1:{server.server_port}/imaging',
                                          data=json.dumps(body).encode(),
                                          headers={'Content-Type': 'application/json'})
                        with urlopen(request, timeout=10) as response:
                            result = json.load(response)
                        self.assertEqual(result['excitation'], excitation)
                        self.assertEqual(result['records'][0][1], result['echo'])
            finally:
                server.shutdown()
                thread.join()
