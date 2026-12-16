# Save protection

Added 15 December 2026. Updated 15 December 2026: recovery mode for a damaged database at startup. Updated 16 December 2026: timed copies while the host runs, a clean-stop copy, Back up now, a last-copy time, a free-space check before each copy and a 20-copy cap. A saved world is the one part of Rose that play cannot rebuild. The host keeps dated SQLite copies when it starts, every 30 minutes by default while it runs, on a clean stop, on demand from the launcher and before a restore. It checks the database before use and starts in recovery mode when the database is damaged so the launcher can restore a dated backup or a downloaded save copy. The launcher downloads a save copy, restores a chosen file or dated backup, shows the last-copy time and offers **BACK UP NOW →**. The database and every copy stay on the host computer.

## What is protected

| Item | Covered by a save copy |
| --- | --- |
| Saved worlds, seats, characters, journal, maps and world state | Yes — the whole SQLite database |
| Lore pack (`lore-pack/` folder beside the database) | No — copy that folder separately |
| Project and character drafts in browser storage | No |
| Journal and infrastructure exports | No — those are JSON records, not restorable saves |

A save copy contains every seat token in the database. Treat it like a password list and keep it on the host computer or a private drive.

## Dated startup copy

Each host start opens the SQLite database, checks it, then copies it with SQLite's backup API into a new file in `backups/` beside the database:

- Default host: `%LOCALAPPDATA%\Rose\backups\worlds-YYYY-MM-DD-HHMMSS.sqlite3` on Windows, or `~/.local/share/Rose/backups/worlds-YYYY-MM-DD-HHMMSS.sqlite3` elsewhere.
- With `--db <path>`: `<database folder>/backups/worlds-YYYY-MM-DD-HHMMSS.sqlite3`.

The name uses the host's local date and time. A second copy in the same second gets `-2` (then `-3`), so a start never overwrites an earlier copy. The host prints the copy path on startup:

```text
ROSE 0.19.0
Open http://localhost:8778
Worlds: C:\Users\name\AppData\Local\Rose\worlds.sqlite3
Save copy: C:\Users\name\AppData\Local\Rose\backups\worlds-2026-12-15-141530.sqlite3
Keep this window open. Ctrl+C stops the host.
```

Old dated copies are removed automatically: the host keeps the newest 20 dated copies in `backups/` (`MAX_BACKUPS` in `rose/save_guard.py`). Startup, timed, manual, clean-stop and before-restore copies all count. Files with other names in `backups/` are left alone. An in-memory database (`:memory:`) has no startup copy. If the host cannot write the startup copy for a good database, it stops with a clear message and does not start. A damaged database does not get a startup copy; the host starts in recovery mode instead.

The copy is consistent even while worlds are open because it uses SQLite's backup API, not a plain file read. Copying `worlds.sqlite3` by hand still works, but stop the host first.

## Timed, manual and clean-stop copies

While the host runs, a backup worker makes a dated copy every 30 minutes by default. Set the interval with `--backup-minutes N`; `--backup-minutes 0` turns timed copies off. A timed copy uses the same checked SQLite backup API under the state lock and the same `worlds-YYYY-MM-DD-HHMMSS.sqlite3` name in `backups/`. If a timed copy fails, the host logs a warning and keeps running; the database is not changed.

The host makes one dated copy when it stops cleanly (Ctrl+C, or SIGTERM on systems that deliver it) before it closes the database. If that copy fails, the host logs a warning and still stops; the last good copy remains.

The launcher's **BACK UP NOW →** button asks `POST /save-backup` for a dated copy at any time. The host makes the copy under the state lock, checks it and returns its file name, saved-world count and last-copy time. The button is hidden in recovery mode, where the database is damaged.

The **SAVE PROTECTION** panel shows **Last copy: YYYY-MM-DD HH:MM:SS** from the newest checked dated backup, or **Last copy: none yet.** The time comes from the backup file name (host local time). `GET /save-status` returns the same `last_copy` text plus `backup_minutes` and `max_backups`. The launcher reads the status from the host when it opens, after a backup or restore, and when the launcher regains focus.

Before each dated copy (startup, timed, manual, clean-stop, before-restore or download snapshot), Rose checks free space in the database folder. It needs the size of the database file plus a 1 MiB margin (`FREE_SPACE_MARGIN`); a restore also counts the chosen copy's size so its temporary file and safety copy fit. If free space is lower, Rose refuses before it creates a temporary file and reports a clear message: `Not enough free disk space to make a save copy: ...`. A startup copy failure stops the host with that message; a timed copy logs a warning; **BACK UP NOW →** returns `507` and shows the message in the launcher; a clean-stop copy logs a warning and shutdown continues; a download or restore returns `507` and leaves the saved worlds unchanged.

## Damage check

`rose/save_guard.py` checks the database when the host starts and before any download or restore. A check passes only when:

1. `PRAGMA integrity_check` returns `ok`.
2. Every row in `worlds` has a text room code and text state.
3. Each state is valid JSON with `game` `Rose`, `engine_schema` `1` and the same `code` as its row.
4. Each state has a `players` list of objects with text `id` and `token`, and a `cells` object whose values are objects.

When a check fails at startup, the host starts in recovery mode, does not change the damaged file, and prints a message with the database path, the reason, the `backups/` folder and the next step:

```text
Rose cannot use its saved-worlds database at C:\...\worlds.sqlite3: The database failed its integrity check: ...
The host started in recovery mode and the file was not changed. Keep this file.
Open the Rose launcher on this computer to restore a dated backup from C:\...\backups or a save copy you downloaded.
```

A file that is not SQLite, a corrupt page, a broken JSON row, a non-Rose save, a mismatched room code, a damaged field record or a damaged player record each produce a clear reason. An existing database file with no `worlds` table, including an empty zero-byte file, also enters recovery mode instead of starting as a new empty save. A missing database file is created fresh as before. The same checks run on an uploaded save copy and on each dated backup in the launcher list; a refused copy leaves every current world and the damaged file unchanged.

## Recovery mode

When the startup check fails, the host keeps running in recovery mode instead of stopping:

- The host prints the recovery message and serves the launcher at the usual address. The launcher shows a **RECOVERY MODE** panel with the reason and the database path. The two project cards, **DOWNLOAD SAVE COPY →** and **BACK UP NOW →** are hidden while the database is damaged.
- `GET /health` reports `"recovery": true`. Game requests (`POST /api`) and save copy downloads (`GET /save-copy`) return `503` with a clear recovery message. The damaged database file is not changed.
- The launcher lists checked dated backups from `backups/` and still accepts a downloaded save copy from the file picker. A restore from the list or from a file replaces the damaged database and leaves recovery mode without a host restart. If the restore is refused, the host stays in recovery mode and the damaged file stays unchanged.

A restore in recovery mode follows this write order under the server's state lock:

1. Write the chosen dated backup or uploaded file to a temporary file beside the database and check it with the damage checks.
2. Copy the damaged live database's bytes to `backups/worlds-before-restore-YYYY-MM-DD-HHMMSS.sqlite3` with a raw file copy. The safety copy keeps the damaged bytes exactly.
3. Replace the live database file with the checked temporary file by a same-folder atomic rename, then move stale `-journal`, `-wal` and `-shm` sidecar files aside so old rollback data cannot touch the restored database.
4. Open and re-check the restored database. If this fails, put the safety copy's bytes and the moved sidecar files back and report the failure. On success, delete the moved sidecar files.
5. Delete the temporary file, clear recovery mode and clear the in-memory clock activity list.

The next game request uses the restored database. A safety copy made from a damaged database is raw damaged bytes, so it is kept on disk but is not offered in the dated backup list. If the safety copy cannot be written, including when free space is too low, the restore stops before replacing the damaged file.

## Launcher download and restore

The launcher has a **SAVE PROTECTION** panel under the two project cards:

- **BACK UP NOW →** makes a dated copy of the current database right away and shows its file name and saved-world count. The panel's **Last copy: ...** line shows the newest checked dated copy time, or **Last copy: none yet.**
- **DOWNLOAD SAVE COPY →** fetches a checked SQLite copy of the current database and saves it as `Rose-save-copy-YYYY-MM-DD-HHMMSS.sqlite3`. The copy includes worlds saved after the last host start.
- **Restore dated backup** lists checked dated backups from `backups/` newest first. Startup, timed, manual, clean-stop and valid before-restore copies appear with their saved-world count. Select one and click **REPLACE ALL WORLDS →** to restore it.
- **Restore save copy** opens a file picker for `.sqlite3` files up to 128 MiB. Select a downloaded save copy and click **REPLACE ALL WORLDS →** to restore it.

Both restore choices ask for a second click. The host checks the file, keeps a dated safety copy of the current database, then replaces all saved worlds with the copy's worlds. In recovery mode the same controls restore the damaged database, and the panel shows the reason above them.

The panel links to the full guide at `/save-protection-guide.txt`.

After a restore, the message names the number of restored worlds and the safety copy, for example:

```text
Restored 2 saved worlds from Rose-save-copy-2026-12-15-141530.sqlite3. The previous database is kept as worlds-before-restore-2026-12-15-142204.sqlite3.
```

The safety copy sits in `backups/`. The host clears its in-memory clock activity list, so every room reconnects with normal polling. A browser seat that exists in the restored copy still works; a seat that does not exist is refused with the usual session message.

A file is refused before any change when it is empty, larger than 128 MiB, not a readable SQLite database, has no `worlds` table, has a damaged or non-Rose world, or arrives with the wrong content type. A restore in normal mode that fails while replacing the database is rolled back from the safety copy. If the live database is already damaged, a restore still replaces it from a good copy; the safety copy then keeps the damaged file's bytes.

## Same-computer rule

The database holds every seat token, so the save status list, Back up now, both restore routes and the save copy download accept only requests from the host computer's loopback interface, checked with the connection's client address. A client on another computer receives `403` with:

```text
Save copies can only be downloaded or restored from the host computer. Open Rose on the host and try again.
```

Restore and Back up now also refuse a cross-origin `Origin` header. Upload restore requires `Content-Type: application/vnd.sqlite3`; dated backup restore and Back up now require a JSON body (`{ "name": "<dated backup file>" }` and `{}`). These rules keep a web page on the host computer from submitting a restore or a backup as a simple form post. A refused restore with a small declared body is drained before the reply so Windows does not reset the response; an upload body over 128 MiB is refused before it is read.

## Routes

| Route | Method | Who | Result |
| --- | --- | --- | --- |
| `/save-status` | GET | host loopback only | `200` with `{ "recovery": <bool>, "error": "<message or empty>", "backups": [{ "name": "<file>", "worlds": N, "kind": "startup" or "before-restore" }], "last_copy": "<YYYY-MM-DD HH:MM:SS or empty>", "backup_minutes": N, "max_backups": N }` |
| `/save-backup` | POST | host loopback only, same origin, `Content-Type: application/json` with `{}` | `200` with `{ "backed_up": true, "name": "<file>", "worlds": N, "last_copy": "<YYYY-MM-DD HH:MM:SS>" }`; `503` in recovery mode; `507` when free space is too low |
| `/save-copy` | GET | host loopback only | `200` with `application/vnd.sqlite3` and `Content-Disposition: attachment; filename="Rose-save-copy-<date>-<time>.sqlite3"`; `503` in recovery mode; `507` when free space is too low |
| `/save-restore` | POST | host loopback only, same origin, `Content-Type: application/vnd.sqlite3` | `200` with `{ "restored": true, "worlds": N, "safety_copy": "<file name>" }`; works in recovery mode; `507` when free space is too low |
| `/save-restore-backup` | POST | host loopback only, same origin, `Content-Type: application/json` with `{ "name": "<dated backup file>" }` | `200` with `{ "restored": true, "worlds": N, "safety_copy": "<file name>", "source": "<file name>" }`; works in recovery mode; `507` when free space is too low |

Restore errors return JSON with an `error` message and status `400` (bad copy, wrong type, wrong origin, body too large, bad backup name), `403` (not the host computer), `500` (an unexpected failure: the prior worlds are retained, or the failure names the safety copy to restore), `503` (game request, Back up now or download while in recovery mode) or `507` (not enough free disk space; the prior worlds are unchanged).

## Normal-mode write order

Under the server's state lock:

1. Write the upload to a temporary file beside the database and fsync it.
2. Check the temporary file with the damage checks above.
3. Copy the current live database to `backups/worlds-before-restore-YYYY-MM-DD-HHMMSS.sqlite3` with SQLite's backup API, without requiring the current worlds to pass the damage check. If SQLite cannot read the damaged database, copy the database file's bytes instead.
4. Copy the temporary file into the live database with SQLite's backup API and check it again.
5. On failure, copy the safety copy back into the live database and report the error.
6. Delete the temporary file and clear the clock activity list.

In both modes a failed rollback names the safety copy to restore, and a recovery-mode rollback puts back the damaged database bytes and any moved sidecar files. The recovery-mode write order is in **Recovery mode** above. The download path copies the live database into a temporary file under the same lock, checks the copy, reads its bytes and deletes the temporary file.

## Tests

- `rose/tests/test_save_protection.py` covers dated copies on each start and repeated names within one second, timed copies while the host runs and their skip in recovery mode, the backup schedule interval and stop, a real timed worker thread making repeated copies, the host entry point starting the backup worker and making startup and clean-stop copies, a clean-stop copy and its failure without blocking a stop, the copy cap removing the oldest copies while leaving other files alone, new copies enforcing the cap, free-space refusal for SQLite copies, raw file copies, download snapshots, Back up now, download and normal or recovery restore with both upload and dated backups, the last-copy time in the status route and Back up now response, the unchanged damaged file and clear recovery message, zero-byte and table-less existing files, corrupt pages, malformed and non-Rose rows, damaged field and player records, the recovery-mode command-line start and clear printed message, the checked backup list and safe backup names, a checked dated download, status listing, restoring a dated backup in normal mode, refused bad backup names and requests, restore with the safety copy and cleared clock activity, restoring over a damaged live database with its damaged bytes kept in the safety copy, recovery mode status and refusals, restoring a dated backup in recovery mode with the damaged bytes kept, restoring an uploaded save copy in recovery mode, safety-copy failure leaving the damaged file unchanged, rollback after an open failure restoring the damaged bytes and sidecar files, refused bad copies with the damaged file unchanged, upload size, content type, Back up now and origin refusals, and the LAN refusal for status, download, Back up now, backup restore and upload restore.
- `rose/tests/ui-save-protection.cjs` runs in the interface smoke flow and covers the launcher Back up now button with the updated last-copy line, dated backup list and restore, download message, empty and oversized files, a damaged copy refused by the host with a clear message, and a successful restore naming the safety copy.
- `rose/tests/ui-lore-edit-browser.cjs` checks the dated startup copies in `backups/`, the launcher panel and last-copy line, the launcher Back up now button, the dated save copy download and restore, recovery mode after startup damage with a dated backup restore at 1440×900 and a downloaded save copy restore at 390×844, the damaged bytes kept as the safety copy, leaving recovery mode without a restart, and the existing overflow checks.

```sh
cd rose
python3 -m unittest discover -s tests -p 'test_save_protection.py' -v
node tests/ui-smoke.cjs --core
bun tests/ui-lore-edit-browser.cjs
```

## Limits

- Copies are made on host start, every 30 minutes while the host runs (or the `--backup-minutes` setting), on Back up now, on a clean stop and before a restore. A forced kill or power loss makes no clean-stop copy; the next start makes a startup copy if the database is still usable. Copies stay in `backups/` unless you download one. The 20-copy cap counts every dated file, including before-restore safety copies. The free-space check covers the database folder and needs the database file size plus 1 MiB; it reserves no space on another drive or folder. Timed copies are skipped in recovery mode.
- A save copy restores all worlds at once. It does not restore one world, the lore pack or browser drafts.
- The check covers SQLite structure and the fields every load needs. It does not replay every world's full history.
- The dated backup list shows only files with dated backup names that pass the damage check. Other files in `backups/` are not listed or restorable from the launcher.
- Recovery mode, the last-copy status and the backup list are available only on the host computer's loopback interface. Other computers receive the same refusal as download and restore until a restore succeeds.
- Seats that were connected during a restore keep their browser session until the next poll; a seat missing from the restored copy must join again.
