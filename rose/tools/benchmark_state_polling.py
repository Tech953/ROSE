#!/usr/bin/env python3
"""Repeatable six-client state polling benchmark for Rose hosts.

Run from the rose folder:

    python tools/benchmark_state_polling.py

For each saved-world size the script seeds six seats in a temporary SQLite
database, starts a real server.py host bound to 127.0.0.1, sends one warm-up
state poll, sequential polls from one client, then a shared-start burst from
the six clients. Every poll must return the same snapshot for its seat, and the
database file bytes, modification time and stored row must stay unchanged.
Exit status is non-zero if any check fails. The timer covers connection setup
through reading the full response; it excludes JSON parsing, browser layout and
drawing. The host CPU column uses Windows process times or Linux /proc and is
n/a on other systems.
"""
import argparse
import ctypes
import hashlib
import json
import math
import os
import shutil
import socket
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import save_guard
import world

SEAT_BUILDS = ['Surveyor', 'Wayfarer', 'Artisan', 'Mediator', 'Wayfarer', 'Artisan']
SEAT_NAMES = ['Host', 'Guest 2', 'Guest 3', 'Guest 4', 'Guest 5', 'Guest 6']


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(('127.0.0.1', 0))
        return probe.getsockname()[1]


def process_cpu(pid):
    """Return total host process CPU seconds when the platform exposes it."""
    if os.name == 'nt':
        try:
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.OpenProcess(0x1000, False, pid)
            if not handle:
                return None
            try:
                from ctypes import wintypes
                times = [wintypes.FILETIME() for _ in range(4)]
                if not kernel32.GetProcessTimes(handle, *[ctypes.byref(item) for item in times]):
                    return None
                def seconds(value):
                    return ((value.dwHighDateTime << 32) | value.dwLowDateTime) / 1e7
                return seconds(times[2]) + seconds(times[3])
            finally:
                kernel32.CloseHandle(handle)
        except Exception:
            return None
    try:
        fields = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
        ticks = os.sysconf(os.sysconf_names['SC_CLK_TCK'])
        return (int(fields[11]) + int(fields[12])) / ticks
    except Exception:
        return None


def seed_database(path, sites):
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path))
    try:
        connection.execute(save_guard.CREATE_TABLE)
        connection.commit()
        code = ('BENCH' + str(sites))[:8].ljust(8, 'X')
        saved = world.new_world(f'poll-bench-{sites}', 'atlas')
        seats = []
        for index, name in enumerate(SEAT_NAMES):
            player = world.add_player(saved, name, SEAT_BUILDS[index])
            seats.append(dict(code=code, id=player['id'], token=player['token'], name=name))
        spawn_x, spawn_y = saved['spawn']
        coordinates = sorted((max(abs(x - spawn_x), abs(y - spawn_y)), y, x)
                             for y in range(spawn_y - 30, spawn_y + 31)
                             for x in range(spawn_x - 30, spawn_x + 31))
        for _, y, x in coordinates:
            if len(saved['cells']) >= sites:
                break
            if world.key(x, y) not in saved['cells']:
                world.visit(saved, x, y)
        if len(saved['cells']) != sites:
            raise RuntimeError(f'Could not seed {sites} sites; generated {len(saved["cells"])}.')
        saved['code'] = code
        saved['started'] = True
        encoded = json.dumps(saved)
        connection.execute('INSERT INTO worlds VALUES (?,?)', (code, encoded))
        connection.commit()
    finally:
        connection.close()
    return seats, len(encoded)


def start_host(database_path):
    port = free_port()
    command = [sys.executable, '-u', str(ROOT / 'server.py'), '--host', '127.0.0.1', '--port', str(port),
               '--db', str(database_path), '--no-browser', '--backup-minutes', '0', '--pulse-seconds', '3600']
    process = subprocess.Popen(command, cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    base = f'http://127.0.0.1:{port}'
    deadline = time.time() + 180
    try:
        while time.time() < deadline:
            if process.poll() is not None:
                output = process.stdout.read() if process.stdout else ''
                raise RuntimeError(f'Rose host exited with code {process.returncode}:\n{output}')
            try:
                with urlopen(base + '/health', timeout=2) as response:
                    health = json.load(response)
                if health.get('ok') and health.get('game') == 'Rose':
                    return process, base
            except Exception:
                time.sleep(0.1)
        raise RuntimeError('Rose host did not answer /health within 180 seconds.')
    except BaseException:
        stop_host(process)
        raise


def stop_host(process):
    if process is None:
        return
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)
    if process.stdout:
        process.stdout.close()


def poll(base, seat, timeout=120):
    payload = json.dumps(dict(code=seat['code'], id=seat['id'], token=seat['token'], op='state')).encode()
    request = Request(base + '/api', data=payload, method='POST', headers={'Content-Type': 'application/json'})
    started = time.perf_counter()
    with urlopen(request, timeout=timeout) as response:
        status = response.status
        body = response.read()
    elapsed = time.perf_counter() - started
    return elapsed, status, body


def database_fingerprint(path, code):
    raw = path.read_bytes()
    connection = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)
    try:
        row = connection.execute('SELECT state FROM worlds WHERE code=?', (code,)).fetchone()[0]
    finally:
        connection.close()
    return dict(file_sha256=hashlib.sha256(raw).hexdigest(), file_bytes=len(raw),
                file_mtime_ns=path.stat().st_mtime_ns, row_sha256=hashlib.sha256(row.encode()).hexdigest())


def percentile(values, percent):
    ordered = sorted(values)
    if not ordered:
        return 0.0
    index = min(len(ordered) - 1, max(0, math.ceil(percent / 100 * len(ordered)) - 1))
    return ordered[index]


def measure_size(sites, clients, polls, sequential, temp_root, timeout):
    folder = temp_root / f'sites-{sites}'
    database_path = folder / 'worlds.sqlite3'
    print(f'Seeding {sites} sites...', file=sys.stderr, flush=True)
    seats, saved_bytes = seed_database(database_path, sites)
    process = None
    try:
        print(f'Starting host for {sites} sites...', file=sys.stderr, flush=True)
        process, base = start_host(database_path)
        before = database_fingerprint(database_path, seats[0]['code'])
        warm_elapsed, status, warm_body = poll(base, seats[0], timeout)
        if status != 200:
            raise RuntimeError(f'Warm-up poll returned HTTP {status}.')
        warm_state = json.loads(warm_body)
        if warm_state.get('code') != seats[0]['code'] or warm_state.get('me', {}).get('name') != seats[0]['name']:
            raise RuntimeError('Warm-up poll returned an unexpected seat or world.')
        warm_digest = hashlib.sha256(warm_body).digest()
        revision = warm_state.get('revision')
        single_times = []
        for _ in range(sequential):
            elapsed, status, body = poll(base, seats[0], timeout)
            if status != 200 or hashlib.sha256(body).digest() != warm_digest:
                raise RuntimeError('A single-client poll failed or returned a changed snapshot.')
            single_times.append(elapsed)
        active = seats[:clients]
        ready = threading.Barrier(len(active) + 1)
        release = threading.Event()
        results = [None] * len(active)
        failures = []

        def worker(index, seat):
            try:
                ready.wait()
                release.wait()
                times = []
                first = None
                length = None
                for _ in range(polls):
                    elapsed, status, body = poll(base, seat, timeout)
                    if status != 200:
                        raise RuntimeError(f'State poll returned HTTP {status}.')
                    digest = hashlib.sha256(body).digest()
                    if first is None:
                        state = json.loads(body)
                        if (state.get('code') != seat['code'] or state.get('me', {}).get('name') != seat['name']
                                or state.get('revision') != revision):
                            raise RuntimeError('A six-client poll returned an unexpected seat, world or revision.')
                        first = digest
                        length = len(body)
                    elif digest != first:
                        raise RuntimeError('A six-client poll returned a changed snapshot.')
                    times.append(elapsed)
                if index == 0 and first != warm_digest:
                    raise RuntimeError('The host seat changed after the warm-up poll.')
                results[index] = (times, first, length)
            except BaseException as exc:
                failures.append(exc)

        threads = [threading.Thread(target=worker, args=(index, seat), daemon=True)
                   for index, seat in enumerate(active)]
        for thread in threads:
            thread.start()
        ready.wait()
        cpu_before = process_cpu(process.pid)
        wall_start = time.perf_counter()
        release.set()
        for thread in threads:
            thread.join()
        wall_end = time.perf_counter()
        cpu_after = process_cpu(process.pid)
        if failures:
            raise failures[0]
        six_times = [value for item in results for value in item[0]]
        lengths = [item[2] for item in results if item[2] is not None]
        after = database_fingerprint(database_path, seats[0]['code'])
        unchanged = before == after
        if not unchanged:
            raise RuntimeError('State polls changed the database file or stored row.')
        cpu_ms = None
        if cpu_before is not None and cpu_after is not None:
            cpu_ms = (cpu_after - cpu_before) * 1000 / len(six_times)
        single_total = sum(single_times)
        return dict(sites=sites, saved_json_bytes=saved_bytes, database_bytes=before['file_bytes'],
                    clients=len(active), polls_per_client=polls, polls=len(six_times),
                    response_median_bytes=statistics.median(lengths),
                    warmup_ms=warm_elapsed * 1000,
                    single_median_ms=statistics.median(single_times) * 1000 if single_times else None,
                    single_throughput=len(single_times) / single_total if single_total else None,
                    six_median_ms=statistics.median(six_times) * 1000,
                    six_p95_ms=percentile(six_times, 95) * 1000,
                    six_max_ms=max(six_times) * 1000,
                    six_throughput=len(six_times) / (wall_end - wall_start) if wall_end > wall_start else None,
                    host_cpu_ms_per_poll=cpu_ms,
                    database_unchanged=unchanged,
                    database_before=before, database_after=after)
    finally:
        stop_host(process)
        shutil.rmtree(folder, ignore_errors=True)


def format_table(rows):
    headers = ['Sites', 'Saved JSON B', 'Database B', '1 client ms', '6 median ms', '6 p95 ms',
               '6 max ms', '6 polls/s', 'Host CPU ms/poll', 'DB unchanged']
    def number(value, digits=1):
        return 'n/a' if value is None else f'{value:.{digits}f}'
    table = [[str(row['sites']), str(row['saved_json_bytes']), str(row['database_bytes']),
              number(row['single_median_ms']), number(row['six_median_ms']), number(row['six_p95_ms']),
              number(row['six_max_ms']), number(row['six_throughput'], 2), number(row['host_cpu_ms_per_poll']),
              'yes' if row['database_unchanged'] else 'no'] for row in rows]
    widths = [max(len(headers[index]), *(len(line[index]) for line in table)) for index in range(len(headers))]
    lines = ['  '.join(value.rjust(widths[index]) if index > 0 else value.ljust(widths[index])
                       for index, value in enumerate(headers))]
    lines.append('  '.join('-' * width for width in widths))
    for line in table:
        lines.append('  '.join(value.rjust(widths[index]) if index > 0 else value.ljust(widths[index])
                               for index, value in enumerate(line)))
    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Measure loopback state polling with multiple clients and saved worlds.')
    parser.add_argument('--sites', default='29,272,1024,2048', help='comma-separated saved-world site counts')
    parser.add_argument('--clients', type=int, default=6, help='polling clients per size (1-6, default 6)')
    parser.add_argument('--polls', type=int, default=12, help='state polls per client in the burst (default 12)')
    parser.add_argument('--sequential', type=int, default=8, help='sequential single-client polls (default 8)')
    parser.add_argument('--json', help='write the raw results to this path')
    parser.add_argument('--timeout', type=float, default=120, help='HTTP request timeout in seconds (default 120)')
    args = parser.parse_args(argv)
    try:
        sizes = [int(part) for part in args.sites.split(',') if part.strip()]
    except ValueError:
        parser.error('--sites must be a comma-separated list of positive integers.')
    if not sizes or any(size < 1 or size > world.MAX_CELLS for size in sizes):
        parser.error(f'Each size must be from 1 to {world.MAX_CELLS} sites.')
    if not 1 <= args.clients <= len(SEAT_NAMES):
        parser.error(f'--clients must be from 1 to {len(SEAT_NAMES)}.')
    if args.polls < 1 or args.sequential < 0:
        parser.error('--polls must be at least 1 and --sequential must be 0 or more.')
    rows = []
    with tempfile.TemporaryDirectory(prefix='rose-poll-bench-', ignore_cleanup_errors=True) as temp:
        for sites in sizes:
            rows.append(measure_size(sites, args.clients, args.polls, args.sequential, Path(temp), args.timeout))
    print(format_table(rows))
    if args.json:
        Path(args.json).write_text(json.dumps(rows, indent=2) + '\n')
    total = sum(row['polls'] for row in rows)
    client_count = rows[0]['clients'] if rows else args.clients
    print(f'PASS: state polling benchmark — {total} {client_count}-client polls stayed stable and all databases stayed unchanged.')


if __name__ == '__main__':
    main()
