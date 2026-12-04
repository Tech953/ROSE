# Join links and the launcher QR

Added 4 December 2026. A room code stays the only credential; this adds a link that carries one, and a code the launcher can show so a phone can scan instead of retyping it.

## The link

`/j/<ROOM CODE>`

- The code is eight characters from the host's own alphabet, `ABCDEFGHJKLMNPQRSTUVWXYZ23456789` (no `I`, `O`, `0` or `1`).
- The host serves the interface for any well-formed code: case-insensitive, optional trailing slash. Anything else is `404`, so a truncated or hand-edited link never pretends to be a room.
- Opening a link fills the room code and opens **SAVED PROJECT / REJOIN FIELD**.
- **A link resumes the seat this browser already holds in that room.** The recorded session is adopted and the field opens with the note `JOIN LINK · ROOM … · RESUMING RECORDED SEAT / <name>`: no explorer is added, and the seat keeps its character. A recorded seat for a different room is left alone.
- If the host no longer recognises the recorded seat, it is dropped and the link joins fresh (below). If the host cannot be reached while checking, the seat is kept and the note asks for another try rather than joining anew.
- Without a recorded seat, a remembered explorer name (`rose-name` in `localStorage`) joins immediately; otherwise the name field takes focus and the note reads `JOIN LINK · ROOM … · ENTER YOUR NAME TO JOIN`.
- A successful join rewrites the address to `/`, so a reload does not submit the form again.
- A link creates nothing by itself: without a name it sends no request at all.

## The launcher code

When this browser has a recorded room, the launcher shows **SHARE THIS FIELD** with a QR of `origin + /j/<code>`.

- The address is the page's own origin. When the host is opened on `localhost` or `127.0.0.1`, a phone cannot reach that name, so the reachable address reported by `GET /health` → `addresses` is used instead.
- The code is drawn locally by `static/join-qr.js`: byte mode, error correction M, versions 1–7 (up to 122 bytes), a white quiet zone and an explicit dark-on-light background for cameras. There is no third-party library and no network request.
- An address too long for version 7 hides the code and shows the link to share instead; there is no silently unscannable code.
- Nothing is stored on the host for this. The code grants nothing by itself: the room code is still required, and the same-origin check on `POST /api` is unchanged.

## Verification

```sh
python3 -m unittest discover -s tests -p 'test_join_links.py'
node tests/ui-smoke.cjs --core
```

`tests/test_join_links.py` covers the route, case folding, the refused paths, the script route and that `/health` lists only reachable addresses. `tests/ui-join.cjs` runs inside the interface flow: path parsing, the encoder against 16 committed reference matrices (all eight masks at two symbol sizes), a real room joined from its link with a remembered name, the same link reopening in a browser that holds that seat (same seat id, no explorer added, note cleared), an expired seat falling back to a fresh join, launcher sharing with its QR, the name prompt when none is remembered, and a malformed link refused.

During development the encoder was also compared with `node-qrcode` for every byte length from 1 to 122 (versions 1–7 all matched at the chosen mask), and a Chromium screenshot of the rendered launcher code decoded back to its exact URL.

## Limits

- A camera scan on a physical phone was not performed; decoding was verified against the rendered image.
- The launcher shares the room this browser recorded. There is no host-wide list of rooms, because room codes are the only credential.
- A link resumes rather than offering a resume-or-join choice. To add a second explorer from the same browser, open the launcher and join by code with a different name.
- Error correction M tolerates moderate print or display degradation, not a badly cropped or tiny code.
