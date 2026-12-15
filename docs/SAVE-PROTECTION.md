# Save protection

Added 15 December 2026. A saved world is the one part of Rose that play cannot rebuild. The host now keeps a dated SQLite copy when it starts, checks the database before use, and the launcher can download a save copy or restore one. The database and every copy stay on the host computer.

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

Old copies are kept. Delete old files in `backups/` yourself when they are no longer useful. An in-memory database (`:memory:`) has no startup copy. If the host cannot write the startup copy, it stops with a clear message and does not start.

The copy is consistent even while worlds are open because it uses SQLite's backup API, not a plain file read. Copying `worlds.sqlite3` by hand still works, but stop the host first.

## Damage check

`rose/save_guard.py` checks the database when the host starts and before any download or restore. A check passes only when:

1. `PRAGMA integrity_check` returns `ok`.
2. Every row in `worlds` has a text room code and text state.
3. Each state is valid JSON with `game` `Rose`, `engine_schema` `1` and the same `code` as its row.
4. Each state has a `players` list of objects with text `id` and `token`, and a `cells` object whose values are objects.

When a check fails, the host does not start, does not change the damaged file, and prints a message with the database path, the reason, the `backups/` folder and the next step:

```text
Rose cannot use its saved-worlds database at C:\...\worlds.sqlite3: The database failed its integrity check: ...
The host did not start and the file was not changed. Keep this file.
Restore the newest dated copy in C:\...\backups or a save copy you downloaded in the launcher, then start Rose again.
```

A file that is not SQLite, a corrupt page, a broken JSON row, a non-Rose save, a mismatched room code, a damaged field record or a damaged player record each produce a clear reason. The same checks run on an uploaded save copy; a refused copy leaves every current world unchanged.

## Launcher download and restore

The launcher has a **SAVE PROTECTION** panel under the two project cards:

- **DOWNLOAD SAVE COPY →** fetches a checked SQLite copy of the current database and saves it as `Rose-save-copy-YYYY-MM-DD-HHMMSS.sqlite3`. The copy includes worlds saved after the last host start.
- **Restore save copy** opens a file picker for `.sqlite3` files up to 128 MiB. After a file is chosen, the message names it and asks for a second click on **REPLACE ALL WORLDS →**. The host checks the file, keeps a dated safety copy of the current database, then replaces all saved worlds with the copy's worlds.

The panel links to the full guide at `/save-protection-guide.txt`.

After a restore, the message names the number of restored worlds and the safety copy, for example:

```text
Restored 2 saved worlds from Rose-save-copy-2026-12-15-141530.sqlite3. The previous database is kept as worlds-before-restore-2026-12-15-142204.sqlite3.
```

The safety copy sits in `backups/`. The host clears its in-memory clock activity list, so every room reconnects with normal polling. A browser seat that exists in the restored copy still works; a seat that does not exist is refused with the usual session message.

A file is refused before any change when it is empty, larger than 128 MiB, not a readable SQLite database, has no `worlds` table, has a damaged or non-Rose world, or arrives with the wrong content type. A restore that fails while replacing the database is rolled back from the safety copy. If the live database is already damaged, the restore still replaces it from a good copy; the safety copy then keeps the damaged file's bytes.

## Same-computer rule

The database holds every seat token, so both routes accept only requests from the host computer's loopback interface, checked with the connection's client address. A client on another computer receives `403` with:

```text
Save copies can only be downloaded or restored from the host computer. Open Rose on the host and try again.
```

Restore also refuses a cross-origin `Origin` header and requires `Content-Type: application/vnd.sqlite3`, which keeps a web page on the host computer from submitting a restore as a simple form post. A refused restore with a small declared body is drained before the reply so Windows does not reset the response; a body over 128 MiB is refused before it is read.

## Routes

| Route | Method | Who | Result |
| --- | --- | --- | --- |
| `/save-copy` | GET | host loopback only | `200` with `application/vnd.sqlite3` and `Content-Disposition: attachment; filename="Rose-save-copy-<date>-<time>.sqlite3"` |
| `/save-restore` | POST | host loopback only, same origin, `Content-Type: application/vnd.sqlite3` | `200` with `{ "restored": true, "worlds": N, "safety_copy": "<file name>" }` |

Restore errors return JSON with an `error` message and status `400` (bad copy, wrong type, wrong origin, body too large), `403` (not the host computer) or `500` (an unexpected failure: the prior worlds are retained, or the failure names the safety copy to restore).

## Write order

Under the server's state lock:

1. Write the upload to a temporary file beside the database and fsync it.
2. Check the temporary file with the damage checks above.
3. Copy the current live database to `backups/worlds-before-restore-YYYY-MM-DD-HHMMSS.sqlite3` with SQLite's backup API, without requiring the current worlds to pass the damage check. If SQLite cannot read the damaged database, copy the database file's bytes instead.
4. Copy the temporary file into the live database with SQLite's backup API and check it again.
5. On failure, copy the safety copy back into the live database and report the error.
6. Delete the temporary file and clear the clock activity list.

The download path copies the live database into a temporary file under the same lock, checks the copy, reads its bytes and deletes the temporary file.

## Tests

- `rose/tests/test_save_protection.py` covers dated copies on each start and repeated names within one second, the unchanged damaged file and clear message, corrupt pages, malformed and non-Rose rows, damaged field and player records, the command-line refusal and exit message, a checked dated download, restore with the safety copy and cleared clock activity, restoring over a damaged live database with its damaged bytes kept in the safety copy, refused bad copies with worlds unchanged, upload size, content type and origin refusals, and the LAN refusal for download and restore.
- `rose/tests/ui-save-protection.cjs` runs in the interface smoke flow and covers the launcher download message, empty and oversized files, a damaged copy refused by the host with a clear message, and a successful restore naming the safety copy.
- `rose/tests/ui-lore-edit-browser.cjs` checks the dated startup copies in `backups/`, the launcher panel, the dated save copy download, and a restore through the launcher file picker that keeps a dated safety copy at 1440×900 and 390×844 after each save/resume flow, along with the existing overflow checks.

```sh
cd rose
python3 -m unittest discover -s tests -p 'test_save_protection.py' -v
node tests/ui-smoke.cjs --core
bun tests/ui-lore-edit-browser.cjs
```

## Limits

- Copies are made on host start and before a restore only. There is no timer, and no copy leaves the computer unless you download it.
- A save copy restores all worlds at once. It does not restore one world, the lore pack or browser drafts.
- The check covers SQLite structure and the fields every load needs. It does not replay every world's full history.
- Seats that were connected during a restore keep their browser session until the next poll; a seat missing from the restored copy must join again.
