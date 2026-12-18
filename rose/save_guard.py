"""Rose save protection: dated save copies, damage checks, recovery and restore.

A save copy holds the saved-worlds database and the host lore pack. The host
copies them on every start, checks them before serving, and starts in recovery
mode when the database is damaged. The launcher lists checked dated backups,
downloads the current save copy, and restores a dated backup or a downloaded
copy. Every action stays on the host computer: the database holds every seat
token and the lore pack holds the host's own notes and images.
"""
import hashlib
import io
import json
import logging
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import tempfile
import time
import zipfile

import lore_pack

SAVE_NAME = 'worlds'
BEFORE_RESTORE = 'worlds-before-restore'
BACKUP_FOLDER = 'backups'
CREATE_TABLE = 'CREATE TABLE IF NOT EXISTS worlds (code TEXT PRIMARY KEY, state TEXT NOT NULL)'
MAX_UPLOAD = 128 * 1024 * 1024
MAX_BACKUPS = 20
FREE_SPACE_MARGIN = 1024 * 1024
SAVE_FORMAT = 'Rose-save-copy'
SAVE_VERSION = 1
SAVE_EXTENSION = '.rose-save'
LEGACY_EXTENSION = '.sqlite3'
SAVE_TYPE = 'application/vnd.rose.save'
LEGACY_TYPE = 'application/vnd.sqlite3'
MAX_MANIFEST = 1024 * 1024
MAX_PACK_RECORD = 4 * 1024 * 1024
MAX_ARCHIVE_UNCOMPRESSED = MAX_UPLOAD + lore_pack.IMAGES_TOTAL_MAX + MAX_PACK_RECORD + MAX_MANIFEST
SAME_COMPUTER = 'Save copies can only be downloaded or restored from the host computer. Open Rose on the host and try again.'
RECOVERY_NOTICE = 'Rose is in recovery mode because its saved-worlds database or lore pack is damaged. Open the launcher on the host computer and restore a dated backup or a save copy first.'
BACKUP_FILE = re.compile(r'^worlds-(?:before-restore-)?\d{4}-\d{2}-\d{2}-\d{6}(?:-\d+)?(?:\.rose-save|\.sqlite3)$')
BACKUP_STAMP = re.compile(r'^worlds-(?:before-restore-)?(\d{4}-\d{2}-\d{2}-\d{6})(?:-(\d+))?(?:\.rose-save|\.sqlite3)$')
SHA256 = re.compile(r'[0-9a-f]{64}\Z')
IMAGE_ENTRY = re.compile(r'lore-pack/images/img-[0-9a-f]{8}\.jpg\Z')


class SaveError(ValueError):
    """A saved-worlds database, lore pack or save copy cannot be used as a Rose save."""


class SpaceError(SaveError):
    """There is not enough free disk space to make a save copy."""


def database_folder(database_path):
    """The folder that holds the database; :memory: uses the system temp folder."""
    if str(database_path) == ':memory:':
        return Path(tempfile.gettempdir())
    return Path(database_path).resolve().parent


def backup_folder(database_path):
    """Dated copies sit in a backups folder beside the database."""
    return database_folder(database_path) / BACKUP_FOLDER


def backup_time(moment=None):
    return time.strftime('%Y-%m-%d-%H%M%S', time.localtime(moment))


def dated_path(database_path, moment=None, label=SAVE_NAME):
    folder = backup_folder(database_path)
    folder.mkdir(parents=True, exist_ok=True)
    base = f'{label}-{backup_time(moment)}'
    path = folder / f'{base}{SAVE_EXTENSION}'
    count = 2
    while path.exists():
        path = folder / f'{base}-{count}{SAVE_EXTENSION}'
        count += 1
    return path


def download_name(moment=None):
    return f'Rose-save-copy-{backup_time(moment)}{SAVE_EXTENSION}'


def backup_time_text(name):
    """Return the readable date and time in a dated backup name, or an empty string."""
    match = BACKUP_STAMP.match(name) if isinstance(name, str) else None
    if not match:
        return ''
    stamp = match.group(1)
    return f'{stamp[:10]} {stamp[11:13]}:{stamp[13:15]}:{stamp[15:17]}'


def startup_message(database_path, reason):
    return (f'Rose cannot use its saved-worlds database at {database_path}: {reason}\n'
            'The host started in recovery mode and the file was not changed. Keep this file. '
            f'Open the Rose launcher on this computer to restore a dated backup from {backup_folder(database_path)} '
            'or a save copy you downloaded. Dated backups include the lore pack.')


def backup_path(database_path, name):
    """Resolve one dated backup name inside the backups folder, or raise SaveError."""
    if not isinstance(name, str) or not BACKUP_FILE.match(name):
        raise SaveError('That is not a dated Rose backup name.')
    path = backup_folder(database_path) / name
    if not path.is_file():
        raise SaveError('That dated backup is not in the backups folder.')
    return path


def list_backups(database_path):
    """Return checked dated backups, newest first, without changing any file."""
    folder = backup_folder(database_path)
    try:
        names = [path.name for path in folder.iterdir() if path.is_file() and BACKUP_FILE.match(path.name)]
    except OSError:
        return []
    rows = []
    for name in names:
        kind = 'archive' if name.endswith(SAVE_EXTENSION) else 'legacy'
        try:
            checked = inspect_save_file(folder / name, kind=kind)
        except (SaveError, OSError):
            continue
        stamp = BACKUP_STAMP.match(name)
        key = (stamp.group(1), int(stamp.group(2) or 1)) if stamp else ('', 0)
        label = 'before-restore' if name.startswith(BEFORE_RESTORE + '-') else 'startup'
        rows.append((key, name, checked['worlds'], label, checked['lore_entries']))
    rows.sort(reverse=True)
    return [dict(name=name, worlds=worlds, kind=kind, lore_entries=lore_entries)
            for _, name, worlds, kind, lore_entries in rows]


def require_free_space(database_path, extra=0):
    """Raise SpaceError when the database folder cannot hold a copy plus a margin."""
    path = Path(database_path)
    try:
        size = path.stat().st_size
    except OSError:
        size = 0
    needed = size + max(0, extra) + FREE_SPACE_MARGIN
    try:
        free = shutil.disk_usage(str(database_folder(database_path))).free
    except OSError as exc:
        raise SpaceError('Rose could not check free disk space for a save copy: ' + str(exc) + '.') from exc
    if free < needed:
        raise SpaceError(f'Not enough free disk space to make a save copy: {free / (1024 * 1024):.1f} MiB free, '
                         f'{needed / (1024 * 1024):.1f} MiB needed. Free space and try again.')


def prune_backups(database_path, keep=None, protect=None):
    """Remove the oldest dated backups beyond the cap; leave every other file alone."""
    keep = MAX_BACKUPS if keep is None else keep
    if not isinstance(keep, int) or keep < 1:
        raise ValueError('Keep at least one dated backup.')
    folder = backup_folder(database_path)
    try:
        dated = []
        for path in folder.iterdir():
            if not path.is_file():
                continue
            match = BACKUP_STAMP.match(path.name)
            if not match:
                continue
            dated.append(((match.group(1), int(match.group(2) or 1), path.name), path))
    except OSError:
        return []
    dated.sort(key=lambda item: item[0])
    remove = max(0, len(dated) - keep)
    removed = []
    for _, path in dated:
        if remove <= 0:
            break
        if protect is not None and path.name == protect:
            continue
        try:
            path.unlink()
        except OSError:
            logging.warning('Could not remove old dated save copy %s', path.name)
            continue
        removed.append(path)
        remove -= 1
    return removed


def inspect_connection(connection, require_table=False):
    """Return the number of saved worlds, or raise SaveError with a clear reason."""
    try:
        rows = connection.execute('PRAGMA integrity_check').fetchall()
        if rows != [('ok',)]:
            detail = '; '.join(str(row[0]) for row in rows[:3] if row)
            raise SaveError('The database failed its integrity check' + (': ' + detail if detail else '') + '.')
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'worlds' not in tables:
            if require_table:
                raise SaveError('This file has no Rose saved-worlds table.')
            return 0
        saved = connection.execute('SELECT code, state FROM worlds').fetchall()
    except sqlite3.DatabaseError as exc:
        raise SaveError('The database file is damaged or is not a SQLite database: ' + str(exc) + '.') from exc
    for code, state in saved:
        if not isinstance(code, str) or not isinstance(state, str):
            raise SaveError('A saved world has an invalid room code or state record.')
        try:
            world = json.loads(state)
        except (TypeError, ValueError) as exc:
            raise SaveError(f'Saved world {code} is damaged: its state is not valid JSON.') from exc
        if not isinstance(world, dict) or world.get('game') != 'Rose' or world.get('engine_schema') != 1:
            raise SaveError(f'Saved world {code} is not a Rose engine save. Use a separate Rose database.')
        if world.get('code') != code:
            raise SaveError(f'Saved world {code} does not match its room code.')
        players = world.get('players')
        cells = world.get('cells')
        if not isinstance(players, list) or not isinstance(cells, dict):
            raise SaveError(f'Saved world {code} is missing its saved players or field.')
        if not all(isinstance(cell, dict) for cell in cells.values()):
            raise SaveError(f'Saved world {code} has a damaged field record.')
        if not all(isinstance(player, dict) and isinstance(player.get('id'), str) and isinstance(player.get('token'), str) for player in players):
            raise SaveError(f'Saved world {code} has a damaged player record.')
    return len(saved)


def inspect_file(path, require_table=True):
    """Check a save file without changing it. Return its saved-world count."""
    try:
        connection = sqlite3.connect(str(path))
    except sqlite3.DatabaseError as exc:
        raise SaveError('The file is not a readable SQLite database: ' + str(exc) + '.') from exc
    try:
        return inspect_connection(connection, require_table=require_table)
    finally:
        connection.close()


def inspect_bytes(data, require_table=True):
    """Check SQLite database bytes without changing them. Return its saved-world count."""
    if not isinstance(data, (bytes, bytearray)):
        raise SaveError('The database copy is not readable.')
    folder = Path(tempfile.gettempdir())
    temp = folder / ('.rose-inspect-' + secrets.token_hex(6) + '.sqlite3')
    try:
        with open(temp, 'wb') as handle:
            handle.write(data)
        return inspect_file(temp, require_table=require_table)
    except OSError as exc:
        raise SaveError('The database copy could not be checked: ' + str(exc) + '.') from exc
    finally:
        try:
            temp.unlink()
        except OSError:
            pass


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _manifest_entry(value, expected_file, max_bytes):
    if not isinstance(value, dict) or set(value) != {'file', 'bytes', 'sha256'}:
        raise SaveError('The save copy manifest is damaged.')
    if value['file'] != expected_file:
        raise SaveError('The save copy manifest names an unexpected file.')
    if type(value['bytes']) is not int or not 0 < value['bytes'] <= max_bytes:
        raise SaveError('The save copy manifest has an invalid file size.')
    if not isinstance(value['sha256'], str) or SHA256.fullmatch(value['sha256']) is None:
        raise SaveError('The save copy manifest has an invalid SHA-256.')
    return value


def _read_zip_entry(archive, info, limit):
    if info.flag_bits & 0x1:
        raise SaveError('The save copy archive is encrypted.')
    if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        raise SaveError('The save copy archive uses an unsupported compression method.')
    if info.file_size > limit:
        raise SaveError('The save copy archive holds a file that is too large.')
    try:
        with archive.open(info, 'r') as handle:
            data = handle.read(limit + 1)
    except (zipfile.BadZipFile, OSError, RuntimeError, ValueError) as exc:
        raise SaveError('The save copy archive is damaged: ' + str(exc) + '.') from exc
    if len(data) > limit:
        raise SaveError('The save copy archive holds a file that is too large.')
    if len(data) != info.file_size:
        raise SaveError('The save copy archive is damaged: a file size does not match its record.')
    return data


def build_save_archive(database_bytes, lore_record, lore_images):
    """Return one checked save copy archive with the database and lore pack."""
    if not isinstance(database_bytes, (bytes, bytearray)):
        raise SaveError('The database copy is not readable.')
    if not isinstance(lore_record, (bytes, bytearray)):
        raise SaveError('The lore pack record is not readable.')
    for name in lore_images:
        if not isinstance(name, str) or lore_pack.FILE.fullmatch(name) is None:
            raise SaveError('The lore pack has an invalid image name.')
    database_bytes = bytes(database_bytes)
    lore_record = bytes(lore_record)
    images = []
    for name, raw in sorted(lore_images.items()):
        raw = bytes(raw)
        images.append(dict(file=f'lore-pack/images/{name}', bytes=len(raw), sha256=_sha256(raw)))
    manifest = {
        'format': SAVE_FORMAT,
        'version': SAVE_VERSION,
        'database': dict(file='worlds.sqlite3', bytes=len(database_bytes), sha256=_sha256(database_bytes)),
        'lore_pack': {
            'record': dict(file='lore-pack/pack.json', bytes=len(lore_record), sha256=_sha256(lore_record)),
            'images': images,
        },
    }
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('worlds.sqlite3', database_bytes)
        archive.writestr('lore-pack/pack.json', lore_record)
        for name, raw in sorted(lore_images.items()):
            archive.writestr(f'lore-pack/images/{name}', bytes(raw), compress_type=zipfile.ZIP_STORED)
        archive.writestr('manifest.json', manifest_bytes)
    return buffer.getvalue()


def inspect_save_bytes(raw, kind=None):
    """Check a save copy archive or a legacy SQLite copy. Return its checked parts."""
    if not isinstance(raw, (bytes, bytearray)):
        raise SaveError('The save copy is not readable.')
    raw = bytes(raw)
    is_zip = raw.startswith(b'PK\x03\x04') or raw.startswith(b'PK\x05\x06') or raw.startswith(b'PK\x07\x08')
    if kind == 'archive' and not is_zip:
        raise SaveError('The save copy archive is damaged or is not a Rose save copy.')
    if kind == 'legacy' or (kind is None and not is_zip):
        worlds = inspect_bytes(raw, require_table=True)
        return dict(legacy=True, database=raw, lore_record=None, lore_images={}, worlds=worlds, lore_entries=None)
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw), 'r')
    except (zipfile.BadZipFile, OSError, ValueError) as exc:
        raise SaveError('The save copy archive is damaged: ' + str(exc) + '.') from exc
    with archive:
        infos = archive.infolist()
        by_name = {}
        for info in infos:
            name = info.filename
            if info.is_dir() or name.endswith('/'):
                raise SaveError('The save copy archive has an unexpected folder entry.')
            if name in by_name:
                raise SaveError('The save copy archive repeats a file name.')
            if name.startswith('/') or '\\' in name or '..' in name.split('/'):
                raise SaveError('The save copy archive has an unsafe file name.')
            if name not in ('manifest.json', 'worlds.sqlite3', 'lore-pack/pack.json') and IMAGE_ENTRY.fullmatch(name) is None:
                raise SaveError('The save copy archive has an unexpected file.')
            by_name[name] = info
        if 'manifest.json' not in by_name or 'worlds.sqlite3' not in by_name or 'lore-pack/pack.json' not in by_name:
            raise SaveError('The save copy archive is missing a required file.')
        manifest_raw = _read_zip_entry(archive, by_name['manifest.json'], MAX_MANIFEST)
        try:
            manifest = json.loads(manifest_raw.decode('utf-8'))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SaveError('The save copy manifest cannot be read.') from exc
        if not isinstance(manifest, dict) or set(manifest) != {'format', 'version', 'database', 'lore_pack'}:
            raise SaveError('The save copy manifest is not valid.')
        if manifest['format'] != SAVE_FORMAT or manifest['version'] != SAVE_VERSION or type(manifest['version']) is not int:
            raise SaveError('The save copy manifest is not a Rose save copy version 1.')
        database_entry = _manifest_entry(manifest['database'], 'worlds.sqlite3', MAX_ARCHIVE_UNCOMPRESSED)
        lore = manifest['lore_pack']
        if not isinstance(lore, dict) or set(lore) != {'record', 'images'}:
            raise SaveError('The save copy manifest is not valid.')
        record_entry = _manifest_entry(lore['record'], 'lore-pack/pack.json', MAX_PACK_RECORD)
        if not isinstance(lore['images'], list):
            raise SaveError('The save copy manifest is not valid.')
        image_entries = []
        image_names = set()
        total_images = 0
        for item in lore['images']:
            if not isinstance(item, dict) or set(item) != {'file', 'bytes', 'sha256'}:
                raise SaveError('The save copy manifest is not valid.')
            file_name = item['file']
            if not isinstance(file_name, str) or IMAGE_ENTRY.fullmatch(file_name) is None:
                raise SaveError('The save copy manifest names an unexpected lore image.')
            if file_name in image_names:
                raise SaveError('The save copy manifest repeats a lore image.')
            image_names.add(file_name)
            _manifest_entry(item, file_name, lore_pack.IMAGE_MAX)
            total_images += item['bytes']
            if total_images > lore_pack.IMAGES_TOTAL_MAX:
                raise SaveError('The save copy lore images are larger than the lore pack limit.')
            image_entries.append(item)
        expected_names = {'manifest.json', 'worlds.sqlite3', 'lore-pack/pack.json'} | image_names
        if set(by_name) != expected_names:
            raise SaveError('The save copy archive does not match its manifest.')
        if sum(info.file_size for info in infos) > MAX_ARCHIVE_UNCOMPRESSED:
            raise SaveError('The save copy archive is too large when unpacked.')
        database_raw = _read_zip_entry(archive, by_name['worlds.sqlite3'], MAX_ARCHIVE_UNCOMPRESSED)
        if len(database_raw) != database_entry['bytes'] or _sha256(database_raw) != database_entry['sha256']:
            raise SaveError('The save copy database does not match its manifest SHA-256.')
        record_raw = _read_zip_entry(archive, by_name['lore-pack/pack.json'], MAX_PACK_RECORD)
        if len(record_raw) != record_entry['bytes'] or _sha256(record_raw) != record_entry['sha256']:
            raise SaveError('The save copy lore record does not match its manifest SHA-256.')
        images = {}
        for item in image_entries:
            data = _read_zip_entry(archive, by_name[item['file']], lore_pack.IMAGE_MAX)
            if len(data) != item['bytes'] or _sha256(data) != item['sha256']:
                raise SaveError(f'The save copy lore image {item["file"]} does not match its manifest SHA-256.')
            images[item['file'].rsplit('/', 1)[1]] = data
    worlds = inspect_bytes(database_raw, require_table=True)
    try:
        record = lore_pack.validate_snapshot(record_raw, images)
    except ValueError as exc:
        raise SaveError('The save copy lore pack is damaged: ' + str(exc)) from exc
    return dict(legacy=False, database=database_raw, lore_record=record_raw, lore_images=images,
                worlds=worlds, lore_entries=len(record['entries']))


def inspect_save_file(path, kind=None):
    """Check one save copy file without changing it."""
    path = Path(path)
    if kind is None:
        if path.suffix.lower() == SAVE_EXTENSION:
            kind = 'archive'
        elif path.suffix.lower() == LEGACY_EXTENSION:
            kind = 'legacy'
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise SaveError('The save copy could not be read: ' + str(exc) + '.') from exc
    return inspect_save_bytes(raw, kind=kind)


def archive_database_bytes(path):
    """Return the raw database bytes from a save copy archive, without checking the database."""
    try:
        with zipfile.ZipFile(path, 'r') as archive:
            manifest = json.loads(archive.read('manifest.json').decode('utf-8'))
            entry = manifest['database']
            data = archive.read('worlds.sqlite3')
            if len(data) != entry['bytes'] or _sha256(data) != entry['sha256']:
                raise SaveError('The safety copy database does not match its manifest.')
            return data
    except SaveError:
        raise
    except (OSError, KeyError, TypeError, ValueError, zipfile.BadZipFile) as exc:
        raise SaveError('The safety copy could not be read.') from exc


def lore_pack_snapshot(database_path):
    """Return checked lore record bytes and images for a save copy."""
    try:
        return lore_pack.snapshot(lore_pack.folder(database_path))
    except (OSError, ValueError) as exc:
        raise SaveError('The lore pack cannot be included in a save copy: ' + str(exc)) from exc


def lore_pack_raw(database_path):
    """Return checked lore bytes when possible, else raw bytes, for a safety copy."""
    root = lore_pack.folder(database_path)
    try:
        return lore_pack.snapshot(root)
    except (OSError, ValueError):
        try:
            return lore_pack.raw_snapshot(root)
        except (OSError, ValueError) as exc:
            raise SaveError('The lore pack cannot be kept in a safety copy: ' + str(exc)) from exc


def _lore_size(record, images):
    return len(record) + sum(len(raw) for raw in images.values())


def database_snapshot_bytes(connection, database_path, verify=True):
    """Return checked, consistent SQLite copy bytes of the live database."""
    folder = database_folder(database_path)
    temp = folder / ('.rose-copy-' + secrets.token_hex(6) + '.tmp')
    try:
        destination = sqlite3.connect(str(temp))
        try:
            connection.backup(destination)
        finally:
            destination.close()
        if verify:
            inspect_file(temp, require_table=True)
        return temp.read_bytes()
    finally:
        try:
            temp.unlink()
        except OSError:
            pass


def _write_archive_file(target, archive):
    temp = target.with_name(target.name + '.' + secrets.token_hex(4) + '.tmp')
    try:
        with open(temp, 'wb') as handle:
            handle.write(archive)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, target)
    except BaseException:
        try:
            temp.unlink()
        except OSError:
            pass
        raise


def copy_connection(connection, database_path, label=SAVE_NAME, moment=None, verify=True):
    """Copy the live database and lore pack into a dated save copy; never overwrite a prior copy."""
    record, images = lore_pack_snapshot(database_path)
    require_free_space(database_path, extra=_lore_size(record, images))
    database = database_snapshot_bytes(connection, database_path, verify=verify)
    archive = build_save_archive(database, record, images)
    target = dated_path(database_path, moment, label)
    try:
        _write_archive_file(target, archive)
        if verify:
            inspect_save_file(target, kind='archive')
        prune_backups(database_path, protect=target.name)
    except BaseException:
        try:
            target.unlink()
        except OSError:
            pass
        raise
    return target


def copy_file(database_path, label=SAVE_NAME, moment=None):
    """Copy raw database bytes and raw lore pack into a dated safety copy."""
    record, images = lore_pack_raw(database_path)
    require_free_space(database_path, extra=_lore_size(record, images))
    try:
        with open(database_path, 'rb') as source:
            database = source.read()
    except OSError as exc:
        raise SaveError('The database file could not be read for a safety copy: ' + str(exc) + '.') from exc
    archive = build_save_archive(database, record, images)
    target = dated_path(database_path, moment, label)
    try:
        _write_archive_file(target, archive)
        prune_backups(database_path, protect=target.name)
    except BaseException:
        try:
            target.unlink()
        except OSError:
            pass
        raise
    return target


def copy_safety_archive(connection, database_path, moment=None):
    """Keep the current database and lore pack as a before-restore safety copy."""
    record, images = lore_pack_raw(database_path)
    require_free_space(database_path, extra=_lore_size(record, images))
    try:
        database = database_snapshot_bytes(connection, database_path, verify=False)
    except sqlite3.DatabaseError:
        logging.warning('SQLite could not copy the damaged database; keeping its file bytes as the safety copy.')
        try:
            with open(database_path, 'rb') as source:
                database = source.read()
        except OSError as exc:
            raise SaveError('The database file could not be read for a safety copy: ' + str(exc) + '.') from exc
    archive = build_save_archive(database, record, images)
    target = dated_path(database_path, moment, BEFORE_RESTORE)
    try:
        _write_archive_file(target, archive)
        prune_backups(database_path, protect=target.name)
    except BaseException:
        try:
            target.unlink()
        except OSError:
            pass
        raise
    return target


def snapshot_bytes(connection, database_path):
    """Return a checked save copy archive of the live database and lore pack as bytes."""
    record, images = lore_pack_snapshot(database_path)
    require_free_space(database_path, extra=_lore_size(record, images))
    database = database_snapshot_bytes(connection, database_path, verify=True)
    return build_save_archive(database, record, images)


def stage_lore_pack(database_path, record, images):
    """Write a checked lore pack into a temporary folder beside the live pack."""
    folder = database_folder(database_path)
    stage = folder / ('.rose-lore-' + secrets.token_hex(6) + '.tmp')
    try:
        lore_pack.write_snapshot(stage, record, images)
    except BaseException:
        discard_lore_pack(stage)
        raise
    return stage


def swap_lore_pack(database_path, stage):
    """Replace the live lore pack with a staged folder; return the prior folder path or None."""
    live = lore_pack.folder(database_path)
    folder = database_folder(database_path)
    old = folder / ('.rose-lore-old-' + secrets.token_hex(6) + '.tmp')
    moved = False
    try:
        if live.exists():
            os.replace(live, old)
            moved = True
        os.replace(stage, live)
    except BaseException:
        if moved:
            try:
                os.replace(old, live)
            except OSError:
                logging.exception('Could not put back the prior lore pack after a failed swap.')
        raise
    return old if moved else None


def restore_lore_pack(database_path, old):
    """Put the prior lore pack back after a failed restore."""
    live = lore_pack.folder(database_path)
    if live.exists():
        shutil.rmtree(live)
    if old is not None and old.exists():
        os.replace(old, live)


def commit_lore_pack(old):
    """Remove the prior lore pack folder after a successful restore."""
    if old is not None and old.exists():
        shutil.rmtree(old, ignore_errors=True)


def discard_lore_pack(path):
    """Remove a temporary lore pack folder."""
    if path is not None and path.exists():
        shutil.rmtree(path, ignore_errors=True)
