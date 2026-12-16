"""Rose save protection: dated SQLite copies, damage checks, recovery and restore.

The saved-worlds database is the one part of Rose that play cannot rebuild.
The host copies it on every start, checks it before serving, and starts in
recovery mode when it is damaged. The launcher lists checked dated backups,
downloads the current database, and restores a dated backup or a downloaded
copy. Every action stays on the host computer: the database holds every seat
token.
"""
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

SAVE_NAME = 'worlds'
BEFORE_RESTORE = 'worlds-before-restore'
BACKUP_FOLDER = 'backups'
CREATE_TABLE = 'CREATE TABLE IF NOT EXISTS worlds (code TEXT PRIMARY KEY, state TEXT NOT NULL)'
MAX_UPLOAD = 128 * 1024 * 1024
MAX_BACKUPS = 20
FREE_SPACE_MARGIN = 1024 * 1024
SAME_COMPUTER = 'Save copies can only be downloaded or restored from the host computer. Open Rose on the host and try again.'
RECOVERY_NOTICE = 'Rose is in recovery mode because its saved-worlds database is damaged. Open the launcher on the host computer and restore a dated backup or a save copy first.'
BACKUP_FILE = re.compile(r'^worlds-(?:before-restore-)?\d{4}-\d{2}-\d{2}-\d{6}(?:-\d+)?\.sqlite3$')
BACKUP_STAMP = re.compile(r'^worlds-(?:before-restore-)?(\d{4}-\d{2}-\d{2}-\d{6})(?:-(\d+))?\.sqlite3$')


class SaveError(ValueError):
    """A saved-worlds database or save copy cannot be used as a Rose save."""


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
    path = folder / f'{base}.sqlite3'
    count = 2
    while path.exists():
        path = folder / f'{base}-{count}.sqlite3'
        count += 1
    return path


def download_name(moment=None):
    return f'Rose-save-copy-{backup_time(moment)}.sqlite3'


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
            'or a save copy you downloaded.')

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
        try:
            worlds = inspect_file(folder / name, require_table=True)
        except (SaveError, OSError):
            continue
        stamp = BACKUP_STAMP.match(name)
        key = (stamp.group(1), int(stamp.group(2) or 1)) if stamp else ('', 0)
        kind = 'before-restore' if name.startswith(BEFORE_RESTORE + '-') else 'startup'
        rows.append((key, name, worlds, kind))
    rows.sort(reverse=True)
    return [dict(name=name, worlds=worlds, kind=kind) for _, name, worlds, kind in rows]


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


def copy_connection(connection, database_path, label=SAVE_NAME, moment=None, verify=True):
    """Copy one live Rose database into a dated backup; never overwrite a prior copy."""
    require_free_space(database_path)
    target = dated_path(database_path, moment, label)
    temp = target.with_name(target.name + '.' + secrets.token_hex(4) + '.tmp')
    try:
        destination = sqlite3.connect(str(temp))
        try:
            connection.backup(destination)
        finally:
            destination.close()
        if verify:
            inspect_file(temp, require_table=True)
        os.replace(temp, target)
        prune_backups(database_path, protect=target.name)
    except BaseException:
        try:
            temp.unlink()
        except OSError:
            pass
        raise
    return target


def copy_file(database_path, label=SAVE_NAME, moment=None):
    """Copy the database file bytes without SQLite; used when the live database is damaged."""
    require_free_space(database_path)
    target = dated_path(database_path, moment, label)
    temp = target.with_name(target.name + '.' + secrets.token_hex(4) + '.tmp')
    try:
        with open(database_path, 'rb') as source, open(temp, 'wb') as destination:
            shutil.copyfileobj(source, destination)
            destination.flush()
            os.fsync(destination.fileno())
        os.replace(temp, target)
        prune_backups(database_path, protect=target.name)
    except BaseException:
        try:
            temp.unlink()
        except OSError:
            pass
        raise
    return target


def snapshot_bytes(connection, database_path):
    """Return a checked, consistent SQLite copy of the live database as bytes."""
    require_free_space(database_path)
    folder = database_folder(database_path)
    temp = folder / ('.rose-copy-' + secrets.token_hex(6) + '.tmp')
    try:
        destination = sqlite3.connect(str(temp))
        try:
            connection.backup(destination)
        finally:
            destination.close()
        inspect_file(temp, require_table=True)
        return temp.read_bytes()
    finally:
        try:
            temp.unlink()
        except OSError:
            pass
