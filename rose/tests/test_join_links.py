"""Join links: /j/<room code> serves the interface, and anything else stays 404."""
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server


class JoinLinkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = tempfile.NamedTemporaryFile(suffix='.sqlite3', delete=False)
        cls.db.close()
        server.init_db(cls.db.name)
        cls.http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        cls.thread = threading.Thread(target=cls.http.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f'http://127.0.0.1:{cls.http.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        cls.thread.join()
        server.DB.close()
        Path(cls.db.name).unlink(missing_ok=True)

    def get(self, path):
        return urlopen(self.base + path, timeout=5)

    def test_join_link_serves_the_interface(self):
        with self.get('/j/ABCD2345') as response:
            self.assertEqual(response.status, 200)
            self.assertIn('text/html', response.headers['Content-Type'])
            body = response.read().decode()
        self.assertIn('id="launcher"', body)
        self.assertIn('/join-qr.js', body)

    def test_link_is_case_insensitive_and_tolerates_a_trailing_slash(self):
        for path in ('/j/abcd2345', '/j/ABCD2345/', '/j/abcd2345/'):
            with self.subTest(path=path), self.get(path) as response:
                self.assertEqual(response.status, 200)

    def test_invalid_codes_serve_no_interface(self):
        for path in ('/j/', '/j/ABCD234', '/j/ABCD23456', '/j/IIIIIIII',
                     '/j/ABCD2340', '/j/ABCD-345', '/j/../../server.py'):
            with self.subTest(path=path):
                with self.assertRaises(HTTPError) as caught:
                    self.get(path)
                self.assertEqual(caught.exception.code, 404)

    def test_join_script_is_served_with_the_game(self):
        with self.get('/join-qr.js') as response:
            self.assertIn('javascript', response.headers['Content-Type'])
            self.assertIn(b'RoseJoinQr', response.read())

    def test_health_reports_only_reachable_addresses(self):
        with self.get('/health') as response:
            payload = json.load(response)
        self.assertIsInstance(payload['addresses'], list)
        self.assertLessEqual(len(payload['addresses']), 3)
        self.assertTrue(all(not address.startswith('127.') for address in payload['addresses']))


if __name__ == '__main__':
    unittest.main()
