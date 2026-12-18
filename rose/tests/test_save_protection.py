"""Rose save protection: startup copies, damage checks, download and restore."""
import base64
import contextlib
import hashlib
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
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lore_pack
import save_guard
import server

ROOT = Path(__file__).resolve().parents[1]
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
CONTENT_TYPE = 'application/vnd.rose.save'
LEGACY_CONTENT_TYPE = 'application/vnd.sqlite3'
BACKUP_NAME = r'^worlds-\d{4}-\d{2}-\d{2}-\d{6}(-\d+)?\.rose-save$'
DOWNLOAD_NAME = r'^attachment; filename="Rose-save-copy-\d{4}-\d{2}-\d{2}-\d{6}(-\d+)?\.rose-save"$'
JPEG = base64.b64decode(
    '/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0a'
    'HBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAA'
    'AAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AVN//2Q=='
)


def empty_lore_record():
    return lore_pack.encode_record(lore_pack.empty())


def archive_bytes(db_path, record=None, images=None):
    if record is None:
        record = empty_lore_record()
    if images is None:
        images = {}
    return save_guard.build_save_archive(Path(db_path).read_bytes(), record, images)


def archive_with_lore(db_path, entries):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / 'lore-pack'
        for payload in entries:
            lore_pack.write_entry(root, payload)
        record, images = lore_pack.snapshot(root)
        return save_guard.build_save_archive(Path(db_path).read_bytes(), record, images)


def read_save_worlds(path):
    checked = save_guard.inspect_save_file(path)
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / 'read.sqlite3'
        db.write_bytes(checked['database'])
        connection = sqlite3.connect(str(db))
        try:
            return connection.execute('SELECT code, state FROM worlds').fetchall()
        finally:
            connection.close()


def add_lore(root, title='Gate', text='A gate of red stone.', image=False):
    payload = {'title': title, 'text': text}
    if image:
        payload['data'] = base64.b64encode(JPEG).decode('ascii')
    return lore_pack.write_entry(root, payload)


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
                self.assertEqual(save_guard.inspect_save_file(first)['worlds'], 1)
                rows = read_save_worlds(first)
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
            self.assertTrue(first.name.endswith('.rose-save'))
            self.assertTrue(second.name.endswith('-2.rose-save'))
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
                self.assertEqual(save_guard.inspect_save_file(path)['worlds'], 1)
                rows = read_save_worlds(path)
                state = json.loads(next(row[1] for row in rows if row[0] == created['code']))
                self.assertEqual(state['seed'], 'timed-copy')
                self.assertIn(path.name, [entry['name'] for entry in save_guard.list_backups(str(db))])
                before = sorted(item.name for item in (Path(tmp) / 'backups').glob('*.rose-save'))
                with mock.patch.object(save_guard.shutil, 'disk_usage', return_value=mock.Mock(free=0)):
                    self.assertIsNone(server.timed_backup())
                self.assertEqual(sorted(item.name for item in (Path(tmp) / 'backups').glob('*.rose-save')), before)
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
                    while time.time() < deadline and len(list((Path(tmp) / 'backups').glob('*.rose-save'))) < 2:
                        time.sleep(0.02)
                    stop.set()
                    worker.join(2)
                self.assertFalse(worker.is_alive())
                copies = sorted((Path(tmp) / 'backups').glob('*.rose-save'))
                self.assertGreaterEqual(len(copies), 2)
                self.assertTrue(all(save_guard.inspect_save_file(copy)['worlds'] == 1 for copy in copies))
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
                self.assertEqual(save_guard.inspect_save_file(copy)['worlds'], 1)
                before = sorted(item.name for item in (Path(tmp) / 'backups').glob('*.rose-save'))
                with mock.patch.object(save_guard.shutil, 'disk_usage', return_value=mock.Mock(free=0)):
                    self.assertIsNone(server.clean_stop_copy())
                self.assertEqual(sorted(item.name for item in (Path(tmp) / 'backups').glob('*.rose-save')), before)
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
                with mock.patch.object(server, 'RoseHTTPServer', FakeServer), \
                     mock.patch.object(server, 'run_backups', side_effect=watched), \
                     mock.patch.object(sys, 'argv', ['server.py', '--db', str(db), '--no-browser', '--port', '0']), \
                     mock.patch.object(server.signal, 'signal'), \
                     contextlib.redirect_stdout(output):
                    server.main()
                self.assertTrue(started, 'main starts the timed backup worker')
                self.assertTrue(server.STOP.is_set())
                copies = sorted((Path(tmp) / 'backups').glob('*.rose-save'))
                self.assertEqual(len(copies), 2)
                self.assertTrue(all(save_guard.inspect_save_file(copy)['worlds'] == 1 for copy in copies))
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
                record, images = save_guard.lore_pack_snapshot(str(db))
                needed = db.stat().st_size + len(record) + sum(len(value) for value in images.values()) + save_guard.FREE_SPACE_MARGIN
                with mock.patch.object(save_guard.shutil, 'disk_usage', return_value=mock.Mock(free=needed)):
                    copy = save_guard.copy_connection(connection, str(db))
                self.assertTrue(copy.is_file())
                self.assertEqual(save_guard.inspect_save_file(copy)['worlds'], 1)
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
            kept = sorted(path.name for path in (Path(tmp) / 'backups').glob('*.rose-save'))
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

    def test_start_database_or_recover_enters_recovery_for_damaged_lore_pack(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / 'worlds.sqlite3'
            make_db(db, [('ONE23456', saved_world('ONE23456'))])
            pack_root = lore_pack.folder(db)
            entry = add_lore(pack_root, image=True)
            image = pack_root / 'images' / entry['image']['file']
            tampered = JPEG + b'x'
            image.write_bytes(tampered)
            before_db = db.read_bytes()
            before_lore = (pack_root / 'pack.json').read_bytes()
            copy, message = server.start_database_or_recover(str(db))
            self.assertIsNone(copy)
            self.assertIsNotNone(message)
            self.assertIn('lore pack', message)
            self.assertIn('recovery mode', message)
            self.assertIn('backups', message)
            self.assertIsNone(server.DB)
            self.assertEqual(server.DB_PATH, str(db))
            self.assertEqual(server.RECOVERY, message)
            self.assertEqual(db.read_bytes(), before_db)
            self.assertEqual((pack_root / 'pack.json').read_bytes(), before_lore)
            self.assertEqual(image.read_bytes(), tampered)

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
            self.assertEqual(save_guard.inspect_save_file(copy)['worlds'], 0)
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
            kept_lore = add_lore(lore_pack.folder(db), 'Host note', 'Keep this note.')
            good = root / 'good.sqlite3'
            make_db(good, [('ONE23456', saved_world('ONE23456'))])
            server.enter_recovery(str(db), 'damaged')
            with mock.patch.object(save_guard, 'copy_file', side_effect=OSError('disk full')):
                with self.assertRaises(RuntimeError) as raised:
                    server.recover_database(good.read_bytes())
            self.assertIn('could not be kept as a safety copy', str(raised.exception))
            self.assertEqual(db.read_bytes(), damaged)
            self.assertEqual(lore_pack.read(lore_pack.folder(db))['entries'], [kept_lore])
            self.assertIsNotNone(server.RECOVERY)
            self.assertIsNone(server.DB)
            self.assertEqual(list(root.glob('.rose-*')), [])
            self.assertEqual(list((root / 'backups').glob('worlds-before-restore-*')), [])

    def test_recovery_rollback_restores_damaged_bytes_sidecars_and_lore_pack(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / 'worlds.sqlite3'
            damaged = b'damaged bytes' * 50
            db.write_bytes(damaged)
            kept_lore = add_lore(lore_pack.folder(db), 'Host note', 'Keep this note.', image=True)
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
            self.assertEqual(lore_pack.read(lore_pack.folder(db))['entries'], [kept_lore])
            self.assertEqual((lore_pack.folder(db) / 'images' / kept_lore['image']['file']).read_bytes(), JPEG)
            self.assertIsNotNone(server.RECOVERY)
            self.assertIsNone(server.DB)
            safety = list((root / 'backups').glob('worlds-before-restore-*.rose-save'))
            self.assertEqual(len(safety), 1)
            self.assertEqual(save_guard.archive_database_bytes(safety[0]), damaged)
            self.assertEqual(list(root.glob('.rose-*')), [])

    def test_recovery_count_mismatch_rolls_back_damaged_bytes_sidecars_and_lore_pack(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / 'worlds.sqlite3'
            damaged = b'damaged bytes' * 50
            db.write_bytes(damaged)
            kept_lore = add_lore(lore_pack.folder(db), 'Host note', 'Keep this note.', image=True)
            journal = Path(str(db) + '-journal')
            journal.write_bytes(b'journal bytes')
            good = root / 'good.sqlite3'
            make_db(good, [('ONE23456', saved_world('ONE23456'))])
            server.enter_recovery(str(db), 'damaged')
            real_init = server.init_db
            def open_then_clear(path):
                real_init(path)
                server.DB.execute('DELETE FROM worlds')
                server.DB.commit()
            with mock.patch.object(server, 'init_db', side_effect=open_then_clear):
                with self.assertRaises(save_guard.SaveError) as raised:
                    with server.LOCK:
                        server.recover_database(archive_bytes(good))
            self.assertIn('did not match', str(raised.exception))
            self.assertEqual(db.read_bytes(), damaged)
            self.assertEqual(journal.read_bytes(), b'journal bytes')
            self.assertEqual(lore_pack.read(lore_pack.folder(db))['entries'], [kept_lore])
            self.assertEqual((lore_pack.folder(db) / 'images' / kept_lore['image']['file']).read_bytes(), JPEG)
            self.assertEqual(server.RECOVERY, 'damaged')
            self.assertIsNone(server.DB)
            safety = list((root / 'backups').glob('worlds-before-restore-*.rose-save'))
            self.assertEqual(len(safety), 1)
            self.assertEqual(save_guard.archive_database_bytes(safety[0]), damaged)
            self.assertEqual(list(root.glob('.rose-*')), [])

    def test_recovery_rollback_failure_names_safety_copy_and_restores_lore_pack(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / 'worlds.sqlite3'
            damaged = b'damaged bytes' * 50
            db.write_bytes(damaged)
            kept_lore = add_lore(lore_pack.folder(db), 'Host note', 'Keep this note.', image=True)
            journal = Path(str(db) + '-journal')
            journal.write_bytes(b'journal bytes')
            good = root / 'good.sqlite3'
            make_db(good, [('ONE23456', saved_world('ONE23456'))])
            server.enter_recovery(str(db), 'damaged')
            with mock.patch.object(server, 'init_db', side_effect=save_guard.SaveError('simulated open failure')), \
                 mock.patch.object(save_guard, 'archive_database_bytes', side_effect=OSError('disk failure')):
                with self.assertRaises(RuntimeError) as raised:
                    with server.LOCK:
                        server.recover_database(archive_bytes(good))
            self.assertIn('damaged file could not be put back automatically', str(raised.exception))
            self.assertRegex(str(raised.exception), r'Restore worlds-before-restore-\d{4}-\d{2}-\d{2}-\d{6}(?:-\d+)?\.rose-save from the backups folder')
            self.assertEqual(journal.read_bytes(), b'journal bytes')
            self.assertEqual(lore_pack.read(lore_pack.folder(db))['entries'], [kept_lore])
            self.assertEqual((lore_pack.folder(db) / 'images' / kept_lore['image']['file']).read_bytes(), JPEG)
            self.assertEqual(server.RECOVERY, 'damaged')
            self.assertIsNone(server.DB)
            safety = list((root / 'backups').glob('worlds-before-restore-*.rose-save'))
            self.assertEqual(len(safety), 1)
            self.assertEqual(save_guard.archive_database_bytes(safety[0]), damaged)
            self.assertEqual(list(root.glob('.rose-*')), [])

    def test_dated_copy_and_download_snapshot_include_the_checked_lore_pack(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'worlds.sqlite3'
            try:
                server.init_db(str(db))
                created = self.create_world('lore-copy')
                entry = add_lore(server.LORE_PACK, 'Gate', 'A red gate.', image=True)
                dated = server.timed_backup()
                checked = save_guard.inspect_save_file(dated)
                self.assertEqual(checked['worlds'], 1)
                self.assertEqual(checked['lore_entries'], 1)
                self.assertEqual(checked['lore_images'][entry['image']['file']], JPEG)
                self.assertEqual(lore_pack.parse_record(checked['lore_record'])['entries'], [entry])
                raw = save_guard.snapshot_bytes(server.DB, str(db))
                checked_raw = save_guard.inspect_save_bytes(raw)
                self.assertEqual(checked_raw['lore_entries'], 1)
                self.assertEqual(checked_raw['lore_images'][entry['image']['file']], JPEG)
                self.assertEqual(read_save_worlds(dated)[0][0], created['code'])
            finally:
                if server.DB is not None:
                    server.DB.close()

    def test_copies_refuse_a_damaged_lore_pack_without_leaving_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'worlds.sqlite3'
            make_db(db, [('ONE23456', saved_world('ONE23456'))])
            entry = add_lore(lore_pack.folder(db), 'Gate', 'A red gate.', image=True)
            (lore_pack.folder(db) / 'images' / entry['image']['file']).write_bytes(JPEG + b'x')
            connection = sqlite3.connect(str(db))
            try:
                for action in (
                    lambda: save_guard.copy_connection(connection, str(db)),
                    lambda: save_guard.snapshot_bytes(connection, str(db)),
                ):
                    with self.assertRaises(save_guard.SaveError) as raised:
                        action()
                    self.assertIn('lore pack', str(raised.exception).lower())
            finally:
                connection.close()
            self.assertFalse((Path(tmp) / 'backups').exists())

    def test_save_archive_integrity_checks_refuse_damaged_parts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / 'worlds.sqlite3'
            make_db(db, [('ONE23456', saved_world('ONE23456'))])
            good = archive_with_lore(db, [
                {'title': 'Gate', 'text': 'A gate.', 'data': base64.b64encode(JPEG).decode('ascii')},
            ])
            checked = save_guard.inspect_save_bytes(good)
            self.assertEqual(checked['lore_entries'], 1)
            image_name = next(iter(checked['lore_images']))
            image_path = f'lore-pack/images/{image_name}'
            with zipfile.ZipFile(io.BytesIO(good), 'r') as source:
                files = {info.filename: source.read(info) for info in source.infolist()}
            manifest = json.loads(files['manifest.json'])

            def rebuilt(changes=None, add=None, drop=()):
                entries = dict(files)
                for key in drop:
                    entries.pop(key, None)
                entries.update(changes or {})
                entries.update(add or {})
                buffer = io.BytesIO()
                with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
                    for key, data in entries.items():
                        archive.writestr(key, data)
                return buffer.getvalue()

            def with_manifest(change):
                updated = json.loads(json.dumps(manifest))
                change(updated)
                raw = (json.dumps(updated, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
                return rebuilt({'manifest.json': raw})

            missing = json.loads(json.dumps(manifest))
            removed = missing['lore_pack']['images'].pop()
            missing_raw = (json.dumps(missing, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
            missing_image = rebuilt({'manifest.json': missing_raw}, drop=[removed['file']])
            tampered = JPEG + b'x'
            tampered_manifest = json.loads(json.dumps(manifest))
            tampered_manifest['lore_pack']['images'][0]['bytes'] = len(tampered)
            tampered_manifest['lore_pack']['images'][0]['sha256'] = hashlib.sha256(tampered).hexdigest()
            tampered_raw = (json.dumps(tampered_manifest, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
            tampered_image = rebuilt({'manifest.json': tampered_raw, image_path: tampered})
            bad_record = b'not json'
            bad_record_manifest = json.loads(json.dumps(manifest))
            bad_record_manifest['lore_pack']['record']['bytes'] = len(bad_record)
            bad_record_manifest['lore_pack']['record']['sha256'] = hashlib.sha256(bad_record).hexdigest()
            bad_record_raw = (json.dumps(bad_record_manifest, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
            bad_record_archive = rebuilt({'manifest.json': bad_record_raw, 'lore-pack/pack.json': bad_record})
            cases = [
                (rebuilt({'worlds.sqlite3': b'not sqlite'}), 'database does not match its manifest'),
                (with_manifest(lambda m: m['lore_pack']['record'].__setitem__('sha256', '0' * 64)),
                 'lore record does not match its manifest'),
                (with_manifest(lambda m: m['lore_pack']['images'][0].__setitem__('sha256', '0' * 64)),
                 'lore image'),
                (missing_image, 'missing from the save copy'),
                (tampered_image, 'does not match its recorded size'),
                (bad_record_archive, 'lore pack is damaged'),
                (with_manifest(lambda m: m.__setitem__('format', 'Other')), 'not a Rose save copy version 1'),
                (rebuilt(add={'notes.txt': b'extra'}), 'unexpected file'),
                (rebuilt(add={'../evil': b'extra'}), 'unsafe file name'),
                (rebuilt(drop=['lore-pack/pack.json']), 'missing a required file'),
            ]
            for raw, expected in cases:
                with self.subTest(expected=expected), self.assertRaises(save_guard.SaveError) as raised:
                    save_guard.inspect_save_bytes(raw)
                self.assertIn(expected, str(raised.exception))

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
            one_archive = archive_bytes(one)
            two_archive = archive_bytes(two)
            files = {
                'worlds-2026-12-15-090000.sqlite3': one.read_bytes(),
                'worlds-2026-12-15-100000.rose-save': one_archive,
                'worlds-2026-12-15-100000-2.rose-save': two_archive,
                'worlds-before-restore-2026-12-15-110000.rose-save': one_archive,
                'worlds-2026-12-15-120000.rose-save': b'broken backup bytes',
                'notes.sqlite3': one.read_bytes(),
                'worlds-2026-12-15-130000.rose-save.tmp': one_archive,
            }
            for name, data in files.items():
                (backups / name).write_bytes(data)
            entries = save_guard.list_backups(str(db))
            self.assertEqual([entry['name'] for entry in entries], [
                'worlds-before-restore-2026-12-15-110000.rose-save',
                'worlds-2026-12-15-100000-2.rose-save',
                'worlds-2026-12-15-100000.rose-save',
                'worlds-2026-12-15-090000.sqlite3',
            ])
            self.assertEqual([entry['worlds'] for entry in entries], [1, 2, 1, 1])
            self.assertEqual([entry['kind'] for entry in entries], ['before-restore', 'startup', 'startup', 'startup'])
            self.assertEqual([entry['lore_entries'] for entry in entries], [0, 0, 0, None])
            self.assertEqual(save_guard.backup_path(str(db), 'worlds-2026-12-15-100000.rose-save').resolve(), (backups / 'worlds-2026-12-15-100000.rose-save').resolve())
            self.assertEqual(save_guard.backup_path(str(db), 'worlds-2026-12-15-090000.sqlite3').resolve(), (backups / 'worlds-2026-12-15-090000.sqlite3').resolve())
            for name in ('../worlds.sqlite3', 'worlds-2026-12-15-100000.rose-save/../x.rose-save', '', None, 42,
                         'worlds-2026-12-15-999999.rose-save', 'worlds-2026-12-15-100000.rose-save.tmp'):
                with self.subTest(name=name), self.assertRaises(save_guard.SaveError):
                    save_guard.backup_path(str(db), name)

    def test_file_copy_keeps_damaged_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'worlds.sqlite3'
            db.write_bytes(b'damaged bytes')
            copy = save_guard.copy_file(str(db), label=save_guard.BEFORE_RESTORE, moment=1700000000)
            self.assertRegex(copy.name, r'^worlds-before-restore-\d{4}-\d{2}-\d{2}-\d{6}\.rose-save$')
            self.assertEqual(save_guard.archive_database_bytes(copy), b'damaged bytes')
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
        for pattern in ['worlds.sqlite3*', '.rose-restore-*', '.rose-copy-*', '.rose-lore-*', '.rose-lore-old-*']:
            for path in self.dir.glob(pattern):
                if path.is_dir():
                    shutil.rmtree(path, ignore_errors=True)
                else:
                    path.unlink()
        shutil.rmtree(self.dir / 'backups', ignore_errors=True)
        shutil.rmtree(self.dir / 'lore-pack', ignore_errors=True)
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

    def test_download_returns_a_checked_dated_save_copy_with_lore_pack(self):
        created = self.create()
        current = self.state(created)
        lore = add_lore(server.LORE_PACK, 'Gate', 'A red gate.', image=True)
        body, headers = self.download()
        self.assertEqual(headers['Content-Type'], CONTENT_TYPE)
        self.assertRegex(headers['Content-Disposition'], DOWNLOAD_NAME)
        self.assertEqual(headers['Cache-Control'], 'no-store')
        copy = self.dir / 'download.rose-save'
        copy.write_bytes(body)
        checked = save_guard.inspect_save_file(copy)
        self.assertFalse(checked['legacy'])
        self.assertEqual(checked['worlds'], 1)
        self.assertEqual(checked['lore_entries'], 1)
        self.assertEqual(checked['lore_images'][lore['image']['file']], JPEG)
        self.assertEqual(lore_pack.parse_record(checked['lore_record'])['entries'], [lore])
        rows = read_save_worlds(copy)
        self.assertEqual([row[0] for row in rows], [created['code']])
        saved = json.loads(rows[0][1])
        self.assertEqual(saved['revision'], current['revision'])
        self.assertEqual(saved['seed'], 'save-guard')
        self.assertEqual(list(self.dir.glob('.rose-copy-*')), [])

    def test_restore_replaces_worlds_and_lore_pack_keeps_safety_copy_and_refuses_bad_files(self):
        created = self.create('Host', 'restore-me')
        original = self.state(created)
        original_lore = add_lore(server.LORE_PACK, 'Gate', 'A red gate.', image=True)
        old_copy, _ = self.download()
        with server.LOCK:
            server.request(dict(code=created['code'], token=created['token'], op='join',
                                name='Guest', build='Artisan'))
        changed = self.state(created)
        self.assertGreater(changed['revision'], original['revision'])
        self.assertEqual(len(changed['players']), 2)
        extra = self.create('Other', 'second-world')
        with server.LOCK:
            lore_pack.delete_entry(server.LORE_PACK, original_lore['id'])
            later_lore = add_lore(server.LORE_PACK, 'Later note', 'Added after the copy.')
        with self.send('POST', self.base + '/save-restore', old_copy, {'Content-Type': CONTENT_TYPE}) as response:
            self.assertEqual(response.status, 200)
            result = json.load(response)
        self.assertEqual(result['restored'], True)
        self.assertEqual(result['worlds'], 1)
        self.assertEqual(result['lore_entries'], 1)
        self.assertRegex(result['safety_copy'], r'^worlds-before-restore-\d{4}-\d{2}-\d{2}-\d{6}(-\d+)?\.rose-save$')
        self.assertEqual(server.ACTIVE, {})
        safety = self.dir / 'backups' / result['safety_copy']
        self.assertTrue(safety.is_file())
        safety_checked = save_guard.inspect_save_file(safety)
        self.assertEqual(safety_checked['worlds'], 2)
        self.assertEqual(safety_checked['lore_entries'], 1)
        self.assertEqual(lore_pack.parse_record(safety_checked['lore_record'])['entries'], [later_lore])
        self.assertEqual(lore_pack.read(server.LORE_PACK)['entries'], [original_lore])
        self.assertEqual((Path(server.LORE_PACK) / 'images' / original_lore['image']['file']).read_bytes(), JPEG)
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
        self.assertRegex(result['safety_copy'], r'^worlds-before-restore-\d{4}-\d{2}-\d{2}-\d{6}(-\d+)?\.rose-save$')
        safety = self.dir / 'backups' / result['safety_copy']
        self.assertTrue(safety.is_file())
        with tempfile.TemporaryDirectory() as tmp:
            safety_db = Path(tmp) / 'safety.sqlite3'
            safety_db.write_bytes(save_guard.archive_database_bytes(safety))
            connection = sqlite3.connect(str(safety_db))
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
            'worlds-2026-12-15-100000.rose-save',
            'worlds-2026-12-15-100000-2.rose-save',
            'worlds-before-restore-2026-12-15-101011.rose-save',
        ]
        for name in names:
            (backups / name).write_bytes(good)
        legacy = self.dir / 'legacy.sqlite3'
        make_db(legacy, [('ONE23456', saved_world('ONE23456'))])
        (backups / 'worlds-2026-12-15-090000.sqlite3').write_bytes(legacy.read_bytes())
        (backups / 'worlds-2026-12-15-120000.rose-save').write_bytes(b'broken backup')
        (backups / 'worlds-2026-12-15-120000.rose-save.tmp').write_bytes(good)
        with self.send('GET', self.base + '/save-status') as response:
            status = json.load(response)
        self.assertFalse(status['recovery'])
        self.assertEqual(status['error'], '')
        self.assertEqual(status['last_copy'], '2026-12-15 10:10:11')
        self.assertEqual(status['max_backups'], save_guard.MAX_BACKUPS)
        self.assertEqual(status['backup_minutes'], server.BACKUP_SECONDS // 60)
        self.assertEqual([entry['name'] for entry in status['backups']], [
            'worlds-before-restore-2026-12-15-101011.rose-save',
            'worlds-2026-12-15-100000-2.rose-save',
            'worlds-2026-12-15-100000.rose-save',
            'worlds-2026-12-15-090000.sqlite3',
        ])
        self.assertEqual([entry['worlds'] for entry in status['backups']], [1, 1, 1, 1])
        self.assertEqual([entry['kind'] for entry in status['backups']], ['before-restore', 'startup', 'startup', 'startup'])
        self.assertEqual([entry['lore_entries'] for entry in status['backups']], [0, 0, 0, None])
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
        self.assertRegex(result['safety_copy'], r'^worlds-before-restore-\d{4}-\d{2}-\d{2}-\d{6}(-\d+)?\.rose-save$')
        safety = backups / result['safety_copy']
        self.assertTrue(safety.is_file())
        self.assertEqual(save_guard.inspect_save_file(safety)['worlds'], 2)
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
        self.assertEqual(result['lore_entries'], 0)
        expected = save_guard.backup_time_text(result['name'])
        self.assertEqual(result['last_copy'], expected)
        copy = self.dir / 'backups' / result['name']
        self.assertTrue(copy.is_file())
        self.assertEqual(save_guard.inspect_save_file(copy)['worlds'], 1)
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
        self.assertEqual(save_guard.inspect_save_file(self.dir / 'backups' / second['name'])['worlds'], 2)
        before = sorted(path.name for path in (self.dir / 'backups').glob('*.rose-save'))
        with mock.patch.object(save_guard.shutil, 'disk_usage', return_value=mock.Mock(free=0)):
            code, body = self.refused('POST', self.base + '/save-backup', b'{}', {'Content-Type': 'application/json'})
            self.assertEqual(code, 507, body)
            self.assertIn('Not enough free disk space', body['error'])
            code, body = self.refused('GET', self.base + '/save-copy')
            self.assertEqual(code, 507, body)
            self.assertIn('Not enough free disk space', body['error'])
        self.assertEqual(sorted(path.name for path in (self.dir / 'backups').glob('*.rose-save')), before)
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
        backup = backups / 'worlds-2026-12-15-100000.rose-save'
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
        (backups / 'worlds-2026-12-15-100000.rose-save').write_bytes(good)
        make_db(backups / 'worlds-2026-12-15-110000.sqlite3', [('BADCODE1', '{broken')])
        for name in ('../worlds.sqlite3', 'worlds-2026-12-15-100000.rose-save/../x.rose-save', '', None, 12,
                     'worlds-2026-12-15-999999.rose-save'):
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
                                  json.dumps({'name': 'worlds-2026-12-15-100000.rose-save'}).encode(),
                                  {'Content-Type': 'text/plain'})
        self.assertEqual(code, 400)
        self.assertIn('Choose a dated backup', body['error'])
        self.assertEqual(self.state(created)['revision'], before['revision'])
        self.assertEqual(save_guard.inspect_file(self.db), 1)
        self.assertEqual(list(backups.glob('worlds-before-restore-*')), [])

    def test_dated_backup_lists_and_restores_lore_pack(self):
        created = self.create('Host', 'dated-lore')
        entry = add_lore(server.LORE_PACK, 'Dated gate', 'A gate of red stone.', image=True)
        with self.send('POST', self.base + '/save-backup', b'{}', {'Content-Type': 'application/json'}) as response:
            self.assertEqual(response.status, 200)
            result = json.load(response)
        self.assertEqual(result['lore_entries'], 1)
        with server.LOCK:
            lore_pack.delete_entry(server.LORE_PACK, entry['id'])
            add_lore(server.LORE_PACK, 'Later note', 'Added after the backup.')
        with self.send('GET', self.base + '/save-status') as response:
            status = json.load(response)
        backup_entry = next(item for item in status['backups'] if item['name'] == result['name'])
        self.assertEqual(backup_entry['lore_entries'], 1)
        with self.send('POST', self.base + '/save-restore-backup',
                       json.dumps({'name': result['name']}).encode(),
                       {'Content-Type': 'application/json'}) as response:
            restored = json.load(response)
        self.assertEqual(restored['lore_entries'], 1)
        self.assertEqual(lore_pack.read(server.LORE_PACK)['entries'], [entry])
        self.assertEqual((Path(server.LORE_PACK) / 'images' / entry['image']['file']).read_bytes(), JPEG)
        self.assertEqual(self.state(created)['revision'], 0)

    def test_legacy_sqlite_restore_changes_worlds_and_keeps_lore_pack(self):
        created = self.create('Host', 'legacy-restore')
        original = self.state(created)
        kept = add_lore(server.LORE_PACK, 'Kept', 'Keep this lore.')
        legacy = self.dir / 'legacy-copy.sqlite3'
        connection = sqlite3.connect(str(legacy))
        try:
            server.DB.backup(connection)
        finally:
            connection.close()
        with server.LOCK:
            server.request(dict(code=created['code'], token=created['token'], op='join',
                                name='Guest', build='Artisan'))
        later = add_lore(server.LORE_PACK, 'Later', 'Added after the legacy copy.')
        with self.send('POST', self.base + '/save-restore', legacy.read_bytes(),
                       {'Content-Type': LEGACY_CONTENT_TYPE}) as response:
            self.assertEqual(response.status, 200)
            result = json.load(response)
        self.assertEqual(result['worlds'], 1)
        self.assertIsNone(result['lore_entries'])
        self.assertRegex(result['safety_copy'], r'^worlds-before-restore-\d{4}-\d{2}-\d{2}-\d{6}(-\d+)?\.rose-save$')
        restored = self.state(created)
        self.assertEqual(restored['revision'], original['revision'])
        self.assertEqual([entry['id'] for entry in lore_pack.read(server.LORE_PACK)['entries']], [kept['id'], later['id']])

    def test_corrupt_live_lore_pack_refuses_backup_and_download(self):
        created = self.create('Host', 'corrupt-lore')
        entry = add_lore(server.LORE_PACK, 'Gate', 'A gate.', image=True)
        image = Path(server.LORE_PACK) / 'images' / entry['image']['file']
        image.write_bytes(image.read_bytes() + b'x')
        code, body = self.refused('POST', self.base + '/save-backup', b'{}', {'Content-Type': 'application/json'})
        self.assertEqual(code, 500, body)
        self.assertIn('lore pack', body['error'].lower())
        code, body = self.refused('GET', self.base + '/save-copy')
        self.assertEqual(code, 500, body)
        self.assertIn('lore pack', body['error'].lower())
        self.assertFalse((self.dir / 'backups').exists())
        self.assertEqual(self.state(created)['revision'], 0)

    def test_legacy_restore_refuses_damaged_live_lore_pack(self):
        created = self.create('Host', 'legacy-damaged-lore')
        entry = add_lore(server.LORE_PACK, 'Gate', 'A gate.', image=True)
        image = Path(server.LORE_PACK) / 'images' / entry['image']['file']
        tampered = JPEG + b'x'
        image.write_bytes(tampered)
        legacy = self.dir / 'legacy-damaged-lore.sqlite3'
        make_db(legacy, [('ONE23456', saved_world('ONE23456'))])
        before = self.state(created)
        code, body = self.refused('POST', self.base + '/save-restore', legacy.read_bytes(), {'Content-Type': LEGACY_CONTENT_TYPE})
        self.assertEqual(code, 400, body)
        self.assertIn('cannot replace the damaged lore pack', body['error'])
        self.assertEqual(self.state(created), before)
        self.assertEqual(image.read_bytes(), tampered)
        self.assertFalse((self.dir / 'backups').exists())

    def test_failed_restore_puts_back_prior_lore_pack(self):
        created = self.create('Host', 'rollback-lore')
        prior = add_lore(server.LORE_PACK, 'Prior', 'Kept before restore.')
        target = add_lore(server.LORE_PACK, 'Target', 'Restored then rolled back.', image=True)
        copy, _ = self.download()
        with server.LOCK:
            lore_pack.delete_entry(server.LORE_PACK, target['id'])
        before = self.state(created)
        with mock.patch.object(save_guard, 'inspect_connection', side_effect=[1, 1, 999]):
            with self.assertRaises(save_guard.SaveError) as raised:
                with server.LOCK:
                    server.restore_database(copy)
        self.assertIn('did not match', str(raised.exception))
        self.assertEqual(self.state(created), before)
        self.assertEqual(lore_pack.read(server.LORE_PACK)['entries'], [prior])
        self.assertFalse((Path(server.LORE_PACK) / 'images' / target['image']['file']).exists())
        self.assertEqual(list(self.dir.glob('.rose-lore-*')), [])

    def test_restore_rollback_failure_names_safety_copy_and_restores_lore_pack(self):
        created = self.create('Host', 'rollback-failure')
        prior = add_lore(server.LORE_PACK, 'Prior', 'Kept before restore.')
        target = add_lore(server.LORE_PACK, 'Target', 'Restored then rolled back.', image=True)
        copy, _ = self.download()
        with server.LOCK:
            lore_pack.delete_entry(server.LORE_PACK, target['id'])
        with mock.patch.object(save_guard, 'inspect_connection', side_effect=[1, 1, 999]), \
             mock.patch.object(save_guard, 'archive_database_bytes', side_effect=OSError('disk failure')):
            with self.assertRaises(RuntimeError) as raised:
                with server.LOCK:
                    server.restore_database(copy)
        self.assertIn('prior database could not be put back automatically', str(raised.exception))
        self.assertRegex(str(raised.exception), r'Restore worlds-before-restore-\d{4}-\d{2}-\d{2}-\d{6}(?:-\d+)?\.rose-save from the backups folder')
        self.assertEqual(lore_pack.read(server.LORE_PACK)['entries'], [prior])
        self.assertFalse((Path(server.LORE_PACK) / 'images' / target['image']['file']).exists())
        self.assertEqual(list(self.dir.glob('.rose-lore-*')), [])

    def test_bad_lore_archive_upload_is_refused_without_change(self):
        created = self.create('Host', 'bad-lore-upload')
        add_lore(server.LORE_PACK, 'Gate', 'A gate.', image=True)
        before = self.state(created)
        good, _ = self.download()
        with zipfile.ZipFile(io.BytesIO(good), 'r') as source:
            files = {info.filename: source.read(info) for info in source.infolist()}
        image_name = next(name for name in files if name.startswith('lore-pack/images/'))
        files[image_name] = files[image_name] + b'x'
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
            for name, data in files.items():
                archive.writestr(name, data)
        code, body = self.refused('POST', self.base + '/save-restore', buffer.getvalue(),
                                  {'Content-Type': CONTENT_TYPE})
        self.assertEqual(code, 400, body)
        self.assertIn('lore image', body['error'])
        self.assertEqual(self.state(created), before)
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
            code, body = self.refused('GET', origin + '/save-status')
            self.assertEqual(code, 403, f'{address}: {body!r}')
            self.assertEqual(body['error'], save_guard.SAME_COMPUTER)
            code, body = self.refused('POST', origin + '/save-backup', b'{}',
                                      {'Content-Type': 'application/json', 'Origin': origin})
            self.assertEqual(code, 403, f'{address}: {body!r}')
            self.assertEqual(body['error'], save_guard.SAME_COMPUTER)
            code, body = self.refused('POST', origin + '/save-restore-backup',
                                      json.dumps({'name': 'worlds-2026-12-15-100000.rose-save'}).encode(),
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
        cls.one_archive = archive_with_lore(one, [
            {'title': 'One gate', 'text': 'A gate of red stone.', 'data': base64.b64encode(JPEG).decode('ascii')},
        ])
        cls.two_archive = archive_with_lore(two, [
            {'title': 'Two notes', 'text': 'A note.'},
            {'title': 'Two photo', 'data': base64.b64encode(JPEG).decode('ascii')},
        ])
        cls.valid_files = {
            'worlds-2026-12-15-100000.rose-save': cls.one_archive,
            'worlds-2026-12-15-110000.rose-save': cls.two_archive,
            'worlds-2026-12-15-120000.rose-save': b'broken backup bytes',
        }
        cls.good = cls.one_archive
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
            if path.is_dir():
                shutil.rmtree(path, ignore_errors=True)
            else:
                path.unlink()
        shutil.rmtree(self.dir / 'lore-pack', ignore_errors=True)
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
                    'worlds-2026-12-15-110000.rose-save',
                    'worlds-2026-12-15-100000.rose-save',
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
            'worlds-2026-12-15-110000.rose-save',
            'worlds-2026-12-15-100000.rose-save',
        ])
        self.assertEqual([entry['worlds'] for entry in status['backups']], [2, 1])
        self.assertEqual([entry['lore_entries'] for entry in status['backups']], [2, 1])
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
        name = 'worlds-2026-12-15-110000.rose-save'
        with self.send('POST', self.base + '/save-restore-backup',
                       json.dumps({'name': name}).encode(),
                       {'Content-Type': 'application/json'}) as response:
            self.assertEqual(response.status, 200)
            result = json.load(response)
        self.assertEqual(result['restored'], True)
        self.assertEqual(result['worlds'], 2)
        self.assertEqual(result['lore_entries'], 2)
        self.assertEqual(result['source'], name)
        self.assertRegex(result['safety_copy'], r'^worlds-before-restore-\d{4}-\d{2}-\d{2}-\d{6}(-\d+)?\.rose-save$')
        safety = self.backups / result['safety_copy']
        self.assertEqual(save_guard.archive_database_bytes(safety), self.damaged)
        self.assertIsNone(server.RECOVERY)
        self.assertEqual(save_guard.inspect_file(self.db), 2)
        restored_lore = lore_pack.read(server.LORE_PACK)
        self.assertEqual([entry['title'] for entry in restored_lore['entries']], ['Two notes', 'Two photo'])
        photo = restored_lore['entries'][1]
        self.assertEqual((Path(server.LORE_PACK) / 'images' / photo['image']['file']).read_bytes(), JPEG)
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
                                      json.dumps({'name': 'worlds-2026-12-15-100000.rose-save'}).encode(),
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
        self.assertEqual(result['lore_entries'], 1)
        self.assertRegex(result['safety_copy'], r'^worlds-before-restore-\d{4}-\d{2}-\d{2}-\d{6}(-\d+)?\.rose-save$')
        self.assertEqual(save_guard.archive_database_bytes(self.backups / result['safety_copy']), self.damaged)
        self.assertIsNone(server.RECOVERY)
        self.assertEqual(save_guard.inspect_file(self.db), 1)
        restored_lore = lore_pack.read(server.LORE_PACK)
        self.assertEqual([entry['title'] for entry in restored_lore['entries']], ['One gate'])
        image = restored_lore['entries'][0]['image']
        self.assertEqual((Path(server.LORE_PACK) / 'images' / image['file']).read_bytes(), JPEG)
        with self.send('GET', self.base + '/health') as response:
            self.assertFalse(json.load(response)['recovery'])

    def test_bad_copy_and_bad_backup_requests_leave_damaged_file(self):
        code, body = self.refused('POST', self.base + '/save-restore', b'not sqlite', {'Content-Type': CONTENT_TYPE})
        self.assertEqual(code, 400, body)
        self.assertIn('cannot be restored', body['error'])
        for name in ('../worlds.sqlite3', 'worlds-2026-12-15-100000.rose-save/../x.rose-save', '', None, 12,
                     'worlds-2026-12-15-120000.rose-save', 'worlds-2026-12-15-999999.rose-save'):
            code, body = self.refused('POST', self.base + '/save-restore-backup',
                                      json.dumps({'name': name}).encode(),
                                      {'Content-Type': 'application/json'})
            self.assertEqual(code, 400, body)
            self.assertIn('cannot be restored', body['error'])
        code, body = self.refused('POST', self.base + '/save-restore-backup',
                                  json.dumps({'name': 'worlds-2026-12-15-100000.rose-save'}).encode(),
                                  {'Content-Type': 'text/plain'})
        self.assertEqual(code, 400, body)
        self.assertIn('Choose a dated backup', body['error'])
        code, body = self.refused('POST', self.base + '/save-restore-backup',
                                  json.dumps({'name': 'worlds-2026-12-15-100000.rose-save'}).encode(),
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

    def test_legacy_restore_is_refused_while_lore_pack_recovery_is_active(self):
        root = self.dir / 'lore-recovery'
        root.mkdir()
        db = root / 'worlds.sqlite3'
        make_db(db, [('ONE23456', saved_world('ONE23456'))])
        pack = lore_pack.folder(db)
        entry = add_lore(pack, 'Gate', 'A red gate.', image=True)
        image = pack / 'images' / entry['image']['file']
        tampered = JPEG + b'x'
        image.write_bytes(tampered)
        copy, message = server.start_database_or_recover(str(db))
        self.assertIsNone(copy)
        self.assertIn('lore pack', message)
        self.assertIn('recovery mode', message)
        self.assertIsNotNone(server.RECOVERY)
        legacy = root / 'legacy.sqlite3'
        make_db(legacy, [('TWO23456', saved_world('TWO23456'))])
        backups = save_guard.backup_folder(db)
        backups.mkdir()
        legacy_name = 'worlds-2026-12-15-080000.sqlite3'
        (backups / legacy_name).write_bytes(legacy.read_bytes())
        before_db = db.read_bytes()
        before_pack = (pack / 'pack.json').read_bytes()
        for label, call in (
            ('upload', lambda: self.refused('POST', self.base + '/save-restore', legacy.read_bytes(), {'Content-Type': LEGACY_CONTENT_TYPE})),
            ('dated backup', lambda: self.refused('POST', self.base + '/save-restore-backup', json.dumps({'name': legacy_name}).encode(), {'Content-Type': 'application/json'})),
        ):
            with self.subTest(label=label):
                code, body = call()
                self.assertEqual(code, 400, body)
                self.assertIn('cannot replace the damaged lore pack', body['error'])
                self.assertIsNotNone(server.RECOVERY)
                self.assertEqual(db.read_bytes(), before_db)
                self.assertEqual((pack / 'pack.json').read_bytes(), before_pack)
                self.assertEqual(image.read_bytes(), tampered)
                self.assertEqual(list(backups.glob('worlds-before-restore-*')), [])
        good = archive_with_lore(legacy, [{'title': 'Fixed', 'text': 'A fixed note.'}])
        with self.send('POST', self.base + '/save-restore', good, {'Content-Type': CONTENT_TYPE}) as response:
            self.assertEqual(response.status, 200)
            result = json.load(response)
        self.assertEqual(result['worlds'], 1)
        self.assertEqual(result['lore_entries'], 1)
        self.assertIsNone(server.RECOVERY)
        self.assertEqual(lore_pack.read(pack)['entries'][0]['title'], 'Fixed')
        self.assertFalse(image.exists())

    def test_legacy_sqlite_upload_recovers_database_and_keeps_lore_pack(self):
        kept = add_lore(lore_pack.folder(self.db), 'Host note', 'Keep this note.')
        legacy = self.dir / 'legacy-recovery.sqlite3'
        make_db(legacy, [('ONE23456', saved_world('ONE23456'))])
        with self.send('POST', self.base + '/save-restore', legacy.read_bytes(),
                       {'Content-Type': LEGACY_CONTENT_TYPE}) as response:
            self.assertEqual(response.status, 200)
            result = json.load(response)
        self.assertEqual(result['worlds'], 1)
        self.assertIsNone(result['lore_entries'])
        self.assertIsNone(server.RECOVERY)
        self.assertEqual(save_guard.inspect_file(self.db), 1)
        self.assertEqual(lore_pack.read(lore_pack.folder(self.db))['entries'], [kept])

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
                                      json.dumps({'name': 'worlds-2026-12-15-100000.rose-save'}).encode(),
                                      {'Content-Type': 'application/json', 'Origin': origin})
            self.assertEqual(code, 403, f'{address}: {body!r}')
            self.assertEqual(body['error'], save_guard.SAME_COMPUTER)
            self.assertEqual(Path(self.db).read_bytes(), self.damaged)
            self.assertIsNotNone(server.RECOVERY)
            return
        self.fail('No non-loopback address reached the host: ' + '; '.join(failures))


if __name__ == '__main__':
    unittest.main()
