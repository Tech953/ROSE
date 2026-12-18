# Rose lore pack

The lore pack is host storage for the user's own lore: manual text and JPEG references. It is separate from the supplied lore record at `rose/reference/lore-record-v012.json`, which stays read-only. A lore entry does not change a saved world, create a route, spend a turn, or grant a right or possession.

The pack holds up to 32 entries. Each entry can carry text, one JPEG, or both. The host can add, edit and delete entries; clients on the network can only read them. Editing can remove a saved JPEG, but it cannot replace one in place.

## Folder beside the database

The pack sits beside the SQLite database, not inside the game source:

- Default host: `%LOCALAPPDATA%\Rose\lore-pack\` on Windows, or `~/.local/share/Rose/lore-pack/` elsewhere.
- With `--db <path>`: `<database folder>/lore-pack/`.

```
lore-pack/
  pack.json
  images/
    img-1a2b3c4d.jpg
```

A save copy from Rose includes the database and this folder in one `.rose-save` archive. A manual backup of the host is the database file plus this one folder. The folder contains no game save.

## Save copies

New save copies include `lore-pack/pack.json` and each JPEG that the record names. The archive manifest records the byte size and SHA-256 of the record and each image. A normal dated copy or download refuses a damaged live pack and leaves every file unchanged. A safety copy made before a restore or by recovery keeps raw lore bytes when the pack is damaged.

Restoring a `.rose-save` copy replaces the live lore pack with the copy's pack. If the live pack is missing, the copy holds an empty record. Orphan images are not copied. A legacy `.sqlite3` copy restores the saved worlds only and leaves the live lore pack unchanged; it is refused while the live lore pack is damaged. At startup, a damaged lore pack with a good database starts the host in recovery mode so the launcher can restore a dated backup or `.rose-save` copy. See `docs/SAVE-PROTECTION.md`.

## Record

`pack.json` holds one `Rose-lore-pack` v1 record:

```json
{
  "format": "Rose-lore-pack",
  "version": 1,
  "entries": [
    {
      "id": "1a2b3c4d",
      "title": "The red gate",
      "text": "A gate of red stone on the north approach.",
      "image": null
    },
    {
      "id": "5e6f7a8b",
      "title": "Gate photograph",
      "text": "",
      "image": {
        "file": "img-5e6f7a8b.jpg",
        "bytes": 48213,
        "sha256": "0f1e2d3c4b5a69788796a5b4c3d2e1f00f1e2d3c4b5a69788796a5b4c3d2e1f0"
      }
    }
  ]
}
```

The host generates the `id`, the file name, `bytes` and `sha256`. The image file name always matches its entry id. The host records measured facts only. It does not interpret the image, name what it shows, or add width and height. The browser could read dimensions from a chosen file; this page does not show them.

`read()` checks the record strictly: exact keys, unique 8-hex ids, title of 1–120 characters, text of at most 64 KiB of UTF-8, a JPEG file name that matches its id, a byte count and a 64-hex SHA-256. A missing pack is empty. A corrupt pack is refused, not repaired.

An edit keeps the entry id. It writes the title and text, keeps the JPEG unless `remove_image` is true, and deletes the JPEG only after the new record is written. A delete removes the entry and its JPEG.

## Limits

| Item | Limit |
| --- | --- |
| Entries | 32 |
| Title | 1–120 characters, trimmed |
| Text | 0–65,536 UTF-8 bytes per entry |
| JPEG | 4 MiB (4,194,304 bytes) per entry, one per entry |
| All images | 32 MiB (33,554,432 bytes) |
| Write body | 6 MiB (6,291,456 bytes) |

A JPEG must start with `FF D8 FF`. The host does not decode the image, so a file with a JPEG header and broken data can be stored. The browser reader may then show a broken image. The limits are also a denial-of-service bound: 32 entries, 32 MiB of images and a 6 MiB body.

The 6 MiB body limit covers the base64 form of a 4 MiB JPEG (5,592,408 bytes) plus a 64 KiB text field and JSON overhead. Other host operations keep their current limits.

## Same-computer write rule

An add, edit or delete is accepted only when the request arrives on the host computer's loopback interface. The check uses the connection's client address, not the URL or `Host` header:

```python
if not lore_pack.is_loopback(self.client_address[0]):
    return self.reply(403, dict(error=lore_pack.SAME_COMPUTER))
```

A remote client cannot spoof its TCP source address. A local page that uses the host's LAN address is also refused, because its connection arrives from the non-loopback address. The `403` goes out before any body read. If the refused request declared a small body, the host then discards it so Windows does not reset the reply; a large declared body is not read. The raw test below sends a 100,000,000-byte declaration with no body and still gets the `403`.

Reads stay open. Any client that can reach the host can read the pack and its JPEGs. This is deliberate: players need the lore, but only the host owner changes it.

On the host, open `http://localhost:<port>/lore-pack.html` to change the pack. The host's own LAN address is refused too, because that connection arrives from the non-loopback address. The refusal text tells the host user to open Rose on the host computer.

The existing same-origin check also applies. A request with an `Origin` header must name the same `Host`. The same-computer rule is separate and stronger: it refuses a valid same-origin write from another computer.

## Routes

| Route | Method | Who | Result |
| --- | --- | --- | --- |
| `/lore-pack.json` | GET | every client | the checked record, or an empty pack |
| `/lore-pack/images/img-<8 hex>.jpg` | GET | every client | the exact saved bytes as `image/jpeg` |
| `/lore-pack` | POST | host loopback only | `201` with the new entry |
| `/lore-pack/<id>` | PATCH | host loopback only | `200` with the changed entry |
| `/lore-pack/<id>` | DELETE | host loopback only | `200` with the removed entry |

The POST body is JSON:

- `{ "title": "...", "text": "..." }` for text;
- `{ "title": "...", "data": "<base64 JPEG>" }` for an image;
- all three fields for one entry with both.

A PATCH sends `{ "title": "...", "text": "..." }` and may add `"remove_image": true`. The id and JPEG stay unless the image is removed. A DELETE sends no body and removes the entry and its JPEG.

An image route serves a file only when the current record names it. The resolved path must stay inside the `images/` folder. Unknown, malformed, uppercase, traversal and orphan names return `404`.

## Write order

Under the server's state lock:

1. Check the client address, content type, body size and JSON shape.
2. Validate the title, text and base64 JPEG, and check every limit.
3. Write the JPEG to a temporary file and `os.replace` it to `images/img-<id>.jpg`.
4. Write the new record to a temporary file and `os.replace` it to `pack.json`.
5. If the record write fails, remove the new image and keep the prior record.

An edit checks the same rules, writes the new record, then deletes the old JPEG only when `remove_image` is true. A delete writes the record without the entry, then deletes its JPEG. If the record write fails, the prior pack and JPEG stay. If the final delete fails, an orphan file can remain; the image route does not serve it.

A read never writes. A handled failed write leaves the prior pack in place and no orphan image. A process kill between the two replacements can leave an orphan image; the image route never serves a file the record does not name. A restart on another port serves the same pack because the pack is on disk beside the database.

## Page

`/lore-pack.html` is a small host page. It loads the saved entries and saves text, one JPEG, or both. It shows the name, byte count and a prefix of the SHA-256 for an image. An oversized file is refused before it is read.

Each entry shows **EDIT** and **DELETE**. **EDIT** fills the form and disables the JPEG picker. It keeps the saved JPEG unless **REMOVE THE SAVED JPEG** is checked. A text-only edit explains that a new JPEG needs a new entry. **DELETE** needs a second click on **CONFIRM DELETE**. Both actions use the same host-only rule; a client on another computer sees the controls but receives the refusal. To replace a JPEG, remove it and add a new entry.

A saved JPEG is shown at the entry width: `#lore-entries img` uses `max-width:100%` and `height:auto`, and the entry text wraps. The page was checked at 1440, 1024, 760, 390 and 320 pixels wide with a saved 78,636-byte JPEG; there was no horizontal scroll and the image scaled down with the card. The save button keeps its gold `.primary` style at every width. The shared quick-action rule now excludes primary buttons, so it cannot make the main action transparent.

A 120-character title with no spaces and a 4,096-character text with no spaces also wrap without horizontal scroll at 390 and 320 pixels. The save message wraps the long title too.

The edit form, the **REMOVE THE SAVED JPEG** control and the **EDIT** / **DELETE** buttons were checked at 390 and 320 pixels. The action buttons stay compact beside each other, the page has no horizontal scroll, and **CONFIRM DELETE** stays inside the viewport.

Saved text keeps the line breaks and blank lines typed in the text box: `#lore-entries li p` uses `white-space:pre-wrap`. The text still wraps at 390 and 320 pixels, including a 300-character run with no spaces.

## Tests

`rose/tests/test_lore_pack.py` covers:

1. A manual entry and a JPEG are stored with the measured file name, bytes and SHA-256; the exact bytes are served; traversal and orphan names return `None`.
2. The 32-entry, title, 64 KiB text, 4 MiB image, base64, JPEG magic, field-shape and empty-entry limits refuse without changing the record.
3. An image of exactly 4 MiB is accepted.
4. The 32 MiB total image limit is enforced.
5. A failed record write removes the new image and keeps the prior pack.
6. The folder sits beside the database.
7. The lore routes serve text, the exact JPEG and the page; an unknown image is `404`.
8. **A write to the host's own LAN address is refused.** The test starts the host on all interfaces, finds the machine's non-loopback IPv4 addresses, reads the pack over that address, then sends a valid same-origin POST, PATCH and DELETE to the same address and requires `403` with the pack bytes unchanged. It also sends a raw LAN POST with `Content-Length: 100000000` and no body, and requires the same `403` before the body would be read. It skips only when the machine has no non-loopback IPv4 address.
9. A foreign `Origin` is refused for POST, PATCH and DELETE.
10. A lore add, edit or delete changes no saved world.
11. A restart on another port serves the same record and JPEG.
12. An edit keeps the id and JPEG, can remove the JPEG when text remains, and refuses an edit that removes the only content.
13. An edit with a bad title, text, flag or unknown field leaves the record unchanged.
14. A delete removes only the named entry and its JPEG. A failed record write keeps the prior pack and image for both edit and delete. Unknown ids return `404`.
15. Snapshot helpers return the checked record and referenced images; a missing pack snapshots as empty; a tampered, missing or extra image is refused; raw snapshot keeps a damaged record and orphan images for a safety copy.

`rose/tests/test_lore.py` checks the supplied lore record at `rose/reference/lore-record-v012.json`: at least 30 records, a non-empty status and text for the 11 named records, and the UNIX alias of EUNIX. It does not check the top-level source list or the other records. It asks all six map-wide briefing topics. Each answer records the asking character in the dialogue log and returns a response from the briefing branch, and the character gains no credential. Run it with `cd rose && py -3 -m unittest discover -s tests -p 'test_lore.py' -v`.

`rose/tests/ui-lore-pack.cjs` checks the page under Bun: the initial load, a text save, an edit, a cancelled edit, exact JPEG bytes in the base64 body, image removal, the two-click delete, per-entry accessible names, an oversized file refused before reading, and the host-computer refusal for save, edit and delete.

A packaged-Chromium check drives Chromium's native file chooser from a real mouse click on the file input, returns a real JPEG, saves it, and measures the page at 1440, 1024, 760, 390 and 320 pixels. A second check saves a 120-character unbroken title and a 4,096-character unbroken text and measures the wrapped save message and entry at 390 and 320 pixels. A third check saves separate lines, a blank line and a 300-character unbroken run, then checks the rendered line positions at 390 and 320 pixels. See `docs/VALIDATION.md`.

`rose/tests/ui-lore-edit-browser.cjs` is a committed Chromium check. It starts a temporary Rose host, database and browser profile, creates a text entry, edits it, seeds and removes a JPEG, and uses the two-click delete. It repeats the flow at 390 and 320 pixels and checks PATCH/DELETE responses, the saved record, the removed image route, a decoded JPEG that stays inside its entry, no horizontal scroll, no edge overflow, and compact same-row action buttons with unique accessible names. The same file also runs the main creation, travel and field flows at 1440×900 and 390×844 with keyboard focus, and runs the save/resume flow at both widths: it reloads with the tab seat kept and checks that the page resumes automatically, drops the tab seat, reloads and resumes the recorded seat through RESUME, restarts the host on the same database and resumes again. The save/resume checks keep the seat and room, explorer name, supplies, character sheet, traveled point and the rest of the saved world state. After each reload or resume the flow also checks that the launcher, the game panel and the world map have no horizontal scroll and no edge overflow at 1440 and 390 pixels. The same file checks that save copies include the lore pack and that recovery restores it. The lore flow stays at 390 and 320 pixels. A missing Chromium fails the check; set `ROSE_ALLOW_NO_CHROME=1` to skip it. Set `ROSE_CHROME` to the browser path when it is not in a usual location. It waits for its host and browser to exit and fails if its temporary folder remains.

GitHub Actions runs every committed lore check and every runnable Python and page check on every pull request and on every push to `main` with `.github/workflows/lore-checks.yml`, so a failing host rule, supplied record, page script, page layout or other engine check fails the run without a manual command. The workflow has no path filter and starts six parallel jobs. The push trigger runs only for `main`, so a push to a pull request branch starts the pull request run alone, and the six checks do not run twice for one branch update. **Lore pack, supplied record and briefings (Python)** runs `python -m unittest discover -s tests -p 'test_lore*.py' -v` on Python 3.12, which covers `test_lore_pack.py`, `test_lore.py`, the supplied record and its briefings. **Lore page script (Bun)** runs `bun tests/ui-lore-pack.cjs` on Bun 1.4.2. **Edit, image removal and delete at 390px and 320px** finds the runner's Google Chrome and runs `bun tests/ui-lore-edit-browser.cjs`: the lore flow at 390 and 320 pixels, then the main creation, travel and field flows at 1440 and 390 pixels with keyboard focus, and the save/resume flow at 1440 and 390, which checks the automatic resume on a plain reload and the RESUME path after the tab seat is dropped and after a host restart, and that the launcher, game panel and world map have no horizontal scroll or edge overflow after each resume. The job name stays for the required-check rule. **Whole engine Python tests** installs Pillow for the monolith checks, then runs `python -m unittest discover -s tests -v`, so every Python module runs, not only the lore ones. **Whole engine page tests** sets up Node 22, installs the pinned optional native canvas (1.2.1) outside the repository, runs the seven isolated interface flows with `node tests/ui-smoke.cjs`, then runs `node tests/ui-survey-trace.cjs`, `node tests/ui-survey-import.cjs` and `node tests/ui-reference-archive.cjs`. **Windows Python suite and launcher (Python)** runs the same Python suite on `windows-latest` with Pillow, runs `rose/tools/start-windows-smoke.ps1` to start the real `Start-Windows.bat` and check its host, launcher page, saved-worlds path and startup text, and runs `tests/ui-lore-edit-browser.cjs` for the Chromium creation, travel and field flows at 1440 and 390 pixels, the save/resume flow at 1440 and 390 (automatic resume on a plain reload, then RESUME after the tab seat is dropped and after a host restart) with the same layout checks after each resume, plus the lore flow at 390 and 320 pixels. All six jobs are required on `main`, and all commands run from `rose/`. A failure in one job does not stop the other jobs. The visual fidelity audit (`tests/ui-fidelity-audit.cjs`) still does not run because it needs a committed `ROSE_AUDIT_BASELINE` folder that this repository does not have.

All six jobs are required status checks on `main`, and the rule enforces them for administrators too (`enforce_admins` is on). A pull request cannot merge while one of them is failing or missing. A direct push of a new commit to `main` is rejected because the commit has no checks; push a branch, open a pull request and merge it when all six are green. If a job name changes, update the required checks in the branch protection settings; the old name keeps the merge blocked until the rule lists the new one. A probe pull request with a red whole-engine check was blocked from merging, even when the branch push run with the same check name was green. See `docs/VALIDATION.md`.

The LAN test is the security test. A unit test of `is_loopback()` alone would not prove the route uses the connection address. This test goes through the real HTTP route from the machine's own non-loopback address.

## Excluded from this slice

- Replacing a JPEG in place. Remove the old JPEG and add a new entry.
- More than one JPEG per entry.
- Image decoding, dimensions, thumbnails, or automatic description.
- Upload from another computer on the network.
- Any route, destination, turn, world save, right or possession.
- Any change to `rose/reference/lore-record-v012.json`.
- A drawing-to-playable-atlas projection. The continental survey stays display-only.

## Run the checks

```sh
cd rose
py -3 -m unittest discover -s tests -p 'test_lore*.py' -v
"$FREEBUFF_BUN" tests/ui-lore-pack.cjs
"$FREEBUFF_BUN" tests/ui-lore-edit-browser.cjs
```

The browser check starts its own temporary host and needs no running server. It uses `ROSE_CHROME` if set; otherwise it looks for Google Chrome in the usual Windows, macOS and Linux locations. A missing browser fails the check unless `ROSE_ALLOW_NO_CHROME=1` is set.
