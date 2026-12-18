"""Rose-lore-pack v1: host-stored, bounded manual lore and measured JPEGs.

The pack lives beside the SQLite database, never inside the game source. The
host writes it; every client may read it. A write is accepted only when the
request arrives on this computer's loopback interface.
"""
import base64
import binascii
import hashlib
import ipaddress
import json
import os
import re
import secrets
from pathlib import Path

FORMAT = 'Rose-lore-pack'
VERSION = 1
MAX_ENTRIES = 32
TITLE_MAX = 120
TEXT_MAX = 64 * 1024
IMAGE_MAX = 4 * 1024 * 1024
IMAGES_TOTAL_MAX = 32 * 1024 * 1024
BODY_MAX = 6 * 1024 * 1024
SAME_COMPUTER = 'Lore entries can only be saved from the host computer. Open Rose on the host and try again.'

ENTRY_KEYS = {'id', 'title', 'text', 'image'}
IMAGE_KEYS = {'file', 'bytes', 'sha256'}
ID = re.compile(r'[0-9a-f]{8}\Z')
FILE = re.compile(r'img-([0-9a-f]{8})\.jpg\Z')
SHA256 = re.compile(r'[0-9a-f]{64}\Z')
JPEG_MAGIC = b'\xff\xd8\xff'


def folder(database_path):
    """Return the lore-pack folder beside the supplied database."""
    return Path(database_path).resolve().parent / 'lore-pack'


def empty():
    return {'format': FORMAT, 'version': VERSION, 'entries': []}


def is_loopback(address):
    """True only for a loopback client address; False for anything unknown."""
    try:
        return ipaddress.ip_address(str(address)).is_loopback
    except ValueError:
        return False


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _title(value):
    _require(isinstance(value, str), 'Use a title of 1–120 characters.')
    title = value.strip()
    _require(1 <= len(title) <= TITLE_MAX, 'Use a title of 1–120 characters.')
    return title


def _text(value):
    _require(isinstance(value, str), 'Text must be a string.')
    _require(len(value.encode('utf-8')) <= TEXT_MAX, 'Text must be at most 64 KiB.')
    return value


def _image(data):
    _require(isinstance(data, str) and data, 'Image data must be base64.')
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError('Image data must be base64.') from exc
    _require(0 < len(raw) <= IMAGE_MAX, 'Choose a JPEG of 4 MiB or less.')
    _require(raw.startswith(JPEG_MAGIC), 'The image must be a JPEG.')
    return raw


def encode_record(record):
    """Return the canonical UTF-8 bytes for one checked pack record."""
    return (json.dumps(record, ensure_ascii=False, indent=2) + '\n').encode('utf-8')


def parse_record(data):
    """Parse and strictly check a saved pack record from UTF-8 bytes."""
    try:
        raw = json.loads(data.decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError('The saved lore pack record cannot be read.') from exc
    _require(isinstance(raw, dict) and set(raw) == {'format', 'version', 'entries'},
             'The saved lore pack record is not valid.')
    _require(raw['format'] == FORMAT and raw['version'] == VERSION and type(raw['version']) is int,
             'The saved lore pack record is not version 1.')
    _require(isinstance(raw['entries'], list) and len(raw['entries']) <= MAX_ENTRIES,
             'The saved lore pack holds more than 32 entries.')
    entries = []
    seen = set()
    for item in raw['entries']:
        _require(isinstance(item, dict) and set(item) == ENTRY_KEYS,
                 'A saved lore entry has an unexpected field.')
        ident = item['id']
        _require(isinstance(ident, str) and ID.fullmatch(ident) is not None,
                 'A saved lore entry has an invalid id.')
        _require(ident not in seen, 'A saved lore entry repeats an id.')
        seen.add(ident)
        title = item['title']
        _require(isinstance(title, str) and 1 <= len(title) <= TITLE_MAX,
                 'A saved lore entry has an invalid title.')
        text = item['text']
        _require(isinstance(text, str) and len(text.encode('utf-8')) <= TEXT_MAX,
                 'A saved lore entry has invalid text.')
        image = item['image']
        if image is not None:
            _require(isinstance(image, dict) and set(image) == IMAGE_KEYS,
                     'A saved lore image has an unexpected field.')
            _require(image['file'] == f'img-{ident}.jpg',
                     'A saved lore image does not match its entry.')
            _require(type(image['bytes']) is int and 0 < image['bytes'] <= IMAGE_MAX,
                     'A saved lore image has an invalid size.')
            _require(isinstance(image['sha256'], str) and SHA256.fullmatch(image['sha256']) is not None,
                     'A saved lore image has an invalid SHA-256.')
        _require(bool(text) or image is not None,
                 'A saved lore entry holds no text or image.')
        entries.append({'id': ident, 'title': title, 'text': text, 'image': image})
    return {'format': FORMAT, 'version': VERSION, 'entries': entries}


def read(root):
    """Read and strictly check the saved pack. A missing pack is empty."""
    pack = Path(root) / 'pack.json'
    if not pack.is_file():
        return empty()
    try:
        data = pack.read_bytes()
    except OSError as exc:
        raise ValueError('The saved lore pack record cannot be read.') from exc
    return parse_record(data)


def _check_image(image, raw):
    """Check one saved JPEG against its recorded size, SHA-256 and JPEG header."""
    name = image['file']
    _require(len(raw) == image['bytes'],
             f'The saved lore image {name} does not match its recorded size.')
    _require(hashlib.sha256(raw).hexdigest() == image['sha256'],
             f'The saved lore image {name} does not match its recorded SHA-256.')
    _require(raw.startswith(JPEG_MAGIC), f'The saved lore image {name} is not a JPEG.')


def snapshot(root):
    """Return checked pack.json bytes and referenced JPEG bytes for a save copy."""
    root = Path(root)
    pack = root / 'pack.json'
    if not pack.is_file():
        return encode_record(empty()), {}
    try:
        data = pack.read_bytes()
    except OSError as exc:
        raise ValueError('The saved lore pack record cannot be read.') from exc
    record = parse_record(data)
    images = {}
    for entry in record['entries']:
        image = entry['image']
        if image is None:
            continue
        try:
            raw = (root / 'images' / image['file']).read_bytes()
        except OSError as exc:
            raise ValueError(f'The saved lore image {image["file"]} cannot be read.') from exc
        _check_image(image, raw)
        images[image['file']] = raw
    return data, images


def validate_snapshot(record_data, images):
    """Check a save copy's lore record and JPEG bytes; return the checked record."""
    record = parse_record(record_data)
    expected = {}
    for entry in record['entries']:
        image = entry['image']
        if image is None:
            continue
        name = image['file']
        _require(name in images, f'The saved lore image {name} is missing from the save copy.')
        raw = images[name]
        _check_image(image, raw)
        expected[name] = raw
    extra = sorted(set(images) - set(expected))
    _require(not extra, f'The save copy has an unexpected lore image: {extra[0] if extra else ""}.')
    return record


def raw_snapshot(root):
    """Return raw pack.json and image bytes for a safety copy, without validation."""
    root = Path(root)
    pack = root / 'pack.json'
    if pack.is_file():
        try:
            data = pack.read_bytes()
        except OSError as exc:
            raise ValueError('The saved lore pack record cannot be read.') from exc
    else:
        data = encode_record(empty())
    images = {}
    images_dir = root / 'images'
    if images_dir.is_dir():
        for path in sorted(images_dir.iterdir()):
            if path.is_file() and FILE.fullmatch(path.name):
                try:
                    images[path.name] = path.read_bytes()
                except OSError as exc:
                    raise ValueError(f'The saved lore image {path.name} cannot be read.') from exc
    return data, images


def write_snapshot(root, record_data, images):
    """Write a checked record and its images into a fresh folder."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    if images:
        (root / 'images').mkdir(parents=True, exist_ok=True)
        for name, raw in sorted(images.items()):
            _write_file(root / 'images' / name, raw)
    _write_file(root / 'pack.json', record_data)


def image_path(root, name):
    """Return the exact saved JPEG for a name in the current record, else None."""
    _require_match = FILE.fullmatch(str(name))
    if _require_match is None:
        return None
    try:
        record = read(root)
    except (OSError, ValueError):
        return None
    if not any(entry['image'] and entry['image']['file'] == name for entry in record['entries']):
        return None
    images = (Path(root) / 'images').resolve()
    path = (images / name).resolve()
    if not path.is_relative_to(images) or not path.is_file():
        return None
    return path


class MissingEntry(ValueError):
    """The requested entry is not in the saved pack."""


def write_entry(root, payload):
    """Validate, then atomically write one entry and its optional JPEG."""
    root = Path(root)
    _require(isinstance(payload, dict), 'Send a JSON object.')
    keys = set(payload)
    _require(keys in ({'title', 'text'}, {'title', 'data'}, {'title', 'text', 'data'}),
             'Send a title with text, one JPEG, or both.')
    title = _title(payload['title'])
    text = _text(payload.get('text', ''))
    raw = _image(payload['data']) if 'data' in payload else None
    _require(bool(text.strip()) or raw is not None, 'Enter text or choose a JPEG.')

    record = read(root)
    entries = record['entries']
    _require(len(entries) < MAX_ENTRIES, 'The lore pack holds at most 32 entries.')
    if raw is not None:
        total = sum(entry['image']['bytes'] for entry in entries if entry['image'])
        _require(total + len(raw) <= IMAGES_TOTAL_MAX, 'The lore pack images total at most 32 MiB.')

    used = {entry['id'] for entry in entries}
    while True:
        ident = secrets.token_hex(4)
        if ident not in used:
            break
    name = f'img-{ident}.jpg'
    image = None
    image_file = None
    if raw is not None:
        image = {'file': name, 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
        image_file = root / 'images' / name

    root.mkdir(parents=True, exist_ok=True)
    if image_file is not None:
        (root / 'images').mkdir(parents=True, exist_ok=True)
        _write_file(image_file, raw)
    entry = {'id': ident, 'title': title, 'text': text, 'image': image}
    record['entries'] = entries + [entry]
    try:
        _write_record(root, record)
    except BaseException:
        if image_file is not None:
            try:
                image_file.unlink()
            except OSError:
                pass
        raise
    return entry


def _entry_index(record, ident):
    """Return the index of a saved entry, or raise MissingEntry for a bad id."""
    if not isinstance(ident, str) or ID.fullmatch(ident) is None:
        raise MissingEntry('Lore entry not found.')
    for index, entry in enumerate(record['entries']):
        if entry['id'] == ident:
            return index
    raise MissingEntry('Lore entry not found.')


def _unlink_image(root, image):
    """Remove a saved JPEG after the record no longer names it; orphans are harmless."""
    if image is None:
        return
    try:
        (Path(root) / 'images' / image['file']).unlink()
    except OSError:
        pass


def update_entry(root, ident, payload):
    """Validate and atomically change one entry; keep its id and optional JPEG."""
    root = Path(root)
    _require(isinstance(payload, dict), 'Send a JSON object.')
    keys = set(payload)
    _require(keys in ({'title', 'text'}, {'title', 'text', 'remove_image'}),
             'Send a title and text to change an entry.')
    remove = payload.get('remove_image', False)
    _require(isinstance(remove, bool), 'remove_image must be true or false.')
    record = read(root)
    index = _entry_index(record, ident)
    old = record['entries'][index]
    title = _title(payload['title'])
    text = _text(payload['text'])
    image = None if remove else old['image']
    _require(bool(text.strip()) or image is not None, 'An entry needs text or a JPEG.')
    entry = {'id': old['id'], 'title': title, 'text': text, 'image': image}
    record['entries'][index] = entry
    _write_record(root, record)
    if remove:
        _unlink_image(root, old['image'])
    return entry


def delete_entry(root, ident):
    """Remove one entry and its JPEG; keep the prior pack if the record write fails."""
    root = Path(root)
    record = read(root)
    index = _entry_index(record, ident)
    entry = record['entries'].pop(index)
    _write_record(root, record)
    _unlink_image(root, entry['image'])
    return entry


def _write_file(target, data):
    temp = target.with_name(target.name + '.' + secrets.token_hex(4) + '.tmp')
    try:
        with open(temp, 'wb') as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, target)
    except BaseException:
        try:
            temp.unlink()
        except OSError:
            pass
        raise


def _write_record(root, record):
    _write_file(Path(root) / 'pack.json', encode_record(record))
