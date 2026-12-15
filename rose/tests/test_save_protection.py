"""Rose save protection: startup copies, damage checks, download and restore."""
import ipaddress
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import save_guard
import server

ROOT = Path(__file__).resolve().parents[1]
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
CONTENT_TYPE = 'application/vnd.sqlite3'
BACKUP_NAME = r'^worlds-\d{4}-\d{2}-\d{2}-\d{6}(-\d+)?\.sqlite3$'
DOWNLOAD_NAME = r'^attachment; filename="Rose-save-copy-\d{4}-\d{2}-\d{2}-\d{6}(-\d+)?\.sqlite3"$'


def make_db(path, rows, table=True):
    connection = sqlite3.connect(str(path))
    try:
        if table:
            connection.execute('CREATE TABLE worlds (code TEXT PRIMARY KEY, state TEXT NOT NULL)')
            connection.executemany('INSERT INTO worlds VALUES (?,?)', rows)
        else:
            connection.execute('CREATE TABLE notes (text TEXT)')
        connection.commit()
    finally:
        connection.close()


def saved_world(code, **fields):
    record = {'game': 'Rose', 'engine_schema': 1, 'code': code, 'players': [], 'cells': {}}
    record.update(fields)
    return json.dumps(record)


def free_port():
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        return probe.getsockname()[1]


def lan_addresses():
    found = []
    for value in server.host_addresses():
        try:
            address = ipaddress.ip_address(value)
        except ValueError:
            continue
        if address.version == 4 and not address.is_loopback:
            found.append(value)
    return found


class SaveGuardStorageTests(unittest.TestCase):
    def tearDown(self):
        try:
            server.DB.close()
        except (AttributeError, sqlite3.Error):
            pass

    def create_world(self, seed='save-guard'):
        with server.LOCK:
            return server.request(dict(op='create', name='Host', build='Surveyor', seed=seed, layout='legacy'))

    def test_start_database_makes_a_dated_copy_on_each_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'worlds.sqlite3'
            try:
                server.init_db(str(db))
                created = self.create_world('first-start')
                server.DB.close()
                first = server.start_database(str(db))
                self.assertIsInstance(first, Path)
                self.assertTrue(first.is_file())
                self.assertEqual(first.parent, (Path(tmp) / 'backups').resolve())
                self.assertRegex(first.name, BACKUP_NAME)
                self.assertEqual(save_guard.inspect_file(first), 1)
                connection = sqlite3.connect(str(first))
                try:
                    rows = connection.execute('SELECT code, state FROM worlds').fetchall()
                finally:
                    connection.close()
                self.assertEqual([row[0] for row in rows], [created['code']])
                self.assertEqual(json.loads(rows[0][1])['seed'], 'first-start')
                server.DB.close()
                second = server.start_database(str(db))
                self.assertNotEqual(second, first)
                self.assertTrue(first.is_file() and second.is_file())
                self.assertEqual(list((Path(tmp) / 'backups').glob('.*.tmp')), [])
            finally:
                server.DB.close()

    def test_dated_copies_never_overwrite_within_one_second(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'worlds.sqlite3'
            make_db(db, [])
            connection = sqlite3.connect(str(db))
            try:
                first = save_guard.copy_connection(connection, str(db), moment=1700000000)
                second = save_guard.copy_connection(connection, str(db), moment=1700000000)
            finally:
                connection.close()
            self.assertNotEqual(first, second)
            self.assertTrue(first.name.endswith('.sqlite3'))
            self.assertTrue(second.name.endswith('-2.sqlite3'))
            self.assertTrue(first.is_file() and second.is_file())

    def test_memory_database_skips_the_startup_copy(self):
        self.assertIsNone(server.start_database(':memory:'))

    def test_file_copy_keeps_damaged_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'worlds.sqlite3'
            db.write_bytes(b'damaged bytes')
            copy = save_guard.copy_file(str(db), label=save_guard.BEFORE_RESTORE, moment=1700000000)
            self.assertRegex(copy.name, r'^worlds-before-restore-\d{4}-\d{2}-\d{2}-\d{6}\.sqlite3$')
            self.assertEqual(copy.read_bytes(), b'damaged bytes')
            self.assertEqual(list((Path(tmp) / 'backups').glob('.*.tmp')), [])

    def test_damaged_database_gives_a_clear_message_and_stays_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'worlds.sqlite3'
            damaged = b'this is not a SQLite database' * 100
            db.write_bytes(damaged)
            with self.assertRaises(save_guard.SaveError) as raised:
                server.init_db(str(db))
            message = str(raised.exception)
            self.assertIn(str(db), message)
            self.assertIn('not a SQLite database', message)
            self.assertIn('did not start', message)
            self.assertIn('backups', message)
            self.assertEqual(db.read_bytes(), damaged)

    def test_corrupt_page_and_bad_world_rows_are_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            big = root / 'big.sqlite3'
            make_db(big, [(f'COD{i:05d}', saved_world(f'COD{i:05d}', notes='x' * 1800)) for i in range(100)])
            data = bytearray(big.read_bytes())
            data[4096:4296] = b'\xff' * 200
            corrupt = root / 'corrupt.sqlite3'
            corrupt.write_bytes(data)
            with self.assertRaises(save_guard.SaveError) as raised:
                save_guard.inspect_file(corrupt)
            self.assertRegex(str(raised.exception), r'integrity check|damaged')
            for rows, expected in (
                ([('BADCODE1', '{not json')], 'not valid JSON'),
                ([('STEMDB01', saved_world('STEMDB01', game='Stem', engine_schema=2))], 'not a Rose engine save'),
                ([('AAAA2345', saved_world('BBBB2345'))], 'does not match its room code'),
                ([('MISSING1', saved_world('MISSING1', players=None))], 'missing its saved players or field'),
                ([('BADFIELD1', saved_world('BADFIELD1', cells={'0,0': 1}))], 'damaged field record'),
                ([('BADPLYR1', saved_world('BADPLYR1', players=[{'id': 'x'}]))], 'damaged player record'),
            ):
                db = root / (rows[0][0] + '.sqlite3')
                make_db(db, rows)
                before = db.read_bytes()
                with self.assertRaises(save_guard.SaveError) as bad:
                    server.init_db(str(db))
                message = str(bad.exception)
                self.assertIn(rows[0][0], message)
                self.assertIn(expected, message)
                self.assertIn('did not start', message)
                self.assertEqual(db.read_bytes(), before)
            no_table = root / 'no-table.sqlite3'
            make_db(no_table, [], table=False)
            with self.assertRaises(save_guard.SaveError) as missing:
                save_guard.inspect_file(no_table)
            self.assertIn('no Rose saved-worlds table', str(missing.exception))
            self.assertEqual(save_guard.inspect_file(big), 100)

    def test_cli_refuses_damaged_database_with_clear_exit_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'worlds.sqlite3'
            damaged = b'garbage bytes' * 100
            db.write_bytes(damaged)
            result = subprocess.run(
                [sys.executable, str(ROOT / 'server.py'), '--db', str(db), '--no-browser',
                 '--port', str(free_port())],
                capture_output=True, text=True, timeout=30,
                env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'},
            )
            output = result.stdout + result.stderr
            self.assertNotEqual(result.returncode, 0, output)
            self.assertIn('saved-worlds database', output)
            self.assertIn('did not start', output)
            self.assertIn('backups', output)
            self.assertNotIn('Traceback', output)
            self.assertEqual(db.read_bytes(), damaged)


class SaveGuardHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        cls.db = str(cls.dir / 'worlds.sqlite3')
        server.init_db(cls.db)
        cls.http = server.ThreadingHTTPServer(('', 0), server.Handler)
        cls.thread = threading.Thread(target=cls.http.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f'http://127.0.0.1:{cls.http.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        cls.thread.join()
        server.DB.close()
        cls.tmp.cleanup()

    def setUp(self):
        server.DB.close()
        for pattern in ['worlds.sqlite3*', '.rose-restore-*', '.rose-copy-*']:
            for path in self.dir.glob(pattern):
                path.unlink()
        shutil.rmtree(self.dir / 'backups', ignore_errors=True)
        server.init_db(self.db)
        server.ACTIVE.clear()

    def tearDown(self):
        server.ACTIVE.clear()

    def send(self, method, url, data=None, headers=None, timeout=10):
        request = urllib.request.Request(url, data=data, method=method, headers=dict(headers or {}))
        return OPENER.open(request, timeout=timeout)

    def refused(self, method, url, data=None, headers=None, timeout=10):
        with self.assertRaises(urllib.error.HTTPError) as raised:
            self.send(method, url, data, headers, timeout)
        exc = raised.exception
        try:
            return exc.code, json.loads(exc.read())
        finally:
            exc.close()

    def create(self, name='Host', seed='save-guard'):
        with server.LOCK:
            return server.request(dict(op='create', name=name, build='Surveyor', seed=seed, layout='legacy'))

    def state(self, who):
        with server.LOCK:
            return server.request(dict(**who, op='state'))

    def download(self):
        with self.send('GET', self.base + '/save-copy') as response:
            return response.read(), {'Content-Type': response.headers['Content-Type'],
                                     'Content-Disposition': response.headers['Content-Disposition'],
                                     'Cache-Control': response.headers['Cache-Control']}

    def test_save_protection_guide_is_served(self):
        with self.send('GET', self.base + '/save-protection-guide.txt') as response:
            self.assertEqual(response.status, 200)
            self.assertIn('text/plain', response.headers['Content-Type'])
            page = response.read().decode('utf-8')
        self.assertIn('Dated startup copy', page)
        self.assertIn('Same-computer rule', page)

    def test_download_returns_a_checked_dated_sqlite_copy(self):
        created = self.create()
        current = self.state(created)
        body, headers = self.download()
        self.assertEqual(headers['Content-Type'], CONTENT_TYPE)
        self.assertRegex(headers['Content-Disposition'], DOWNLOAD_NAME)
        self.assertEqual(headers['Cache-Control'], 'no-store')
        copy = self.dir / 'download.sqlite3'
        copy.write_bytes(body)
        self.assertEqual(save_guard.inspect_file(copy), 1)
        connection = sqlite3.connect(str(copy))
        try:
            rows = connection.execute('SELECT code, state FROM worlds').fetchall()
        finally:
            connection.close()
        self.assertEqual([row[0] for row in rows], [created['code']])
        saved = json.loads(rows[0][1])
        self.assertEqual(saved['revision'], current['revision'])
        self.assertEqual(saved['seed'], 'save-guard')
        self.assertEqual(list(self.dir.glob('.rose-copy-*')), [])

    def test_restore_replaces_worlds_keeps_safety_copy_and_refuses_bad_files(self):
        created = self.create('Host', 'restore-me')
        original = self.state(created)
        old_copy, _ = self.download()
        with server.LOCK:
            server.request(dict(code=created['code'], token=created['token'], op='join',
                                name='Guest', build='Artisan'))
        changed = self.state(created)
        self.assertGreater(changed['revision'], original['revision'])
        self.assertEqual(len(changed['players']), 2)
        extra = self.create('Other', 'second-world')
        with self.send('POST', self.base + '/save-restore', old_copy, {'Content-Type': CONTENT_TYPE}) as response:
            self.assertEqual(response.status, 200)
            result = json.load(response)
        self.assertEqual(result['restored'], True)
        self.assertEqual(result['worlds'], 1)
        self.assertRegex(result['safety_copy'], r'^worlds-before-restore-\d{4}-\d{2}-\d{2}-\d{6}(-\d+)?\.sqlite3$')
        self.assertEqual(server.ACTIVE, {})
        safety = self.dir / 'backups' / result['safety_copy']
        self.assertTrue(safety.is_file())
        self.assertEqual(save_guard.inspect_file(safety), 2)
        restored = self.state(created)
        self.assertEqual(restored['revision'], original['revision'])
        self.assertEqual(restored['players'], original['players'])
        with self.assertRaises(ValueError) as missing:
            with server.LOCK:
                server.fetch(extra['code'])
        self.assertIn('World not found', str(missing.exception))
        self.assertEqual(list(self.dir.glob('.rose-restore-*')), [])
        request = urllib.request.Request(self.base + '/api', data=json.dumps({**created, 'op': 'state'}).encode(),
                                         headers={'Content-Type': 'application/json'}, method='POST')
        with OPENER.open(request, timeout=5) as response:
            served = json.load(response)
        self.assertEqual(served['revision'], original['revision'])
        self.assertEqual(served['code'], created['code'])

    def test_restore_replaces_a_damaged_live_database(self):
        created = self.create('Host', 'damaged-live')
        original = self.state(created)
        good, _ = self.download()
        with server.LOCK:
            server.DB.execute('INSERT OR REPLACE INTO worlds VALUES (?,?)', ('BADROW22', '{not json'))
            server.DB.commit()
        with self.assertRaises(save_guard.SaveError):
            save_guard.inspect_file(self.db)
        with self.send('POST', self.base + '/save-restore', good, {'Content-Type': CONTENT_TYPE}) as response:
            self.assertEqual(response.status, 200)
            result = json.load(response)
        self.assertEqual(result['worlds'], 1)
        self.assertRegex(result['safety_copy'], r'^worlds-before-restore-\d{4}-\d{2}-\d{2}-\d{6}(-\d+)?\.sqlite3$')
        safety = self.dir / 'backups' / result['safety_copy']
        self.assertTrue(safety.is_file())
        connection = sqlite3.connect(str(safety))
        try:
            codes = sorted(row[0] for row in connection.execute('SELECT code FROM worlds'))
        finally:
            connection.close()
        self.assertEqual(codes, sorted([created['code'], 'BADROW22']))
        restored = self.state(created)
        self.assertEqual(restored['revision'], original['revision'])
        self.assertEqual(save_guard.inspect_file(self.db), 1)
        self.assertEqual(list(self.dir.glob('.rose-restore-*')), [])

    def test_bad_save_copies_are_refused_without_changing_worlds(self):
        created = self.create()
        before = self.state(created)
        good, _ = self.download()
        root = self.dir / 'bad'
        root.mkdir()
        make_db(root / 'no-table.sqlite3', [], table=False)
        make_db(root / 'bad-json.sqlite3', [('BADCODE1', '{broken')])
        make_db(root / 'foreign.sqlite3', [('STEMDB01', saved_world('STEMDB01', game='Stem', engine_schema=2))])
        make_db(root / 'wrong-code.sqlite3', [('AAAA2345', saved_world('BBBB2345'))])
        make_db(root / 'missing.sqlite3', [('MISSING1', saved_world('MISSING1', cells=None))])
        make_db(root / 'bad-field.sqlite3', [('BADFIELD1', saved_world('BADFIELD1', cells={'0,0': 1}))])
        payloads = [
            (b'not a sqlite database' * 20, 'not a SQLite database'),
            ((root / 'no-table.sqlite3').read_bytes(), 'no Rose saved-worlds table'),
            ((root / 'bad-json.sqlite3').read_bytes(), 'BADCODE1'),
            ((root / 'foreign.sqlite3').read_bytes(), 'not a Rose engine save'),
            ((root / 'wrong-code.sqlite3').read_bytes(), 'does not match its room code'),
            ((root / 'missing.sqlite3').read_bytes(), 'missing its saved players or field'),
            ((root / 'bad-field.sqlite3').read_bytes(), 'damaged field record'),
        ]
        for payload, expected in payloads:
            code, body = self.refused('POST', self.base + '/save-restore', payload, {'Content-Type': CONTENT_TYPE})
            self.assertEqual(code, 400, body)
            self.assertIn('cannot be restored', body['error'])
            self.assertIn(expected, body['error'])
        self.assertFalse((self.dir / 'backups').exists())
        self.assertEqual(list(self.dir.glob('.rose-restore-*')), [])
        after = self.state(created)
        self.assertEqual(after['revision'], before['revision'])
        self.assertEqual(save_guard.inspect_file(self.db), 1)

    def test_upload_limits_content_type_and_origin_refusals(self):
        created = self.create()
        before = self.state(created)
        good, _ = self.download()
        code, body = self.refused('POST', self.base + '/save-restore', json.dumps({'copy': 'text'}).encode(),
                                  {'Content-Type': 'application/json'})
        self.assertEqual(code, 400)
        self.assertIn('save copy file', body['error'])
        code, body = self.refused('POST', self.base + '/save-restore', b'', {'Content-Type': CONTENT_TYPE})
        self.assertEqual(code, 400)
        self.assertIn('128 MiB', body['error'])
        code, body = self.refused('POST', self.base + '/save-restore', good,
                                  {'Content-Type': CONTENT_TYPE, 'Origin': 'http://other.example'})
        self.assertEqual(code, 400)
        self.assertIn('Cross-origin actions are not accepted.', body['error'])
        with socket.create_connection(('127.0.0.1', self.http.server_port), timeout=5) as raw:
            raw.sendall((f'POST /save-restore HTTP/1.0\r\nHost: 127.0.0.1:{self.http.server_port}\r\n'
                         f'Content-Type: {CONTENT_TYPE}\r\nContent-Length: 150000000\r\n\r\n').encode('ascii'))
            raw.settimeout(5)
            chunks = []
            while True:
                try:
                    chunk = raw.recv(4096)
                except socket.timeout:
                    self.fail('The host waited for an oversized body instead of refusing it.')
                if not chunk:
                    break
                chunks.append(chunk)
        raw_response = b''.join(chunks)
        self.assertIn(b'400', raw_response.split(b'\r\n', 1)[0], raw_response[:200])
        self.assertIn(b'128 MiB', raw_response)
        self.assertEqual(self.state(created)['revision'], before['revision'])
        self.assertEqual(save_guard.inspect_file(self.db), 1)
        self.assertFalse((self.dir / 'backups').exists())

    def test_lan_address_cannot_download_or_restore_save_copy(self):
        addresses = lan_addresses()
        if not addresses:
            self.skipTest('This machine has no non-loopback IPv4 address.')
        created = self.create()
        before = self.state(created)
        good, _ = self.download()
        failures = []
        for address in addresses:
            origin = f'http://{address}:{self.http.server_port}'
            try:
                with OPENER.open(origin + '/health', timeout=5) as response:
                    self.assertEqual(json.load(response)['game'], 'Rose')
            except (urllib.error.URLError, OSError) as exc:
                failures.append(f'{address}: host unreachable: {exc}')
                continue
            code, body = self.refused('GET', origin + '/save-copy')
            self.assertEqual(code, 403, f'{address}: {body!r}')
            self.assertEqual(body['error'], save_guard.SAME_COMPUTER)
            code, body = self.refused('POST', origin + '/save-restore', good,
                                      {'Content-Type': CONTENT_TYPE, 'Origin': origin})
            self.assertEqual(code, 403, f'{address}: {body!r}')
            self.assertEqual(body['error'], save_guard.SAME_COMPUTER)
            self.assertEqual(self.state(created)['revision'], before['revision'])
            self.assertEqual(save_guard.inspect_file(self.db), 1)
            return
        self.fail('No non-loopback address reached the host: ' + '; '.join(failures))


if __name__ == '__main__':
    unittest.main()
