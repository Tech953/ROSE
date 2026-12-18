# Save protection

Added 15 December 2026. Updated 15 December 2026: recovery mode for a damaged database at startup. Updated 16 December 2026: timed copies while the host runs, a clean-stop copy, Back up now, a last-copy time, a free-space check before each copy and a 20-copy cap. Updated 18 December 2026: save copies now include the host lore pack in one `.rose-save` archive with SHA-256 integrity checks; legacy `.sqlite3` copies still restore the database only.

A saved world and the host lore pack are the parts of Rose that play cannot rebuild. The host keeps dated save copies when it starts, every 30 minutes by default while it runs, on a clean stop, on demand from the launcher and before a restore. Each new save copy holds the saved-worlds database and the host lore pack in one `.rose-save` ZIP archive. It checks the database and the lore pack before use and starts in recovery mode when the database or the lore pack is damaged, so the launcher can restore a dated backup or a downloaded save copy. The launcher downloads a save copy, restores a chosen file or dated backup, shows the last-copy time and offers **BACK UP NOW →**. The database, the lore pack and every copy stay on the host computer.

## What is protected

| Item | Covered by a save copy |
| --- | --- |
| Saved worlds, seats, characters, journal, maps and world state | Yes — the whole SQLite database |
| Lore pack (`lore-pack/` folder beside the database) | Yes — `lore-pack/pack.json` and each JPEG it names, in every new `.rose-save` copy |
| Project and character drafts in browser storage | No |
| Journal and infrastructure exports | No — those are JSON records, not restorable saves |

A legacy `.sqlite3` copy holds only the database. Restoring a legacy copy replaces the saved worlds and leaves the live lore pack unchanged. A legacy copy is refused when the live lore pack is damaged, because it cannot replace the pack.

A save copy contains every seat token in the database and the host's own lore notes and images. Treat it as private. Keep it on the host computer or a private drive.

## Save copy format

A new save copy is a ZIP archive with the `.rose-save` extension. It holds:

- `worlds.sqlite3` — the saved-worlds database.
- `lore-pack/pack.json` — the checked `Rose-lore-pack` v1 record.
- `lore-pack/images/img-<8 hex>.jpg` — each JPEG that the record names.
- `manifest.json` — format `Rose-save-copy`, version 1, with the byte size and SHA-256 of the database, the lore record and each image.

The dated file names are:

- Dated backup: `backups/worlds-YYYY-MM-DD-HHMMSS.rose-save`.
- Before-restore safety copy: `backups/worlds-before-restore-YYYY-MM-DD-HHMMSS.rose-save`.
- Downloaded copy: `Rose-save-copy-YYYY-MM-DD-HHMMSS.rose-save`.

A new copy always includes the lore pack. When the live pack is missing, the copy holds an empty `Rose-lore-pack` record and no images. An image that no record names (an orphan image) is not copied.

Legacy `.sqlite3` dated backups and downloaded copies are still accepted. The dated backup list marks them with `"lore_entries": null`. Restoring one replaces the saved worlds only and leaves the live lore pack unchanged, so it is refused while the live lore pack is damaged.

A normal dated copy or download refuses a damaged live lore pack with a clear error and leaves every file unchanged. A safety copy made before a restore or by recovery uses raw lore bytes when the live pack is damaged, so the damaged state is kept.

## Integrity checks

`rose/save_guard.py` checks the database, the lore pack and the archive. A check passes only when all of these rules hold.

Database:

1. `PRAGMA integrity_check` returns `ok`.
2. Every row in `worlds` has a text room code and text state.
3. Each state is valid JSON with `game` `Rose`, `engine_schema` `1` and the same `code` as its row.
4. Each state has a `players` list of objects with text `id` and `token`, and a `cells` object whose values are objects.

Lore pack:

1. The record is a strict `Rose-lore-pack` v1 record with unique 8-hex ids, a title of 1–120 characters, text of at most 64 KiB of UTF-8, and image metadata with a matching file name, byte count and 64-hex SHA-256.
2. Each referenced image exists, has the recorded byte size and SHA-256, and starts with the JPEG header `FF D8 FF`.
3. No referenced image is missing and no image that the record does not name is present.

Archive:

1. The file is a readable ZIP archive with no encryption and only stored or deflated entries.
2. It has no folder entry, duplicate name, absolute name, backslash in a name, `..` path part or unexpected file.
3. `manifest.json`, `worlds.sqlite3` and `lore-pack/pack.json` are present, and the file set matches the manifest exactly.
4. The manifest has the exact format, version, database, lore record and image fields, with a valid byte size and SHA-256 for each file.
5. The database, lore record and each image match their manifest byte size and SHA-256, and the database and lore pack pass the checks above.

The archive reader limits the manifest to 1 MiB, the lore record to 4 MiB, each image to 4 MiB, all images to 32 MiB and the total unpacked size to 165 MiB. An uploaded save copy is limited to 128 MiB. A refused archive returns a clear reason such as `The save copy database does not match its manifest SHA-256.` or `The save copy lore pack is damaged: ...`. The live file and the current lore pack are not changed.

## Dated startup copy

Each host start opens the SQLite database, checks it and the lore pack, then writes one `.rose-save` copy in `backups/` beside the database:

- Default host: `%LOCALAPPDATA%\Rose\backups\worlds-YYYY-MM-DD-HHMMSS.rose-save` on Windows, or `~/.local/share/Rose/backups/worlds-YYYY-MM-DD-HHMMSS.rose-save` elsewhere.
- With `--db <path>`: `<database folder>/backups/worlds-YYYY-MM-DD-HHMMSS.rose-save`.

The name uses the host's local date and time. A second copy in the same second gets `-2` (then `-3`), so a start never overwrites an earlier copy. The host prints the copy path on startup:

```text
ROSE 0.19.0
Open http://localhost:8778
Worlds: C:\Users\name\AppData\Local\Rose\worlds.sqlite3
Save copy: C:\Users\name\AppData\Local\Rose\backups\worlds-2026-12-18-141530.rose-save
Keep this window open. Ctrl+C stops the host.
```

Old dated copies are removed automatically: the host keeps the newest 20 dated copies in `backups/` (`MAX_BACKUPS` in `rose/save_guard.py`). Startup, timed, manual, clean-stop and before-restore copies all count, including legacy `.sqlite3` dated files. Files with other names in `backups/` are left alone. An in-memory database (`:memory:`) has no startup copy.

The database part is consistent even while worlds are open because it uses SQLite's backup API, not a plain file read. Copying `worlds.sqlite3` and the `lore-pack/` folder by hand still works, but stop the host first.

If the database is good but the startup copy cannot be written for a disk-space or permission reason, the host stops with a clear message and does not start. A damaged database does not get a startup copy; the host starts in recovery mode instead. If the database is good but the lore pack is damaged, the host also starts in recovery mode, leaves the database and lore pack unchanged, and prints a clear message so the launcher can restore a dated backup or save copy.

## Timed, manual and clean-stop copies

While the host runs, a backup worker makes a dated copy every 30 minutes by default. Set the interval with `--backup-minutes N`; `--backup-minutes 0` turns timed copies off. A timed copy uses the same checked database backup and lore pack snapshot under the state lock and the same `worlds-YYYY-MM-DD-HHMMSS.rose-save` name in `backups/`. If a timed copy fails, the host logs a warning and keeps running; the database and lore pack are not changed.

The host makes one dated copy when it stops cleanly (Ctrl+C, or SIGTERM on systems that deliver it) before it closes the database. If that copy fails, the host logs a warning and still stops; the last good copy remains.

The launcher's **BACK UP NOW →** button asks `POST /save-backup` for a dated copy at any time. The host makes the copy under the state lock, checks it and returns its file name, saved-world count, lore entry count and last-copy time. The button is hidden in recovery mode, where the database or lore pack is damaged.

The **SAVE PROTECTION** panel shows **Last copy: YYYY-MM-DD HH:MM:SS** from the newest checked dated backup, or **Last copy: none yet.** The time comes from the backup file name (host local time). `GET /save-status` returns the same `last_copy` text plus `backup_minutes`, `max_backups` and each checked backup with its saved-world count and `lore_entries` count (`null` for a legacy copy). The launcher reads the status from the host when it opens, after a backup or restore, and when the launcher regains focus.

Before each dated copy (startup, timed, manual, clean-stop, before-restore or download snapshot), Rose checks free space in the database folder. It needs the size of the database file, the size of the lore record and images, and a 1 MiB margin (`FREE_SPACE_MARGIN`); a restore also counts the chosen copy's bytes and its unpacked database and lore pack so its temporary files and safety copy fit. If free space is lower, Rose refuses before it creates a temporary file and reports a clear message: `Not enough free disk space to make a save copy: ...`. A startup copy failure stops the host with that message; a timed copy logs a warning; **BACK UP NOW →** returns `507` and shows the message in the launcher; a clean-stop copy logs a warning and shutdown continues; a download or restore returns `507` and leaves the saved worlds and lore pack unchanged.

## Damage check

`rose/save_guard.py` checks the database and lore pack when the host starts and before any download or restore. The database checks are listed in **Integrity checks** above. The lore pack check calls the same strict record and image rules as the lore pack reader.

When a check fails for the database at startup, the host starts in recovery mode, does not change the damaged file, and prints a message with the database path, the reason, the `backups/` folder and the next step:

```text
Rose cannot use its saved-worlds database at C:\...\worlds.sqlite3: The database failed its integrity check: ...
The host started in recovery mode and the file was not changed. Keep this file.
Open the Rose launcher on this computer to restore a dated backup from C:\...\backups or a save copy you downloaded. Dated backups include the lore pack.
```

A file that is not SQLite, a corrupt page, a broken JSON row, a non-Rose save, a mismatched room code, a damaged field record or a damaged player record each produce a clear reason. An existing database file with no `worlds` table, including an empty zero-byte file, also enters recovery mode instead of starting as a new empty save. A missing database file is created fresh as before.

When the database is good but the lore pack is damaged at startup, the host closes the database, enters recovery mode and prints a message with the database path, the lore pack error, the `backups/` folder and the next step. The database and the damaged lore pack stay unchanged until a restore succeeds.

The same database, lore pack and archive checks run on an uploaded save copy and on each dated backup in the launcher list. A refused copy leaves every current world and the damaged files unchanged.

## Recovery mode

When the startup check fails for the database or the lore pack, the host keeps running in recovery mode instead of stopping:

- The host prints the recovery message and serves the launcher at the usual address. The launcher shows a **RECOVERY MODE** panel with the reason and the database path. The two project cards, **DOWNLOAD SAVE COPY →** and **BACK UP NOW →** are hidden while the database or lore pack is damaged.
- `GET /health` reports `"recovery": true`. Game requests (`POST /api`) and save copy downloads (`GET /save-copy`) return `503` with a clear recovery message. The damaged database file and lore pack are not changed.
- The launcher lists checked dated backups from `backups/` and still accepts a downloaded save copy from the file picker. A restore from the list or from a file replaces the damaged database and, for a `.rose-save` copy, the lore pack, then leaves recovery mode without a host restart. If the restore is refused, the host stays in recovery mode and the damaged files stay unchanged.

A restore in recovery mode follows this write order under the server's state lock:

1. Write the chosen dated backup or uploaded file's database to a temporary file beside the database and check it with the database damage checks. For a `.rose-save` copy, also check the archive, manifest and lore pack, then stage the lore pack in a temporary folder beside the live pack.
2. Copy the damaged live database's bytes and the current lore pack to `backups/worlds-before-restore-YYYY-MM-DD-HHMMSS.rose-save` with raw file copies. The safety copy keeps the damaged bytes, and the raw lore pack when it is damaged.
3. Replace the live database file with the checked temporary file by a same-folder atomic rename, then move stale `-journal`, `-wal` and `-shm` sidecar files aside so old rollback data cannot touch the restored database. For a `.rose-save` copy, swap the staged lore pack into place and keep the prior pack folder aside.
4. Open and re-check the restored database. If this fails, put the safety copy's database bytes, the prior lore pack folder and the moved sidecar files back and report the failure. On success, delete the moved sidecar files and the prior lore pack folder.
5. Delete the temporary files, clear recovery mode and clear the in-memory clock activity list.

The next game request uses the restored database and lore pack. A safety copy made from a damaged database or damaged lore pack fails inspection, so it is kept on disk but is not offered in the dated backup list. If the safety copy cannot be written, including when free space is too low, the restore stops before replacing the damaged files.

## Launcher download and restore

The launcher has a **SAVE PROTECTION** panel under the two project cards:

- **BACK UP NOW →** makes a dated `.rose-save` copy of the current database and lore pack right away and shows its file name, saved-world count and lore entry count. The panel's **Last copy: ...** line shows the newest checked dated copy time, or **Last copy: none yet.**
- **DOWNLOAD SAVE COPY →** fetches a checked `.rose-save` copy of the current database and lore pack and saves it as `Rose-save-copy-YYYY-MM-DD-HHMMSS.rose-save`. The copy includes worlds saved after the last host start.
- **Restore dated backup** lists checked dated backups from `backups/` newest first. Startup, timed, manual, clean-stop and valid before-restore copies appear with their saved-world count and lore entry count. Legacy `.sqlite3` copies show their saved-world count only. Select one and click **REPLACE ALL WORLDS →** to restore it.
- **Restore save copy** opens a file picker for `.rose-save` files and legacy `.sqlite3` files up to 128 MiB. Select a downloaded save copy and click **REPLACE ALL WORLDS →** to restore it.

Both restore choices ask for a second click. The host checks the file, keeps a dated safety copy of the current database and lore pack, then replaces all saved worlds. For a `.rose-save` copy it also replaces the live lore pack. For a legacy `.sqlite3` copy it replaces the saved worlds only and leaves the live lore pack unchanged; a legacy copy is refused while the live lore pack is damaged, so restore a `.rose-save` copy instead. In recovery mode the same controls restore the damaged database and lore pack, and the panel shows the reason above them.

The panel links to the full guide at `/save-protection-guide.txt`.

After a restore, the message names the number of restored worlds and the safety copy, for example:

```text
Restored 2 saved worlds from Rose-save-copy-2026-12-18-141530.rose-save. The previous database and lore pack are kept as worlds-before-restore-2026-12-18-142204.rose-save.
```

The safety copy sits in `backups/` and holds the prior database and lore pack. The host clears its in-memory clock activity list, so every room reconnects with normal polling. A browser seat that exists in the restored copy still works; a seat that does not exist is refused with the usual session message.

A file is refused before any change when it is empty, larger than 128 MiB, not a readable `.rose-save` archive or legacy SQLite database, has a damaged manifest or hash mismatch, has a damaged or missing lore pack, has no `worlds` table, has a damaged or non-Rose world, or arrives with the wrong content type. A legacy `.sqlite3` copy is also refused while the live lore pack is damaged. A restore in normal mode that fails while replacing the database or lore pack is rolled back from the safety copy, including the prior lore pack. If the live database or lore pack is already damaged, a restore from a `.rose-save` copy still replaces it from a good copy; the safety copy then keeps the damaged bytes.

## Same-computer rule

The database holds every seat token and the lore pack holds the host's own notes, so the save status list, Back up now, both restore routes and the save copy download accept only requests from the host computer's loopback interface, checked with the connection's client address. A client on another computer receives `403` with:

```text
Save copies can only be downloaded or restored from the host computer. Open Rose on the host and try again.
```

Restore and Back up now also refuse a cross-origin `Origin` header. Upload restore requires `Content-Type: application/vnd.rose.save` or the legacy `application/vnd.sqlite3`; dated backup restore and Back up now require a JSON body (`{ "name": "<dated backup file>" }` and `{}`). These rules keep a web page on the host computer from submitting a restore or a backup as a simple form post. A refused restore with a small declared body is drained before the reply so Windows does not reset the response; an upload body over 128 MiB is refused before it is read.

## Routes

| Route | Method | Who | Result |
| --- | --- | --- | --- |
| `/save-status` | GET | host loopback only | `200` with `{ "recovery": <bool>, "error": "<message or empty>", "backups": [{ "name": "<file>", "worlds": N, "lore_entries": N or null, "kind": "startup" or "before-restore" }], "last_copy": "<YYYY-MM-DD HH:MM:SS or empty>", "backup_minutes": N, "max_backups": N }` |
| `/save-backup` | POST | host loopback only, same origin, `Content-Type: application/json` with `{}` | `200` with `{ "backed_up": true, "name": "<file>", "worlds": N, "lore_entries": N, "last_copy": "<YYYY-MM-DD HH:MM:SS>" }`; `503` in recovery mode; `507` when free space is too low |
| `/save-copy` | GET | host loopback only | `200` with `application/vnd.rose.save` and `Content-Disposition: attachment; filename="Rose-save-copy-<date>-<time>.rose-save"`; `500` when the live database or lore pack cannot be checked; `503` in recovery mode; `507` when free space is too low |
| `/save-restore` | POST | host loopback only, same origin, `Content-Type: application/vnd.rose.save` or `application/vnd.sqlite3` | `200` with `{ "restored": true, "worlds": N, "safety_copy": "<file name>", "lore_entries": N or null }`; works in recovery mode; `507` when free space is too low |
| `/save-restore-backup` | POST | host loopback only, same origin, `Content-Type: application/json` with `{ "name": "<dated backup file>" }` | `200` with `{ "restored": true, "worlds": N, "safety_copy": "<file name>", "source": "<file name>", "lore_entries": N or null }`; works in recovery mode; `507` when free space is too low |

Restore errors return JSON with an `error` message and status `400` (bad copy, wrong type, wrong origin, body too large, bad backup name), `403` (not the host computer), `500` (an unexpected failure: the prior worlds and lore pack are retained, or the failure names the safety copy to restore), `503` (game request, Back up now or download while in recovery mode) or `507` (not enough free disk space; the prior worlds and lore pack are unchanged).

## Normal-mode write order

Under the server's state lock:

1. Check the upload or file with the archive, database and lore pack checks above. For a `.rose-save` copy, write the database to a temporary file beside the live database, fsync it and re-check it. Write the lore pack into a temporary folder beside the live pack.
2. Check free space for the chosen copy, the unpacked database and lore pack, and the safety copy.
3. Copy the current live database and lore pack to `backups/worlds-before-restore-YYYY-MM-DD-HHMMSS.rose-save` with SQLite's backup API and the checked lore snapshot; if SQLite cannot read the live database, copy its raw bytes. The safety copy does not need the current state to pass the damage check.
4. For a `.rose-save` copy, swap the staged lore pack into place and keep the prior pack folder aside. Copy the checked temporary database into the live database with SQLite's backup API and check it again. For a legacy `.sqlite3` copy, skip the lore pack swap.
5. On failure, copy the safety copy's database bytes back into the live database, put the prior lore pack folder back when it was swapped, and report the error. On success, delete the prior lore pack folder.
6. Delete the temporary file and staged folder, and clear the clock activity list.

Both `restore_database()` and `recover_database()` in `rose/server.py` run through one `_SaveRestore` transaction class. Two small helpers hold the mode-specific database steps: `_OpenRestore` for the open connection and `_RecoveryRestore` for the damaged file and sidecars. The class's single `rollback()` method owns the put-back of the database, the prior lore pack and any moved sidecar files for both modes. A failed rollback names the safety copy to restore. The recovery-mode write order is in **Recovery mode** above. The download path copies the live database into a temporary file under the same lock, snapshots the checked lore pack, builds and checks the archive, reads its bytes and deletes the temporary file.

## Tests

- `rose/tests/test_lore_pack.py` covers strict record reads and writes, limits, failed writes, route security, restart behavior and the new `snapshot`, `validate_snapshot` and `raw_snapshot` helpers, including missing, tampered, extra and corrupted lore files.
- `rose/tests/test_save_protection.py` covers dated `.rose-save` copies on each start and repeated names within one second, the included lore record and referenced images, omitted orphan images, the empty lore pack when no pack exists, the SHA-256 manifest, archive and lore pack integrity refusals, legacy `.sqlite3` copies restoring the database and leaving the live lore pack unchanged, a damaged live lore pack refusing a normal backup or download and refusing legacy restores, safety copies keeping raw damaged lore bytes, the backup schedule interval and stop, a real timed worker thread making repeated copies, startup and clean-stop copies, the copy cap removing the oldest copies while leaving other files alone, free-space refusal, download snapshots, Back up now, download and normal or recovery restore with both upload and dated backups, lore pack replacement and rollback, `lore_entries` counts in the status and restore responses, the last-copy time, the unchanged damaged database and lore pack, zero-byte and table-less existing files, corrupt pages, malformed and non-Rose rows, damaged field and player records, damaged lore pack entering recovery at startup, the recovery-mode command-line start and clear printed message, the checked backup list and safe backup names, restoring a dated backup in normal mode, refused bad backup names and requests, restoring over a damaged live database or lore pack with the damaged bytes kept in the safety copy, restoring a dated backup and an uploaded `.rose-save` copy in recovery mode, legacy upload and dated backup restores refused during lore-pack recovery until a `.rose-save` restore succeeds, safety-copy failure leaving the damaged state unchanged, rollback after an open failure restoring the damaged bytes, prior lore pack and sidecar files, refused bad copies, upload size, content type, Back up now and origin refusals, and the LAN refusal for status, download, Back up now, backup restore and upload restore.
- `rose/tests/ui-save-protection.cjs` runs in the interface smoke flow and covers the launcher Back up now button with the updated last-copy line, dated `.rose-save` backup list and restore, the ZIP save copy download and message, empty and oversized files, a damaged copy refused by the host with a clear message, and a successful restore naming the `.rose-save` safety copy.
- `rose/tests/ui-lore-edit-browser.cjs` checks the dated `.rose-save` startup copies in `backups/`, the launcher panel and last-copy line, the launcher Back up now button, the dated save copy download with the lore pack inside, restore and safety copy, recovery mode after startup damage with a dated backup restore at 1440×900 and a downloaded save copy restore at 390×844, the damaged bytes kept as the safety copy, the restored lore pack, leaving recovery mode without a restart, and the existing overflow checks.

```sh
cd rose
python3 -m unittest discover -s tests -p 'test_lore_pack.py' -v
python3 -m unittest discover -s tests -p 'test_save_protection.py' -v
node tests/ui-smoke.cjs --core
bun tests/ui-lore-edit-browser.cjs
```

## Limits

- Copies are made on host start, every 30 minutes while the host runs (or the `--backup-minutes` setting), on Back up now, on a clean stop and before a restore. A forced kill or power loss makes no clean-stop copy; the next start makes a startup copy if the database and lore pack are still usable. Copies stay in `backups/` unless you download one. The 20-copy cap counts every dated file, including before-restore safety copies and legacy `.sqlite3` files. The free-space check covers the database folder and needs the database file size, the lore pack size plus 1 MiB; it reserves no space on another drive or folder. Timed copies are skipped in recovery mode.
- A save copy restores all worlds and the lore pack at once. It does not restore one world or browser drafts. A legacy `.sqlite3` copy restores the worlds only and leaves the live lore pack unchanged; it is refused while the live lore pack is damaged.
- The check covers SQLite structure, the fields every load needs, the lore pack record and its referenced images. It does not replay every world's full history or decode a JPEG beyond its header.
- The dated backup list shows only `.rose-save` or legacy `.sqlite3` files with dated backup names that pass the checks. Other files in `backups/` are not listed or restorable from the launcher. A safety copy of a damaged database or lore pack is kept on disk but is not listed.
- Recovery mode, the last-copy status and the backup list are available only on the host computer's loopback interface. Other computers receive the same refusal as download and restore until a restore succeeds.
- Seats that were connected during a restore keep their browser session until the next poll; a seat missing from the restored copy must join again.
