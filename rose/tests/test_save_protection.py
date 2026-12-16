"""Rose save protection: startup copies, damage checks, download and restore."""
import contextlib
import io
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
import time
import unittest
from unittest import mock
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
        server.RECOVERY = None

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

    def test_timed_backup_makes_a_checked_copy_while_running_and_skips_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'worlds.sqlite3'
            try:
                server.init_db(str(db))
                created = self.create_world('timed-copy')
                path = server.timed_backup()
                self.assertIsInstance(path, Path)
                self.assertEqual(path.parent, (Path(tmp) / 'backups').resolve())
                self.assertRegex(path.name, BACKUP_NAME)
                self.assertEqual(save_guard.inspect_file(path), 1)
                connection = sqlite3.connect(str(path))
                try:
                    state = json.loads(connection.execute('SELECT state FROM worlds WHERE code=?', (created['code'],)).fetchone()[0])
                finally:
                    connection.close()
                self.assertEqual(state['seed'], 'timed-copy')
                self.assertIn(path.name, [entry['name'] for entry in save_guard.list_backups(str(db))])
                before = sorted(item.name for item in (Path(tmp) / 'backups').glob('*.sqlite3'))
                with mock.patch.object(save_guard.shutil, 'disk_usage', return_value=mock.Mock(free=0)):
                    self.assertIsNone(server.timed_backup())
                self.assertEqual(sorted(item.name for item in (Path(tmp) / 'backups').glob('*.sqlite3')), before)
                server.DB.close()
                server.enter_recovery(str(db), 'simulated damage')
                self.assertIsNone(server.timed_backup())
            finally:
                if server.DB is not None:
                    server.DB.close()

    def test_backup_schedule_waits_for_the_interval_and_stops(self):
        class Stop:
            def __init__(self):
                self.waits = []
            def wait(self, seconds):
                self.waits.append(seconds)
                return len(self.waits) > 2
        copied = []
        stop = Stop()
        with mock.patch.object(server, 'BACKUP_SECONDS', 123):
            server.run_backups(stop, lambda: copied.append(1))
        self.assertEqual(stop.waits, [123, 123, 123])
        self.assertEqual(len(copied), 2)
        with mock.patch.object(server, 'BACKUP_SECONDS', 0):
            server.run_backups(stop, lambda: copied.append(2))
        self.assertEqual(stop.waits, [123, 123, 123])
        self.assertEqual(len(copied), 2)

    def test_timed_worker_makes_repeated_copies_and_stops(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'worlds.sqlite3'
            try:
                server.init_db(str(db))
                self.create_world('timed-worker')
                stop = threading.Event()
                with mock.patch.object(server, 'BACKUP_SECONDS', 0.05):
                    worker = threading.Thread(target=server.run_backups, kwargs={'stop': stop}, daemon=True)
                    worker.start()
                    deadline = time.time() + 5
                    while time.time() < deadline and len(list((Path(tmp) / 'backups').glob('*.sqlite3'))) < 2:
                        time.sleep(0.02)
                    stop.set()
                    worker.join(2)
                self.assertFalse(worker.is_alive())
                copies = sorted((Path(tmp) / 'backups').glob('*.sqlite3'))
                self.assertGreaterEqual(len(copies), 2)
                self.assertTrue(all(save_guard.inspect_file(copy) == 1 for copy in copies))
            finally:
                if server.DB is not None:
                    server.DB.close()

    def test_clean_stop_copy_makes_a_dated_copy_and_does_not_block_stop_on_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'worlds.sqlite3'
            try:
                server.init_db(str(db))
                self.create_world('clean-stop')
                copy = server.clean_stop_copy()
                self.assertIsInstance(copy, Path)
                self.assertRegex(copy.name, BACKUP_NAME)
                self.assertEqual(save_guard.inspect_file(copy), 1)
                before = sorted(item.name for item in (Path(tmp) / 'backups').glob('*.sqlite3'))
                with mock.patch.object(save_guard.shutil, 'disk_usage', return_value=mock.Mock(free=0)):
                    self.assertIsNone(server.clean_stop_copy())
                self.assertEqual(sorted(item.name for item in (Path(tmp) / 'backups').glob('*.sqlite3')), before)
                self.assertEqual(list((Path(tmp) / 'backups').glob('.*.tmp')), [])
            finally:
                if server.DB is not None:
                    server.DB.close()

    def test_main_makes_a_clean_stop_copy_and_starts_the_backup_worker(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'worlds.sqlite3'
            server.init_db(str(db))
            self.create_world('main-clean-stop')
            server.DB.close()
            server.DB = None
            started = []
            original = server.run_backups
            def watched(*args, **kwargs):
                started.append(True)
                return original(*args, **kwargs)
            class FakeServer:
                def __init__(self, address, handler):
                    self.server_port = 0
                def serve_forever(self):
                    deadline = time.time() + 5
                    while not started and time.time() < deadline:
                        time.sleep(0.01)
                    raise KeyboardInterrupt()
                def server_close(self):
                    pass
            output = io.StringIO()
            try:
                with mock.patch.object(server, 'ThreadingHTTPServer', FakeServer), \
                     mock.patch.object(server, 'run_backups', side_effect=watched), \
                     mock.patch.object(sys, 'argv', ['server.py', '--db', str(db), '--no-browser', '--port', '0']), \
                     mock.patch.object(server.signal, 'signal'), \
                     contextlib.redirect_stdout(output):
                    server.main()
                self.assertTrue(started, 'main starts the timed backup worker')
                self.assertTrue(server.STOP.is_set())
                copies = sorted((Path(tmp) / 'backups').glob('*.sqlite3'))
                self.assertEqual(len(copies), 2)
                self.assertTrue(all(save_guard.inspect_file(copy) == 1 for copy in copies))
                text = output.getvalue()
                self.assertIn('Save copy:', text)
                self.assertIn('Clean-stop save copy:', text)
                self.assertNotIn('Traceback', text)
            finally:
                server.STOP.clear()
                if server.DB is not None:
                    try:
                        server.DB.close()
                    except sqlite3.Error:
                        pass
                server.DB = None

    def test_copies_refuse_low_disk_space_without_leaving_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / 'worlds.sqlite3'
            make_db(db, [('ONE23456', saved_world('ONE23456'))])
            connection = sqlite3.connect(str(db))
            try:
                with mock.patch.object(save_guard.shutil, 'disk_usage', return_value=mock.Mock(free=0)):
                    for action in (
                        lambda: save_guard.copy_connection(connection, str(db)),
                        lambda: save_guard.copy_file(str(db)),
                        lambda: save_guard.snapshot_bytes(connection, str(db)),
                    ):
                        with self.assertRaises(save_guard.SpaceError) as raised:
                            action()
                        self.assertIn('Not enough free disk space', str(raised.exception))
                self.assertFalse((root / 'backups').exists())
                self.assertEqual(list(root.glob('.rose-*')), [])
                needed = db.stat().st_size + save_guard.FREE_SPACE_MARGIN
                with mock.patch.object(save_guard.shutil, 'disk_usage', return_value=mock.Mock(free=needed)):
                    copy = save_guard.copy_connection(connection, str(db))
                self.assertTrue(copy.is_file())
                self.assertEqual(save_guard.inspect_file(copy), 1)
            finally:
                connection.close()

    def test_backup_cap_removes_oldest_copies_and_keeps_other_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / 'worlds.sqlite3'
            make_db(db, [])
            backups = root / 'backups'
            backups.mkdir()
            names = [
                'worlds-2026-12-15-090000.sqlite3',
                'worlds-2026-12-15-100000.sqlite3',
                'worlds-2026-12-15-100000-2.sqlite3',
                'worlds-before-restore-2026-12-15-110000.sqlite3',
                'worlds-2026-12-15-120000.sqlite3',
            ]
            for name in names:
                (backups / name).write_bytes(b'copy')
            (backups / 'notes.sqlite3').write_bytes(b'keep')
            (backups / 'worlds-2026-12-15-130000.sqlite3.tmp').write_bytes(b'keep')
            removed = save_guard.prune_backups(str(db), keep=3)
            self.assertEqual([path.name for path in removed], [
                'worlds-2026-12-15-090000.sqlite3',
                'worlds-2026-12-15-100000.sqlite3',
            ])
            self.assertEqual(sorted(path.name for path in backups.iterdir()), [
                'notes.sqlite3',
                'worlds-2026-12-15-100000-2.sqlite3',
                'worlds-2026-12-15-120000.sqlite3',
                'worlds-2026-12-15-130000.sqlite3.tmp',
                'worlds-before-restore-2026-12-15-110000.sqlite3',
            ])
            with self.assertRaises(ValueError):
                save_guard.prune_backups(str(db), keep=0)

    def test_new_copies_remove_copies_beyond_the_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'worlds.sqlite3'
            make_db(db, [('ONE23456', saved_world('ONE23456'))])
            connection = sqlite3.connect(str(db))
            try:
                with mock.patch.object(save_guard, 'MAX_BACKUPS', 2):
                    copies = [save_guard.copy_connection(connection, str(db), moment=1700000000 + step) for step in range(3)]
            finally:
                connection.close()
            kept = sorted(path.name for path in (Path(tmp) / 'backups').glob('*.sqlite3'))
            self.assertEqual(len(kept), 2)
            self.assertNotIn(copies[0].name, kept)
            self.assertIn(copies[1].name, kept)
            self.assertIn(copies[2].name, kept)

    def test_start_database_or_recover_opens_damaged_database_in_recovery_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'worlds.sqlite3'
            damaged = b'damaged bytes' * 100
            db.write_bytes(damaged)
            copy, message = server.start_database_or_recover(str(db))
            self.assertIsNone(copy)
            self.assertIsNotNone(message)
            self.assertIn('recovery mode', message)
            self.assertIn('backups', message)
            self.assertIsNone(server.DB)
            self.assertEqual(server.DB_PATH, str(db))
            self.assertEqual(server.RECOVERY, message)
            self.assertEqual(db.read_bytes(), damaged)

    def test_start_database_or_recover_creates_a_missing_database_normally(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'worlds.sqlite3'
            copy, message = server.start_database_or_recover(str(db))
            self.assertIsNone(message)
            self.assertIsNone(server.RECOVERY)
            self.assertIsInstance(copy, Path)
            self.assertTrue(copy.is_file())
            self.assertTrue(db.is_file())
            self.assertEqual(save_guard.inspect_file(db), 0)
            self.assertEqual(save_guard.inspect_file(copy), 0)
            server.DB.close()

    def test_start_database_or_recover_refuses_existing_empty_tableless_or_bad_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / 'worlds.sqlite3'
            no_table = root / 'no-table.sqlite3'
            bad_row = root / 'bad-row.sqlite3'
            make_db(no_table, [], table=False)
            make_db(bad_row, [('BADCODE1', '{broken')])
            big = root / 'big.sqlite3'
            make_db(big, [(f'COD{i:05d}', saved_world(f'COD{i:05d}', notes='x' * 1800)) for i in range(100)])
            corrupt = bytearray(big.read_bytes())
            corrupt[4096:4296] = b'\xff' * 200
            cases = [
                (b'', 'no Rose saved-worlds table'),
                (no_table.read_bytes(), 'no Rose saved-worlds table'),
                (bad_row.read_bytes(), 'not valid JSON'),
                (bytes(corrupt), 'damaged'),
            ]
            for content, expected in cases:
                with self.subTest(expected=expected):
                    try:
                        server.DB.close()
                    except (AttributeError, sqlite3.Error):
                        pass
                    server.DB = None
                    db.write_bytes(content)
                    copy, message = server.start_database_or_recover(str(db))
                    self.assertIsNone(copy)
                    self.assertIn('recovery mode', message)
                    self.assertIn(expected, message)
                    self.assertIn('backups', message)
                    self.assertEqual(db.read_bytes(), content)
                    self.assertIsNone(server.DB)
                    self.assertEqual(server.RECOVERY, message)

    def test_recovery_restore_safety_copy_failure_leaves_damaged_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / 'worlds.sqlite3'
            damaged = b'damaged bytes' * 50
            db.write_bytes(damaged)
            good = root / 'good.sqlite3'
            make_db(good, [('ONE23456', saved_world('ONE23456'))])
            server.enter_recovery(str(db), 'damaged')
            with mock.patch.object(save_guard, 'copy_file', side_effect=OSError('disk full')):
                with self.assertRaises(RuntimeError) as raised:
                    server.recover_database(good.read_bytes())
            self.assertIn('could not be kept as a safety copy', str(raised.exception))
            self.assertEqual(db.read_bytes(), damaged)
            self.assertIsNotNone(server.RECOVERY)
            self.assertIsNone(server.DB)
            self.assertEqual(list(root.glob('.rose-*')), [])
            self.assertEqual(list((root / 'backups').glob('worlds-before-restore-*')), [])

    def test_recovery_rollback_restores_damaged_bytes_and_sidecars(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / 'worlds.sqlite3'
            damaged = b'damaged bytes' * 50
            db.write_bytes(damaged)
            journal = Path(str(db) + '-journal')
            journal.write_bytes(b'journal bytes')
            good = root / 'good.sqlite3'
            make_db(good, [('ONE23456', saved_world('ONE23456'))])
            server.enter_recovery(str(db), 'damaged')
            with mock.patch.object(server, 'init_db', side_effect=save_guard.SaveError('simulated open failure')):
                with self.assertRaises(save_guard.SaveError) as raised:
                    server.recover_database(good.read_bytes())
            self.assertIn('simulated open failure', str(raised.exception))
            self.assertEqual(db.read_bytes(), damaged)
            self.assertEqual(journal.read_bytes(), b'journal bytes')
            self.assertIsNotNone(server.RECOVERY)
            self.assertIsNone(server.DB)
            safety = list((root / 'backups').glob('worlds-before-restore-*.sqlite3'))
            self.assertEqual(len(safety), 1)
            self.assertEqual(safety[0].read_bytes(), damaged)
            self.assertEqual(list(root.glob('.rose-*')), [])

    def test_list_backups_returns_checked_copies_newest_first_and_refuses_bad_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / 'worlds.sqlite3'
            make_db(db, [])
            backups = root / 'backups'
            backups.mkdir()
            one = root / 'one.sqlite3'
            two = root / 'two.sqlite3'
            make_db(one, [('ONE23456', saved_world('ONE23456'))])
            make_db(two, [('TWO23456', saved_world('TWO23456')), ('TWO23457', saved_world('TWO23457'))])
            files = {
                'worlds-2026-12-15-090000.sqlite3': one.read_bytes(),
                'worlds-2026-12-15-100000.sqlite3': one.read_bytes(),
                'worlds-2026-12-15-100000-2.sqlite3': two.read_bytes(),
                'worlds-before-restore-2026-12-15-110000.sqlite3': one.read_bytes(),
                'worlds-2026-12-15-120000.sqlite3': b'broken backup bytes',
                'notes.sqlite3': one.read_bytes(),
                'worlds-2026-12-15-130000.sqlite3.tmp': one.read_bytes(),
            }
            for name, data in files.items():
                (backups / name).write_bytes(data)
            entries = save_guard.list_backups(str(db))
            self.assertEqual([entry['name'] for entry in entries], [
                'worlds-before-restore-2026-12-15-110000.sqlite3',
                'worlds-2026-12-15-100000-2.sqlite3',
                'worlds-2026-12-15-100000.sqlite3',
                'worlds-2026-12-15-090000.sqlite3',
            ])
            self.assertEqual([entry['worlds'] for entry in entries], [1, 2, 1, 1])
            self.assertEqual([entry['kind'] for entry in entries], ['before-restore', 'startup', 'startup', 'startup'])
            self.assertEqual(save_guard.backup_path(str(db), 'worlds-2026-12-15-100000.sqlite3').resolve(), (backups / 'worlds-2026-12-15-100000.sqlite3').resolve())
            for name in ('../worlds.sqlite3', 'worlds-2026-12-15-100000.sqlite3/../x.sqlite3', '', None, 42,
                         'worlds-2026-12-15-999999.sqlite3', 'worlds-2026-12-15-100000.sqlite3.tmp'):
                with self.subTest(name=name), self.assertRaises(save_guard.SaveError):
                    save_guard.backup_path(str(db), name)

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
            self.assertIn('recovery mode', message)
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
                self.assertIn('recovery mode', message)
                self.assertEqual(db.read_bytes(), before)
            no_table = root / 'no-table.sqlite3'
            make_db(no_table, [], table=False)
            with self.assertRaises(save_guard.SaveError) as missing:
                save_guard.inspect_file(no_table)
            self.assertIn('no Rose saved-worlds table', str(missing.exception))
            self.assertEqual(save_guard.inspect_file(big), 100)

    def test_cli_starts_recovery_mode_for_damaged_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'worlds.sqlite3'
            damaged = b'garbage bytes' * 100
            db.write_bytes(damaged)
            port = free_port()
            env = {**os.environ, 'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONUNBUFFERED': '1'}
            process = subprocess.Popen(
                [sys.executable, str(ROOT / 'server.py'), '--db', str(db), '--host', '127.0.0.1',
                 '--no-browser', '--port', str(port)],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env,
            )
            base = f'http://127.0.0.1:{port}'
            try:
                health = None
                deadline = time.time() + 20
                while time.time() < deadline and process.poll() is None:
                    try:
                        with OPENER.open(base + '/health', timeout=1) as response:
                            health = json.load(response)
                        break
                    except (urllib.error.URLError, OSError):
                        time.sleep(0.1)
                self.assertIsNotNone(health, 'The host did not open its health route in recovery mode.')
                self.assertTrue(health['recovery'])
                with OPENER.open(base + '/save-status', timeout=5) as response:
                    status = json.load(response)
                self.assertTrue(status['recovery'])
                self.assertEqual(status['backups'], [])
                payload = json.dumps({'op': 'create', 'name': 'Host', 'build': 'Surveyor'}).encode()
                request = urllib.request.Request(base + '/api', data=payload, method='POST',
                                                 headers={'Content-Type': 'application/json'})
                with self.assertRaises(urllib.error.HTTPError) as raised:
                    OPENER.open(request, timeout=5)
                self.assertEqual(raised.exception.code, 503)
                self.assertIn('recovery mode', json.load(raised.exception)['error'])
                raised.exception.close()
                self.assertEqual(db.read_bytes(), damaged)
            finally:
                process.terminate()
                try:
                    output = process.communicate(timeout=10)[0]
                except subprocess.TimeoutExpired:
                    process.kill()
                    output = process.communicate(timeout=10)[0]
            self.assertIn('saved-worlds database', output)
            self.assertIn('recovery mode', output)
            self.assertIn('backups', output)
            self.assertIn(f'http://localhost:{port}', output)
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
        server.RECOVERY = None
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

    def test_save_status_lists_dated_backups_and_restores_one(self):
        created = self.create('Host', 'backup-restore')
        original = self.state(created)
        good, _ = self.download()
        backups = self.dir / 'backups'
        backups.mkdir(exist_ok=True)
        names = [
            'worlds-2026-12-15-100000.sqlite3',
            'worlds-2026-12-15-100000-2.sqlite3',
            'worlds-before-restore-2026-12-15-101011.sqlite3',
        ]
        for name in names:
            (backups / name).write_bytes(good)
        (backups / 'worlds-2026-12-15-120000.sqlite3').write_bytes(b'broken backup')
        (backups / 'worlds-2026-12-15-120000.sqlite3.tmp').write_bytes(good)
        with self.send('GET', self.base + '/save-status') as response:
            status = json.load(response)
        self.assertFalse(status['recovery'])
        self.assertEqual(status['error'], '')
        self.assertEqual(status['last_copy'], '2026-12-15 10:10:11')
        self.assertEqual(status['max_backups'], save_guard.MAX_BACKUPS)
        self.assertEqual(status['backup_minutes'], server.BACKUP_SECONDS // 60)
        self.assertEqual([entry['name'] for entry in status['backups']], [
            'worlds-before-restore-2026-12-15-101011.sqlite3',
            'worlds-2026-12-15-100000-2.sqlite3',
            'worlds-2026-12-15-100000.sqlite3',
        ])
        self.assertEqual([entry['worlds'] for entry in status['backups']], [1, 1, 1])
        self.assertEqual([entry['kind'] for entry in status['backups']], ['before-restore', 'startup', 'startup'])
        extra = self.create('Other', 'second-world')
        self.assertEqual(save_guard.inspect_file(self.db), 2)
        with self.send('POST', self.base + '/save-restore-backup',
                       json.dumps({'name': names[0]}).encode(),
                       {'Content-Type': 'application/json'}) as response:
            self.assertEqual(response.status, 200)
            result = json.load(response)
        self.assertEqual(result['restored'], True)
        self.assertEqual(result['worlds'], 1)
        self.assertEqual(result['source'], names[0])
        self.assertRegex(result['safety_copy'], r'^worlds-before-restore-\d{4}-\d{2}-\d{2}-\d{6}(-\d+)?\.sqlite3$')
        self.assertTrue((backups / result['safety_copy']).is_file())
        self.assertEqual(save_guard.inspect_file(self.db), 1)
        restored = self.state(created)
        self.assertEqual(restored['revision'], original['revision'])
        with self.assertRaises(ValueError):
            with server.LOCK:
                server.fetch(extra['code'])
        request = urllib.request.Request(self.base + '/api', data=json.dumps({**created, 'op': 'state'}).encode(),
                                         headers={'Content-Type': 'application/json'}, method='POST')
        with OPENER.open(request, timeout=5) as response:
            self.assertEqual(json.load(response)['revision'], original['revision'])

    def test_backup_now_makes_a_copy_reports_last_copy_and_refuses_bad_requests(self):
        created = self.create('Host', 'manual-copy')
        with self.send('GET', self.base + '/save-status') as response:
            initial = json.load(response)
        self.assertEqual(initial['backups'], [])
        self.assertEqual(initial['last_copy'], '')
        with self.send('POST', self.base + '/save-backup', b'{}', {'Content-Type': 'application/json'}) as response:
            self.assertEqual(response.status, 200)
            result = json.load(response)
        self.assertTrue(result['backed_up'])
        self.assertRegex(result['name'], BACKUP_NAME)
        self.assertEqual(result['worlds'], 1)
        expected = save_guard.backup_time_text(result['name'])
        self.assertEqual(result['last_copy'], expected)
        copy = self.dir / 'backups' / result['name']
        self.assertTrue(copy.is_file())
        self.assertEqual(save_guard.inspect_file(copy), 1)
        with self.send('GET', self.base + '/save-status') as response:
            status = json.load(response)
        self.assertEqual(status['last_copy'], expected)
        self.assertEqual([entry['name'] for entry in status['backups']], [result['name']])
        with server.LOCK:
            server.request(dict(code=created['code'], token=created['token'], op='join', name='Guest', build='Artisan'))
        self.create('Other', 'second-world')
        with self.send('POST', self.base + '/save-backup', b'{}', {'Content-Type': 'application/json'}) as response:
            second = json.load(response)
        self.assertEqual(second['worlds'], 2)
        self.assertNotEqual(second['name'], result['name'])
        self.assertEqual(save_guard.inspect_file(self.dir / 'backups' / second['name']), 2)
        before = sorted(path.name for path in (self.dir / 'backups').glob('*.sqlite3'))
        with mock.patch.object(save_guard.shutil, 'disk_usage', return_value=mock.Mock(free=0)):
            code, body = self.refused('POST', self.base + '/save-backup', b'{}', {'Content-Type': 'application/json'})
            self.assertEqual(code, 507, body)
            self.assertIn('Not enough free disk space', body['error'])
            code, body = self.refused('GET', self.base + '/save-copy')
            self.assertEqual(code, 507, body)
            self.assertIn('Not enough free disk space', body['error'])
        self.assertEqual(sorted(path.name for path in (self.dir / 'backups').glob('*.sqlite3')), before)
        self.assertEqual(list(self.dir.glob('.rose-*')), [])
        code, body = self.refused('POST', self.base + '/save-backup', b'{}', {'Content-Type': 'text/plain'})
        self.assertEqual(code, 400, body)
        self.assertIn('BACK UP NOW', body['error'])
        code, body = self.refused('POST', self.base + '/save-backup', b'[]', {'Content-Type': 'application/json'})
        self.assertEqual(code, 400, body)
        code, body = self.refused('POST', self.base + '/save-backup', b'{}',
                                  {'Content-Type': 'application/json', 'Origin': 'http://other.example'})
        self.assertEqual(code, 400, body)
        self.assertIn('Cross-origin actions are not accepted.', body['error'])
        self.assertEqual(save_guard.inspect_file(self.db), 2)

    def test_restore_refuses_when_free_space_is_too_low(self):
        created = self.create('Host', 'low-space-restore')
        before = self.state(created)
        good, _ = self.download()
        backups = self.dir / 'backups'
        backups.mkdir()
        backup = backups / 'worlds-2026-12-15-100000.sqlite3'
        backup.write_bytes(good)
        with mock.patch.object(save_guard.shutil, 'disk_usage', return_value=mock.Mock(free=0)):
            code, body = self.refused('POST', self.base + '/save-restore', good, {'Content-Type': CONTENT_TYPE})
            self.assertEqual(code, 507, body)
            self.assertIn('Not enough free disk space', body['error'])
            code, body = self.refused('POST', self.base + '/save-restore-backup',
                                      json.dumps({'name': backup.name}).encode(),
                                      {'Content-Type': 'application/json'})
            self.assertEqual(code, 507, body)
            self.assertIn('Not enough free disk space', body['error'])
        self.assertEqual(self.state(created)['revision'], before['revision'])
        self.assertEqual(save_guard.inspect_file(self.db), 1)
        self.assertEqual(list(self.dir.glob('.rose-restore-*')), [])
        self.assertEqual([path.name for path in backups.iterdir()], [backup.name])

    def test_dated_backup_restore_refuses_bad_names_and_requests(self):
        created = self.create()
        before = self.state(created)
        backups = self.dir / 'backups'
        backups.mkdir(exist_ok=True)
        good, _ = self.download()
        (backups / 'worlds-2026-12-15-100000.sqlite3').write_bytes(good)
        make_db(backups / 'worlds-2026-12-15-110000.sqlite3', [('BADCODE1', '{broken')])
        for name in ('../worlds.sqlite3', 'worlds-2026-12-15-100000.sqlite3/../x.sqlite3', '', None, 12,
                     'worlds-2026-12-15-999999.sqlite3'):
            code, body = self.refused('POST', self.base + '/save-restore-backup',
                                      json.dumps({'name': name}).encode(),
                                      {'Content-Type': 'application/json'})
            self.assertEqual(code, 400, body)
            self.assertIn('cannot be restored', body['error'])
        code, body = self.refused('POST', self.base + '/save-restore-backup',
                                  json.dumps({'name': 'worlds-2026-12-15-110000.sqlite3'}).encode(),
                                  {'Content-Type': 'application/json'})
        self.assertEqual(code, 400, body)
        self.assertIn('BADCODE1', body['error'])
        code, body = self.refused('POST', self.base + '/save-restore-backup', b'{"name":"x"}',
                                  {'Content-Type': 'application/json', 'Origin': 'http://other.example'})
        self.assertEqual(code, 400)
        self.assertIn('Cross-origin actions are not accepted.', body['error'])
        code, body = self.refused('POST', self.base + '/save-restore-backup',
                                  json.dumps({'name': 'worlds-2026-12-15-100000.sqlite3'}).encode(),
                                  {'Content-Type': 'text/plain'})
        self.assertEqual(code, 400)
        self.assertIn('Choose a dated backup', body['error'])
        self.assertEqual(self.state(created)['revision'], before['revision'])
        self.assertEqual(save_guard.inspect_file(self.db), 1)
        self.assertEqual(list(backups.glob('worlds-before-restore-*')), [])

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
            code, body = self.refused('GET', origin + '/save-status')
            self.assertEqual(code, 403, f'{address}: {body!r}')
            self.assertEqual(body['error'], save_guard.SAME_COMPUTER)
            code, body = self.refused('POST', origin + '/save-backup', b'{}',
                                      {'Content-Type': 'application/json', 'Origin': origin})
            self.assertEqual(code, 403, f'{address}: {body!r}')
            self.assertEqual(body['error'], save_guard.SAME_COMPUTER)
            code, body = self.refused('POST', origin + '/save-restore-backup',
                                      json.dumps({'name': 'worlds-2026-12-15-100000.sqlite3'}).encode(),
                                      {'Content-Type': 'application/json', 'Origin': origin})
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


class SaveGuardRecoveryHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        cls.db = str(cls.dir / 'worlds.sqlite3')
        cls.damaged = b'not a SQLite database' * 100
        cls.backups = cls.dir / 'backups'
        cls.backups.mkdir()
        source = cls.dir / 'source'
        source.mkdir()
        one = source / 'one.sqlite3'
        two = source / 'two.sqlite3'
        make_db(one, [('ONE23456', saved_world('ONE23456'))])
        make_db(two, [('TWO23456', saved_world('TWO23456')), ('TWO23457', saved_world('TWO23457'))])
        cls.valid_files = {
            'worlds-2026-12-15-100000.sqlite3': one.read_bytes(),
            'worlds-2026-12-15-110000.sqlite3': two.read_bytes(),
            'worlds-2026-12-15-120000.sqlite3': b'broken backup bytes',
        }
        cls.good = one.read_bytes()
        Path(cls.db).write_bytes(cls.damaged)
        try:
            server.init_db(cls.db)
        except save_guard.SaveError as exc:
            cls.reason = str(exc)
        server.enter_recovery(cls.db, cls.reason)
        cls.http = server.ThreadingHTTPServer(('', 0), server.Handler)
        cls.thread = threading.Thread(target=cls.http.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f'http://127.0.0.1:{cls.http.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()
        cls.thread.join()
        try:
            server.DB.close()
        except (AttributeError, sqlite3.Error):
            pass
        server.DB = None
        server.DB_PATH = None
        server.RECOVERY = None
        cls.tmp.cleanup()

    def setUp(self):
        try:
            server.DB.close()
        except (AttributeError, sqlite3.Error):
            pass
        server.DB = None
        for path in self.backups.iterdir():
            if path.is_file():
                path.unlink()
        for name, data in self.valid_files.items():
            (self.backups / name).write_bytes(data)
        for path in self.dir.glob('.rose-*'):
            path.unlink()
        Path(self.db).write_bytes(self.damaged)
        for suffix in ('-journal', '-wal', '-shm'):
            Path(self.db + suffix).unlink(missing_ok=True)
        server.enter_recovery(self.db, self.reason)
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

    def test_empty_or_tableless_database_enters_recovery_mode_at_startup(self):
        root = self.dir / 'startup'
        root.mkdir(exist_ok=True)
        no_table = root / 'no-table.sqlite3'
        bad_row = root / 'bad-row.sqlite3'
        make_db(no_table, [], table=False)
        make_db(bad_row, [('BADCODE1', '{broken')])
        for content, expected in (
            (b'', 'no Rose saved-worlds table'),
            (no_table.read_bytes(), 'no Rose saved-worlds table'),
            (bad_row.read_bytes(), 'not valid JSON'),
        ):
            with self.subTest(expected=expected):
                try:
                    server.DB.close()
                except (AttributeError, sqlite3.Error):
                    pass
                server.DB = None
                Path(self.db).write_bytes(content)
                copy, message = server.start_database_or_recover(self.db)
                self.assertIsNone(copy)
                self.assertIn('recovery mode', message)
                self.assertIn(expected, message)
                self.assertEqual(Path(self.db).read_bytes(), content)
                with self.send('GET', self.base + '/save-status') as response:
                    status = json.load(response)
                self.assertTrue(status['recovery'])
                self.assertIn(expected, status['error'])
                self.assertEqual([entry['name'] for entry in status['backups']], [
                    'worlds-2026-12-15-110000.sqlite3',
                    'worlds-2026-12-15-100000.sqlite3',
                ])

    def test_recovery_mode_serves_launcher_status_and_refuses_game_routes(self):
        with self.send('GET', self.base + '/health') as response:
            health = json.load(response)
        self.assertTrue(health['recovery'])
        with self.send('GET', self.base + '/') as response:
            page = response.read().decode('utf-8')
        self.assertIn('id="save-recovery"', page)
        self.assertIn('id="save-backup-select"', page)
        with self.send('GET', self.base + '/save-status') as response:
            status = json.load(response)
        self.assertTrue(status['recovery'])
        self.assertIn('not a SQLite database', status['error'])
        self.assertIn('recovery mode', status['error'])
        self.assertIn('backups', status['error'])
        self.assertEqual([entry['name'] for entry in status['backups']], [
            'worlds-2026-12-15-110000.sqlite3',
            'worlds-2026-12-15-100000.sqlite3',
        ])
        self.assertEqual([entry['worlds'] for entry in status['backups']], [2, 1])
        self.assertEqual(status['last_copy'], '2026-12-15 11:00:00')
        payload = json.dumps({'op': 'create', 'name': 'Host', 'build': 'Surveyor'}).encode()
        code, body = self.refused('POST', self.base + '/api', payload, {'Content-Type': 'application/json'})
        self.assertEqual(code, 503, body)
        self.assertIn('recovery mode', body['error'])
        code, body = self.refused('GET', self.base + '/save-copy')
        self.assertEqual(code, 503, body)
        self.assertIn('recovery mode', body['error'])
        code, body = self.refused('POST', self.base + '/save-backup', b'{}', {'Content-Type': 'application/json'})
        self.assertEqual(code, 503, body)
        self.assertIn('recovery mode', body['error'])
        self.assertEqual(Path(self.db).read_bytes(), self.damaged)
        self.assertEqual(list(self.dir.glob('.rose-*')), [])

    def test_dated_backup_restore_recovers_host_and_keeps_damaged_file(self):
        name = 'worlds-2026-12-15-110000.sqlite3'
        with self.send('POST', self.base + '/save-restore-backup',
                       json.dumps({'name': name}).encode(),
                       {'Content-Type': 'application/json'}) as response:
            self.assertEqual(response.status, 200)
            result = json.load(response)
        self.assertEqual(result['restored'], True)
        self.assertEqual(result['worlds'], 2)
        self.assertEqual(result['source'], name)
        self.assertRegex(result['safety_copy'], r'^worlds-before-restore-\d{4}-\d{2}-\d{2}-\d{6}(-\d+)?\.sqlite3$')
        safety = self.backups / result['safety_copy']
        self.assertEqual(safety.read_bytes(), self.damaged)
        self.assertIsNone(server.RECOVERY)
        self.assertEqual(save_guard.inspect_file(self.db), 2)
        with self.send('GET', self.base + '/health') as response:
            self.assertFalse(json.load(response)['recovery'])
        with self.send('GET', self.base + '/save-status') as response:
            status = json.load(response)
        self.assertFalse(status['recovery'])
        self.assertTrue(safety.is_file())
        self.assertGreaterEqual(len(status['backups']), 2)
        self.assertTrue(all(entry['name'] != result['safety_copy'] for entry in status['backups']))
        with server.LOCK:
            created = server.request(dict(op='create', name='Host', build='Surveyor', seed='recovered', layout='legacy'))
        self.assertRegex(created['code'], r'^[A-Z2-9]{8}$')
        self.assertEqual(save_guard.inspect_file(self.db), 3)

    def test_restore_refuses_when_free_space_is_too_low_in_recovery(self):
        before = sorted(path.name for path in self.backups.iterdir())
        with mock.patch.object(save_guard.shutil, 'disk_usage', return_value=mock.Mock(free=0)):
            code, body = self.refused('POST', self.base + '/save-restore', self.good, {'Content-Type': CONTENT_TYPE})
            self.assertEqual(code, 507, body)
            self.assertIn('Not enough free disk space', body['error'])
            code, body = self.refused('POST', self.base + '/save-restore-backup',
                                      json.dumps({'name': 'worlds-2026-12-15-100000.sqlite3'}).encode(),
                                      {'Content-Type': 'application/json'})
            self.assertEqual(code, 507, body)
            self.assertIn('Not enough free disk space', body['error'])
        self.assertEqual(Path(self.db).read_bytes(), self.damaged)
        self.assertIsNotNone(server.RECOVERY)
        self.assertEqual(list(self.dir.glob('.rose-*')), [])
        self.assertEqual(sorted(path.name for path in self.backups.iterdir()), before)

    def test_uploaded_save_copy_recovers_host(self):
        with self.send('POST', self.base + '/save-restore', self.good, {'Content-Type': CONTENT_TYPE}) as response:
            self.assertEqual(response.status, 200)
            result = json.load(response)
        self.assertEqual(result['restored'], True)
        self.assertEqual(result['worlds'], 1)
        self.assertRegex(result['safety_copy'], r'^worlds-before-restore-\d{4}-\d{2}-\d{2}-\d{6}(-\d+)?\.sqlite3$')
        self.assertEqual((self.backups / result['safety_copy']).read_bytes(), self.damaged)
        self.assertIsNone(server.RECOVERY)
        self.assertEqual(save_guard.inspect_file(self.db), 1)
        with self.send('GET', self.base + '/health') as response:
            self.assertFalse(json.load(response)['recovery'])

    def test_bad_copy_and_bad_backup_requests_leave_damaged_file(self):
        code, body = self.refused('POST', self.base + '/save-restore', b'not sqlite', {'Content-Type': CONTENT_TYPE})
        self.assertEqual(code, 400, body)
        self.assertIn('cannot be restored', body['error'])
        for name in ('../worlds.sqlite3', 'worlds-2026-12-15-100000.sqlite3/../x.sqlite3', '', None, 12,
                     'worlds-2026-12-15-120000.sqlite3', 'worlds-2026-12-15-999999.sqlite3'):
            code, body = self.refused('POST', self.base + '/save-restore-backup',
                                      json.dumps({'name': name}).encode(),
                                      {'Content-Type': 'application/json'})
            self.assertEqual(code, 400, body)
            self.assertIn('cannot be restored', body['error'])
        code, body = self.refused('POST', self.base + '/save-restore-backup',
                                  json.dumps({'name': 'worlds-2026-12-15-100000.sqlite3'}).encode(),
                                  {'Content-Type': 'text/plain'})
        self.assertEqual(code, 400, body)
        self.assertIn('Choose a dated backup', body['error'])
        code, body = self.refused('POST', self.base + '/save-restore-backup',
                                  json.dumps({'name': 'worlds-2026-12-15-100000.sqlite3'}).encode(),
                                  {'Content-Type': 'application/json', 'Origin': 'http://other.example'})
        self.assertEqual(code, 400, body)
        self.assertIn('Cross-origin actions are not accepted.', body['error'])
        code, body = self.refused('POST', self.base + '/save-restore', self.good,
                                  {'Content-Type': CONTENT_TYPE, 'Origin': 'http://other.example'})
        self.assertEqual(code, 400, body)
        self.assertIn('Cross-origin actions are not accepted.', body['error'])
        self.assertEqual(list(self.backups.glob('worlds-before-restore-*')), [])
        self.assertEqual(Path(self.db).read_bytes(), self.damaged)
        self.assertIsNotNone(server.RECOVERY)

    def test_lan_cannot_list_or_restore_dated_backups_in_recovery(self):
        addresses = lan_addresses()
        if not addresses:
            self.skipTest('This machine has no non-loopback IPv4 address.')
        failures = []
        for address in addresses:
            origin = f'http://{address}:{self.http.server_port}'
            try:
                with OPENER.open(origin + '/health', timeout=5) as response:
                    self.assertEqual(json.load(response)['game'], 'Rose')
            except (urllib.error.URLError, OSError) as exc:
                failures.append(f'{address}: host unreachable: {exc}')
                continue
            code, body = self.refused('GET', origin + '/save-status')
            self.assertEqual(code, 403, f'{address}: {body!r}')
            self.assertEqual(body['error'], save_guard.SAME_COMPUTER)
            code, body = self.refused('POST', origin + '/save-backup', b'{}',
                                      {'Content-Type': 'application/json', 'Origin': origin})
            self.assertEqual(code, 403, f'{address}: {body!r}')
            self.assertEqual(body['error'], save_guard.SAME_COMPUTER)
            code, body = self.refused('POST', origin + '/save-restore-backup',
                                      json.dumps({'name': 'worlds-2026-12-15-100000.sqlite3'}).encode(),
                                      {'Content-Type': 'application/json', 'Origin': origin})
            self.assertEqual(code, 403, f'{address}: {body!r}')
            self.assertEqual(body['error'], save_guard.SAME_COMPUTER)
            self.assertEqual(Path(self.db).read_bytes(), self.damaged)
            self.assertIsNotNone(server.RECOVERY)
            return
        self.fail('No non-loopback address reached the host: ' + '; '.join(failures))


if __name__ == '__main__':
    unittest.main()
