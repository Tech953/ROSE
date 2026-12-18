"""Rose-lore-pack v1: host storage, measured JPEGs, limits and same-computer writes."""
import base64
import hashlib
import ipaddress
import json
import shutil
import socket
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lore_pack
import server

ROOT = Path(__file__).resolve().parents[1]
JPEG = base64.b64decode(
    '/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0a'
    'HBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAA'
    'AAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AVN//2Q=='
)
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def record_bytes(root):
    path = Path(root) / 'pack.json'
    return path.read_bytes() if path.exists() else None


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


class LorePackStorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / 'lore-pack'

    def test_manual_text_and_jpeg_are_stored_with_measured_facts(self):
        self.assertTrue(JPEG.startswith(b'\xff\xd8\xff'))
        text = lore_pack.write_entry(self.root, {'title': '  The red gate  ', 'text': 'A gate of red stone.'})
        self.assertEqual(text['title'], 'The red gate')
        self.assertEqual(text['text'], 'A gate of red stone.')
        self.assertIsNone(text['image'])
        both = lore_pack.write_entry(self.root, {
            'title': 'Gate photograph',
            'text': 'Seen from the north approach.',
            'data': base64.b64encode(JPEG).decode('ascii'),
        })
        self.assertEqual(both['image'], {
            'file': f'img-{both["id"]}.jpg',
            'bytes': len(JPEG),
            'sha256': hashlib.sha256(JPEG).hexdigest(),
        })
        record = lore_pack.read(self.root)
        self.assertEqual(record['format'], 'Rose-lore-pack')
        self.assertEqual(record['version'], 1)
        self.assertEqual([entry['id'] for entry in record['entries']], [text['id'], both['id']])
        saved = self.root / 'images' / both['image']['file']
        self.assertEqual(saved.read_bytes(), JPEG)
        self.assertEqual(lore_pack.image_path(self.root, both['image']['file']), saved.resolve())
        for name in ('../pack.json', 'img-../../x.jpg', 'pack.json', 'IMG-aaaaaaaa.jpg',
                     'img-zzzzzzzz.jpg', f'img-{"0" * 8}.jpg', f'img-{both["id"]}.jpg/joiner'):
            self.assertIsNone(lore_pack.image_path(self.root, name), name)

    def test_limits_refuse_without_changing_the_record(self):
        for index in range(lore_pack.MAX_ENTRIES):
            lore_pack.write_entry(self.root, {'title': f'Entry {index}', 'text': f'Note {index}.'})
        before = record_bytes(self.root)
        too_large = base64.b64encode(b'\xff\xd8\xff' + b'x' * lore_pack.IMAGE_MAX).decode('ascii')
        cases = {
            'thirty-third entry': {'title': 'One more', 'text': 'No.'},
            'long title': {'title': 'x' * 121, 'text': 'No.'},
            'text over 64 KiB': {'title': 'Long text', 'text': 'é' * 32769},
            'four MiB plus one': {'title': 'Large image', 'data': too_large},
            'not base64': {'title': 'Bad image', 'data': 'not base64'},
            'not a JPEG': {'title': 'PNG image', 'data': base64.b64encode(b'\x89PNG\r\n\x1a\n' + b'x' * 40).decode('ascii')},
            'extra field': {'title': 'Extra', 'text': 'No.', 'route': 'foothills'},
            'empty entry': {'title': 'Empty'},
            'empty text': {'title': 'Empty text', 'text': '   '},
        }
        for label, payload in cases.items():
            with self.subTest(case=label), self.assertRaises(ValueError):
                lore_pack.write_entry(self.root, payload)
            self.assertEqual(record_bytes(self.root), before, label)
        self.assertEqual(len(lore_pack.read(self.root)['entries']), lore_pack.MAX_ENTRIES)

    def test_exact_image_limit_is_accepted(self):
        raw = b'\xff\xd8\xff' + b'\x00' * (lore_pack.IMAGE_MAX - 3)
        entry = lore_pack.write_entry(self.root, {
            'title': 'Exact limit',
            'data': base64.b64encode(raw).decode('ascii'),
        })
        self.assertEqual(entry['image']['bytes'], lore_pack.IMAGE_MAX)
        self.assertEqual((self.root / 'images' / entry['image']['file']).stat().st_size, lore_pack.IMAGE_MAX)

    def test_total_image_limit_is_enforced(self):
        with mock.patch.object(lore_pack, 'IMAGES_TOTAL_MAX', len(JPEG) + 1):
            lore_pack.write_entry(self.root, {'title': 'First', 'data': base64.b64encode(JPEG).decode('ascii')})
            with self.assertRaisesRegex(ValueError, '32 MiB'):
                lore_pack.write_entry(self.root, {'title': 'Second', 'data': base64.b64encode(JPEG).decode('ascii')})
        self.assertEqual(len(lore_pack.read(self.root)['entries']), 1)

    def test_failed_record_write_removes_the_new_image(self):
        kept = lore_pack.write_entry(self.root, {'title': 'Kept', 'data': base64.b64encode(JPEG).decode('ascii')})
        before = record_bytes(self.root)
        with mock.patch.object(lore_pack, '_write_record', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                lore_pack.write_entry(self.root, {'title': 'Lost', 'data': base64.b64encode(JPEG + b'x').decode('ascii')})
        self.assertEqual(record_bytes(self.root), before)
        self.assertEqual(sorted(path.name for path in (self.root / 'images').iterdir()), [kept['image']['file']])
        self.assertEqual(len(lore_pack.read(self.root)['entries']), 1)
        self.assertEqual([path.name for path in self.root.rglob('*.tmp')], [])

    def test_pack_folder_sits_beside_the_database(self):
        database = self.root.parent / 'worlds.sqlite3'
        self.assertEqual(lore_pack.folder(database), self.root.resolve())

    def test_snapshot_returns_checked_record_and_images(self):
        entry = lore_pack.write_entry(self.root, {
            'title': 'Gate', 'text': 'A gate.', 'data': base64.b64encode(JPEG).decode('ascii'),
        })
        record, images = lore_pack.snapshot(self.root)
        self.assertEqual(lore_pack.parse_record(record)['entries'], [entry])
        self.assertEqual(images, {entry['image']['file']: JPEG})
        self.assertEqual(lore_pack.validate_snapshot(record, images)['entries'], [entry])
        image = self.root / 'images' / entry['image']['file']
        tampered = JPEG + b'x'
        image.write_bytes(tampered)
        with self.assertRaisesRegex(ValueError, 'recorded size'):
            lore_pack.snapshot(self.root)
        with self.assertRaisesRegex(ValueError, 'recorded size'):
            lore_pack.validate_snapshot(record, {entry['image']['file']: tampered})
        image.unlink()
        with self.assertRaisesRegex(ValueError, 'cannot be read'):
            lore_pack.snapshot(self.root)
        with self.assertRaisesRegex(ValueError, 'missing from the save copy'):
            lore_pack.validate_snapshot(record, {})
        with self.assertRaisesRegex(ValueError, 'unexpected lore image'):
            lore_pack.validate_snapshot(record, {entry['image']['file']: JPEG, 'img-00000000.jpg': JPEG})

    def test_snapshot_missing_pack_is_empty_and_raw_snapshot_keeps_damage(self):
        record, images = lore_pack.snapshot(self.root)
        self.assertEqual(lore_pack.parse_record(record), lore_pack.empty())
        self.assertEqual(images, {})
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / 'pack.json').write_bytes(b'not json')
        orphan = self.root / 'images' / 'img-00000000.jpg'
        orphan.parent.mkdir(parents=True, exist_ok=True)
        orphan.write_bytes(JPEG)
        raw_record, raw_images = lore_pack.raw_snapshot(self.root)
        self.assertEqual(raw_record, b'not json')
        self.assertEqual(raw_images, {'img-00000000.jpg': JPEG})
        with self.assertRaises(ValueError):
            lore_pack.snapshot(self.root)

    def test_edit_keeps_id_and_image_and_can_remove_the_jpeg(self):
        entry = lore_pack.write_entry(self.root, {
            'title': 'Old gate',
            'text': 'Old text.',
            'data': base64.b64encode(JPEG).decode('ascii'),
        })
        image_file = self.root / 'images' / entry['image']['file']
        updated = lore_pack.update_entry(
            self.root, entry['id'], {'title': ' New gate ', 'text': 'First line.\nSecond line.'}
        )
        self.assertEqual(updated['id'], entry['id'])
        self.assertEqual(updated['title'], 'New gate')
        self.assertEqual(updated['text'], 'First line.\nSecond line.')
        self.assertEqual(updated['image'], entry['image'])
        self.assertTrue(image_file.is_file())
        self.assertEqual(lore_pack.read(self.root)['entries'], [updated])

        photo_only = lore_pack.update_entry(self.root, entry['id'], {'title': 'Gate photograph', 'text': ''})
        self.assertEqual(photo_only['image'], entry['image'])
        self.assertEqual(photo_only['text'], '')
        before = record_bytes(self.root)
        with self.assertRaisesRegex(ValueError, 'text or a JPEG'):
            lore_pack.update_entry(
                self.root, entry['id'], {'title': 'No content', 'text': '', 'remove_image': True}
            )
        self.assertEqual(record_bytes(self.root), before)
        self.assertTrue(image_file.is_file())

        removed = lore_pack.update_entry(
            self.root, entry['id'], {'title': 'Gate note', 'text': 'A note.', 'remove_image': True}
        )
        self.assertIsNone(removed['image'])
        self.assertFalse(image_file.exists())
        self.assertIsNone(lore_pack.image_path(self.root, entry['image']['file']))

    def test_edit_validation_rejects_bad_documents_without_change(self):
        entry = lore_pack.write_entry(self.root, {
            'title': 'Kept',
            'text': 'Kept text.',
            'data': base64.b64encode(JPEG).decode('ascii'),
        })
        before = record_bytes(self.root)
        image_file = self.root / 'images' / entry['image']['file']
        cases = {
            'missing text': {'title': 'No text'},
            'extra field': {'title': 'Extra', 'text': 'No.', 'extra': True},
            'blank title': {'title': '   ', 'text': 'No.'},
            'long title': {'title': 'x' * 121, 'text': 'No.'},
            'bad remove flag': {'title': 'Flag', 'text': 'No.', 'remove_image': 'yes'},
            'text over 64 KiB': {'title': 'Long', 'text': 'é' * 32769},
            'remove the only content': {'title': 'Empty', 'text': '   ', 'remove_image': True},
        }
        for label, payload in cases.items():
            with self.subTest(case=label), self.assertRaises(ValueError):
                lore_pack.update_entry(self.root, entry['id'], payload)
            self.assertEqual(record_bytes(self.root), before, label)
            self.assertTrue(image_file.is_file(), label)
        for ident in ('00000000', '../bad', '', 'ABCDEF12'):
            with self.assertRaises(lore_pack.MissingEntry):
                lore_pack.update_entry(self.root, ident, {'title': 'Missing', 'text': 'No.'})
            with self.assertRaises(lore_pack.MissingEntry):
                lore_pack.delete_entry(self.root, ident)
        self.assertEqual(record_bytes(self.root), before)

    def test_delete_removes_only_the_named_entry_and_its_jpeg(self):
        text = lore_pack.write_entry(self.root, {'title': 'Text only', 'text': 'Keep or remove.'})
        image = lore_pack.write_entry(self.root, {
            'title': 'Photo',
            'data': base64.b64encode(JPEG).decode('ascii'),
        })
        image_file = self.root / 'images' / image['image']['file']
        self.assertEqual(lore_pack.delete_entry(self.root, text['id']), text)
        self.assertEqual([entry['id'] for entry in lore_pack.read(self.root)['entries']], [image['id']])
        with self.assertRaises(lore_pack.MissingEntry):
            lore_pack.delete_entry(self.root, text['id'])
        self.assertEqual(lore_pack.delete_entry(self.root, image['id']), image)
        self.assertFalse(image_file.exists())
        self.assertIsNone(lore_pack.image_path(self.root, image['image']['file']))
        self.assertEqual(lore_pack.read(self.root)['entries'], [])

    def test_failed_record_write_keeps_prior_pack_for_edit_and_delete(self):
        entry = lore_pack.write_entry(self.root, {
            'title': 'Kept',
            'text': 'Kept text.',
            'data': base64.b64encode(JPEG).decode('ascii'),
        })
        before = record_bytes(self.root)
        image_file = self.root / 'images' / entry['image']['file']
        with mock.patch.object(lore_pack, '_write_record', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                lore_pack.update_entry(self.root, entry['id'], {'title': 'Lost edit', 'text': 'No.'})
            self.assertEqual(record_bytes(self.root), before)
            self.assertTrue(image_file.is_file())
            with self.assertRaises(OSError):
                lore_pack.delete_entry(self.root, entry['id'])
            self.assertEqual(record_bytes(self.root), before)
            self.assertTrue(image_file.is_file())
        self.assertEqual(lore_pack.read(self.root)['entries'], [entry])


class LorePackHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = str(Path(cls.tmp.name) / 'worlds.db')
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
        shutil.rmtree(server.LORE_PACK, ignore_errors=True)

    def send(self, method, url, payload=None, headers=None, timeout=10):
        body = json.dumps(payload).encode('utf-8') if payload is not None else None
        request_headers = dict(headers or {})
        if body is not None:
            request_headers.setdefault('Content-Type', 'application/json')
        request = urllib.request.Request(url, data=body, method=method, headers=request_headers)
        return OPENER.open(request, timeout=timeout)

    def post(self, url, payload, headers=None, timeout=10):
        return self.send('POST', url, payload, headers, timeout)

    def refused(self, method, url, payload=None, headers=None, timeout=10):
        with self.assertRaises(urllib.error.HTTPError) as raised:
            self.send(method, url, payload, headers, timeout)
        exc = raised.exception
        try:
            return exc.code, exc.read()
        finally:
            exc.close()

    def test_lore_routes_serve_the_pack_and_exact_jpeg(self):
        with self.post(self.base + '/lore-pack', {'title': 'Red gate', 'text': 'A gate of red stone.'}) as response:
            self.assertEqual(response.status, 201)
            text_entry = json.load(response)['entry']
        self.assertIsNone(text_entry['image'])
        with self.post(self.base + '/lore-pack', {
            'title': 'Gate photograph', 'data': base64.b64encode(JPEG).decode('ascii'),
        }) as response:
            self.assertEqual(response.status, 201)
            image_entry = json.load(response)['entry']
        self.assertEqual(image_entry['image']['bytes'], len(JPEG))
        self.assertEqual(image_entry['image']['sha256'], hashlib.sha256(JPEG).hexdigest())
        with urllib.request.urlopen(self.base + '/lore-pack.json', timeout=5) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers['Content-Type'], 'application/json; charset=utf-8')
            record = json.load(response)
        self.assertEqual(record['format'], 'Rose-lore-pack')
        self.assertEqual([entry['title'] for entry in record['entries']], ['Red gate', 'Gate photograph'])
        with urllib.request.urlopen(self.base + '/lore-pack/images/' + image_entry['image']['file'], timeout=5) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers['Content-Type'], 'image/jpeg')
            self.assertEqual(response.read(), JPEG)
        with self.assertRaises(urllib.error.HTTPError) as missing:
            urllib.request.urlopen(self.base + '/lore-pack/images/img-00000000.jpg', timeout=5)
        try:
            self.assertEqual(missing.exception.code, 404)
        finally:
            missing.exception.close()
        with urllib.request.urlopen(self.base + '/lore-pack.html', timeout=5) as response:
            page = response.read().decode('utf-8')
            self.assertEqual(response.status, 200)
        for element in ('lore-form', 'lore-title', 'lore-text', 'lore-image', 'lore-image-label',
                        'lore-edit-note', 'lore-remove-image-label', 'lore-remove-image',
                        'lore-save', 'lore-cancel', 'lore-status', 'lore-entries'):
            self.assertIn(f'id="{element}"', page)
        self.assertIn('/lore-pack.js', page)
        with urllib.request.urlopen(self.base + '/lore-pack.js', timeout=5) as response:
            self.assertEqual(response.read(), (ROOT / 'static' / 'lore-pack.js').read_bytes())

    def test_edit_and_delete_routes_change_one_entry(self):
        with self.post(self.base + '/lore-pack', {'title': 'Red gate', 'text': 'A gate of red stone.'}) as response:
            text_entry = json.load(response)['entry']
        with self.post(self.base + '/lore-pack', {
            'title': 'Gate photograph',
            'text': 'Seen from the north.',
            'data': base64.b64encode(JPEG).decode('ascii'),
        }) as response:
            image_entry = json.load(response)['entry']
        text_url = self.base + '/lore-pack/' + text_entry['id']
        image_url = self.base + '/lore-pack/' + image_entry['id']

        with self.send('PATCH', text_url, {'title': 'Red arch', 'text': 'A changed gate.'}) as response:
            self.assertEqual(response.status, 200)
            changed = json.load(response)['entry']
        self.assertEqual(changed['id'], text_entry['id'])
        self.assertEqual(changed['title'], 'Red arch')
        self.assertEqual(changed['text'], 'A changed gate.')
        self.assertIsNone(changed['image'])

        with self.send('PATCH', image_url, {'title': 'Gate photo', 'text': 'A new caption.'}) as response:
            self.assertEqual(response.status, 200)
            changed_image = json.load(response)['entry']
        self.assertEqual(changed_image['id'], image_entry['id'])
        self.assertEqual(changed_image['image'], image_entry['image'])
        with urllib.request.urlopen(
            self.base + '/lore-pack/images/' + image_entry['image']['file'], timeout=5
        ) as response:
            self.assertEqual(response.read(), JPEG)

        with self.send('DELETE', text_url) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(json.load(response)['entry']['id'], text_entry['id'])
        with urllib.request.urlopen(self.base + '/lore-pack.json', timeout=5) as response:
            self.assertEqual([entry['id'] for entry in json.load(response)['entries']], [image_entry['id']])
        with self.send('DELETE', image_url) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(json.load(response)['entry']['id'], image_entry['id'])
        with urllib.request.urlopen(self.base + '/lore-pack.json', timeout=5) as response:
            self.assertEqual(json.load(response)['entries'], [])
        with self.assertRaises(urllib.error.HTTPError) as missing:
            urllib.request.urlopen(self.base + '/lore-pack/images/' + image_entry['image']['file'], timeout=5)
        try:
            self.assertEqual(missing.exception.code, 404)
        finally:
            missing.exception.close()

    def test_edit_can_remove_the_jpeg_over_http(self):
        with self.post(self.base + '/lore-pack', {
            'title': 'Photo note',
            'text': 'A caption.',
            'data': base64.b64encode(JPEG).decode('ascii'),
        }) as response:
            entry = json.load(response)['entry']
        with self.send('PATCH', self.base + '/lore-pack/' + entry['id'], {
            'title': 'Photo note', 'text': 'A new caption.', 'remove_image': True,
        }) as response:
            self.assertEqual(response.status, 200)
            changed = json.load(response)['entry']
        self.assertIsNone(changed['image'])
        self.assertEqual(changed['text'], 'A new caption.')
        with self.assertRaises(urllib.error.HTTPError) as missing:
            urllib.request.urlopen(self.base + '/lore-pack/images/' + entry['image']['file'], timeout=5)
        try:
            self.assertEqual(missing.exception.code, 404)
        finally:
            missing.exception.close()

        with self.post(self.base + '/lore-pack', {
            'title': 'Only a photo', 'data': base64.b64encode(JPEG).decode('ascii'),
        }) as response:
            photo = json.load(response)['entry']
        before = record_bytes(server.LORE_PACK)
        code, body = self.refused('PATCH', self.base + '/lore-pack/' + photo['id'], {
            'title': 'No content', 'text': '', 'remove_image': True,
        })
        self.assertEqual(code, 400)
        self.assertIn('text or a JPEG', json.loads(body)['error'])
        self.assertEqual(record_bytes(server.LORE_PACK), before)
        self.assertTrue((Path(server.LORE_PACK) / 'images' / photo['image']['file']).is_file())

    def test_edit_validation_and_missing_ids_leave_the_pack_unchanged(self):
        with self.post(self.base + '/lore-pack', {'title': 'Kept', 'text': 'Kept text.'}) as response:
            entry = json.load(response)['entry']
        before = record_bytes(server.LORE_PACK)
        url = self.base + '/lore-pack/' + entry['id']
        for payload in (
            {'title': 'No text'},
            {'title': 'Extra', 'text': 'No.', 'extra': True},
            {'title': '   ', 'text': 'No.'},
            {'title': 'Flag', 'text': 'No.', 'remove_image': 'yes'},
        ):
            code, body = self.refused('PATCH', url, payload)
            self.assertEqual(code, 400, body)
            self.assertEqual(record_bytes(server.LORE_PACK), before)
        code, body = self.refused('PATCH', url, {'title': 'Text', 'text': 'No.'},
                                  {'Content-Type': 'text/plain'})
        self.assertEqual(code, 400)
        self.assertIn('JSON required', json.loads(body)['error'])
        for method, missing in (
            ('PATCH', self.base + '/lore-pack/00000000'),
            ('DELETE', self.base + '/lore-pack/00000000'),
            ('PATCH', self.base + '/lore-pack/not-an-id'),
            ('DELETE', self.base + '/lore-pack/not-an-id'),
        ):
            code, body = self.refused(method, missing,
                                      {'title': 'Missing', 'text': 'No.'} if method == 'PATCH' else None)
            self.assertEqual(code, 404, body)
            self.assertEqual(json.loads(body)['error'], 'Lore entry not found.')
            self.assertEqual(record_bytes(server.LORE_PACK), before)

    def test_lan_address_cannot_write_the_pack(self):
        addresses = lan_addresses()
        if not addresses:
            self.skipTest('This machine has no non-loopback IPv4 address.')
        with self.post(self.base + '/lore-pack', {'title': 'Host entry', 'text': 'Written on the host.'}) as response:
            self.assertEqual(response.status, 201)
            host_entry = json.load(response)['entry']
        before = record_bytes(server.LORE_PACK)
        failures = []
        for address in addresses:
            origin = f'http://{address}:{self.http.server_port}'
            try:
                with OPENER.open(origin + '/lore-pack.json', timeout=5) as response:
                    readable = json.load(response)
            except (urllib.error.URLError, OSError) as exc:
                failures.append(f'{address}: read failed: {exc}')
                continue
            self.assertEqual(readable['format'], 'Rose-lore-pack')
            code, body = self.refused('POST', origin + '/lore-pack', {
                'title': 'Network entry', 'text': 'This must not be saved.',
            }, {'Origin': origin})
            self.assertEqual(code, 403, f'{address}: {body!r}')
            self.assertEqual(json.loads(body)['error'], lore_pack.SAME_COMPUTER)
            code, body = self.refused('PATCH', origin + '/lore-pack/' + host_entry['id'], {
                'title': 'Network edit', 'text': 'This must not be saved.',
            }, {'Origin': origin})
            self.assertEqual(code, 403, f'{address}: {body!r}')
            self.assertEqual(json.loads(body)['error'], lore_pack.SAME_COMPUTER)
            code, body = self.refused('DELETE', origin + '/lore-pack/' + host_entry['id'], None, {'Origin': origin})
            self.assertEqual(code, 403, f'{address}: {body!r}')
            self.assertEqual(json.loads(body)['error'], lore_pack.SAME_COMPUTER)
            self.assertEqual(record_bytes(server.LORE_PACK), before)
            self.assertEqual([entry['title'] for entry in lore_pack.read(server.LORE_PACK)['entries']], ['Host entry'])
            # The refusal must come first: send a huge length and no body. A guard after
            # self.rfile.read(n) would wait for the missing bytes instead of refusing.
            with socket.create_connection((address, self.http.server_port), timeout=5) as raw:
                head = (f'POST /lore-pack HTTP/1.0\r\nHost: {address}:{self.http.server_port}\r\n'
                        f'Origin: http://{address}:{self.http.server_port}\r\n'
                        'Content-Type: application/json\r\nContent-Length: 100000000\r\n\r\n')
                raw.sendall(head.encode('ascii'))
                raw.settimeout(5)
                chunks = []
                while True:
                    try:
                        chunk = raw.recv(4096)
                    except socket.timeout:
                        self.fail('The host waited for the unreceived body instead of refusing it.')
                    if not chunk:
                        break
                    chunks.append(chunk)
            raw_response = b''.join(chunks)
            self.assertIn(b'403', raw_response.split(b'\r\n', 1)[0], raw_response[:200])
            self.assertIn(lore_pack.SAME_COMPUTER.encode('utf-8'), raw_response)
            self.assertEqual(record_bytes(server.LORE_PACK), before)
            return
        self.fail('No non-loopback address reached the host: ' + '; '.join(failures))

    def test_foreign_origin_cannot_write_the_pack(self):
        with self.post(self.base + '/lore-pack', {'title': 'Cross origin', 'text': 'Keep this.'}) as response:
            entry = json.load(response)['entry']
        before = record_bytes(server.LORE_PACK)
        code, body = self.refused('POST', self.base + '/lore-pack', {'title': 'Cross origin', 'text': 'No.'},
                                  {'Origin': 'http://other.example'})
        self.assertEqual(code, 400)
        self.assertIn('Cross-origin actions are not accepted.', json.loads(body)['error'])
        code, body = self.refused('PATCH', self.base + '/lore-pack/' + entry['id'],
                                  {'title': 'Changed', 'text': 'No.'}, {'Origin': 'http://other.example'})
        self.assertEqual(code, 400)
        self.assertIn('Cross-origin actions are not accepted.', json.loads(body)['error'])
        code, body = self.refused('DELETE', self.base + '/lore-pack/' + entry['id'], None,
                                  {'Origin': 'http://other.example'})
        self.assertEqual(code, 400)
        self.assertIn('Cross-origin actions are not accepted.', json.loads(body)['error'])
        self.assertEqual(record_bytes(server.LORE_PACK), before)
        self.assertEqual(lore_pack.read(server.LORE_PACK)['entries'][0]['title'], 'Cross origin')

    def test_lore_writes_do_not_change_saved_worlds(self):
        before = server.DB.execute('SELECT COUNT(*) FROM worlds').fetchone()[0]
        with self.post(self.base + '/lore-pack', {'title': 'No world', 'text': 'This is not a save.'}) as response:
            self.assertEqual(response.status, 201)
            entry = json.load(response)['entry']
        with self.send('PATCH', self.base + '/lore-pack/' + entry['id'], {'title': 'No world yet', 'text': 'Still no save.'}) as response:
            self.assertEqual(response.status, 200)
        with self.send('DELETE', self.base + '/lore-pack/' + entry['id']) as response:
            self.assertEqual(response.status, 200)
        after = server.DB.execute('SELECT COUNT(*) FROM worlds').fetchone()[0]
        self.assertEqual(after, before)
        self.assertEqual(lore_pack.read(server.LORE_PACK)['entries'], [])

    def test_pack_folder_sits_beside_the_database(self):
        self.assertEqual(Path(server.LORE_PACK), (Path(self.db).parent / 'lore-pack').resolve())


class LorePackRestartTests(unittest.TestCase):
    def test_pack_survives_a_restart_on_another_port(self):
        with tempfile.TemporaryDirectory() as tmp:
            database = str(Path(tmp) / 'worlds.db')
            server.init_db(database)
            first = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
            thread = threading.Thread(target=first.serve_forever, daemon=True)
            thread.start()
            try:
                url = f'http://127.0.0.1:{first.server_port}/lore-pack'
                body = json.dumps({'title': 'Persistent', 'text': 'Beside the database.',
                                   'data': base64.b64encode(JPEG).decode('ascii')}).encode('utf-8')
                request = urllib.request.Request(url, data=body, method='POST',
                                                 headers={'Content-Type': 'application/json'})
                with OPENER.open(request, timeout=5) as response:
                    saved = json.load(response)['entry']
                first.shutdown()
                first.server_close()
                thread.join()
                server.DB.close()
                server.init_db(database)
                second = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
                second_thread = threading.Thread(target=second.serve_forever, daemon=True)
                second_thread.start()
                try:
                    with urllib.request.urlopen(f'http://127.0.0.1:{second.server_port}/lore-pack.json', timeout=5) as response:
                        record = json.load(response)
                    self.assertEqual(record['entries'], [saved])
                    with urllib.request.urlopen(
                        f'http://127.0.0.1:{second.server_port}/lore-pack/images/{saved["image"]["file"]}', timeout=5
                    ) as response:
                        self.assertEqual(response.read(), JPEG)
                finally:
                    second.shutdown()
                    second.server_close()
                    second_thread.join()
            finally:
                server.DB.close()


if __name__ == '__main__':
    unittest.main()
