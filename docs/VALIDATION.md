# Interface smoke host pulse — validation (18 December 2026)

`rose/tests/ui-smoke.cjs` now starts its inline smoke host with `PULSE_SECONDS=3600`, the same long pulse the Chromium flow already uses with `--pulse-seconds 3600`. The modeled DOM stubs `setInterval` to a no-op, so a 30-second world pulse during the long canvas-only checks advanced the host revision without a page poll. The next action then used the old revision and the host refused it with “The world changed. Review the new state and submit your action again; nothing was spent.” That refusal showed up at the world-map button (the panel stayed hidden) or on the first companion RECRUIT click (the second click then left the count at 1/2). Travel still advances in the clock worker. No game, server or interface code changed, and all assertions stay the same.

Local Windows: `PYTHON=python bun tests/ui-smoke.cjs --core` passed five consecutive runs in 75s, 90s, 80s, 152s and 108s. Each run passed the core flow, including the launcher save protection flow, world map travel and entry, and two recruited companions. The direct `bun` command needs `PYTHON=python` on this computer because the `python3` Store alias exits; CI Node 22 remains authoritative for the smoke flow. After those five core runs, one run of each other smoke flow (`--rovers`, `--direction`, `--materials`, `--weather`, `--animations` and `--particles`) also passed with exit code 0, in 3s, 22s, 24s, 18s, 45s and 101s, so the shared host change did not break them.

Limits: validation ran on one local Windows computer with native canvas and a modeled DOM. Five consecutive passes do not prove that every run or every load will pass. No interface file changed, and I did not view the UI by eye.

# One save restore transaction — validation (18 December 2026)

`rose/server.py` now runs normal-mode restore and recovery restore through one `_SaveRestore` class. Two small mode helpers hold only the operations that differ: `_OpenRestore` works on the open database connection and `_RecoveryRestore` replaces the damaged database file, moves and restores sidecars, and closes the reopened connection on a failed count check. The shared transaction has no mode branches: it owns the preparation (archive, database, lore-pack and free-space checks plus the checked temporary database), the safety copy, lore pack staging and swap, commit, cleanup, and one `rollback()` method that puts back the database, the prior lore pack and any moved sidecars and reports the safety copy on failure. `restore_database()` and `recover_database()` are thin wrappers that check their mode, run the transaction and clear the state caches; `recover_database()` also exits recovery mode. Error messages, safety copies, legacy `.sqlite3` behavior, rollback order and recovery sidecar handling stay the same. Recovery checks the restored world count after `init_db()`; if that check fails, the rollback closes the reopened database and keeps recovery mode active before it puts the damaged files back. Added three tests in `rose/tests/test_save_protection.py`: recovery count mismatch rollback, and rollback failure in both normal and recovery mode (the safety copy is named and the prior lore pack is still put back). `docs/SAVE-PROTECTION.md` and `rose/docs/SAVE-PROTECTION.md` (identical) describe the shared transaction, and both changelogs are updated. The existing `ServerTests.test_state_polls_leave_the_database_unchanged` check is unchanged, and the six required workflow check names are unchanged.

Local Windows: `python -m unittest discover -s tests -p 'test_save_protection.py'` passed 54 tests in 69.283s; `python -m unittest discover -s tests -p 'test_foundation.py'` passed 29 tests in 18.908s; `python -m unittest discover -s tests -p 'test_lore_pack.py'` passed 21 tests in 14.271s; `python -m unittest discover -s tests` passed 644 tests in 231.837s with the same two pre-existing ResourceWarnings, two logged low-space warnings and two expected logged rollback-failure tracebacks from the new tests. `bun tests/ui-lore-edit-browser.cjs` passed 363 checks with exit code 0. `PYTHON=python bun tests/ui-smoke.cjs --core` passed all isolated interface flows on the final code; earlier runs passed the launcher save-protection flow but some stopped at unrelated interface timing assertions (the companion count showed 1/2 or the world map panel stayed hidden). The direct `bun` command needs `PYTHON=python` on this computer because the `python3` Store alias exits; CI Node 22 remains authoritative for the smoke flow.

Limits: validation ran on one local Windows computer and headless Chrome. The local smoke flow is intermittent on unrelated game UI assertions, and the save-protection flow passed in every run. No interface file changed, and I did not view the UI by eye.

# Lore pack in save protection — validation (18 December 2026)

Put the host lore pack into save protection. `rose/lore_pack.py` now exposes `snapshot`, `validate_snapshot`, `raw_snapshot` and `write_snapshot`, with `encode_record` and `parse_record` shared by the normal reader and writer. `rose/save_guard.py` now builds and checks `.rose-save` ZIP archives that hold `worlds.sqlite3`, `lore-pack/pack.json`, each referenced JPEG and a SHA-256 `manifest.json` (`Rose-save-copy` v1), limits archive entries and total unpacked bytes, accepts legacy `.sqlite3` copies, and stages, swaps, restores and commits the lore pack for restores. Normal dated copies, downloads and startup copies include the lore pack; a missing pack gives an empty record and orphan images are not copied. A damaged live lore pack refuses a normal copy or download with a clear error; safety copies use raw lore bytes when the pack is damaged. `rose/server.py` replaces the live lore pack on `.rose-save` restore and recovery, rolls back the database, lore pack and sidecars, returns `lore_entries` in backup and restore replies, serves `/save-copy` as `application/vnd.rose.save`, accepts both new and legacy upload types, refuses legacy restores while the live lore pack is damaged (including during recovery), and starts recovery mode when a startup check finds a damaged lore pack beside a good database. The launcher label is now **SAVE COPY**, the panel and file picker mention the lore pack, the BACK UP NOW message includes the lore entry count, and the download and restore messages name the lore pack. `docs/SAVE-PROTECTION.md` and `rose/docs/SAVE-PROTECTION.md` stay identical; `docs/LORE-PACK.md`, `rose/README.md`, both changelogs and this record are updated. The existing `ServerTests.test_state_polls_leave_the_database_unchanged` check is unchanged, and the six required workflow check names are unchanged.

Local Windows: `python -m unittest discover -s tests -p 'test_lore_pack.py'` passed 21 tests in 6.931s; `python -m unittest discover -s tests -p 'test_save_protection.py'` passed 51 tests in 42.068s; `python -m unittest discover -s tests` passed 641 tests in 217.357s with the same two pre-existing ResourceWarnings and two logged low-space warnings. `bun tests/ui-lore-edit-browser.cjs` passed 363 checks with exit code 0; it checks `.rose-save` startup copies, the download contains the lore pack, recovery restores the lore pack from both a dated backup and an uploaded save copy, and the `.rose-save` safety copies keep the damaged database bytes. `PYTHON=python bun tests/ui-smoke.cjs --core` passed all isolated interface flows, including the launcher save protection flow with the updated `.rose-save` download, dated backup and restore messages. The direct `bun` command needs `PYTHON=python` on this computer because the `python3` Store alias exits; CI Node 22 remains authoritative for the smoke flow.

Limits: validation ran on one local Windows computer and headless Chrome. The browser flow uses `.rose-save` copies; legacy `.sqlite3` restore and upload acceptance, and legacy refusal while the live lore pack is damaged, are covered by the Python tests, not by the browser flow. A damaged lore pack at startup is covered by Python tests, not by the browser flow. The archive check validates hashes, the manifest, the database fields and the lore record and JPEG headers; it does not decode image content beyond the JPEG header or replay a world. I did not view the UI by eye.

# Larger HTTP listen queue — validation (18 December 2026)

Added `RoseHTTPServer` in `rose/server.py`, a `ThreadingHTTPServer` subclass with `request_queue_size=64` (Python's default is 5), and `main()` now uses it. The larger listen queue lets a browser reload open its parallel script and image requests without refused connections. No route, reply, save, cache or interface behavior changed. Added `ServerTests.test_host_uses_a_larger_listen_queue` in `rose/tests/test_foundation.py` to check the subclass and queue size. The existing main clean-stop test now patches `RoseHTTPServer`, so it checks the class `main()` uses. Other local host launchers in `rose/tests/ui-smoke.cjs`, `rose/tests/ui-reference-archive.cjs` and `rose/tools/verify_lore_transport.py` now use `RoseHTTPServer` too. The database-unchanged test is unchanged.

Local Windows: `python -m unittest discover -s tests -p 'test_foundation.py'` passed 29 tests in 19.774s; `python -m unittest discover -s tests -p 'test_save_protection.py'` passed 39 tests in 30.580s; `python -m unittest discover -s tests` passed 627 tests in 237.667s with the same two pre-existing ResourceWarnings and two logged low-space warnings. `bun tests/ui-lore-edit-browser.cjs` passed 361 checks with exit code 0 in three consecutive runs, each with the same PASS line. The previous 17 December record stays as written; its browser failure and diagnostic queue change were not part of that tree.

Limits: validation ran on one local Windows computer with headless Chrome. Three consecutive passes do not prove that every computer or load will avoid refused connections. The queue holds up to 64 pending connections; it is not unlimited. No interface file changed, and I did not view the UI by eye.

# Direct cached state replies — validation (17 December 2026)

Removed the remaining JSON work on warm HTTP state polls. `rose/server.py` now stores each cached seat reply as UTF-8 JSON bytes in `entry['states']` (`cached_state`); a warm hit returns those bytes directly. `state_poll(d, encoded=False)` returns those bytes when the HTTP path asks for them and a decoded dictionary for direct state calls; `request(d)` keeps its existing dictionary return for direct callers, while `Handler.do_POST` calls `state_poll(d, True)` for state requests so bytes reach `Handler.reply` without decoding the cached reply as JSON or encoding it again. Direct `request()` calls still decode a fresh dictionary for each caller from the immutable cached bytes. The existing cache limits and invalidation are unchanged: a save drops that room's entry, and restores, recovery changes and database opens clear the whole cache. First polls and new-seat polls still build a snapshot on a copied view and encode it once. The existing `ServerTests.test_state_polls_leave_the_database_unchanged` check is unchanged. Added `ServerTests.test_warm_http_state_poll_sends_cached_bytes_without_json_work` in `rose/tests/test_foundation.py`: it warms one HTTP state poll, checks the cache holds the exact reply bytes, patches the server's `json.loads` and `json.dumps` to count calls, and asserts a second HTTP state poll returns the same bytes with one request decode and zero reply encodes; it also checks direct `request()` still returns the decoded dictionary and `state_poll(..., True)` returns the bytes.

The benchmark ran on the same local computer as the previous record (Windows 10 Home 10.0.19045, Intel Core i5-4570 with four logical processors, 7.9 GiB memory, Python 3.14.8 32-bit), from `rose/`, with default arguments: four sizes (`29,272,1024,2048` sites), six seats, one warm-up poll, eight sequential polls and six clients × twelve shared-start polls. One run used the tree before this change and one used the focused final tree after it; no unrelated server-setting change was present in either run. Each run seeded fresh temporary databases; response medians stayed at 256,364–268,481 bytes before and 256,372–268,493 bytes after, with small differences from fresh random seat records. All 288 six-client polls per run returned stable snapshots, and database file SHA-256, file bytes, modification time and stored row SHA-256 were unchanged at every size in both runs. Warm-up polls, which still read and decode the saved world and build the first snapshot, were 134.1, 345.6, 1,180.8 and 2,055.4 ms before and 106.1, 337.5, 1,128.1 and 2,116.9 ms after at the four sizes.

| Saved JSON B | Sites | 1 client median, before → after | 6 clients median, before → after | 6 clients p95, before → after | 6 clients max, before → after | 6 clients polls/s, before → after | Host CPU ms/poll, before → after | Database unchanged |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| 766,113 | 29 | 13.9 → 2.2 ms | 84.2 → 13.7 ms | 488.4 → 401.4 ms | 667.4 → 572.7 ms | 46.06 → 97.36 | 14.8 → 6.5 | yes |
| 7,028,494 | 272 | 14.4 → 2.2 ms | 87.0 → 13.1 ms | 472.4 → 463.6 ms | 799.4 → 701.9 ms | 40.53 → 82.79 | 19.7 → 9.1 | yes |
| 26,579,160 | 1,024 | 15.4 → 4.5 ms | 86.3 → 14.4 ms | 709.1 → 598.9 ms | 919.6 → 883.5 ms | 38.98 → 68.00 | 19.1 → 10.4 | yes |
| 52,847,243 | 2,048 | 15.4 → 1.4 ms | 85.5 → 13.5 ms | 666.8 → 733.9 ms | 1,070.5 → 1,140.4 ms | 35.96 → 55.18 | 22.1 → 12.8 | yes |

The single-client median fell by about 71–91% (1.4–4.5 ms after; the 1,024-site run was higher than the other sizes in this run). The six-client median fell by about 83–85%, throughput rose by 53–111%, and host CPU per poll fell by 42–56%. The six-client p95 and max include the first poll for each of the five new seats, which is a cache miss that still builds and encodes a snapshot on a copied view; those tail values varied with scheduling and were slightly higher only at 2,048 sites (p95 +67.1 ms, max +69.9 ms), while the median and CPU improved at every size. The first warm-up poll still reads the saved world, so it stayed in the same range. Warm HTTP state polls now skip reply JSON decoding and encoding; they still parse the small request JSON and handle HTTP over loopback.

Local Windows: `python -m unittest discover -s tests -p 'test_foundation.py'` passed 28 tests in 17.424s, including the unchanged database-unchanged test and the new raw-byte HTTP test. `python -m unittest discover -s tests` passed 626 tests in 229.111s with the same two pre-existing ResourceWarnings and two logged low-space warnings. The repeatable benchmark command above passed with all 288 six-client polls stable and every database unchanged. `bun tests/ui-lore-edit-browser.cjs` could not complete cleanly on this computer: Chrome intermittently received `ERR_CONNECTION_REFUSED` for static scripts and images during page reloads even when `/health` returned 200, and the same failure reproduced with the previous server. In a separate diagnostic run, setting `ThreadingHTTPServer.request_queue_size=64` made the 361-check browser flow pass; that unrelated change is not part of this tree. No interface file changed, and I did not view the UI by eye.

Limits: the cache is in host memory only (up to 8 rooms and 64 MiB of saved JSON, plus pre-encoded reply bytes keyed by seat, narrator setting, pulse interval and room clock error); it is changed only by this host's saves, restores and database opens, not by an outside process replacing the database file while the host runs. The first state poll after a save or restore, and the first poll for each new seat, still reads the world, builds a snapshot on a copied view and encodes it once; the benchmark's p95 and max include those misses. Direct `request()` calls still decode cached bytes to return a fresh dictionary, so the reply JSON saving applies to the HTTP state path. Warm HTTP polls still parse the small request JSON and handle HTTP over loopback. The benchmark measures one local Windows computer, one loopback host, warm file cache, one world per run, 32-bit Python, one run per size before and after, and fresh random seat records; it excludes browser JSON parse, layout and drawing, LAN/Wi-Fi, TLS, phones, cold disk cache, concurrent actions, clock ticks, backups, restores and memory high-water mark. The benchmark is a manual tool, not a CI step.

# Cached state polling with large saves — validation (16 December 2026)

Reduced read-only state polling cost for large saves with an in-memory host cache. `rose/server.py` now keeps a decoded saved world for up to 8 recently polled rooms and 64 MiB of saved JSON (`state_room`), and encoded replies keyed by seat, narrator setting, pulse interval and room clock error (`cached_state`). Repeated state polls read the cached world and reply without reading SQLite or decoding the saved JSON. A save drops that room's cache entry; restores, recovery changes, database opens and database re-opens clear the whole cache. Snapshot calls run on a copied view (`state_view`) of the local cell and other mutable records so the cached world stays unchanged. The existing `ServerTests.test_state_polls_leave_the_database_unchanged` check is kept unchanged. Added `ServerTests.test_state_cache_matches_fresh_snapshots_and_refreshes_after_changes` and `ServerTests.test_state_cache_is_bounded_to_recent_rooms` in `rose/tests/test_foundation.py`: they compare cached replies with fresh snapshots for six seats at different landmarks, reject a wrong token, assert a warm poll does not read the database, check refresh after an action, a clock pulse, a restore and a database re-open, and check room and byte limits. Added `rose/tools/benchmark_state_polling.py` as a repeatable six-client polling check. Run it from the rose folder with `python tools/benchmark_state_polling.py` (or `python3`); optional flags select `--sites`, `--clients`, `--polls`, `--sequential` and `--json`. It seeds each world and six seats in a temporary SQLite database, starts a real `server.py` host on 127.0.0.1, runs one warm-up poll, eight sequential one-client polls and six clients × twelve shared-start polls, requires every poll to return the same snapshot for its seat, and exits non-zero if any poll fails or changes the database file bytes, modification time or stored row. The benchmark is a manual tool, not a CI step; run it when polling code changes.

The same local computer as the earlier measurement (Windows 10 Home 10.0.19045, Intel Core i5-4570 with four logical processors, 7.9 GiB memory, Python 3.14.8 32-bit) ran `python tools/benchmark_state_polling.py` from `rose/` with the default sizes and settings. Worlds use the atlas layout, six seats added with `world.add_player`, cells generated with `world.visit()` in a centered coordinate order, and a separate temporary SQLite database per size. The host ran with `--no-browser --backup-minutes 0 --pulse-seconds 3600`; no timed copy, clock tick or action ran during measurement. Client timing covers connection setup, request send, host lock wait, cache lookup and reading the full response; it excludes browser JSON parse, layout and drawing. Host CPU came from Windows `GetProcessTimes`. Responses stayed at a median of 256,368–268,483 bytes. All 288 six-client polls returned stable snapshots, and database file SHA-256, file bytes, modification time and stored row SHA-256 were equal before and after all polls at every size.

| Saved JSON | Sites | Database | 1 client median | 6 clients median | 6 clients p95 | 6 clients max | 6 clients throughput | Host CPU per poll (6 clients) | Database unchanged |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| 766,113 B | 29 | 778,240 B | 22.7 ms | 57.0 ms | 323.5 ms | 455.0 ms | 65.44 polls/s | 14.5 ms | yes |
| 7,028,494 B | 272 | 7,045,120 B | 28.5 ms | 56.8 ms | 437.5 ms | 589.8 ms | 59.49 polls/s | 16.3 ms | yes |
| 26,579,160 B | 1,024 | 26,615,808 B | 30.1 ms | 59.9 ms | 490.2 ms | 650.5 ms | 55.38 polls/s | 16.5 ms | yes |
| 52,847,243 B | 2,048 | 52,908,032 B | 21.0 ms | 57.6 ms | 497.8 ms | 763.6 ms | 51.01 polls/s | 18.2 ms | yes |

Against the earlier six-client record below, the 2,048-site six-client median fell from 10,456.3 ms to 57.6 ms and throughput rose from 0.573 to 51.01 polls/s; the 1,024-site median fell from 5,489.3 ms to 59.9 ms (1.09 to 55.38 polls/s), 272 sites from 1,828.6 ms to 56.8 ms (3.26 to 59.49 polls/s), and 29 sites from 661.6 ms to 57.0 ms (8.95 to 65.44 polls/s). The new benchmark's seeded worlds differ slightly in saved bytes from the earlier record because seed strings, cell visit order and random seat identities differ; site counts and scale match. The new six-client throughput is above the 1.5 polls/s offered by six browsers at the normal 4 s interval at every size; this remains an arithmetic comparison, not a paced test. Warm-up poll time was 108.6, 264.9, 834.2 and 1,531.8 ms at the four sizes, and the first poll for each seat after a cache fill needs a snapshot on a copied view, which is visible in p95 and max; later polls use the cached reply.

Local Windows: `python -m unittest discover -s tests -p 'test_foundation.py' -v` passed 27 tests in 24.945s; `test_assurance.py` passed 10 tests, `test_navigation.py` passed 21 tests and `test_story_systems.py` passed 28 tests. `python -m unittest discover -s tests` passed 625 tests in 186.800s with the same two pre-existing ResourceWarnings and two logged low-space warnings. `bun tests/ui-lore-edit-browser.cjs` passed 361 checks with exit code 0 and the same PASS line; no interface file changed, and the browser flow was rerun to check polling, actions and restarts still work. The repeatable benchmark command above passed with all 288 six-client polls stable and every database unchanged.

One audit pass was run; its real defects (the record direction, cache invalidation-scope and reply-key wording, benchmark `--clients` PASS label and n/a text, and rerunning the default benchmark and full suite on the final tree) were fixed. No second audit was run.

Limits: the cache is in host memory only (up to 8 rooms and 64 MiB of saved JSON, plus encoded replies keyed by seat, narrator setting, pulse interval and room clock error); it is changed only by this host's saves, restores and database opens, not by an outside process replacing the database file while the host runs. The first state poll after a save or restore, and the first poll for each new seat, still reads the world and builds a snapshot on a copied view; the benchmark's p95 and max include those misses. The benchmark measures one local Windows computer, one loopback host, warm file cache, one world per run, 32-bit Python and one run per size; it excludes browser JSON parse, layout and drawing, LAN/Wi-Fi, TLS, phones, cold disk cache, concurrent actions, clock ticks, backups, restores and memory high-water mark. The host still reads and encodes the cached reply for every HTTP poll, so the remaining per-poll cost is mostly JSON encoding/decoding and HTTP handling, not SQLite or full-world reads.

# Six-client state polling with large saves — validation (16 December 2026)

Measured state polling through the real host on four seeded worlds after state polls stopped saving the database. This computer reports Windows 10 Home (10.0.19045), an Intel Core i5-4570 with four logical processors, 7.9 GiB of memory and Python 3.14.8 (32-bit). Each world used the atlas layout, six registered seats (the host plus five other seats, all added with `world.add_player`; no join requests were sent), and its own temporary SQLite database; cells were generated with `world.visit()`. The four world sizes were 29 sites (772,928 bytes of saved JSON; 782,336-byte database), 272 sites (7,005,841; 7,024,640), 1,024 sites (26,561,635; 26,599,424) and the 2,048-site limit (52,863,331; 52,924,416). The host ran as a local `server.py` subprocess bound to 127.0.0.1 with `--no-browser --backup-minutes 0 --pulse-seconds 3600`; no timed copy, clock tick or action ran during measurement. Clients sent real HTTP `POST /api` state requests with separate seat tokens and a new loopback connection per request. Each size got one warm-up poll, 8 sequential polls from one client, then 6 client threads that sent 12 polls each back-to-back (72 polls) after a shared start barrier. Client elapsed time covers connection setup, request send, host lock wait, database read, snapshot, JSON encoding and reading the full response; it excludes browser JSON parse, layout and drawing. Host CPU time came from Windows `GetProcessTimes`. Database file SHA-256, file modification time and stored row SHA-256 were equal before and after all polls at every size.

| Saved JSON | Sites | Database | Median response | 1 client median | 6 clients median | 6 clients p95 | 6 clients max | 6 clients throughput | Host CPU per poll (6 clients) | Database unchanged |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| 0.74 MiB | 29 | 0.75 MiB | 267,433 B | 82.4 ms | 661.6 ms | 703.1 ms | 780.6 ms | 8.95 polls/s | 69.2 ms | yes |
| 6.68 MiB | 272 | 6.70 MiB | 257,102 B | 282.2 ms | 1,828.6 ms | 1,874.4 ms | 1,884.4 ms | 3.26 polls/s | 199.9 ms | yes |
| 25.3 MiB | 1,024 | 25.4 MiB | 254,232 B | 882.8 ms | 5,489.3 ms | 5,579.5 ms | 5,612.5 ms | 1.09 polls/s | 595.5 ms | yes |
| 50.4 MiB | 2,048 | 50.5 MiB | 260,514 B | 1,688.4 ms | 10,456.3 ms | 10,646.5 ms | 10,751.7 ms | 0.573 polls/s | 1,139.5 ms | yes |

Direct path and removed write cost (medians from a separate process; direct path had 8 repeats per size and the old save column had 3 repeats on a disposable database copy):

| Saved JSON | Fetch | Snapshot | Response encode | Direct total | Old save: serialize | Old save: database | Old save total |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.74 MiB | 21.3 ms | 47.8 ms | 4.1 ms | 71.6 ms | 14.4 ms | 171.7 ms | 186.4 ms |
| 6.68 MiB | 198.5 ms | 57.6 ms | 4.4 ms | 261.8 ms | 128.5 ms | 669.7 ms | 800.2 ms |
| 25.3 MiB | 751.6 ms | 76.3 ms | 3.9 ms | 863.0 ms | 497.6 ms | 2,520.7 ms | 3,020.4 ms |
| 50.4 MiB | 1,530.8 ms | 103.9 ms | 5.1 ms | 1,664.0 ms | 1,033.5 ms | 5,311.2 ms | 6,350.4 ms |

Observations: At the largest world, `fetch` (SQLite read, JSON decode and load initializers) takes 92% of direct poll time (1,530.8 of 1,664.0 ms), snapshot takes about 6% and response encoding about 0.3%; at the smallest world snapshot takes 67% (47.8 of 71.6 ms) and fetch 30%. State response medians stay between 248.3 and 261.2 KiB at all sizes because the response holds the local view and bounded fields. Six-client throughput is close to one-client throughput at the larger sizes (3.26 vs 3.49; 1.09 vs 1.13; 0.573 vs 0.578 polls/s) but 25% lower at the smallest (8.95 vs 11.91 polls/s; host CPU per poll rises from 50.8 to 69.2 ms). Six-client median latency is about six times the one-client median at large sizes: the shared state lock and whole-world read/parse serialize polls, so extra clients queue. The host used about 0.65 of one logical processor. All 72 polls per size succeeded and left the database file bytes, modification time and stored row unchanged. The browser polls every 4 s (and every 500 ms while traveling); six clients at the 4 s interval ask for 1.5 polls/s. That offered rate is above measured six-client capacity at 25.3 and 50.4 MiB (1.09 and 0.573 polls/s) and below capacity at 0.74 and 6.68 MiB (8.95 and 3.26 polls/s), so all six seats polling at the normal interval can queue at the two largest sizes. This is an arithmetic comparison, not a paced test. The old-save column times serialization of the unchanged saved row plus an `INSERT OR REPLACE` commit on a disposable copy; it is an isolated three-repeat measure of the write step that state polls no longer run on this computer, not a measured six-client old-host run or the old post-snapshot `save(w)` path.

One audit pass was run; it found no code defects and its wording corrections (seeded seats, smallest-size throughput and CPU, breakdown scope, response-size range and old-write wording) were fixed. No second audit was run.

Limits: one local Windows computer, one loopback host, warm file cache after one warm-up poll, one world with six seats per run, 32-bit Python, and the legal maximum of 2,048 sites. Client timing reads the response bytes without parsing JSON on every poll (only the warm-up poll parsed it) and excludes browser JSON parse, layout and drawing, LAN/Wi-Fi latency, TLS, phones, multiple worlds, concurrent actions, clock ticks, backups and restores. Load was closed-loop back-to-back polling, not a paced browser cadence, and each size had one run. Memory high-water mark, disk reads on a cold cache, long-duration stability and other hardware were not measured. State polls still read and decode the complete saved world under the shared state lock on every request, which is the main remaining cost at large saves.

# Read-only state polls — validation (16 December 2026)

Made read-only `state` polls stop saving the world. `server.request()` now returns `get_state(w,p)` for `op == 'state'` without calling `save(w)`; loading the world still applies in-memory defaults for the snapshot, and the room activity timer still records the poll in memory. Actions, joins, clock pulses, restores and other allowed changes save as before. Added `ServerTests.test_state_polls_leave_the_database_unchanged` in `rose/tests/test_foundation.py`: after start and a planted seed it records the snapshot, database file bytes, file modification time and stored row text, makes three state polls through the state lock, and asserts every poll returns the same snapshot and the file bytes, modification time and stored row text stay unchanged. README, engine guide and changelogs were updated. The six required check names are unchanged.

Local Windows: `python -m unittest discover -s tests -p 'test_foundation.py' -v` passed 25 tests in 10.673s; `python -m unittest discover -s tests -p 'test_save_protection.py'` passed 39 tests in 36.126s; `python -m unittest discover -s tests` passed 623 tests in 201.699s with the same two pre-existing ResourceWarnings and two logged low-space warnings. `bun tests/ui-lore-edit-browser.cjs` passed 361 checks with exit code 0 and printed the same PASS line as the timed save copy record; no interface file changed, and the browser flow was rerun to check polling, actions and restarts still work.

One audit pass was run; it found no defects that needed a fix and noted optional coverage depth for an HTTP poll and a legacy save missing snapshot defaults. No second audit was run.

Limits: validation runs on one local Windows computer. The test checks three state polls on one small world and compares the database file bytes, modification time and stored row text; it does not measure polling speed, large saves or many players. Snapshot helpers may still create default fields in memory for the returned snapshot; those defaults are saved only when a later allowed change saves the world. The UI was not viewed by eye in this change.

# Timed save copies — validation (16 December 2026)

Added timed backup copies while the host runs, a clean-stop copy, a Back up now button, a last-copy time, a 20-copy cap and a free-space check before each copy. The host runs a backup worker with `--backup-minutes N` (default 30; `0` turns timed copies off) that makes a checked SQLite copy under the state lock at the set interval. `run_backups(stop, action)` waits for the interval and stops on the shared event; `timed_backup()` logs a warning and keeps the host running if a copy fails. On a clean stop (Ctrl+C, and SIGTERM where delivered), `clean_stop_copy()` writes one dated copy before the database closes; a failure logs a warning and shutdown continues. `POST /save-backup` makes a dated copy on demand for loopback, same-origin JSON requests, returns the name, saved-world count and last-copy time, and is hidden in recovery mode; recovery and LAN requests are refused with the existing rules. `GET /save-status` now returns `last_copy`, `backup_minutes` and `max_backups`; the launcher shows **Last copy: YYYY-MM-DD HH:MM:SS** (or **Last copy: none yet.**), adds **BACK UP NOW →**, hides that button in recovery mode, reads status when it opens, after a backup or restore and on focus (no minute-by-minute full rescan), and keeps a selected dated backup across refreshes while clearing a stale selection message when the copy is removed. Every dated copy and download snapshot calls `require_free_space()` first: it needs the database file size plus `FREE_SPACE_MARGIN` (1 MiB) in the database folder and raises `SpaceError`; a restore also counts the chosen copy's size and checks before it writes its temporary file. Startup stays fatal, timed and clean-stop copies log a warning, and HTTP manual backup, download, normal restore and recovery restore return `507` with the reason; a recovery-mode safety-copy `SpaceError` also returns `507` and leaves the damaged file unchanged. `/save-status` reads the backup list under the state lock. `prune_backups()` removes the oldest dated copies beyond `MAX_BACKUPS` (20) after each successful copy while protecting the new copy and leaving other files alone. Docs (`docs/SAVE-PROTECTION.md`, copied to `rose/docs/SAVE-PROTECTION.md`), README, changelogs and tests were updated; the six required check names are unchanged.

Local Windows: this Windows 11 computer with Python 3.14.8 and Bun 1.4.2 ran the tests from `rose/`. `python -m unittest discover -s tests -p 'test_save_protection.py'` passed 39 tests in 31.383s. `python -m unittest discover -s tests` passed 622 tests in 200.340s; the two logged low-space warnings come from the new clean-stop and timed-copy refusal tests, and two pre-existing ResourceWarnings in other tests remain. `bun tests/ui-lore-edit-browser.cjs` passed 361 checks with exit code 0 and printed `PASS: browser checks — 361 checks: lore edit/delete at 390px and 320px, main creation/travel/field at 1440px and 390px, save/resume after a plain reload, a reload without the tab seat and a host restart at 1440px and 390px, dated startup copies, the save copy download and restore on the launcher, recovery mode after startup damage with dated backup restore at 1440px and downloaded copy restore at 390px, with keyboard focus.` The new browser checks cover the Back up now button, the updated last-copy line, the panel after recovery restore, and the hidden Back up now button in recovery mode. The launcher save protection test in `tests/ui-smoke.cjs` passed inside the core smoke flow under a temporary local fetch retry shim (`PASS: launcher save protection — dated startup backup restore, Back up now with last-copy time, dated copy download, empty and oversized file checks, refused damaged copy with a clear error, and restore with the safety copy named.`); `tests/ui-smoke.cjs` cannot run directly on this computer because Bun 1.4.2 sees HTTP client failures against Python's HTTP/1.0 server.

One audit pass was run; its real defects (restore free-space preflight and recovery `507`, unlocked backup-list read, repeated full status scans from the UI timer, stale selected-backup message, and missing worker/main and recovery low-space tests) were fixed. No second audit was run after the fixes.

Limits: validation runs on one local Windows computer with one database size and a mocked low-space `shutil.disk_usage`; the free-space check and 20-copy cap are not tested on a full physical disk, another drive or very large saves. Timed copies run only while the host process is alive; a forced kill or power loss makes no clean-stop copy. The schedule is tested with a fake stop event and with a real worker thread at a shortened interval, plus the host entry point starting the worker and making startup and clean-stop copies; a full 30-minute wait in a running host was not measured. The UI was not viewed by eye; the browser check measures layout and reads the rendered text in headless Chrome at 1440×900 and 390×844, and the launcher smoke uses the real interface logic with a shim. The lore pack folder and browser drafts are not in a save copy. The 20-copy cap includes before-restore safety copies.

# Startup database recovery — validation (15 December 2026)

Added a startup recovery path for a damaged saved-worlds database. When the start check fails, the host now keeps running in recovery mode, prints the reason and keeps the damaged file unchanged. The launcher shows a **RECOVERY MODE** panel, hides the project cards and save copy download, lists checked dated backups newest first from `backups/`, and still accepts a downloaded save copy. `GET /save-status` reports recovery state and the backup list; `POST /save-restore-backup` restores a dated backup by name; `POST /save-restore` restores an uploaded copy in recovery mode. Both restores replace the damaged file under the state lock, keep `worlds-before-restore-<date>-<time>.sqlite3` with the damaged file bytes, move `-journal`/`-wal`/`-shm` sidecars aside, reopen and re-check the database, and leave recovery mode without a restart; a failed open puts the damaged bytes and sidecars back. An existing zero-byte file or an existing SQLite file without the `worlds` table enters recovery mode; a missing file starts fresh as before. `POST /api` and `GET /save-copy` return `503` with a clear recovery message. All save routes stay loopback-only; backup restore also requires JSON and same origin. Tests, the guide (`docs/SAVE-PROTECTION.md`, copied to `rose/docs/SAVE-PROTECTION.md`), README and changelog entries, and workflow comments were updated without changing the six required check names. One audit pass was run; its real defects (zero-byte/table-less startup files and sidecar preservation on rollback) were fixed.

Local Windows: this Windows 11 computer with Python 3.14.8 and Bun 1.4.2 ran the tests from `rose/`. `python -m unittest discover -s tests -p 'test_save_protection.py'` passed 28 tests after the final server tweak. `python -m unittest discover -s tests` passed 611 tests in 193.452s before that tweak. `bun tests/ui-lore-edit-browser.cjs` passed 359 checks with exit code 0 and printed `PASS: browser checks — 359 checks: lore edit/delete at 390px and 320px, main creation/travel/field at 1440px and 390px, save/resume after a plain reload, a reload without the tab seat and a host restart at 1440px and 390px, dated startup copies, the save copy download and restore on the launcher, recovery mode after startup damage with dated backup restore at 1440px and downloaded copy restore at 390px, with keyboard focus.` The launcher save protection test in `tests/ui-smoke.cjs` passed inside the core smoke flow under a temporary local fetch retry shim (`PASS: launcher save protection — dated startup backup restore, dated copy download, empty and oversized file checks, refused damaged copy with a clear error, and restore with the safety copy named.`); the full local smoke flow printed its final PASS lines but the local Bun process did not exit before the 240-second command limit. `tests/ui-smoke.cjs` cannot run directly on this computer because Bun 1.4.2 sees HTTP client failures against Python's HTTP/1.0 server; the direct Node 22 result is the CI page job below. No second audit was run after the fixes.

CI: pull request [23](https://github.com/Tech953/ROSE/pull/23) run [49647837505](https://github.com/Tech953/ROSE/actions/runs/49647837505) passed all six jobs on head `a4ac5cf` in 201 seconds. The **Edit, image removal and delete at 390px and 320px** job ([152912084316](https://github.com/Tech953/ROSE/actions/runs/49647837505/job/152912084316)) passed with the 359-check PASS line above. The **Windows Python suite and launcher (Python)** job ([152912083638](https://github.com/Tech953/ROSE/actions/runs/49647837505/job/152912083638)) passed with `Ran 611 tests in 74.009s`, `OK`, the `Start-Windows.bat` smoke PASS line (`PASS: Start-Windows.bat started Rose 0.19.0 at http://127.0.0.1:8778, created its default database and served the launcher page.`), and the same 359-check line. The **Whole engine page tests** job ([152912084267](https://github.com/Tech953/ROSE/actions/runs/49647837505/job/152912084267)) passed with `PASS: launcher save protection — dated startup backup restore, dated copy download, empty and oversized file checks, refused damaged copy with a clear error, and restore with the safety copy named.` The **Whole engine Python tests** job ([152912084346](https://github.com/Tech953/ROSE/actions/runs/49647837505/job/152912084346)) passed with `Ran 611 tests in 57.836s` and `OK`.

Limits: validation runs on one local Windows computer and GitHub runners (`windows-latest` and Ubuntu). Local `tests/ui-smoke.cjs` ran only with the temporary client retry shim and did not exit cleanly; the direct Node 22 smoke run is the CI result. The damage check validates SQLite structure and the fields every load needs (JSON, game, engine schema, room code, players and field values); it does not replay a world or validate every nested field, so deeper internal damage can still pass the check and fail later. Recovery mode and the dated backup list are available only on the host computer's loopback interface. The launcher lists only dated files in `backups/` that pass the damage check; a safety copy made from damaged bytes is kept but not listed. The browser flow checks recovery and restore in headless Chrome at 1440×900 and 390×844 on one runner and one local computer; it is not tested in other browsers, on a phone/touch device, or with a file larger than the test copy. Copies are made only at host start and before a restore; there is no timer. The lore pack folder and browser drafts are not in a save copy.

# Save protection — validation (15 December 2026)

Added `rose/save_guard.py`, the startup damage check and dated SQLite copy, and the launcher save protection panel with `GET /save-copy` and `POST /save-restore`. Each host start checks the database with `PRAGMA integrity_check` and every `worlds` row (valid JSON, Rose engine schema, matching room code, players and field records). A damaged database stops the host with a clear message, leaves the file unchanged, and names the `backups/` folder. A good database is copied with SQLite's backup API to `backups/worlds-YYYY-MM-DD-HHMMSS.sqlite3` beside the database (`-2`, `-3` on a collision) and the host prints `Save copy: <path>`. The launcher downloads a checked dated copy as `Rose-save-copy-YYYY-MM-DD-HHMMSS.sqlite3` or restores a chosen file after a second click; restore checks the file, keeps `worlds-before-restore-<date>-<time>.sqlite3` without requiring the live database to pass the damage check (raw file fallback if SQLite cannot copy it), replaces all worlds with SQLite's backup API, re-checks the restored worlds, and rolls back from the safety copy on failure. Both routes accept loopback requests only; restore also refuses a cross-origin `Origin`, requires `Content-Type: application/vnd.sqlite3`, and caps the body at 128 MiB. Tests, the guide (`docs/SAVE-PROTECTION.md`, copied to `rose/docs/SAVE-PROTECTION.md`), README and changelog entries, and workflow comments were updated without changing the six required check names.

Local Windows: this Windows 11 computer with Python 3.14.8 and Bun 1.4.2 ran the new tests from `rose/`. `python -m unittest discover -s tests -p 'test_save_protection.py' -v` passed 14 tests. `python -m unittest discover -s tests` passed 597 tests in 193.837s. `bun tests/ui-lore-edit-browser.cjs` passed 321 checks with exit code 0 and printed `PASS: browser checks — 321 checks: lore edit/delete at 390px and 320px, main creation/travel/field at 1440px and 390px, save/resume after a plain reload, a reload without the tab seat and a host restart at 1440px and 390px, dated startup copies, the save copy download and restore on the launcher, with keyboard focus.` The new launcher save protection test in `tests/ui-smoke.cjs` passed inside the smoke flow under a temporary Bun client retry shim. `tests/ui-smoke.cjs` could not run directly on this computer because Bun 1.4.2 saw intermittent HTTP client failures against Python's HTTP/1.0 server and the bundled Node 24.22.3 crashed in undici; the direct smoke-flow result is the CI Node 22 job below.

CI: pull request [23](https://github.com/Tech953/ROSE/pull/23) run [49621209726](https://github.com/Tech953/ROSE/actions/runs/49621209726) passed all six jobs on head `ef4c113` in 208 seconds. The **Edit, image removal and delete at 390px and 320px** job ([152816695539](https://github.com/Tech953/ROSE/actions/runs/49621209726/job/152816695539)) passed in 38 seconds with `PASS: browser checks — 321 checks: lore edit/delete at 390px and 320px, main creation/travel/field at 1440px and 390px, save/resume after a plain reload, a reload without the tab seat and a host restart at 1440px and 390px, dated startup copies, the save copy download and restore on the launcher, with keyboard focus.` The **Windows Python suite and launcher (Python)** job ([152816696411](https://github.com/Tech953/ROSE/actions/runs/49621209726/job/152816696411)) passed in 120 seconds; its log shows `Ran 597 tests in 60.398s`, the `Start-Windows.bat` smoke PASS line (`PASS: Start-Windows.bat started Rose 0.19.0 at http://127.0.0.1:8778, created its default database and served the launcher page.`), and the same 321-check line. The **Whole engine page tests** job ([152816696065](https://github.com/Tech953/ROSE/actions/runs/49621209726/job/152816696065)) passed with `PASS: launcher save protection — dated copy download, empty and oversized file checks, refused damaged copy with a clear error, and restore with the safety copy named.` The **Whole engine Python tests** job ([152816696284](https://github.com/Tech953/ROSE/actions/runs/49621209726/job/152816696284)) passed with `Ran 597 tests in 43.846s`.

Limits: validation runs on one local Windows computer and GitHub runners (`windows-latest` and Ubuntu). Local `tests/ui-smoke.cjs` ran only with the temporary client retry shim; the direct Node 22 smoke run is the CI result. The damage check validates SQLite structure and the fields every load needs (JSON, game, engine schema, room code, players and field values); it does not replay a world or validate every nested field, so deeper internal damage can still pass the check and fail later. The startup failure path stops the host, so recovery from a damaged startup database is a manual copy from `backups/` (or restoring a good file there as `worlds.sqlite3`) before the host starts; the launcher restore is available only after a host starts. The browser flow checks restore through the launcher file picker at 1440×900 and 390×844 in headless Chrome on one runner and one local computer; it is not tested in other browsers, on a phone/touch device, or with a file larger than the test copy. Copies are made only at host start and before a restore; there is no timer. The lore pack folder and browser drafts are not in a save copy.


# Chromium layout checks after save and resume — validation (15 December 2026)

Extended the save/resume flow in `rose/tests/ui-lore-edit-browser.cjs` to check the layout after each reload and resume at 1440×900 and 390×844. `runSaveResume(width)` now calls the existing `mainMeasure` and `checkNoOverflow` helpers after eight points in the flow: the game panel after the plain reload resumes automatically; the world map after that resume; the launcher after the reload without the tab seat; the game panel after RESUME starts the recorded world; the world map after that resume; the launcher after the host restarts on the same database; the game panel after RESUME starts the restarted world; and the world map after that resume. Each point checks no horizontal scroll and no edge overflow, and each visible local field canvas or world canvas stays in view. The 390px run checks these points at 390×844, and the same flow also checks them at 1440×900. The flow now reports 305 checks, up from 261.

Local Windows: this Windows 11 computer with Python 3.14.8 and Bun 1.4.2 ran `bun tests/ui-lore-edit-browser.cjs` from `rose/` twice. Both runs passed 305 checks with exit code 0 and printed `PASS: browser checks — 305 checks: lore edit/delete at 390px and 320px, main creation/travel/field at 1440px and 390px, save/resume after a plain reload, a reload without the tab seat and a host restart at 1440px and 390px, with keyboard focus.`

CI: pull request [22](https://github.com/Tech953/ROSE/pull/22) run [49582498363](https://github.com/Tech953/ROSE/actions/runs/49582498363) passed all six jobs on head `69039ae` in 168 seconds. The **Edit, image removal and delete at 390px and 320px** job ([152677460552](https://github.com/Tech953/ROSE/actions/runs/49582498363/job/152677460552)) passed in 36 seconds with `PASS: browser checks — 305 checks: lore edit/delete at 390px and 320px, main creation/travel/field at 1440px and 390px, save/resume after a plain reload, a reload without the tab seat and a host restart at 1440px and 390px, with keyboard focus.` The **Windows Python suite and launcher (Python)** job ([152677460430](https://github.com/Tech953/ROSE/actions/runs/49582498363/job/152677460430)) passed in 99 seconds; its log shows `Ran 583 tests in 43.229s`, the `Start-Windows.bat` smoke PASS line, and the same 305-check line. The docs head `5ac9e45` run [49583409123](https://github.com/Tech953/ROSE/actions/runs/49583409123) also passed all six jobs in 207 seconds.

Limits: the layout checks run at 1440×900 and 390×844, with headless Chrome on one `windows-latest` or Ubuntu runner and one local Windows computer. The 390px run is a resized desktop viewport, not a phone or touch device. They check visible page scroll, element edges and each shown canvas; they do not audit internal scroll containers or other browsers. The save/resume flow checks one recorded seat at each width, not a second explorer, a cleared browser profile, or a save opened by a different Rose version. The lore flow stays at 390 and 320 pixels and the main flow at 1440 and 390.

# Chromium save/resume at 390px — validation (15 December 2026)

Extended the save/resume flow in `rose/tests/ui-lore-edit-browser.cjs` to run at 390×844 as well as 1440×900. `runSaveResume(390)` runs after the mobile main flow, and `runSaveResume` sets the viewport for its width. The flow repeats the same checks at both widths: the world map shows `STOPPED` at `WORLD [-9.80,3.20]` before the reload; a plain reload with the tab seat kept resumes automatically without RESUME and keeps the same seat and room, explorer name, supplies, character sheet, saved world and traveled point; the tab seat is then dropped, the page reloads, the launcher offers RESUME, RESUME shows a focus ring and starts the recorded world with the same facts; finally the page closes, the host restarts on the same database, the launcher offers the recorded seat, RESUME starts it and the checks run again. The summary line now names 1440px and 390px.

Local Windows: this Windows 11 computer with Python 3.14.8 and Bun 1.4.2 ran `bun tests/ui-lore-edit-browser.cjs` from `rose/` twice. Both runs passed 261 checks with exit code 0 and printed `PASS: browser checks — 261 checks: lore edit/delete at 390px and 320px, main creation/travel/field at 1440px and 390px, save/resume after a plain reload, a reload without the tab seat and a host restart at 1440px and 390px, with keyboard focus.`

CI: pull request [20](https://github.com/Tech953/ROSE/pull/20) run [49486233857](https://github.com/Tech953/ROSE/actions/runs/49486233857) passed all six jobs on head `12232ac` in 187 seconds. The **Windows Python suite and launcher (Python)** job ([152341526801](https://github.com/Tech953/ROSE/actions/runs/49486233857/job/152341526801)) passed in 132 seconds; its log shows `Ran 583 tests in 71.457s`, the `Start-Windows.bat` smoke PASS line, and `PASS: browser checks — 261 checks: lore edit/delete at 390px and 320px, main creation/travel/field at 1440px and 390px, save/resume after a plain reload, a reload without the tab seat and a host restart at 1440px and 390px, with keyboard focus.` The **Edit, image removal and delete at 390px and 320px** job ([152341527111](https://github.com/Tech953/ROSE/actions/runs/49486233857/job/152341527111)) passed in 63 seconds with the same 261-check line. The docs head `c48b507` run [49487099272](https://github.com/Tech953/ROSE/actions/runs/49487099272) also passed all six jobs. On `main`, push run [49487800705](https://github.com/Tech953/ROSE/actions/runs/49487800705) attempt 1 failed the **Windows Python suite and launcher (Python)** job ([152346711684](https://github.com/Tech953/ROSE/actions/runs/49487800705/job/152346711684)) on the final console check with a Chrome network error (`net::ERR_NO_BUFFER_SPACE`) while loading `art/rose-3d-garden-aethergale-v6.png`; all 261 browser checks had passed. Attempt 2 reran only the Windows job ([152348353408](https://github.com/Tech953/ROSE/actions/runs/49487800705/job/152348353408)), which passed in 136 seconds with `Ran 583 tests in 71.360s`, the `Start-Windows.bat` smoke PASS line and the same 261-check line; the other five jobs stayed green from attempt 1.

Limits: the save/resume flow runs at 1440×900 and 390×844, with headless Chrome on one `windows-latest` or Ubuntu runner and one local Windows computer. The 390px run is a resized desktop viewport, not a phone or touch device. It checks one recorded seat at each width, not a second explorer, a cleared browser profile, or a save opened by a different Rose version. The lore flow stays at 390 and 320 pixels and the main flow at 1440 and 390.

# Chromium automatic resume on a plain reload — validation (15 December 2026)

Extended the save/resume flow in `rose/tests/ui-lore-edit-browser.cjs` with a plain page reload while the tab seat stays in `sessionStorage`. After creating a world and traveling, the check reloads without touching storage and waits for the game panel to replace the launcher with `HOST CONNECTED`. It checks that the page resumed without clicking RESUME, that the same seat and room return, and that the explorer name, supplies, character sheet and traveled point are unchanged. It reads the host state with the recorded seat and compares the full saved world against the baseline from before the reload, excluding only `revision` and the computed `scene.action_availability` panel. The existing closed-tab flow then removes the tab seat, reloads, resumes through RESUME, restarts the host on the same database and resumes again.

Local Windows: this Windows 11 computer with Python 3.14.8 and Bun 1.4.2 ran `bun tests/ui-lore-edit-browser.cjs` from `rose/` twice. Both runs passed 230 checks with exit code 0; the first printed the earlier summary wording and the second, after the summary text was extended to name the plain reload, printed `PASS: browser checks — 230 checks: lore edit/delete at 390px and 320px, main creation/travel/field at 1440px and 390px, save/resume after a plain reload, a reload without the tab seat and a host restart at 1440px, with keyboard focus.`

CI: pull request [18](https://github.com/Tech953/ROSE/pull/18) run [49461006158](https://github.com/Tech953/ROSE/actions/runs/49461006158) passed all six jobs on head `1aa2153` in 184 seconds. The **Windows Python suite and launcher (Python)** job ([152257759011](https://github.com/Tech953/ROSE/actions/runs/49461006158/job/152257759011)) passed in 91 seconds; its log shows `Ran 583 tests in 41.546s`, the `Start-Windows.bat` smoke PASS line, and `PASS: browser checks — 230 checks: lore edit/delete at 390px and 320px, main creation/travel/field at 1440px and 390px, save/resume after a plain reload, a reload without the tab seat and a host restart at 1440px, with keyboard focus.` The **Edit, image removal and delete at 390px and 320px** job ([152257758710](https://github.com/Tech953/ROSE/actions/runs/49461006158/job/152257758710)) passed in 47 seconds with the same 230-check line.

On the docs head `4a98e15`, pull request run [49461661212](https://github.com/Tech953/ROSE/actions/runs/49461661212) attempt 1 failed the **Windows Python suite and launcher (Python)** job ([152259953915](https://github.com/Tech953/ROSE/actions/runs/49461661212/job/152259953915)) on the 390px mobile flow with a Chrome network error (`net::ERR_NO_BUFFER_SPACE`) while loading `art/rose-3d-garden-aethergale-tone1-v6.png`. Rerunning the failed job (attempt 2) passed all six jobs; attempt 2 reran only the Windows job, and the other five jobs stayed green from attempt 1. The Windows job ([152262475164](https://github.com/Tech953/ROSE/actions/runs/49461661212/job/152262475164)) passed in 127 seconds with `Ran 583 tests in 65.641s`, the `Start-Windows.bat` smoke PASS line and the same 230-check line.

Limits: the plain reload runs at 1440×900 only, with headless Chrome on one `windows-latest` or Ubuntu runner and one local Windows computer. It checks one recorded seat, not a second explorer, a cleared browser profile, or a save opened by a different Rose version. The lore flow stays at 390 and 320 pixels and the main flow at 1440 and 390.

# Chromium saved-world comparison — validation (14 December 2026)

Strengthened the save/resume flow in `rose/tests/ui-lore-edit-browser.cjs`. The check now reads the host state with the recorded seat before the reload and after each resume. It compares every top-level field except `revision`, which advances with actions, and the computed `scene.action_availability` panel. The comparison covers the journal, contract, reputation, map, atlas, companions, materials, location, scene tiles and units, and the rest of the saved world. The reload and the host restart must both match the baseline.

The check also requires the world map to be `STOPPED` at the traveled point, checks the room code after both resumes, requires the RESUME control to show its focus ring and reach `HOST CONNECTED`, and checks that the launcher error line is empty. The first host start no longer uses the restart retry loop; the restart keeps it.

Local Windows: this Windows 11 computer with Python 3.14.8 and Bun 1.4.2 ran `bun tests/ui-lore-edit-browser.cjs` from `rose/` twice in a row. Both runs printed `PASS: browser checks — 224 checks: lore edit/delete at 390px and 320px, main creation/travel/field at 1440px and 390px, save/resume after a reload and a host restart at 1440px, with keyboard focus.` with exit code 0.

CI: pull request [17](https://github.com/Tech953/ROSE/pull/17) run [49344718310](https://github.com/Tech953/ROSE/actions/runs/49344718310) passed all six jobs on head `25f29be` in 205 seconds. The **Windows Python suite and launcher (Python)** job ([151849295052](https://github.com/Tech953/ROSE/actions/runs/49344718310/job/151849295052)) passed in 109 seconds; its log shows `Ran 583 tests in 55.364s`, the `Start-Windows.bat` smoke PASS line, and `PASS: browser checks — 224 checks: lore edit/delete at 390px and 320px, main creation/travel/field at 1440px and 390px, save/resume after a reload and a host restart at 1440px, with keyboard focus.` The **Edit, image removal and delete at 390px and 320px** job ([151849295007](https://github.com/Tech953/ROSE/actions/runs/49344718310/job/151849295007)) passed in 33 seconds with the same 224-check line.

Limits: the comparison runs at 1440×900 only, with headless Chrome on one `windows-latest` or Ubuntu runner and one local Windows computer. It excludes the revision counter and the computed action-availability panel; it does not compare the database bytes. It checks one recorded seat, not a second explorer, a cleared browser profile, or a save opened by a different Rose version. The lore flow stays at 390 and 320 pixels and the main flow at 1440 and 390.

# Chromium save and resume — validation (14 December 2026)

Extended `rose/tests/ui-lore-edit-browser.cjs` with a save and resume flow at 1440×900. After the main flow creates a world, travels to `WORLD [-9.80,3.20]` and enters the local field, the check opens the world map and records the seat and visible state. It then removes the tab's `sessionStorage` seat, reloads the page, focuses **RESUME SAVED SESSION**, checks its focus ring and activates it. It checks that the launcher names the recorded seat and room, that the same seat and room return, and that the explorer name, supplies, character sheet and traveled point are unchanged.

The check then closes the page, stops the host, checks the database file on disk, starts a new host on the same port and database, reloads and resumes again. It checks the same facts after the restart. The page is closed before the host stops, so the intentional disconnect cannot leave a false page error. The world map status may be `ARRIVED` or `STOPPED`; entering the field ends the route but keeps the point.

Local Windows: this Windows 11 computer with Python 3.14.8 and Bun 1.4.2 ran `bun tests/ui-lore-edit-browser.cjs` from `rose/` twice in a row. Both runs printed `PASS: browser checks — 222 checks: lore edit/delete at 390px and 320px, main creation/travel/field at 1440px and 390px, save/resume after a reload and a host restart at 1440px, with keyboard focus.` with exit code 0.

CI: pull request [16](https://github.com/Tech953/ROSE/pull/16) run [49338870919](https://github.com/Tech953/ROSE/actions/runs/49338870919) passed all six jobs on head `04307ea` in 187 seconds. The **Windows Python suite and launcher (Python)** job ([151828201134](https://github.com/Tech953/ROSE/actions/runs/49338870919/job/151828201134)) passed in 126 seconds; its log shows `Ran 583 tests in 68.969s`, the `Start-Windows.bat` smoke PASS line, and `PASS: browser checks — 222 checks: lore edit/delete at 390px and 320px, main creation/travel/field at 1440px and 390px, save/resume after a reload and a host restart at 1440px, with keyboard focus.` The **Edit, image removal and delete at 390px and 320px** job ([151828201059](https://github.com/Tech953/ROSE/actions/runs/49338870919/job/151828201059)) passed in 41 seconds with the same 222-check line.

Limits: the save/resume flow runs at 1440×900 only, with headless Chrome on one `windows-latest` or Ubuntu runner and one local Windows computer. It checks one recorded seat, not a second explorer, a cleared browser profile, or a save opened by a different Rose version. The lore flow stays at 390 and 320 pixels and the main flow at 1440 and 390.

# Windows Chromium creation, travel and field — validation (14 December 2026)

The required **Windows Python suite and launcher (Python)** job now sets up Bun 1.4.2 and runs `rose/tests/ui-lore-edit-browser.cjs` on `windows-latest` after the Python suite and the `Start-Windows.bat` smoke test. The job keeps its displayed name because that name is the required status check. A failure in the Chromium check fails the required job and blocks a merge.

The check uses the runner's Chrome at `C:/Program Files/Google/Chrome/Application/chrome.exe`. It starts its own temporary host, SQLite database and Chrome profile, then stops both processes and removes the folder. It runs the lore edit, image removal and delete flow at 390 and 320 pixels, and creation, travel and field at 1440 and 390 pixels with keyboard focus. It reports 199 checks.

Local Windows: this Windows 11 computer with Python 3.14.8 and Bun 1.4.2 ran `bun tests/ui-lore-edit-browser.cjs` from `rose/` and printed `PASS: browser checks — 199 checks: lore edit/delete at 390px and 320px, main creation/travel/field at 1440px and 390px, with keyboard focus.` with exit code 0.

CI: pull request [15](https://github.com/Tech953/ROSE/pull/15) run [49227110553](https://github.com/Tech953/ROSE/actions/runs/49227110553) passed all six jobs on head `f788f19` in 166 seconds. **Windows Python suite and launcher (Python)** ([job 151442044280](https://github.com/Tech953/ROSE/actions/runs/49227110553/job/151442044280)) passed; its log shows `Ran 583 tests in 55.349s`, `PASS: Start-Windows.bat started Rose 0.19.0 at http://127.0.0.1:8778, created its default database and served the launcher page.`, and `PASS: browser checks — 199 checks: lore edit/delete at 390px and 320px, main creation/travel/field at 1440px and 390px, with keyboard focus.` The browser step took 17 seconds.

Limits: one `windows-latest` runner image with its installed Chrome version, not a pinned browser. The check does not cover Edge, Firefox, a headed browser, or a real player's Windows computer. The Python suite and launcher smoke test still run before it. The job's displayed name stays for the required-check rule.

# Six required checks on main — validation (14 December 2026)

Added **Windows Python suite and launcher (Python)** to the required status checks on `main`. `PATCH /repos/Tech953/ROSE/branches/main/protection/required_status_checks` returned `200` with `strict: false` and six contexts under the GitHub Actions app (`app_id` 15368):

- Lore pack, supplied record and briefings (Python)
- Lore page script (Bun)
- Edit, image removal and delete at 390px and 320px
- Whole engine Python tests
- Whole engine page tests
- Windows Python suite and launcher (Python)

A readback of `GET .../protection` listed all six contexts, `strict: false`, and `enforce_admins.enabled: true`. The call changed only the required status checks.

The Windows job is already green on `main`: push run [49223753989](https://github.com/Tech953/ROSE/actions/runs/49223753989) passed all six jobs on `7d63ab2`. The documentation pull request for this record must pass the same six checks before it can merge. The workflow comment, `AGENTS.md`, both changelogs, the lore-pack guide and the Windows record now name six checks.

Not covered: a deliberately failing Windows run on a pull request. The rule lists the context, so GitHub blocks a merge while that check is missing, pending or red. The earlier whole-engine probe showed that behavior for a required check; no new probe was run for this context.

# Windows Python suite and Start-Windows.bat — validation (14 December 2026)

`.github/workflows/lore-checks.yml` now has a `windows-python` job named **Windows Python suite and launcher (Python)** on `windows-latest`. It installs Python 3.12 and Pillow, runs `python -m unittest discover -s tests -v` from `rose/`, then runs `rose/tools/start-windows-smoke.ps1`. It is now the sixth required check on `main`; see the record above. The other five checks and their names are unchanged.

The smoke test starts the real `Start-Windows.bat` with a temporary `LOCALAPPDATA` and `BROWSER` set to a command that exits, so it opens no browser window. It waits up to 60 seconds for `/health`, checks `game: Rose` and version 0.19.0, loads `/` and checks `id="launcher"`, checks that the default `Rose\worlds.sqlite3` exists, and checks the startup text. It then stops the process tree with `taskkill /T /F` and removes its temporary folder. `Start-Windows.bat` now forwards its arguments (`%*`), so `-Port 18778` can run the same launcher beside a player host that holds 8778. The CI job passes no arguments and uses 8778.

The recorded Windows run had 2 failures and 12 errors. Causes and fixes:

- **Line endings.** `core.autocrlf=true` checked out LF files as CRLF. The art-direction source hashes cover LF bytes, so `test_exact_source_coverage_and_provenance` failed, and `test_monoliths` failed the same way once Pillow was installed. New `.gitattributes` sets `* -text` so a checkout writes the stored bytes, and `*.bat text eol=crlf` keeps the batch launcher usable by `cmd.exe`. A fresh worktree has LF reference files and a CRLF launcher.
- **Text encoding.** `test_biomes` and `test_art_direction` read UTF-8 reference files with the platform default (`cp1252`). Those reads now pass `encoding='utf-8'`.
- **Locked temporary databases.** Ten tests opened a temporary SQLite database and let the folder cleanup (or the join-link file unlink) run first; Windows held the file (`WinError 32`). `test_join_links`, `test_lifecycle`, `test_particles`, `test_photonics`, `test_research` (two tests), `test_vrex` (two), and `test_workshop_resonance` (two) now close `server.DB` before cleanup: the temporary-folder tests in a `finally`, and `test_join_links` in `tearDownClass` before the file unlink.
- **Missing Pillow.** `test_monoliths` could not import in the recorded local run. The job installs Pillow, as the Linux Python job does; the local fixed run installed Pillow 13.0.0.

Validation:

- Local: a fresh worktree of the branch on this Windows 11 computer with Python 3.14.8 and Pillow 13.0.0 ran **583 tests in 196.340s** with `py -3 -m unittest discover -s tests -v` from `rose/`. The result was `OK`; no failure or error.
- Local launcher: `powershell.exe -NoProfile -ExecutionPolicy Bypass -File rose/tools/start-windows-smoke.ps1 -Port 18778` printed `PASS: Start-Windows.bat started Rose 0.19.0 at http://127.0.0.1:18778, created its default database and served the launcher page.` Two older Rose hosts on this computer held 8778, so the local smoke test used the forwarded port.
- CI: pull request [12](https://github.com/Tech953/ROSE/pull/12) run [49220014654](https://github.com/Tech953/ROSE/actions/runs/49220014654) passed all six jobs on head `fe2fba3` in 208 seconds. **Windows Python suite and launcher (Python)** ([job 151419236942](https://github.com/Tech953/ROSE/actions/runs/49220014654/job/151419236942)) passed in 101 seconds; its log shows `Ran 583 tests in 70.650s` and `PASS: Start-Windows.bat started Rose 0.19.0 at http://127.0.0.1:8778, created its default database and served the launcher page.` The five checks required at that time passed. The docs-only head `8a80691` passed all six jobs in run [49220761601](https://github.com/Tech953/ROSE/actions/runs/49220761601), and the merge commit `5fc58bb` passed all six in push run [49221387408](https://github.com/Tech953/ROSE/actions/runs/49221387408).

Limits: one `windows-latest` runner image; local Python is 3.14.8 32-bit, CI is 3.12. The smoke test checks startup, health, the launcher page, the database path and the startup text; it does not click the interface, does not test a real browser on Windows, and the page flows still run only on Linux. The Windows job is now required; at the time of the recorded run it was additional, so that run did not test the merge gate. Existing checkouts keep their old line endings until they are checked out again; a fresh clone gets the stored bytes.

# Main creation, travel and field in Chromium — validation (13 December 2026)

Extended `rose/tests/ui-lore-edit-browser.cjs` from the lore edit/delete flow to the main interface. The same required job starts a temporary host, database and Chromium profile, clears browser storage, and runs the flow at **1440×900** and **390×844**:

- Tab to **NEW PROJECT** and press Enter. Check that the button shows a focus ring.
- Tab from the seed field to **APPLY TEMPLATE**, check its focus ring and press Enter. Check that the starter menu fills the seed with `rose-balanced-survey`.
- Start at the CRT control and Tab through the creation form. Check that `name`, `build` and `seed` follow in order and that the name field shows a focus ring.
- Type the name, choose `NanoClad Scout`, set a test seed, then Tab from the CRT control through the form to **CREATE PROJECT**, check its focus ring and press Enter. Check the host connects and the world starts.
- Tab from the CRT control to **WORLD MAP** and press Enter. Check the canvas has a real size and painted pixels, and that the two control groups stack at 390 and sit side by side at 1440.
- Set the world coordinates to `-9.8,3.2`, then Tab from the world canvas to **GO** and press Enter. Check the host reports `ARRIVED` at `WORLD [-9.80,3.20]`.
- Tab from **WORLD MAP** to **LOCAL FIELD** and press Enter. Check the field canvas paints, the selection grid fits, keys 1 and 2 change the cursor mode, and Tab leaves each canvas for a visible control.
- Check no horizontal scroll or edge overflow at creation, after creation, on the world map and in the field.
- Check the name, build and seed fields, both canvases, the creation buttons and the scene/destination selectors have accessible names, and no visible button lacks a name.
- Check no console error, exception or error log.

The lore flow remains at 390 and 320 pixels. The main flow adds 100 checks: **199 checks pass** with `"$FREEBUFF_BUN" tests/ui-lore-edit-browser.cjs` from `rose/`, on Windows with Google Chrome and Python 3.14.8. The script fetches `/catalog` before each page load and fails if the catalog does not initialize; it does not reload and continue.

CI: pull request [11](https://github.com/Tech953/ROSE/pull/11) run [49102564779](https://github.com/Tech953/ROSE/actions/runs/49102564779) passed all five checks on head `edb3cae`. The browser job [151043809601](https://github.com/Tech953/ROSE/actions/runs/49102564779/job/151043809601) passed in 37 seconds, and its log ends with the 199-check PASS line. The whole run took 189 seconds.

Limits: one headless Chromium at two viewport sizes. The 390px run is a resized desktop viewport, not a phone or touch device. The check does not test Firefox, Safari, a screen reader, browser zoom or contrast. It checks focus rings and accessible names, not a full accessibility audit. It does not run at 320px or test every control.

The required check keeps the name **Edit, image removal and delete at 390px and 320px** so the branch-protection context does not change. Its workflow step is now **Run the browser layout and keyboard checks**.

# Two stale checks repaired after enforcement — validation (13 December 2026)

Pull request [7](https://github.com/Tech953/ROSE/pull/7) was the first change to use the enforced path. Its **Whole engine Python tests** job failed two tests; the same job failed in push run [49055202748](https://github.com/Tech953/ROSE/actions/runs/49055202748) for `7f6ba21`, the push that had bypassed the rule. The other four checks passed on the pull request. The bypass had hidden both failures.

- `rose/tests/test_projects.py` expected `document['character']['schema'] == 2`. `characters.default()` and `characters.validate()` have returned schema 3 since the perk layer. The assertion now expects 3.
- `rose/tests/test_fidelity_baseline.py` reported `world: changed [424d169081a3 -> 14b6ce79c39c]`. The fixture pins the starting actor records, and the two player-seat character records now carry `schema: 3` and `perks: []`. The fixture was regenerated with `python tools/fidelity_baseline.py --write` as [FIDELITY-BASELINE](FIDELITY-BASELINE.md) instructs.

The regenerated fixture changed only the `world` section hash (`424d169081a3…` to `14b6ce79c39c…`) and the overall hash (`10138666ae31…` to `c9e5bd399a35…`). The section count (118), the actor count (9) and the grid count (925) stayed the same. To prove the move is exactly the perk layer, the current world was rebuilt, the `perks` key was removed from each player character record and its `schema` set back to 2; that record hashed to the old `424d169081a3…`, so no other field moved.

Validation: `python -m unittest tests.test_projects tests.test_fidelity_baseline -v` passed 16 tests, including the updated schema assertion and the baseline comparison. `python tools/fidelity_baseline.py` matches 118 sections at `sha256 c9e5bd399a35…`. On pull request head `47b644c` and on merge commit `a539910`, all five CI checks passed, including **Whole engine Python tests** with both repaired modules.

# Admin enforcement on main — validation (13 December 2026)

The push of `7f6ba21` to `main` landed with `Bypassed rule violations for refs/heads/main: 5 of 5 required status checks are expected`. Cause: the branch protection rule required the five checks but kept `enforce_admins: false`, and the connected git credential has `admin: true` on the repository. GitHub accepts a direct push from an exempt administrator first and starts the push workflow after that, so a required check cannot gate that push. The workflow was not at fault: it already runs all five jobs on every push to `main` and every pull request, and the repository has no ruleset.

Fix: `POST /repos/Tech953/ROSE/branches/main/protection/enforce_admins` returned `200` with `{"enabled": true}`. A readback of `GET .../protection` showed `enforce_admins.enabled: true`, the same five check contexts under the GitHub Actions app (`app_id` 15368), `strict: false`, and force pushes, deletions and branch lock still off. No check was renamed, removed or weakened.

Evidence: an empty commit `1f6e74f` was pushed directly to `main`, and GitHub rejected it:

```
remote: error: GH006: Protected branch update failed for refs/heads/main.
remote: - 5 of 5 required status checks are expected.
 ! [remote rejected] HEAD -> main (protected branch hook declined)
```

`origin/main` and local `main` stayed at `7f6ba21` after the attempt. An administrator therefore cannot push a commit to `main` without the checks.

Consequence: a new commit cannot be pushed directly to `main` because it carries no checks, and a push run cannot start before the push is accepted. Changes therefore arrive through a pull request whose head passes all five checks; the pull request run supplies them. If a job name changes, update the required checks first; a pull request that renames a required job cannot merge until the rule lists the new name and it is green. Repository administrators can still change or delete the rule through the repository settings or the API; the rule governs pushes and merges, not the settings.

With the rule enforced, pull request 7 returned `mergeable: true` and `mergeable_state: blocked` while **Whole engine Python tests** failed; its own unrelated changes were docs and a comment, so the administrator credential could not merge it. The connected credential has admin permission on the repository, so GitHub permissions did not stop the change. Not covered: a second account, a fork pull request, and an attempted merge with a red check after enforcement; the earlier probe record below shows the blocked merge state before enforcement.

# Perk layer — validation (13 December 2026)

Added two Academy-style perks to Rose without changing the four attributes or the 25 skills. **Keen Senses** (survival, common) adds one point to every check that uses Percept and needs Percept 3 or the percept skill at 2. **Iron Will** (combat, common) lowers the condition penalty by one, to a minimum of zero, and needs Body 3 or fieldcraft 2. The D20 line and every check record show the perk as its own part. Character creation offers one optional starting perk that must meet its listed requirement; the creator disables an unmet option and rejects an unmet template. A further perk is recorded with `perk <id>` after 6 recorded experience; the first is free if creation skipped it and must also meet its requirement. Character templates move to schema 3, and schema 1 and 2 records load with an empty perk list; a malformed perk value is cleared.

Validation: `python -m unittest discover -s tests -p "test_story_systems.py" -v` passed 28 tests, including nine new perk tests. `python -m unittest discover -s tests -p "test_engine.py" -v` passed 119 tests. The core page flow `node tests/ui-smoke.cjs --core` passed under Bun 1.4.2 with Python 3.14.8 on Windows after the rule change; it includes the creator's disabled Iron Will option, the Keen Senses choice, the stored perk, the sheet line, the one-perk template guard, the unmet-perk rejection, the project-template and join flows. A local-only launcher retried loopback fetches to the just-started host; the committed harness is unchanged. The CI page job runs under Node 22 and was not run here. The page flow does not test a full browser layout.

# Particles page flow — host-update resubmission (12 December 2026)

The page job failed twice with "The world changed. Review the new state and submit your action again; nothing was spent." The failing control was `void-2` (`void_step` target `2`), not `register` as the earlier record said. The job log shows the assertion at `rose/tests/ui-particles.cjs:24` and `false !== true` at 14:48:46 UTC, 37 seconds after the flow started.

Cause: the host owns `w['revision']`. An autonomous pulse (30 seconds) and each second of atlas travel advance it. The page sends the revision from its last state. When a pulse lands between that state and the next click, the host refuses the action. The guard is correct and spends nothing. The page tells the player to review the state and submit again. The harness did not resubmit, so the flow failed.

Fix: `rose/tests/ui-particles.cjs` wraps the page's `fetch`. When a request that carries a revision gets that exact refusal, the harness reads the current state and submits the same request once with the new revision. The server guard is unchanged and still refuses stale requests. A `RESUBMIT` line names the operation and both revisions. The flow also sends one deliberate stale `look` and asserts that the resubmission applies it. The VREX diagnostic comparison repeats only when the host clock advanced during the read-only window; a diagnostic that advances the tick itself still fails every attempt.

Validation: the flow passed under Bun 1.4.2 with Python 3.14.8 on Windows. One run logged a real resubmission (`act` from revision 52 to 53) in addition to the deliberate `look` (0 to 1); the final run logged the deliberate one and passed. The final PASS line covers the full particle/construction/optics/VREX flow. A local-only launcher retried one failed loopback fetch to the just-started host; the committed harness is unchanged. The CI job runs the same file under Node 22; that run is not part of this record.

# One run per branch update — validation (12 December 2026)

Limited the push trigger in `.github/workflows/lore-checks.yml` to `main`:

```yaml
on:
  push:
    branches: [main]
  pull_request:
  workflow_dispatch:
```

A push to a pull request branch now starts no push run. The pull request run supplies all five checks for that branch, and a push to `main` still starts a push run. Branch protection is unchanged.

The push of `12f0a90` to `main` started push run [48984916360](https://github.com/Tech953/ROSE/actions/runs/48984916360) with all five jobs green.

Temporary pull request [5](https://github.com/Tech953/ROSE/pull/5) came from `probe/check-trigger` (head `430151d`, base `12f0a90`). Its branch carried one empty commit, so the tree matched `main`. Thirty seconds after the branch push, the runs API listed `0` workflow runs for the head; no push run started. Opening the pull request started exactly one run, [48985367774](https://github.com/Tech953/ROSE/actions/runs/48985367774), with event `pull_request`, and all five jobs started.

Temporary [pull request 6](https://github.com/Tech953/ROSE/pull/6) came from `probe/check-trigger-2` (base `3138eba`, first commit `f84cd42`), also with an empty commit. While the pull request was open, a second empty commit `97db729` was pushed to the same branch. The runs API listed one run for `97db729`, event `pull_request` ([48986898625](https://github.com/Tech953/ROSE/actions/runs/48986898625)). The branch listed two runs, both `pull_request`, one per commit, and no push run. The second run passed all five jobs, and the pull request returned `mergeable: true` and `mergeable_state: clean`. This is the exact case: a push to a branch with an open pull request starts one pull request run and no push run.

Attempt 1 failed only **Whole engine page tests**: `rose/tests/ui-particles.cjs` refused the `void_step` action at the `void-2` control with "The world changed. Review the new state and submit your action again; nothing was spent." (The job log shows line 24; an earlier version of this record said `register`.) The same tree had passed the `main` push run minutes before. The cause is the host clock: an autonomous pulse advances the room revision, and the page sends the revision from its last state. The guard is correct and spends nothing. The harness did not resubmit, so the flow failed. See the particles resubmission record above.

A rerun of the failed jobs (attempt 2) passed all five. The API then returned `mergeable: true` and `mergeable_state: clean`. The particles flow now resubmits one refused action after a host update; see the record above.

Pull requests 5 and 6 were closed without a merge (`merged: false`, 14:32:58 and 14:45:37 UTC). Their remote branches were deleted (`204`, then `404`), their local branches were deleted, and the stale remote-tracking refs were pruned. `main` was `12f0a90` for pull request 5 and `3138eba` for pull request 6; this record then moved it. No pull request is open.

An intended effect: a branch push without a pull request starts no checks. The required decision is on the pull request or on `main`. Not covered: a pull request from a fork, and the cause of the particles flake.

# A red whole-engine check blocks a merge — probe (12 December 2026)

Two temporary pull requests from `probe/engine-required-check` and `probe/engine-required-check-2` targeted `main` at `7fcde2f`. Each added only `rose/tests/test_engine_required_probe.py`, a test that fails on purpose.

Probe 1 ([pull request 3](https://github.com/Tech953/ROSE/pull/3), head `a021b1c`): the test failed on every run. The branch push run [48918498038](https://github.com/Tech953/ROSE/actions/runs/48918498038) and the pull request run [48918503017](https://github.com/Tech953/ROSE/actions/runs/48918503017) each failed in **Whole engine Python tests**; the other four checks passed. The job log shows `test_probe_fails_on_purpose ... FAIL` and `AssertionError: Probe: the whole-engine check must fail to test the merge rule.` The pull request API returned `mergeable: true` (no conflict) and `mergeable_state: blocked`.

Probe 2 ([pull request 4](https://github.com/Tech953/ROSE/pull/4), head `b91c936`): the test skips on a push and fails on a pull request. The push run [48918999007](https://github.com/Tech953/ROSE/actions/runs/48918999007) passed all five checks, so the pull request's red check was the only failing one among the ten check runs on the head: five green from the push and five from the pull request. The pull request run [48919004410](https://github.com/Tech953/ROSE/actions/runs/48919004410) failed only in **Whole engine Python tests**; the other four passed. The API again returned `mergeable: true` and `mergeable_state: blocked`. A green run with the same check name did not clear the red pull request check. Both runs completed because the push and pull request groups are now separate; neither cancelled the other.

I did not call the merge endpoint. The connected credential is a repository admin, the admin bypass is on, and neither probe was meant to land. Both pull requests were closed without a merge (`merged: false`, 02:24:08 UTC for pull request 3 and 02:28:38 UTC for pull request 4), and both remote branches were deleted (`204`, then `404`); the local branches were deleted too. `main` stayed at `7fcde2f` during the probes; this record then moved it to `371087e`, and no pull request is open.

Not covered: a non-admin account. `mergeable_state: blocked` disables the merge for a normal user, but an admin can still bypass the rule while `enforce_admins` is off. A merge attempt with the admin credential was not made.

# All five checks required on main — validation (12 December 2026)

Set the required status checks on `main` to the five job names in `.github/workflows/lore-checks.yml`:

- **Lore pack, supplied record and briefings (Python)**
- **Lore page script (Bun)**
- **Edit, image removal and delete at 390px and 320px**
- **Whole engine Python tests**
- **Whole engine page tests**

`PUT /repos/Tech953/ROSE/branches/main/protection` returned `200`. A readback of `GET .../protection/required_status_checks` listed all five contexts under the GitHub Actions app (`app_id` 15368), with `strict: false`. The other settings stay as they were: no required review, no push restrictions, no linear-history rule, force pushes and deletions off, and `enforce_admins: false`. The connected git credential has admin permission, so GitHub permissions did not stop the change.

The push and pull request runs now use separate concurrency groups (`github.event_name` is part of the group), so a pull request run cannot cancel the push run and leave a required check cancelled.

A pull request now cannot merge while one of the five checks is failing or missing, unless a repository admin bypasses the rule. The admin bypass stays on, so an admin merge or a direct admin push can land without the checks. A direct push by a non-admin also needs the checks to pass. The push that recorded this change still showed the admin bypass line.

A temporary pull request with a failing whole-engine check was run later on the same day; the probe record above shows the red check and the blocked state. The failing-check block for the lore checks was exercised on 11 December 2026 (see below). A later rename of a job still needs a matching update to the protection rule.

# Whole engine checks on every push — validation (12 December 2026)

Extends `.github/workflows/lore-checks.yml` so a push and a pull request run the whole engine, not only the lore checks. The workflow display name is now **Rose checks**. The file name and the three lore job names stay because those names were the required checks on `main` at that time.

New jobs:

- **Whole engine Python tests** sets up Python 3.12, installs Pillow (the monolith checks import it), and runs `python -m unittest discover -s tests -v` from `rose/`.
- **Whole engine page tests** sets up Python 3.12 and Node 22, installs `@napi-rs/canvas` into `$RUNNER_TEMP/canvas` and sets `CODEX_PRIMARY_RUNTIME_NODE_MODULES` so the art-direction flow has its native renderer, then runs `node tests/ui-smoke.cjs` (seven isolated flows: core, rovers, direction, materials, weather, animations and particles) and `node tests/ui-survey-trace.cjs`, `node tests/ui-survey-import.cjs` and `node tests/ui-reference-archive.cjs` from `rose/`.

At that time the two new jobs were not required checks; only the three lore jobs were required, and the branch protection rule was unchanged. That changed later on 12 December 2026; see the record above.

The first run [48908947714](https://github.com/Tech953/ROSE/actions/runs/48908947714) for commit `2105c90` failed in the page job only. `ui-reference-archive.cjs` asserted `health.version === '0.18.0'` while the engine reports `0.19.0`. Commit `6414300` changed the expectation to `0.19.0` and recorded the fix in the changelog. The check now reads `VERSION` from `rose/engine.py` and compares it to `/health`, so a later version bump does not red the job for a stale literal.

Run [48909440300](https://github.com/Tech953/ROSE/actions/runs/48909440300) passed for commit `6414300` on 12 December 2026. All five jobs succeeded:

| Job | Time |
| --- | --- |
| Whole engine page tests | 166 s |
| Lore pack, supplied record and briefings (Python) | 19 s |
| Lore page script (Bun) | 10 s |
| Whole engine Python tests | 60 s |
| Edit, image removal and delete at 390px and 320px | 43 s |

The whole run took 168 seconds (00:57:01–00:59:49 UTC). The Python log shows `Ran 574 tests in 42.219s` and `OK`. The page log shows `PASS: complete interface regression — all seven isolated flows completed.` and a pass line for each of the three remaining page checks.

After the review changes, run [48910703226](https://github.com/Tech953/ROSE/actions/runs/48910703226) passed for commit `44596ff`, which pins `@napi-rs/canvas` 1.2.1 and reads the engine version from `rose/engine.py`.

Local checks on this Windows machine were not used as the CI result. The full Python suite ran 570 tests with 2 failures, 12 errors and 22 skipped in 179.318 seconds: the failures come from CRLF file hashes and a UTF-8 file read as cp1252, and the errors from Windows temporary-SQLite locks (`WinError 32`) and the missing Pillow module. The lore subset passed in earlier records. Local page flows passed for rovers, materials, weather, animations and art direction with the native canvas; core and particles hit a Windows `connection refused` through the host, and the reference archive stopped at its 10-second host-startup timeout; the same host command printed a port when run alone. The first CI run is therefore the evidence for the whole engine.

Not covered: the visual fidelity audit (`tests/ui-fidelity-audit.cjs`), which needs a committed `ROSE_AUDIT_BASELINE` folder that this repository does not have; the full Python suite and page flows on Windows; other runner images; full browser layout (the page flows use a modeled DOM and the native canvas); other browsers; and a merge blocked by the new jobs, which were not required then. `@napi-rs/canvas` is pinned to 1.2.1; Pillow is not pinned.

# A failing required lore check blocks the merge — validation (11 December 2026)

Opened temporary pull request [2](https://github.com/Tech953/ROSE/pull/2) from `probe/lore-required-check` (head `9b2fd43`) against `main` at `92d2415`. The branch added `rose/tests/test_lore_ci_probe.py`, which fails only when `GITHUB_EVENT_NAME` is `pull_request`. A merge would therefore not have failed the push run.

The branch push run [48855891215](https://github.com/Tech953/ROSE/actions/runs/48855891215) and the pull request run [48855901129](https://github.com/Tech953/ROSE/actions/runs/48855901129) share the workflow concurrency group, so the pull request run cancelled the push run. In the pull request run, **Lore pack, supplied record and briefings (Python)** failed, **Lore page script (Bun)** passed, and **Edit, image removal and delete at 390px and 320px** passed. The Python job log shows `test_probe_fails_only_on_a_pull_request ... FAIL`, `Ran 22 tests in 1.826s` and `FAILED (failures=1)`. The head carried six check runs: three cancelled from the push run and three completed from the pull request run, with the three required names.

The pull request API returned `mergeable: true` (no conflict) and `mergeable_state: blocked` while the required Python check failed. GitHub uses `blocked` to disable the merge button. I did not call the merge endpoint: the connected credential is a repository admin, the admin bypass is on, and the probe was not meant to land on `main`.

The pull request was closed without a merge (`merged: false`, 19:19:38 UTC) and the remote branch was deleted. The probe left `main` at `92d2415`; the validation records that follow moved `main` past it. The working tree was clean.

Not covered: an attempted merge through the API or the page, the admin bypass path, and a push run after a merge. The block is read from GitHub's merge state, not from a rejected merge request.

# Required lore checks on main — validation (11 December 2026)

`main` had no branch protection rule. Added a required status check rule with the three check names from `.github/workflows/lore-checks.yml`:

- **Lore pack, supplied record and briefings (Python)**
- **Lore page script (Bun)**
- **Edit, image removal and delete at 390px and 320px**

The GitHub API `PUT /repos/Tech953/ROSE/branches/main/protection` returned `200` and listed all three contexts under the GitHub Actions check app (`app_id` 15368). The workflow is configured for `pull_request`; only push runs were observed. The rule keeps `strict` off, requires no review, and has no push allowlist; force pushes and deletions are off. The connected git credential has admin permission on the repository, so GitHub permissions did not stop the change.

A pull request now cannot merge while one of the three required checks is failing or missing, unless an admin bypasses the rule. A direct push to `main` also needs the checks to pass. The connected credential is a repository admin, so the push that added this record showed `Bypassed rule violations for refs/heads/main: 3 of 3 required status checks are expected` and landed without the checks. Not covered: the rule was confirmed from the API response, not by opening a pull request with a failing run. The admin bypass stays on while `enforce_admins` is off. A later change to a job name also needs an update to the required check, or merges stay blocked.

# Supplied lore record and briefings on every push — validation (11 December 2026)

Changes the `lore-host` job in `.github/workflows/lore-checks.yml` to one Python step on Python 3.12 from `rose/`:

- `python -m unittest discover -s tests -p 'test_lore*.py' -v`, so a failing pack test cannot skip the supplied-record check

The committed `rose/tests/test_lore.py` checks the supplied record at `rose/reference/lore-record-v012.json`: at least 30 records, a non-empty status and text for the 11 named records (series, scale, substrate, void, immunix, absolutix, endcaps, EUNIX, great-web, economy and research), and the UNIX alias of EUNIX. It does not check the top-level source list or the other records. It asks all six map-wide briefing topics through the engine. Each answer records the asking character in the dialogue log and returns a response from the briefing branch, and no credential is added.

Locally, `py -3 -m unittest discover -s tests -p 'test_lore*.py' -v` passes **21 tests in 6.419, 6.731 and 7.695 seconds** on three consecutive runs: 19 lore-pack and 2 supplied-record tests. One earlier local run aborted in `test_edit_validation_and_missing_ids_leave_the_pack_unchanged` with a Windows `WinError 10053` connection abort on a refused PATCH; the three reruns did not repeat it. The workflow parses with Bun's `Bun.YAML` parser as the three jobs `lore-host`, `lore-page` and `lore-browser`, and actionlint 1.7.12 reports no findings.

GitHub Actions run [48849807142](https://github.com/Tech953/ROSE/actions/runs/48849807142) passed for commit `0a03e79` on 11 December 2026. Every job and step succeeded. **Lore pack, supplied record and briefings** took 12 seconds with its single test step green; **Lore page script** took 13 seconds; **Edit, image removal and delete** took 48 seconds. The whole run took 52 seconds (18:40:09–18:41:01 UTC).

Not covered by this change: the top-level source list, the other records in the supplied record, the other Python test modules, the full Python suite, other browsers, other runner images, the failure path of the new step in CI, and the `pull_request` trigger. Only push runs were observed. The workflow is not a required status check.

# All lore checks on every push — validation (11 December 2026)

Renames `.github/workflows/lore-browser-check.yml` to `.github/workflows/lore-checks.yml` and gives the workflow three parallel jobs. Every push, every pull request and a manual start now run every committed lore-pack check, not only the Chromium layout check:

- **Host lore-pack rules (Python)** runs `python -m unittest tests.test_lore_pack -v` on Python 3.12 from `rose/`. This is the 19-test host suite: storage, limits, edit, delete, the same-computer rule and the image routes.
- **Lore page script (Bun)** runs `bun tests/ui-lore-pack.cjs` on Bun 1.4.2 from `rose/`. This checks the page script's load, save, edit, cancel, JPEG removal, two-click delete and host refusals in a simulated page.
- **Edit, image removal and delete at 390px and 320px** is the existing Chromium job, unchanged: it finds the runner's Google Chrome and runs `bun tests/ui-lore-edit-browser.cjs` at 390 and 320 pixels.

The jobs run in parallel, so a failure in one does not hide another check. The workflow has no path filter, keeps the browser job's 15-minute timeout, adds 10-minute timeouts for the other two jobs, and keeps one concurrency group per branch so a newer change cancels an older run. The Python job uses only the standard library; both Bun jobs use the pinned Bun 1.4.2.

Locally, `py -3 -m unittest tests.test_lore_pack -v` passes **19 tests in 6.838 seconds**, including the real LAN refusal, and `"$FREEBUFF_BUN" tests/ui-lore-pack.cjs` passes. The workflow parses with Bun's `Bun.YAML` parser as the three jobs `lore-host`, `lore-page` and `lore-browser`, and actionlint 1.7.12 reports no findings.

GitHub Actions run [48714774989](https://github.com/Tech953/ROSE/actions/runs/48714774989) passed for commit `c56f9f8` on 11 December 2026. Every job and step succeeded: **Host lore-pack rules** took 14 seconds, **Lore page script** took 11 seconds, and **Edit, image removal and delete** took 19 seconds in parallel. The whole run took 22 seconds (04:38:42–04:39:04 UTC), close to the 24 seconds of the earlier one-job run.

Not covered by this change: the other Python test modules, including `test_lore.py`, which checks the supplied lore record and briefings rather than the lore pack; other browsers; other runner images; and the `pull_request` trigger. Only push runs were observed. The workflow is not a required status check.

# Automatic lore edit/delete browser check — validation (11 December 2026)

Adds `.github/workflows/lore-browser-check.yml`. The workflow runs `rose/tests/ui-lore-edit-browser.cjs` on every push and every pull request, and can also be started by hand. It has no path filter, so a change anywhere in the repository runs the check. It checks out the repository, sets up Python 3.12 and Bun 1.4.2, finds the runner's Chromium and sets `ROSE_CHROME`, then runs the check from `rose/`. A failed browser check fails the workflow. Runs of one branch share a concurrency group, so a newer change cancels an older run.

The workflow file parses as YAML with Bun's `Bun.YAML` parser and passes actionlint 1.7.12 with no findings. The check itself still passes locally: **99 checks at 390 and 320 pixels**. GitHub Actions run [48709963820](https://github.com/Tech953/ROSE/actions/runs/48709963820) passed for commit `14ad251` on 11 December 2026. Every step succeeded: checkout, Python 3.12, Bun 1.4.2, Chromium discovery and the browser check. The job took 24 seconds (04:00:20–04:00:44 UTC). The test exits 0 only after every check passes; the local run of the same command printed 99 checks. A disposable detached worktree with `.lore-entry-actions button { display: block; width: 100%; }` appended to `rose/static/style.css` failed 6 of 99 checks at 390 and 320 pixels and exited 1; the three compact-action-row checks failed at each width. This shows the run goes red for the layout regression it was added to catch. The worktree was removed.

Not covered: other browsers, other runner images, replacing a JPEG in place, the full Python suite, the complete `ui-smoke --core` flow, and a second physical machine. The browser check and its manual command are described in [LORE-PACK](LORE-PACK.md).

# Repeatable Chromium lore edit/delete check — validation (11 December 2026)

Adds `rose/tests/ui-lore-edit-browser.cjs`, a committed Chromium check. It starts a temporary Rose host on a free loopback port, a temporary database and a temporary Chromium profile. It clears test entries, seeds one real JPEG entry from `rose/reference/art/continuous-scenery/settlement-reference.jpg`, then runs the flow at 390 and 320 pixels: create a text entry, edit its title and three-line text, seed and edit a JPEG entry, remove its image, and delete the text entry with the two-click confirmation.

`"$FREEBUFF_BUN" tests/ui-lore-edit-browser.cjs` passes **99 checks at 390 and 320 pixels**. At each width, the seeded JPEG is served, decoded, and shown inside its entry before the layout checks. PATCH returns `200` and changes only the named entry; the record keeps the id and the new three-line text. Removing the JPEG sends `remove_image: true`, the record holds `image: null`, and the old image route returns `404`. The first DELETE click changes the button to CONFIRM DELETE and sends no request; the second DELETE returns `200`, and the final record holds only the edited photo note. Every stage has no horizontal scroll and no element crossing the viewport edge. EDIT and DELETE stay compact on one row at both widths, including EDIT and CONFIRM DELETE, and their accessible names are unique. The page had no console error or exception; the existing `/favicon.ico` 404 is filtered.

The test needs a Chromium binary. It uses `ROSE_CHROME` or the usual Windows, macOS and Linux Chrome locations. A missing browser fails; `ROSE_ALLOW_NO_CHROME=1` skips the check. It uses `ROSE_PYTHON` or `py -3` on Windows and `python3` elsewhere. It starts and stops its own host and browser, waits for both to exit, and fails if its temporary folder remains. The host runs with `PYTHONDONTWRITEBYTECODE=1`, so the check leaves no bytecode folder.

Not covered: other browsers, replacing a JPEG in place, the complete Python suite, the complete `ui-smoke --core` flow, and a second physical machine. The earlier temporary browser evidence remains below; this committed check makes the edit/delete layout repeatable.

# Lore-pack host edit and delete — validation (11 December 2026)

Adds host-only `PATCH /lore-pack/<id>` and `DELETE /lore-pack/<id>`. EDIT fills the form from one entry and disables the JPEG picker. The edit can keep the JPEG or set `remove_image: true` when text remains. DELETE needs a second click on CONFIRM DELETE. Both routes use the existing loopback and same-origin checks, so a remote client stays read-only.

`py -3 -m unittest tests.test_lore_pack -v` passes **19 tests in 6.216 seconds**. The tests cover a text edit, an edit that keeps its id and JPEG, image removal, refusal to remove the only text or JPEG, bad title/text/flag/unknown fields, unknown and malformed ids, deletion of one entry and its JPEG, and a failed record write for both edit and delete. The real LAN test sends a POST, a PATCH and a DELETE from the host's non-loopback IPv4 address and requires `403` with unchanged pack bytes. The raw 100,000,000-byte POST still gets the `403` before the body is read. A foreign `Origin` is refused for all three methods. Add, edit and delete create no saved world.

`"$FREEBUFF_BUN" tests/ui-lore-pack.cjs` passes. It covers EDIT fill, PATCH, cancel, image removal, the two-click delete, an oversized file refused before reading, and the host-computer refusal for save, edit and delete.

The packaged-Chromium flow used a temporary host on `127.0.0.1:8799` and a temporary database. A real JPEG, `rose/reference/art/continuous-scenery/settlement-reference.jpg` (78,636 bytes), was seeded through the host route. At 390 and 320 pixels, the page had no horizontal scroll or viewport edge crossing. Both entries showed EDIT and DELETE. EDIT filled the form, disabled the picker, hid REMOVE and explained that a new JPEG needs a new entry. A real click on SAVE CHANGES sent a PATCH with the new title and three-line text; the host returned `200`, the record held the new text, and the page did not duplicate the entry.

At 320 pixels, EDIT on the JPEG entry showed the REMOVE THE SAVED JPEG control and its note. The label fit inside the form. Checking it and saving sent `remove_image: true`; the host returned `200`, the record held `image: null`, and the old image route returned `404`. The first DELETE click changed the button to CONFIRM DELETE. Every EDIT and DELETE button had a unique accessible name, and the confirm button kept its delete action clear. The second click sent DELETE, the host returned `200`, and the final record held only the edited photo note. All 32 checks passed. The only resource log was the existing `/favicon.ico` 404; there was no page error or exception.

One visual defect was found and fixed. The shared `.launcher-card button` rule made each EDIT and DELETE button full width and stacked them. `.lore-entry-actions button` now sets `width:auto`, `min-width:0`, `margin-top:0` and `align-self:auto`, so the two actions stay compact at both widths. The updated 320-pixel screenshots show EDIT and DELETE side by side, and EDIT and CONFIRM DELETE inside the viewport.

Not covered: replacing a JPEG in place (remove it and add a new entry), the complete Python suite, the complete `ui-smoke --core` flow, and a second physical computer. The LAN refusal was exercised from this machine's non-loopback address, not from another machine.

# Lore-pack saved line breaks — validation (10 December 2026)

Saved text with two short lines, a blank line, one sentence and a 300-character run with no spaces through the page form on a temporary host and database. The POST body, host response and saved record held the exact text with `\n` line breaks.

Before the fix, the saved record had the line breaks but the page rendered the text with `white-space:normal`, so the browser collapsed them into one block. `#lore-entries li p` now uses `white-space:pre-wrap`; `overflow-wrap:anywhere` still breaks the long run.

After the fix, 23 checks pass at 390 and 320 pixels. The first two lines start on separate rows, the blank row before the sentence is kept, and the long run starts on a new row at the left edge. The 300-character run wraps inside the 245-pixel and 175-pixel text boxes, and the last line follows it. No horizontal scroll or viewport edge crossing occurred, and the console had no error. The saved text is 343 pixels high at 390 and 429 pixels high at 320.

No image was saved in this check. The earlier picker, image-width and long-title checks remain as recorded below.

# Lore-pack long unbroken title and text — validation (10 December 2026)

Saved a 120-character title with no spaces and a 4,096-character text with no spaces through the page form on a temporary host and database. The POST body held the exact title and text, the host returned `201`, and the saved record held both.

Measured at 390 and 320 pixels wide. Before the fix, the entry title and the entry text wrapped, but the save message repeated the full 120-character title with no wrap rule. Its content was 952 pixels wide in a 285-pixel box at 390 and a 215-pixel box at 320, so the document was 997 pixels wide. `overflow-wrap:anywhere` now applies to `#lore-status` as well as `#lore-entries`.

After the fix, 18 checks pass. At 390 pixels the document is 375 pixels wide; at 320 it is 305. The 120-character title wraps to 177 and 253 pixels high, and the 4,096-character text wraps to 2,851 and 4,009 pixels high. The save message wraps to 133 and 177 pixels high. No element crossed the left or right viewport edge, and the console had no error.

This check saved one text entry and no image. The picker and image-width checks remain as recorded in the earlier record below.

# Lore-pack native picker and narrow-width check — validation (10 December 2026)

Exercised `/lore-pack.html` in the packaged Chromium against a temporary host at `127.0.0.1:8799` and a temporary database. A real mouse event on the JPEG input opened Chromium's native file chooser. The driver intercepted `Page.fileChooserOpened` and returned `rose/reference/art/continuous-scenery/settlement-reference.jpg` (78,636 bytes) through `DOM.setFileInputFiles`. The input fired one `change` event. The file name then appeared in the input.

A typed title and a real click on SAVE ENTRY sent `POST /lore-pack`. The base64 body decoded byte for byte to the chosen file. The host returned `201`. The record held `bytes: 78636` and SHA-256 `09412b29e85c891e349f41756cd546828c5a587abffae20f88e5a285531726e1`. The page showed the saved image from `/lore-pack/images/img-<id>.jpg`; that request returned `200 image/jpeg`, and the image decoded at 638×480.

The page was measured at 1440, 1024, 760, 390 and 320 pixels wide. No element crossed the left or right viewport edge, the document had no horizontal scroll, and the console had no error or exception. The saved image was 638, 638, 615, 245 and 175 pixels wide at those widths. All 24 checks passed. `tests/ui-lore-pack.cjs` still passes under Bun.

Two defects were found and fixed:

- `#lore-entries img` had no width bound. The 638-pixel image pushed the document to 723 pixels at 390 and 320. Entry images now use `max-width:100%` and `height:auto`, and the entry list uses `overflow-wrap:anywhere`.
- `.quick button` set `font-size:11px` and `background:transparent` after `.primary`. This matched the SAVE ENTRY button and made dark text on a dark background at every width. The rule now excludes primary buttons (`.quick button:not(.primary)`). The button shows the gold primary background and 15px text at all five widths. The lore-pack page is the only page that puts a primary button in a `.quick` group; the other groups keep their transparent secondary style.

Chromium ran headless, so its native chooser was intercepted before the operating-system dialog appeared. The file was returned through the same chooser event that a dialog uses. The page's earlier text-save and LAN-refusal evidence is unchanged. Not covered: editing or deleting entries, the complete Python suite, and a second physical computer.

# Rose lore pack and same-computer write rule — validation (10 December 2026)

Adds `rose/lore_pack.py`, the `Rose-lore-pack` v1 record beside the SQLite database, the read routes `/lore-pack.json` and `/lore-pack/images/img-<8 hex>.jpg`, the loopback-only `POST /lore-pack`, and the `/lore-pack.html` page. The pack holds at most 32 entries, a 1–120 character title, 0–64 KiB of UTF-8 text per entry, one JPEG of at most 4 MiB per entry, 32 MiB of images, and a 6 MiB write body. The host records the file name, byte count and SHA-256; it does not decode or describe the image.

A write is refused with `403` before the body is read unless the TCP client address is a loopback address. The existing same-origin check still applies. Reads stay open to every client that can reach the host.

`python3 -m unittest tests.test_lore_pack tests.test_survey` passes **26 tests in 7.037 seconds**: 12 lore-pack and 14 survey. A discovery run of `test_lore*.py` passes **14 tests in 5.424 seconds**. `tests/ui-lore-pack.cjs` passes under the bundled Bun runtime.

The same-computer test is a real route test. It starts the host on all interfaces, gets the machine's non-loopback IPv4 addresses, reads `/lore-pack.json` over one of those addresses (`200`), then sends a valid same-origin text write to the same address with `Content-Type: application/json` and requires `403` with the host-computer error and unchanged `pack.json` bytes. It also sends a raw LAN request with `Content-Length: 100000000` and no body and requires the same `403`, so a later refactor cannot move the guard after the body read. The test skips only when the machine has no non-loopback IPv4 address. This host has one, so the test did not skip. A separate manual host on `0.0.0.0` returned `200` for a LAN read and `403` for the same valid same-origin LAN write; the pack kept its existing entries.

The refusal path answers with `403` before the body, then discards a small declared body before closing. Without that step, Windows occasionally reset the connection and discarded the refusal. After the change, the LAN test passed **40 consecutive runs**.

The packaged Chromium preview loaded `/lore-pack.html` with a saved JPEG entry: the image request returned `200`, the page showed the title, `160 bytes` and the SHA-256 prefix, and the console had no messages. Entering a title and text and pressing SAVE ENTRY sent `POST /lore-pack` (`201`), reloaded `/lore-pack.json` (`200`), cleared the form, showed the saved confirmation, and added the text entry to the list. The JPEG entry was written through the host route before the page load; the page's native file picker was not clicked.

Not covered: a second physical computer, the page's native file picker, editing or deleting entries, image decoding or dimensions, a full layout review at narrow widths, the complete Python suite, and the complete `ui-smoke --core` flow (which still does not finish on this host under Bun).

# Full trace-page exercise in Chromium — validation (9 December 2026)

Exercised the trace page on a temporary host and database in the packaged Chromium at 1440×1000 pixels. The page loaded the supplied 19-feature survey with no console message. A canvas click on a feature vertex selected `central-canopy`; a hit check confirmed the canvas was the top element at that point. ADD POLYGON, three canvas clicks and CLOSE POLYGON added `trace-20` with 3 points. ADD POINT and one canvas click added `trace-21` with 1 point. SET PAPER CORNERS and four canvas clicks set a four-corner page contour. Canvas clicks were dispatched to the element after the same hit check.

VALIDATE AND EXPORT produced a valid Rose-survey v1 document of 14,305 bytes: 21 features, four paper corners, `metric_transform: null`, `application/json`, file name `Rose-survey.json`, and the success message "Validated and exported 21 features. No route, destination or world save was changed." The exact JSON was re-imported through the real file input's change handler: 21 features, 21 options, the title and 1152×1536 drawing size restored, and "Imported 21 validated features. Nothing is saved on the host."

After the import, the layout was checked at 1440, 760 and 390 pixels wide. There was no horizontal overflow. The two-column layout became one column at 760 pixels. The trace buttons fit in one row at 1440 and 760 and wrapped without clipping at 390. The side panel stayed inside the viewport. No runtime or layout problem was found, so no code changed.

The browser's file-save step was suppressed to avoid writing a file; the export blob, MIME type, file name and JSON were captured and re-imported. The native file-picker dialog was not clicked, and `ui-smoke --core` was not run. After the exercise, `python3 -m unittest discover -s tests -p 'test_survey.py'` passes **14 tests in 1.297 seconds**; `tests/ui-survey-trace.cjs` and `tests/ui-survey-import.cjs` pass under the bundled Bun runtime.

# One shared Rose-survey v1 browser validator — validation (9 December 2026)

Moves the Rose-survey v1 checker out of `rose/static/survey.js` and `rose/static/survey-trace.js` into `rose/static/survey-format.js`. Both pages load that module before their own script. The game panel requires the landmark register before it accepts a link; the trace page validates imports and exports against the served register. Bounds, error messages, normalized geometry, unknown-field refusal, the 4 MiB game file limit, the 1 MiB trace import limit and display-only behavior are unchanged. The host serves the module at `/survey-format.js`; `rose/survey.py` remains authoritative.

`python3 -m unittest discover -s tests -p 'test_survey.py'` passes **14 tests in 1.262 seconds**: the existing 13 plus `SurveyFormatModuleTests`, which requires the module before `survey.js` on `/` and before `survey-trace.js` on `/survey-trace.html`, requires both consumers to name the shared module, and forbids either consumer from defining the validator or its bounds again. The test also checks the served module byte for byte. `tests/ui-survey-trace.cjs` and `tests/ui-survey-import.cjs` pass under the bundled Bun runtime (Node is not installed on this host); the trace check also asserts that `RoseSurveyTrace.check` is the shared function.

A packaged-Chromium load on a temporary host and database opened `/` and `/survey-trace.html`. On `/`, `survey-format.js` loaded before `survey.js`, both `RoseSurveyFormat.check` and `RoseSurvey.load` were functions, and the console had no messages. On the trace page, the shared module loaded before `survey-trace.js`, `RoseSurveyTrace.check` was the same function, the supplied 19-feature survey loaded through the shared converter, and the console had no messages. The network log showed the two scripts, the survey, the approach register and the drawing all return 200.

Not covered: the native file picker, canvas pointer tracing, a full layout review and the complete `ui-smoke --core` flow, which still does not finish on this host under Bun.

# Game Rose-survey import — validation (9 December 2026)

Adds a local import to the continental panel: `rose/static/survey.js` now validates and displays an exported `Rose-survey` v1 document with the authoritative 4 MiB file limit and the 1–200 feature cap. The page draws the normalized geometry and printed-page contour only. An imported document adds no route, selects no destination, spends no turn and changes no saved world; its recorded approach links are shown as not applied and are checked against the served landmark register. A rejected or oversized file leaves the current map in place. The shipped schema 1 survey still loads and keeps its two approach links.

`python3 -m unittest discover -s tests -p 'test_survey.py'` passes **13 tests in 1.273 seconds**: the existing conversion, format bounds, CLI and trace-page checks, plus the game page/script element contract, the 4 MiB and 200-feature constants, the 4 MiB file refusal, and the served `/survey.js`. `tests/ui-survey-import.cjs` passes under the bundled Bun runtime (Node is not installed on this host): a 19-feature export loads, 200 features pass and 201 fail, a 4 MiB file passes and one byte more is refused before reading, malformed JSON and forged fields are refused while the current map stays, an approach-bearing import is refused until the landmark register is known, a failed register blocks it, and imported `red_gate` and `enact-hills` links never reach the route callback. Both shipped approaches still call it. A late shipped-survey fetch cannot replace an import.

The complete `node tests/ui-smoke.cjs --core` flow could not finish on this host under Bun: one run did not initialize the character creator, and a retry lost the local host connection. That flow was not used as evidence for this slice. A packaged-Chromium check on a temporary host and database loaded the shipped geometry as a Rose-survey through the real file input's change handler: the panel showed 19 features, the display-only note, a hidden source link and a hidden approach control, and the world map stayed open. The native file-picker dialog itself was not clicked, and a full layout review or pointer trace was not made. The module test draws through a modeled canvas; the existing environment flow's native-canvas paint was not rerun.

# Engine fidelity baseline — validation (9 December 2026)

Adds `rose/fidelity.py`, `rose/tools/fidelity_baseline.py`, `rose/tests/test_fidelity_baseline.py` and `rose/tests/fidelity-baseline.json`. The pinned record is built from the shipped `balanced-survey` project: 925 atlas cells, the spawn and all 28 landmark routes, 29 site records with public works and 127-tile scenes, and the complete starting actor records. The spawn is also the THORNS landmark, so the 29 records cover 28 unique cells. The fixture stores 118 section counts and hashes.

`python3 -m unittest discover -s tests -p 'test_fidelity_baseline.py'` passes **6 tests in 0.797 seconds**. The same project rebuilds an identical record in the same process. The fixture covers all 37 × 25 atlas cells, 28 landmark routes and a 127-tile spawn scene. Two tests mutate a sealed copy of the fixture: a changed grid hash or count names `grid`, and a corrupt overall hash or wrong fixture version is refused. `python3 tools/fidelity_baseline.py` matches 118 sections at overall `sha256 10138666ae31…`, both in the test process and in a separate process.

The drift path was checked on a copy of the fixture: changing the grid count to 1 exits 2 with the fixture-hash line and `grid: changed (pinned 1, current 925)`; replacing the grid hash with zeros exits 2 with the fixture-hash line and `grid: changed [000000000000 -> 8659c0893d84]`. The tool reports each hand-edited fixture as corrupt and still names `grid`. No repository file was changed for those checks, and the temporary copy was removed.

The full Python suite was not rerun for this slice. Not covered: player seats, saves, turns, action resolution and rendered browser output. The record does include generated starting records (actor biographies, landmark descriptions, palettes), so an intended content change moves it.

# Rose-survey trace and export — validation (7 December 2026)

Adds the first bounded drawing-to-map slice: a local continental trace/export page at `/survey-trace.html`, a `Rose-survey` v1 document with a Python validator in `rose/survey.py`, and a CLI in `rose/tools/survey.py`. The page loads the supplied photograph and converts the existing nineteen-feature schema 1 survey into v1 in browser memory. Select, polygon, point, four-corner calibration, feature metadata, delete, import and validated export are present. Exporting creates no route, destination, turn or saved-world change.

`python3 -m unittest discover -s tests -p 'test_survey.py'` passes **10 tests in 1.393 seconds**: all nineteen supplied features preserve their geometry, confidence, descriptions and two approach links through conversion and a JSON round trip; the format bounds reject forged fields, bad geometry, non-normalized points, unknown approaches, a metric transform and escaping or directory drawing URLs; the CLI converts and rejects; the host serves the page, script, approach register and main-page link; the page provides every element the script reads; and unregistered Python source stays unserved. `node tests/ui-survey-trace.cjs` passes the browser-side validator and legacy conversion without a browser.

The complete Python suite on this Windows host ran **541 tests with 22 skipped** and reported two failures and twelve errors in unrelated areas of the existing suite: `test_art_direction` and `test_biomes` read reference text through the platform's cp1252 default, `test_monoliths` needs Pillow, and several SQLite tests hit Windows file locks while removing temporary databases. The ten new tests passed within that run.

The page's pointer tracing, canvas paint, file import and download were checked through the module and the page/script element contract, not a full browser session or a click-through of the canvas. Layout and pointer behaviour remain unverified.

# Withdrawal direction — validation (6 December 2026)

Disengagement previously always crossed through `candidates[0]`, the first passable compass direction in the engine's order, which could move a player sideways or straight toward the construct. `tactical.retreat()` now scores each passable exit by the hex distance between the construct and the boundary hex the player would step through (the player's local hex shifted one step in that compass direction), crosses through the farthest, keeps the engine's direction order for equal scores, and falls back to `candidates[0]` when no exit is farther than standing still. The outer-hex requirement, crossing check, AP cost and sector movement are unchanged.

`TacticalTests.test_edge_withdrawal_chooses_the_farthest_passable_exit` enters atlas sector `-8,3` on outer hex `5,0`, meets a construct at `2,0` west of the player, withdraws, and asserts the crossing lands east in `-7,3` rather than the first listed sector. `test_retreat_falls_back_to_the_first_candidate_when_no_exit_is_farther` places the construct two hexes east with only the east and south exits: the south exit only ties the standing distance and the east exit is closer, so the first listed candidate is returned instead of the tied south exit. Restoring `candidates[0]` in the flee branch fails the first test (`-10,2` instead of `-9,3`); removing the fallback fails the second (`south` instead of `east`); `tactical.py` was restored byte-identically after both checks.

`python3 -m unittest discover -s tests` passes **531 tests in 69.975 seconds**. Both cases exercise the rule through the engine; no interface file changed, so the browser flows were not rerun.

# Settling legacy multi-encounter saves — validation (5 December 2026)

A world saved before the one-encounter guard could reload with two live encounters and keep the skipped-cycle bug alive. Loading now settles that state deterministically: `tactical.settle()` sorts active encounters by cell coordinate, keeps the one in the lowest `(x, y)` sector, and sets every other one aside. A set-aside encounter closes as `suspended` with no current turn, its participants' `local_guard` and `local_overwatch` are released, its unresolved construct returns to `watchful`, and one scene change records the settlement. `server.fetch()` runs it after the companion and fauna defaults, so every load of a saved world settles before any action, join or pulse sees the state.

The earliest sector is kept because it is the stable, reproducible choice across identical saves, and because all of the encounters are equally stale: nothing in the save records which one started first. A legacy save that holds a single live encounter is untouched.

`python3 -m unittest discover -s tests` passes **529 tests in 44.670 seconds**. `PersistenceTests.test_reload_settles_two_live_encounters_into_the_earliest_sector` starts a world, opens the host's encounter in the spawn cell, hand-builds the second legacy encounter in a neighbouring sector for a guest with guard and overwatch set and its construct already engaged, saves and fetches the world, and checks that the earliest encounter is still active while the later one is inactive and `suspended`, its construct is `watchful`, the guest's stances are cleared, exactly one encounter is live, and engaging in the set-aside sector is refused. It then closes the kept encounter through `tactical.close()` — the shared close path every ending action uses — and asserts the tick advances exactly one cycle, no encounter remains live, and the guest can engage in the set-aside sector without the clock moving again, so the skipped-cycle bug is pinned from the reload through the next fight's opening. Removing `tactical.settle(w)` from `server.fetch()` fails that test at the set-aside encounter (`True is not false`), and `server.py` was restored byte-identically afterwards.

No interface file changed, so the browser flows were not rerun; the settled record was checked through the engine and `server.fetch()`, not in a rendered field.

# One live encounter per world — validation (5 December 2026)

`tactical.begin()` now refuses to open an encounter while any other cell already holds a live one, and `availability()` reports *Another encounter is already in progress* on the Engage control instead of offering it. `navigation.cross()` leaves an interrupting construct waiting without starting combat when another encounter holds the clock, so a crossing player is not left moved and then rejected. With one encounter per world, the close of the only live fight runs its ecological cycle again instead of `world.tick()` returning early because a second fight elsewhere holds the clock.

`python3 -m unittest discover -s tests` passes **528 tests in 38.001 seconds**. `TacticalTests` pins the concurrent case — a second player in a neighbouring sector is refused, the live encounter stays active, the second construct stays watchful with no encounter opened, the tick does not move, and the control carries the refusal reason — and the sequential case: closing the first encounter advances the tick, the second player then engages successfully, and that close advances the tick again. `TravelTests` pins a crossing into a hostile sector while another encounter is live: the player arrives, the journey stops for the encounter, and the construct stays watchful with no second encounter. Removing the `begin()` guard fails the concurrent case (`ValueError not raised`); removing the crossing guard makes the travel case raise that refusal instead of stopping cleanly. Both files were restored byte-identically afterwards.

No interface file changed, so the browser flows were not rerun; the Engage control's disabled reason was checked through `availability()`, not in a rendered field.

# Stance release on close and engage — validation (5 December 2026)

`tactical.close()` now resets `local_guard` and `local_overwatch` for every participant, including a watcher already withdrawn from the fight, and `tactical.begin()` clears both for every player standing in the sector plus the allies who join. Previously `overwatch_shot()` cleared the flag only for players still standing in the encounter sector, so fleeing or an ally's killing blow left the reservation set: the control then reported “You are already watching this approach”, and the next encounter fired the reserved shot without spending a new scrap charge.

`python3 -m unittest discover -s tests` passes **525 tests in 39.937 seconds**. Three `TacticalTests` cases cover both ending paths and the begin-side reset: a player who reserves overwatch, moves to an outer hex and flees ends with the flag cleared; a recruited companion that disables the construct on its turn closes the encounter and clears the watcher's reservation; and engaging with a stale flag and guard clears both and makes Overwatch available again. Removing either reset block fails all three (the withdrawal case reports `True is not false`), and the fixed file was then restored byte-identically.

The behaviour was exercised through the host resolver, not a live browser session; no interface file changed, so the browser flows were not rerun and the field control's text was not re-read.

# Roving lifecycle and scouting — validation (4 December 2026)

Rovers now have a lifecycle rather than a single placement. `combat.move_rovers()` runs inside `world.tick()`, so an idle host pulse advances them without a player action: an unresolved rover waits six cycles, then moves to a deterministic surveyed neighbour, never onto a landmark, any sector that already holds a threat (unresolved, resolved or truce), any player's sector, or the starting field station; it is also skipped while it shares a player's sector. A rover away from the player expires after 24 quiet cycles. `combat.scout()` reveals unresolved adjacent rovers to a player with fieldcraft 2 or an active remote view; `snapshot()` exposes the sightings in `scouted`, the local map cells and opportunities. Landmarks are excluded from the draw itself, so a crossing into one cannot draw a rover and a rest at a landmark shelter cannot either; the starting field station is excluded from both the draw and movement by its own rule, so it stays quiet on either map layout, while an ordinary sector shelter can still draw one. A negotiated truce survives a draw just as it survives movement, while a disabled wreck can still be replaced. Disabling a rover pays one scrap from its frame and never the two-scrap cache.

`python3 -m unittest discover -s tests` passes **522 tests in 36.286 seconds**. `RovingTravel` covers the wait/move cycle, current-sector protection, expiry, JSON save/reload with identical movement and journal history, a reloaded rover that stays engaged while its encounter is live and then resumes its cycle and expires once that encounter closes, an engaged rover past its lifetime with no live encounter that holds its sector and then expires once the flag clears, two-client scouting agreement, real rest draws and unresolved, truce and resolved rest outcomes without a `combat.roam` mock, all crossing outcomes, rest and crossing draws that leave a negotiated truce standing, landmark exclusion, a landmark shelter that refuses the rest draw while an ordinary shelter still draws one, a starting field station that refuses the draw on either map layout and refuses a rover's move onto it, telegraph gating, frame-versus-cache rewards, RNG stream isolation, chance bounds, a legacy-map case where a rover's only neighbour holds a resolved or truce construct and must not move or replace it, a two-neighbour route where the blocked direction is skipped but the free direction is taken, a pulse-only cycle that moves a rover with no player action, and a second-player case where the only free neighbour is occupied and the rover must stay put. `TacticalTests` also pins that an attack before Engage is refused, leaving the construct watchful and no encounter open, so combat keeps a single entry point. The complete `node tests/ui-smoke.cjs` seven-flow regression exits 0, including a crossed-rover snapshot that surfaces the threat selection and engage controls; the interface flows now wait for the actual `rule-generation-hostility` field, removing a startup race under load. The interface checks use modeled semantic DOM and native canvas; a full browser layout and audible playback remain untested.

# Roving travel — validation (4 December 2026)

`world.crossing_result()` now calls `combat.roam()` after a sector crossing, using the same deterministic roll as a resting camp: `engine.rng(seed, 'roam', sector, tick)` with a chance of half the world's `generation.hostility`, capped at 50%. The draw still refuses while an unresolved construct is already present. The crossing message names the arriving rover.

`python3 -m unittest discover -s tests` passes **495 tests in 39.255 seconds**. `RovingTravel` checks that two identical worlds with the same seed, sector and tick draw the same construct, that a crossing calls the roving helper with the arriving sector and the expected chance, and that a real `world.act(..., {'action': 'move'})` crossing without a `combat.roam` mock places an unresolved rover in the destination cell and its snapshot scene. The end-to-end case pre-visits the sector to suppress its ordinary threat roll, then selects a seeded tick whose rover roll succeeds. A companion case seeds a successful roll at a destination that already holds an unresolved construct, and asserts the crossing keeps that exact construct, text and scene unchanged rather than drawing or replacing one. The resolved counterpart seeds the same successful roll over a resolved construct and asserts the crossing replaces it with a new unresolved rover while the old disabled construct is left as it stood. A final case seeds a failing roll over a resolved construct and asserts the crossing draws nothing and leaves that construct unchanged in the cell and scene. The complete `node tests/ui-smoke.cjs` six-flow regression exits 0; the animation, art-direction, material and weather flows now wait for all 23 dynamically built engine fields before reading them, removing a startup race exposed by the larger variable set.

The rover was exercised through the host resolver and the modelled interface flow, not a full browser layout; the deterministic draw is seeded and tested, not statistically benchmarked.

# Engagement facing — validation (4 December 2026)

`tactical.begin()` now turns every human and ally toward the construct and points the construct at the initiating explorer before initiative runs, rather than at the first player in the room. Previously both sides defaulted to heading 0, so a construct standing east of the player read as facing away and the first strike received the rear bonus. The first case checks both saved headings, the preview's zero facing bonus and the absence of `rear facing` in the first committed check's reasons. A second two-player case puts the host east of the construct and the second player west, has the second player start the encounter, and confirms the construct faces west: that player's opening attack is not a rear attack. The old code used `humans[0]` (the host), which would have granted the second player the rear bonus.

`python3 -m unittest discover -s tests` passes **489 tests in 36.867 seconds**.

# Field legibility and tactical reactions — validation (4 December 2026)

The tactical layer now exposes a read-only attack forecast, a sight/cover overlay, saved facing with a bounded flank/rear rule, overwatch, breakable stone cover, cover-seeking wounded constructs, local exploration memory, XP training, resting rovers and a memoised sight read. The field also shows the round, health, AP and threat intent, and the latest committed action's roll as **WHY**.

`python3 -m unittest discover -s tests` passes **487 tests in 35.747 seconds**. New cases cover: preview bonus, chance and damage matching the committed resolver; cover lowering the preview; a named blocker with an unavailable reason; receipt text; flank, rear and disabled facing; the bounds and defaults of `facing_bonus` across every starter project; overwatch spending its charge and resolving on the construct turn; a shot breaking adjacent cover into rubble; a wounded construct stepping into cover; exploration memory revealing the next ring; `train` spending 3 XP and refusing an insufficient or capped purchase; the sight cache reusing one entry and invalidating on terrain change; and a resting camp drawing one roving construct. `node tests/ui-smoke.cjs` (the complete six-flow interface regression) exits 0 with 23 engine fields, the sight overlay toggle, turn-strip health/AP text, threat intent, attack preview text and a **WHY** receipt after Guard.

The overlay, preview, turn strip and receipt were checked through the modelled DOM and the actual canvas renderer, not a full browser layout; narrow-screen wrapping and colour perception remain unverified. The sight cache is tested behaviourally, not benchmarked. Overwatch was exercised through the host resolver and the field controls are read from the same availability records, not clicked in a live browser session.

# Naming the hiding hex — validation (4 December 2026)

`hexgrid.sight_blocker()` now returns the first hex on the sight line that hides the goal, and `visible()` is its `None` check, so the host stamps each blocked tile with a `sight_blocker` record (position, prefab, opaque) alongside `sight`. The readout appends `LINE OF SIGHT BLOCKED BY <TERRAIN> [hex]`, labelling a rock, an opaque structure by its prefab, or walkable high ground as `HIGH GROUND`.

`python3 -m unittest discover -s tests` passes **476 tests in 38.545 seconds**. The new geometry case puts two blocking hexes on one line and checks the first is named, then turns that hex into a rock and checks its prefab and opacity travel with it, and confirms an adjacent goal reports no blocker. The readout case now also checks the named position matches the ridge on the line and that a clear tile carries no blocker. `node tests/ui-smoke.cjs --core` exits 0 and matches the readout's `BLOCKED BY <label> [x,y]` text for a real blocked hex.

Checked through the modeled DOM and the canvas flow, not a full browser layout; the longer blocked line wrapping on a narrow field panel remains untested.

# Sight in the hex readout — validation (4 December 2026)

Each local scene tile now carries a `sight` result computed by the host with the world's own `combat.sight_rise`, and the hex readout appends `LINE OF SIGHT CLEAR` or `LINE OF SIGHT BLOCKED`.

`python3 -m unittest discover -s tests` passes **475 tests in 38.306 seconds**. The new engine case raises a ridge two steps above the line between the player and a construct, checks the snapshot reports the player's hex visible and the far hex blocked, then raises `sight_rise` to 3 and sees the same hex become visible. `node tests/ui-smoke.cjs --core` exits 0 and checks the readout: the player's own hex is clear and the first blocked hex in the field reads as blocked when selected.

The readout was checked through the modeled DOM and the canvas flow, not a full browser layout; how the longer line wraps on a narrow field panel is untested.

# Sight rise as a rule — validation (4 December 2026)

The line-of-sight threshold that was hard-coded as `hexgrid.SIGHT_RISE` now lives in the engine as `combat.sight_rise` (1–3, default 2), and all four call sites (encounter interruption, action availability, shot resolution and parley) pass it from the world's rules. `hexgrid.visible()` keeps the same default so standalone geometry calls behave as before.

`python3 -m unittest discover -s tests` passes **474 tests in 35.206 seconds**. `tests/test_engine.py` adds a bounds case — 0, 4, `"2"` and `True` rejected; 1–3 accepted; the default and every starter project at 2 — and a tactical case where a walkable ridge two steps above the line stops a crystallin shot at the default, then `sight_rise = 3` lets the same shot spend its charge and resolve. `tests/ui-smoke.cjs --core` checks **twenty-two** engine fields, including `sight_rise` at its default, and the launcher line counting them.

The earlier fixed-threshold validation section below is kept as recorded at its date. Full browser layout and the in-world feel of the 1–3 range remain untested.

# Height in line of sight — validation (4 December 2026)

A hex now blocks sight when it stands far above the line between attacker and target, and an opaque hex far below it is seen over. Every other visibility rule is unchanged.

`python3 -m unittest discover -s tests` passes **473 tests in 34.064 seconds**. `tests/test_engine.py` adds two cases: walkable ground at `SIGHT_RISE` above a flat line blocks sight while one step less does not, and a rock two steps below a line between two high hexes is exposed while the same rock level with the line still blocks. Both use a flattened line of real tiles so only the height under test differs.

No client code changed, so the interface flows and the canvas render output were not rerun; the fail messages for a blocked encounter and shot now mention high ground. Whether a phone-height or unusual aspect layout hides the message remains untested.

# Tactical terrain variables — validation (4 December 2026)

Makes hex cover and elevation rules-driven in attack and guard resolution: `combat.cover_bonus` multiplies a hex's cover value and `combat.high_ground` pays per elevation step an attacker stands above its target. The engine now carries twenty-one variables.

`python3 -m unittest discover -s tests` passes **471 tests in 33.626 seconds**. `tests/test_engine.py` adds five cases: the high-ground helper returns its rule-scaled bonus, pays nothing for attacking downhill, is silent and inert at a zero rule, a real crystallin shot records `high ground +2`, and `combat.cover_bonus` doubles a guarded stance's hex cover while the context bonus stays clamped at its documented ceiling. Two more cases check the new bounds (including rejected booleans and strings) and that every starter project carries both defaults.

`node tests/ui-smoke.cjs --core` passes the launcher flow with **twenty-one** variable fields, both showing their defaults, and the engine line counting what the host declares; every existing flow still passes. The hex readout and destination options show cover and elevation. Full browser layout, and whether a phone can read the taller readout, remain untested.

# Join links and QR — validation (4 December 2026)

Adds `/j/<room code>`, a remembered explorer name for link arrivals, a link that resumes the seat this browser already holds, and a locally drawn QR on the launcher.

`python3 -m unittest discover -s tests -p 'test_join_links.py'` passes **5 tests**: the interface is served for well-formed codes in any case and with an optional trailing slash, seven malformed paths return `404`, `/join-qr.js` is served as JavaScript, and `/health` reports at most three non-loopback addresses.

`node tests/ui-smoke.cjs --core` passes the new join-links flow (path parsing, 16 committed reference matrices covering all eight masks at two symbol sizes, a real room joined from its link with a remembered name, the same link reopened in a browser that already holds that seat — same seat id, no explorer added to the room, entry screen closed and note cleared — an expired seat dropped and replaced by a fresh join, launcher sharing and its QR, a name prompt when none is remembered, and a malformed link refused) together with the existing launcher, project-template, environment and full interface flows. The six isolated flows were not repeated for this launcher-side change.

The complete Python suite passes **466 tests in 34.363 seconds** after the resume change. That change is client-side only: no host code, route or format changed, so the five route tests above stand unchanged.

Encoder cross-check: the module reproduced `node-qrcode` byte-mode matrices for every length from 1 to 122 bytes at its chosen mask (versions 1–7), refused a 123-byte address, and a Chromium screenshot of the launcher code decoded back to its exact URL. A physical phone camera scan was not performed. The share strip was inspected at 1440 and 390 px; other browser layouts remain unverified.

# Project creation templates — validation (4 December 2026)

Adds the `Rose-project` v1 creation format, the new-world template menu and the host creation path.

The complete Python suite passes **461 tests** with no failures or errors once Pillow is installed for `test_monoliths`; `tests/test_projects.py` adds ten cases covering every starter document, forged and oversized imports, character validation and `op: "create"` with a project, including the mixed-request refusal.

`node tests/ui-smoke.cjs` completes all six isolated flows in one run: core play/assurance, art direction, materials, weather, physics animation and particle/optical/background physics. The core flow passes the new engine-launcher flow (initial menu, mode-specific fields and claim, the room-code requirement for a saved rejoin and stored-draft access) and the project-template flow (host-published menu, starter apply, export shape, four rejected imports with draft retention, a valid import applying creation choices and the browser draft round trip) together with the existing visual, lighting, monolith, continuous-scenery and environment checks. The particle readout is text-heavy, and `@napi-rs/canvas` draws no text when no font face is registered, so the environment check needs the DejaVu monospace face the earlier audits register; this image ships no system fonts, and with that face provided the 800 × 420 readout renders and every flow passes. Nothing in the engine, its tests or its assets changed to satisfy that check. Full browser layout remains untested, and the modeled semantic DOM does not establish rendered accessibility.

See `PROJECT-CREATION-TEMPLATES.md`.

# Rose 0.18.0 — Validation

Validated on 16 October 2026. The complete Python suite passes **438 tests in 34.970 seconds**. The source-linked art-direction tests cover all 80 image contributions, 44 exact lore records, 58 exact cited facts, evidence/placement boundaries, 110 unit recipes, 43 qualitative products, defensive current-region narration, public blueprint data and fixed HTTP routes.

`node tests/ui-smoke.cjs` completes the full interface audit in six sequential isolated processes: core play/assurance, art direction, materials, weather, physics animation and particle/optical/background-physics flows. Each uses the actual Python HTTP host and modeled semantic DOM; installed native canvas decodes and draws the shipped assets. This isolation bounds native image-bank retention. The reference archive interface also passes separately via `node tests/ui-reference-archive.cjs`.

The initial monolithic run exceeded memory after completing material/weather controls. One initial isolated core attempt encountered the harness one-second asynchronous readiness deadline; its deadline is now ten seconds. Behavioral checks are unchanged. Successful final flow receipts and durations appear in `ui-regression-audit-v018.json`.

The new native control verifies six material finishes, exact alpha/soft shadows/colored practicals, bounded cache, unchanged host state, persistent comparison settings, exclusions for actors/projects/remote/void/unplaced/legacy views and **508 matched tile-sampled picks and routes**. The four regional fixture pairs share one frozen layout; their comparison is not a record of visiting four live locations. An initial blank composition was caught during visual review; immutable panel snapshots, visible-content checks and exact served PNG bytes now guard the export.

All 1,073 baseline files are retained, 664 legacy protected art/kernel hashes and all 80 original image payloads match, and geography remains unchanged. Historical test-generated previews and JSON/text receipts have been restored from the verified baseline. New 0.18 outputs retain their own versioned names. New modeled assets, full browser layout, audible playback and hardware/assistive-technology validation remain outside the completed scope. See `validation-results-v018.json` and `code-audit-v018.json`.

## Reproduce

```bash
python3 -m unittest discover -s tests -v
node tests/ui-smoke.cjs
node tests/ui-reference-archive.cjs
python3 tools/build_art_direction.py
```

Rebuilding the art-direction register does not rewrite the original corpus. Native renderer checks require `@napi-rs/canvas`; full interactive browser testing is separate.

# Previous Rose 0.17.1 — Validation

Validated on 16 October 2026.

## Current visual reference integration

The complete Python suite passes **430 tests in 56.410 seconds**, including nine new source-integrity, generation-scope and actual HTTP cases. Every one of the 80 unique original PNG routes preserves SHA256, MIME type and response headers. Three document routes pass; six unknown, altered or encoded paths return 404. All 93 alias names resolve to their original payloads. Full PNG decode and decoded RGBA SHA256 checks pass for all 80 unique images.

The focused real-HTTP/archive-interface flow passes using the shipped HTML/JavaScript and a parsed semantic DOM. Checks cover all 80 no-script original links, no image preloads, case-insensitive alias search, combined/empty filters, subject counts, one-preview bounds, source dimensions and exact bytes, same-card/different-card stale-event rejection, error recovery, filter cleanup and unchanged saved world/character export. The engine reports 0.17.1.

Read-only context checks retain the registered player identity, current-region scope, defensive copies, unplaced geography and remote/percept exclusion. Unassigned landscapes, framework concepts and battle scenarios never enter profile guidance. Current saved material, light and weather remain authoritative.

All **978 baseline members** remain present. All **664 protected art-source, prepared-asset, art-manifest and numerical physics/VREX/optical/research hashes** are unchanged. `geography.py`, `navigation.py` and `hexgrid.py` retain their bytes. This update changes source context and reference browsing; it does not add new modeled sprites, simulated effects or map destinations.

Full browser layout was not tested: the installed automation package has no Chromium binary. The semantic DOM checks do not establish rendered accessibility or art sign-off. Existing Windows/LAN/audio and human-balance limitations remain as recorded below. The historical source ZIP remains partial; these independent PNG attachments include a complete Designer image.

See `VISUAL-REFERENCE-REVIEW.md`, `validation-results-v0171.json`, `code-audit-v0171.json`, `visual-reference-ui-audit-v0171.json`, `validation-python-v0171.txt` and `validation-reference-ui-v0171.txt`.

## Retained 0.17.0 validation

# Rose 0.17.0 — Validation

Validated on 15 October 2026 local time / 16 October UTC.

## Current 0.17.0 weather response verification

The complete Python suite passes **421 tests in 33.319 seconds**, including 17 focused surface/weather cases. The full live HTTP, interface-logic and native-canvas flow passes, including retained travel, companions, material/destruction, animation, ecology, optics and hidden VREX cases. The final focused native-weather control also passes and follows the actual System reduced-motion preference. Nine positive guide/source/script routes retain exact bytes and headers; three altered routes return 404.

Surface checks cover rain, drying, dust, lashing strain, shared regional wind, unchanged foundations, idempotent clocks, pause/combat holds, cold migration, new-object history, successful and failed care costs, private ownership, physical range, stock, destroyed/rigid object rejection, existing-wear protection, remote/percept isolation, bounded optional interpretation and SQLite persistence. Native output preserves alpha exactly and pins the fabric patch boundaries; motion varies with wind and restraint. Wet/dust color changes, rigid exclusion, phase holds/resume, reduced/System preferences and cache bounds are verified. The real object menu exposes guarded surface care.

All 952 baseline members are retained. All 664 protected art-source, prepared-asset, art-manifest and numerical physics/VREX/optical/research member hashes remain unchanged. Numeric weather quantities are game-scale approximations. The moving patch is an interior prepared-surface treatment, not a mesh cloth simulation or a new sprite bake. Full browser layout, Windows launch, LAN sessions, audio playback and human balance remain unverified. The original source upload remains partial.

Read `WEATHER-RESPONSE-GUIDE.md`, `validation-results-v017.json`, `weather-response-ui-audit-v017.json`, `lore-transport-http-v017.json` and `code-audit-v017.json`. The current `validation-*-v017.txt` logs retain the runs.

## Retained 0.16.0 validation record

Validated on 5 October 2026 in Linux with Python standard-library tests, Node, live HTTP and native canvas.

## Current 0.16.0 source integration verification

The complete Python suite passes **404 tests in 52.294 seconds**. The 13 focused biome/source cases and 24 foundation cases pass. The full live-HTTP/interface/native-canvas flow passes, including the retained animation, materials, ecology, travel, companions, optics and hidden VREX checks. Seven positive reference routes preserve exact bytes and response headers; three unknown or altered routes return 404. The current health version and Atlas Record source link are verified.

Source tests verify 17 CRC-recovered member hashes, complete document/paragraph references, unplaced geography, incomplete source prose, draft titles and composition theory status. They verify qualitative unit records without invented combat numbers, defensive context copies, read-only prose/briefings, character dialogue history, Rapport/teaching NPC context, failed-check limits, ordinary-region narrator context and remote/void separation. Local narrator interpretation accepts the displayed biome topic and rejects invented topics.

All 905 baseline archive members are retained. Existing art-source, prepared sprites and art manifests and the numerical physics/VREX/optical/research kernels retain their bytes. The integration guide separates implemented context from future growth, morphology, material and animation requirements. New source images remain presentation references. Full browser layout, Windows launch, LAN sessions and human balance remain unverified. The original source ZIP is incomplete; no coverage is claimed for the interrupted image or subsequent files.

Read `LORE-TRANSPORT-INTEGRATION.md`, `validation-results-v016.json`, `lore-transport-http-v016.json` and `code-audit-v016.json`. The current `validation-*-v016.txt` logs retain the checks; prior releases below retain their original counts.

## Retained 0.15.0 validation record

Validated on 4 October 2026 in Linux, using Python's standard library, Node, NumPy, Pillow and the optional native `@napi-rs/canvas` backend for development checks. The game itself requires Python 3.10+ and a JavaScript-enabled browser. The supplied Aurora Windows executable was not run.

## Current 0.15.0 animation verification

The complete Python suite passes **391 tests in 29.501 seconds**. Nineteen new host cases cover contiguous action paths and six headings, confirmed damage/contact, misses and rejected actions, shared guard timing, ranged charges, AP-held motion, first collapse and finite clearing, pack rejection, detached/bounded cue history, SQLite restoration, prior-save hardware migration, solver endpoints, no input, shutdown and public-data boundaries.

The full `node tests/ui-smoke.cjs` regression and focused `--animations` flow pass with the real HTTP host, modeled DOM and native canvas. Client controls cover sequential movement/attack playback, terrain-elevation interpolation, confirmed-hit recoil, fatal-hit presentation, one strike with multiple recipients, serial deduplication, first connection/gaps, pause/resume, hidden-field discard, profile persistence, invalid-path/contact rejection, track/queue bounds and no hardware extrapolation. Native controls sample 16 collapse frames per region and three pose offsets for each of three mechanical applications per region. The current moving sprite remains selectable; prepared-surface masks reject shadows/padding. Reads and renders retain host state and closed energy accounts.

Visual review corrected early ruin/death presentation and an initially blank comparison sheet caused by drawing before PNG decode. Native frame captures now show movement, fitted pump endpoints and continuous demolition. The test DOM no longer retains unattached canvas buffers in its control inventory; the complete flow finishes within this environment's memory budget. `Rose-physics-animation-preview.png` and the 19-frame, 3,640 ms GIF retain the verified renderer output.

All 891 delivered 0.14.0 archive members remain in the updated package. Source art, prepared PNGs, art manifests and authoring inputs retain their bytes, as do the numerical physics/VREX/optical/research kernels. Motion adapters intentionally change scene, tactical, material and mechanical presentation. Hardware poses contain normalized phase, pixel offset, angle and contact/sleep state; solver traces/measurements remain off screen. Debris remains a prepared-surface visual prototype rather than a new Blender bake or rigid-body simulation. Full browser layout, audible playback, Windows launch, LAN sessions and human balance remain unverified.

`validation-results-v015.json`, `animation-motion-audit-v015.json`, `code-audit-v015.json` and the three `validation-*-v015.txt` logs record this release. Earlier counts and receipts below describe their respective versions.

## Retained 0.14.0 material verification

The full Python suite passes **372 tests**, including 37 material behavior cases. The complete real-HTTP/native interface flow passes general play, art banks, continuous travel, survival/companions, infrastructure, construction, spectrum optics, hidden physics/VREX and assurance. The focused `node tests/ui-smoke.cjs --materials` control also passes.

Material cases verify fractional weather exposure, duplicate/held clocks, explicit weapon wear on misses, prerequisites before AP/ammunition/wear, reduced weapon damage and disabled mod effects, real uninstall/reinstall identity, failed repair input costs, replacement generation and retirement, once-only recovery, full-pack rejection, failed recovery retention, collapse/link/cover consequences, private ownership, escrow/condition transfer, NPC personal stock, cold migration, recorded-zero migration and SQLite restart.

Native controls compare intact, worn, fractured and ruined frames for five object types across all four regions. They verify lower debris silhouettes, solid-alpha ownership, shadow/padding rejection, legacy and vector fallbacks, a 32-frame cache bound and unchanged host state. The material live-host flow approaches a public building, destroys it through registered controls, repairs the worn staff, clears and recovers finite material, rejects duplicate recovery and opens per-rock controls. `material-aging-audit-v014.json` and `Rose-material-aging-and-destruction.png` retain the measured cases and field rendering.

Original Blender, sprite PNG, authoring and art-manifest bytes remain unchanged. Numerical `physics.py`, `vrex.py`, `photonics.py` and `research.py` remain unchanged; the mechanical fatigue adapter intentionally routes damage into material collapse. Measurements remain off screen. Derived fracture/debris frames are prototype canvas compositions, not a new Blender fracture bake or rigid-body debris simulation. Full browser layout, audible playback, Windows launch, LAN sessions and human balance remain unverified. `validation-results-v014.json` and `code-audit-v014.json` record the current release; earlier counts below describe their respective versions.

## Retained 0.13.3 scale verification

The complete Python suite passes **335 tests in 27.481 seconds**. The full real-HTTP/native interface flow passes, including general play, all four art banks, ecology/construction, optics, hidden VREX/physics and assurance flows. The monolith control also passes independently through `node tests/ui-smoke.cjs --monoliths`.

Twelve original closed meshes fit the current solid node footprints and have positive volume. Their twenty-four indexed idle/worn frames retain complete transparent margins for both opaque mass and projected ground shadows. All source/atlas receipts match. Native controls cover four regions, body-relative height hierarchy, unchanged service scale, selection on upper solid pixels, transparent padding, player occlusion/picking, incomplete construction, bounded composition and unchanged host state. Matched WN/CITY fields retain all 113 navigation paths each. `monolith-scale-audit-v0133.json` and `Rose-monolith-scale-comparison.png` retain the measurements and matched rendering.

The new cores use a separately recorded software 3D rasterizer, rather than a new Blender/Cycles bake. The complete Detailed bank now has 132 indexed PNGs and 144 game entries. The original Blender source and all original sprite PNGs retain their delivered bytes. VREX, physics, optical and research modules retain their prior bytes and off-screen presentation. `validation-results-v0133.json` and `code-audit-v0133.json` record this release; earlier counts and receipts below describe their respective releases.

## Retained 0.13.2 scenery verification

The full suite passes **330 tests in 26.680 seconds**. The full real-HTTP/native interface flow passes, including construction, optics and off-screen VREX/physics applications. A final focused native lighting control also passes after adding the ground-mask cache bound check.

Matched prior/current scenes retain **127 sampled sprite/ground picks and 113 navigation paths in each of two regions**. The four-region light preview uses continuous ground and a cleared selection. Scenery controls verify opaque viewport coverage outside the finite navigation domain, unchanged pixels after circulation-tag changes, stable reachable approaches under actor movement and growth, growth-dependent ground cover, optional grid picking, entry reset, onward-travel notice and unchanged host state.

The two-view terrain cache and thirty-two-mask light cache are bounded. Warm frozen native-frame averages are approximately 1.5 ms for WN_TOWER and 1.3 ms for CITY_CLOUD_S. These exclude full browser layout and do not establish device FPS. `renderer-audit-v0132.json` and `Rose-continuous-terrain-comparison.png` retain the matched evidence. Seven supplied visual references are retained unchanged; no source bake or portrait performance is claimed. See `CONTINUOUS-TERRAIN-AND-PORTRAIT-GUIDE.md` for coverage and remaining asset work.

## Gameplay and persistence

**372 Python tests pass.** The suite covers the inherited RPG engine and the combined update:

- Persistent material clocks, weathering, use wear, failed gear, paid maintenance, identity-preserving reinstall, structural and project destruction, finite recovery, physical footprint clearance, owner authority and prior-save migration.

- Validated generation variables; seeded infrastructure, stock conservation, operating networks, repair and maintenance commitments; exact regeneration of the bundled 28-site initial blueprint.
- Continuous destination/point travel, arrival/entry, interruption/resume, terrain passability, discovery, recovery and restricted scopes. Local axial paths, movement/AP cost, cover, line of sight and tactical turn ordering.
- Comprehensive character templates, persistent presentation, registered appearance/voice, NPC conversation, contracts, faction/context checks, up to two companions, consent/attitude and physical work/rest cycles.
- Soil constraints, planted stages and one-time establishment, drought/wilt/decay, detritus/soil conversion, erosion and care costs. Construction escrow, adjacency, path preservation, completion into node/link topology, weather work loss, contributor identity, single-refund cancellation and legacy-save continuity.
- Seeded particle IDs, pair forces, finite bounds and 600-cycle evolution; radiant transformations, referenced formations, EUNIX degradation/reactivation, habitat coupling and owned sampling/deposit. Generated/imported mass accounting and SQLite restart retain all registered identities.
- Fully validated import batches, host/pause requirements, duplicate/evolved-source rejection and permission isolation. Individual export does not extract or advance. Void branch revisits, finite supplies, baseline restrictions, exhausted/failed-check return and archive-capacity refusal retain continuity. A full archive permits new baseline exploration with an unresolved readout.
- All five registered lore dialogue topics, commentary statuses and spelling aliases; narration context remains observational.
- Asset registration, palette/shadow semantics, tone alpha, body provenance, source/recipe checksums, preserved earlier art, path textures and source references.

Run from the `rose` directory:

```sh
python3 -m unittest discover -s tests -v
```

Mechanics tests deliberately control random results where checking success/setback costs. This verifies rules and boundaries; it does not establish human game balance.

## Live HTTP and native interface

`node tests/ui-smoke.cjs` launches the actual Python HTTP host with temporary SQLite storage. A modeled DOM exercises the real client scripts and network requests. Native canvas decodes the shipped images and runs actual field, lighting, display, map and instrument code.

The combined flow checks character creation, nineteen rule controls, four art styles, all five body families, two companions, physical structure approaches, repairs, stock draws, exchange, blueprint export, point travel, combat/AP/parley, remote/paused boundaries and reconnect.

Separate live worlds verify shelter construction from actual harvested material through five successful work actions into a real node; registration and finite expedition preparation; tangible void entry/branching; depleted outward-supply lock and usable return; unchanged baseline anchor; and disabled baseline construction/public-power controls while in void. A particle import larger than the old 64 KiB request limit is accepted while paused by the host, while oversized ordinary requests remain rejected at 64 KiB. Duplicate import rejection preserves state/revision and credentials. Field/single-object export and isolated potential alter no world state.

Native pixel checks verify current-asset alpha picking, transparent padding, real foreground occlusion/fade and click-through; staged construction draw/hit bounds; soil/plant display; four distinct lighting signatures, fixture outages, portable-hearth handling, blocker-aware spill, preserved alpha/black shadows, bounded caches and exact baked-only fallback. Display checks compare exact Sharp/CRT Off pixels with the softened field, preserve native label settings/order and reuse buffers.

The converted survey loads from the real host, retains three confirmed anchors and sixteen interpreted features, serves the original JPEG, prepares only known approaches, and invents no metric transform. Static HTML contains **213 unique IDs** and **12 advertised JavaScript routes**, all fetched by the HTTP check.

The harness also checks attachment/focus, pending choices, stable NPC records, unchanged menus, malformed responses, serialized polls, stale replies, disconnect during walks/polls, timeout fallback, restricted storage and corrupted remembered sessions. Mock audio nodes verify explicit enable/mute, envelopes, panning and cleanup; audible playback is not claimed.

To rerun only the construction/particle/void live flow:

```sh
node tests/ui-smoke.cjs --particles
```

This still uses the actual host and client operations. Travel waits for the real one-second host pulses within a bounded deadline; it does not advance the world by test-side teleportation.

## Art and file integrity

The complete composition contains **46 original models and 1,244 raw PNG frames**: **1,152 retained body/construct frames** and **92 freshly rendered environment frames**. Export contains **120 current indexed PNGs / 132 game entries** in a shared v6 palette. There are **34 physical practical fixtures** and four regional signatures. Camera, inverse scale, foot origins and body alpha are preserved; current RGB is reindexed rather than claimed byte-identical to the old body atlas. Exact v1–v5 source/atlas banks remain archived.

Every raw frame passes source/catalog coverage and boundary/opaque-ground validation. The current source SHA-256 is recorded in `art-source/render-record.json`; per-model provenance and pinned body checksums distinguish inherited renders from current scenery. Two independent saved-source repeats, WN and CITY workshops, have **identical decoded RGBA pixels, maximum channel delta zero**. PNG metadata bytes differ. `repeat-render-v6.json` records this two-frame measurement; no second complete bake is claimed.

The retained 0.13.2 source syntax audit covers **115 Python files and 26 JavaScript/CJS files**, including preserved authoring sources. **551 project PNG/GIF/JPEG/WebP files** pass image integrity and full frame decoding, covering **565 decoded project frames**; inherited raw-frame coverage remains recorded in the prior rendering receipts. All **93 JSON files** parse. The 669 protected art and authoring files match the delivered 0.13.1 package byte for byte. The complete VREX, optical and research modules also match that baseline. Engine ZIPs receive CRC checks and filename/exclusion review before delivery. `code-audit-v0132.json` records the current audit; older release receipts remain retained.

The native graphics are 1000 × 620 local/world fields, a 1000 × 1240 converted survey and an 800 × 420 particulate readout. Lossless regional, construction and display comparison panels freeze each actual canvas state and await PNG decode before composition. Visual review confirmed distinct regions/stages and complete survey output after repairing the preview harness. These are renderer outputs, not full HTML page screenshots.

## Limits of the verification

Full browser layout, live pointer/touch hardware, screen readers, audible playback, Windows launcher execution, LAN multiplayer, inference from a live local model, original Aurora cross-application execution and human balance have not been verified in this environment.

The engine is a finite prototype. Its baseline atlas has 37 × 25 survey sectors; particle materialization is budgeted at 256 fields and 64 objects per field. Conceptual recursive addresses and planetary/Africa comparisons do not create a literal infinite or atom-by-atom planet simulation. Soil/weather rates, particle forces, light spill and strain are bounded game approximations. Kinetic measurement is not an exact conservative physics solver or experimental time-crystal evidence. Regional “spectrum” denotes artistic RGB signatures, not a wavelength-resolved renderer.

Five body families remain shared, rather than bespoke photorealistic likenesses for every NPC. Full interiors/wall/roof banks, talking portraits/voice, individual inventory art, Mezzes/southern cartography, Endcap capture, full EUNIX physiology, Absolutix protection, administrator extraction contracts, disk paging and a complete third-game narrative remain production work. The commentary register preserves these directions without presenting them as completed mechanics.

## Earlier optical update verification

Eighteen optical tests verify cold readouts, spectral sensitivity, moisture/degradation broadening, physical workshop approach, skill/context/standing records, failed-drive input, finite stores, capacity/thermal/offline/manual quenching, duplicate ticks, mode decay, bounded habitat coupling, void gates, SQLite continuity, cold 0.9 migration and import-energy isolation.

The full `node tests/ui-smoke.cjs` flow passes, including the construction/particle/void/research flow available separately through `--particles` with the actual local HTTP host and native canvas backend. The added flow uses normal hex walking and waits for actual collector production before pumping. It verifies retained selector drafts, Light checks, paid input, a balanced ledger, controller quench, and the original JPEG route. The new 800 × 770 preview combines the actual 800 × 420 particle instrument, 800 × 280 spectral/history view and current readouts. A modeled DOM cannot establish full browser layout or assistive-technology behavior.

The scientific corpus is indexed and its relevant sections recorded; no empirical numeric data are invented from ragged paper exports. The unchanged sprite bake is checked against the preceding engine package, rather than rerendered for an unrelated instrument update.


## VREX systems update verification (0.12.0)

The update adds 29 VREX cases alongside the prior 256 regressions: independent harmonic and conservative tether solutions, finite runs in all presets, explicit gain/return ownership, outages, final measurements, sampling identity, stale reports, active-drive limits, bounded history, persisted replay, exports and second-seat revision rejection.

The HTTP/client/native-canvas flow walks normally to a real workshop, waits for collector production, selects stimulus, drives and perturbs the graph, tests isolated dynamics, exports a record, dissipates storage and extends the graph at rest. It checks draft/focus retention, current labels and stale reports. The new preview combines actual field and instrument pixels with measured captions.

Full browser layout, assistive technology, Windows, audible playback, LAN sessions and human balance remain unverified. See `validation-results-v012.json` and `code-audit-v012.json` for final results and retained source/art integrity.

Final result: **285 Python tests passed in 21.656 seconds**, and the full `node tests/ui-smoke.cjs` suite passed. The shipped live record uses force 0.42, angular frequency 1.9 and the Returned preset. Its normalized residual is approximately 1.96e-9; refinement ratio is approximately 16.79; blind recovery score is approximately 0.999879. The coarse convergence ledger reports Fail at dt=1/8, while the finer two steps pass. That negative result is retained. Collective order is Not Detected; laboratory status is Not Run.

## 0.12.1 background component verification

VREX gameplay controls and telemetry are removed. The live HTTP/interface flow observes internal physics through authenticated development requests and verifies that ordinary Wait advances hidden observations. Normal refreshes, DOM, menus and help omit the component's measurement details. Independent solver and conservation tests remain unchanged. Two additional regressions verify background tracking and the narrator/intent context boundary. See `validation-results-v0121.json` and `code-audit-v0121.json` for final measured results.

The full Python suite passes **287 tests in 22.200 seconds**. General gameplay, renderer and assurance flows passed in the broad interface run. That run then reached the new off-screen development request, where a missing revision correctly triggered the host's stale-request guard. After supplying the current revision in the harness, `node tests/ui-smoke.cjs --particles` passed the complete particle/construction/optics/background-VREX flow. Unchanged general flows were not repeated. These checks use real HTTP and native canvas with a modeled DOM; they do not establish full browser layout.

## 0.13.0 physics emulation verification

The final suite passes **321 Python tests in 27.162 seconds**, adding 34 mechanics/application cases. Independent checks cover inertial motion, gravity refinement, shape inertia/torque, harmonic spring period, momentum conservation, elastic exchange, frictional dissipation, primitive normals, broadphase equivalence, bounded thin-wall passage, pre-mutation over-budget rejection, work receipts, quiet groups and known-delay/constant/irregular correlation controls.

Application checks cover paid fitting/operation, faction and physical guards, ordinary Wait, duplicate-cycle refusal, unchanged upstream results with a downstream observer, unloaded/no-input nulls, actual water conservation, reserved construction attribution, outages, cold repairs, declared setback costs, refitting, saved replay, observational export and isolated development tests. Unowned downstream input and same-cycle fatigue failure cannot create a device job or contract repair proof.

`physics-benchmark-v013.json` records nine isolated application controls. All final cases pass. The coarse press result at dt=1/128 fails its unchanged 1 percent limit with normalized residual 0.0123041634. Refinement to 1/256 gives 0.0062211399; 1/512 gives 0.0031208261. This measured first-order refinement is recorded without adjusting heat or claiming an exact conservative solver. VREX retains its tighter 1e-6 limit and existing independent controls.

The broad `node tests/ui-smoke.cjs` run passed general gameplay and the added pump flow before the timestep refinement. The final `--particles` run passed with the refined solver and final guards: actual physical fitting, paid operation, work transfer, hidden archives, ordinary-play motion, read-only export and disengagement. An intermediate preview encoding crossed an autonomous host pulse; the revision guard correctly rejected the stale return intent. The harness now polls after preview encoding. Production revision and action rules remain intact.

Both supplied physics PDFs are retained unchanged. Complete text indexing, selected textbook review and rendered diagram coverage are recorded in `reference/physics/source-register-v013.json`. Full browser layout, Windows launch, audible playback, LAN sessions, live local-model inference and human balance remain unverified. The new solver is a bounded planar primitive emulation; full 3D meshes, fluid fields, fracture, cloth, all-speed CCD and physical calibration are outside this release. See `validation-results-v013.json` for the complete measured record.

## 0.13.1 physics and graphical fidelity audit

The complete Python suite passes **330 tests in 27.234 seconds**, including nine new independent solver regressions. The focused 43-case physics/application suite also passes after explicitly simulating a 0.13.0 workshop record without an authored assembly angle. Angled rail impacts, perpendicular work refusal, constraint reaction, projected dashpot response, invalid ledger/geometry refusal, static shutdown geometry and externally loaded reset refusal are covered. All nine device controls pass in `physics-benchmark-v0131.json`; prior negative/refinement results remain retained.

The full real-HTTP/native interface harness passes the combined update. A focused final run also passes after the shutdown refinements, including fitting, paid operation, hidden records, ordinary-play work transfer, conserved output and disengagement. Native graphics controls test additive practical colors, solid-hex ground blocking, alpha/shadow preservation, display fallback and bounded frame caching.

Matched shipped/current renderer fixtures preserve **127 sampled hex-center picks in each of two regions** and identical live host state. `Rose-audit-before-after.png` uses the same prepared sprite bank and frozen geometry with regional enabled/condition presentation copies. No new source bake is represented by this comparison. Twenty current frozen frames average approximately **25.7 ms** for WN_TOWER and **33.8 ms** for CITY_CLOUD_S on the native Linux canvas backend. These figures exclude full browser layout and do not establish device FPS.

Graphical fidelity is a **partial pass** against the requested hyper/faux-realism. Repeated body families, sparse biome dressing, dedicated construction/mechanism art, interiors and portrait performances remain production gaps. The focused `PHYSICS-AND-GRAPHICAL-FIDELITY-AUDIT.md` distinguishes these from repaired renderer defects. Full browser layout, Windows, audible playback, LAN and human balance remain unverified.
