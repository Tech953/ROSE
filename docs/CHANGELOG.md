# Unreleased

- Stop the local interface smoke flow from failing on autonomous 30-second world ticks: the modeled DOM has no periodic state poll, so `rose/tests/ui-smoke.cjs` now starts its inline host with the same 3600-second pulse as the browser flow while travel still advances in the clock worker. The world-map and companion-count assertions are unchanged; see `docs/VALIDATION.md`.

- Run normal restore and recovery restore through one shared transaction in `rose/server.py`: `_SaveRestore` owns the checks, temporary database, safety copy, lore pack swap, apply, commit, cleanup and one `rollback()` method for the database, prior lore pack and recovery sidecars. Public behavior and error messages stay the same; recovery also checks the restored world count. See `docs/SAVE-PROTECTION.md` and `docs/VALIDATION.md`.
- Put the lore pack into save protection: new dated copies, downloads, restores and recovery safety copies are `.rose-save` ZIP archives that hold the saved-worlds database, `lore-pack/pack.json`, each referenced JPEG and a SHA-256 manifest. Normal copies and downloads refuse a damaged live lore pack; restores replace the lore pack with rollback, and a damaged lore pack at startup enters recovery mode. Legacy `.sqlite3` copies still restore the saved worlds only and leave the live lore pack unchanged. See `docs/SAVE-PROTECTION.md`, `docs/LORE-PACK.md` and `docs/VALIDATION.md`.
- Use a larger HTTP listen queue so browser reloads can fetch static scripts and images without refused connections: `RoseHTTPServer` sets `request_queue_size=64` (Python's default is 5), and `main()` uses it. Add a focused test and record three consecutive 361-check browser passes in `docs/VALIDATION.md`.
- Cache decoded saved worlds and direct reply bytes for read-only state polls: the host keeps a decoded copy of recently polled worlds (up to 8 rooms and 64 MiB of saved JSON) and pre-encoded reply bytes keyed by seat, narrator setting, pulse interval and room clock error. The HTTP state path sends cached reply bytes directly, so repeated polls no longer read the database, decode the saved world, or decode and re-encode the reply; direct `request()` callers still get a fresh dictionary. A save drops that room's cache entry; restores, recovery changes and database re-opens clear the whole cache; polls still leave the database unchanged. Add `rose/tools/benchmark_state_polling.py` for a repeatable manual six-client polling check that also verifies the database file bytes, modification time and stored row stay unchanged. See `docs/VALIDATION.md`.
- Make read-only state polls stop saving the world: a state poll now returns the current snapshot without writing the saved world back, so polling leaves the database file and saved state unchanged. Actions, joins, clock pulses, restores and other changes still save as before. See `docs/VALIDATION.md`.
- Keep timed save copies while the host runs: the host now makes a dated copy every 30 minutes by default (`--backup-minutes N`, `0` turns timed copies off), one on a clean stop, and one on demand from the launcher's **BACK UP NOW →** button. The **SAVE PROTECTION** panel shows the last-copy time, checks free space before each copy, and removes the oldest dated copies beyond 20. A low-space copy is refused with a clear message and leaves no partial file. Timed and clean-stop copies share the existing `backups/worlds-<date>-<time>.sqlite3` names and cap. See `docs/SAVE-PROTECTION.md` and `docs/VALIDATION.md`.
- Add save protection for the saved-worlds database: each host start checks the SQLite database for damage and keeps a dated copy in `backups/` beside the database. A damaged database starts the host in recovery mode, leaves the damaged file unchanged, and shows a **RECOVERY MODE** panel in the launcher that lists checked dated backups and accepts a downloaded save copy, so the player can restore the database without copying files by hand. The **SAVE PROTECTION** panel downloads a dated save copy and restores a dated backup or a downloaded copy after a second click, keeping a safety copy of the prior database. Save routes stay on the host computer because the database holds seat tokens. See `docs/SAVE-PROTECTION.md` and `docs/VALIDATION.md`.
- Save and resume the recorded seat at 1440×900 and 390×844 in the Chromium check: after creating a world and traveling, the check reloads with the tab seat kept and checks that the page resumes the same seat, room, explorer, supplies, character sheet, traveled point and the rest of the saved world state without a click. It then drops the tab seat, reloads, resumes the recorded seat from browser storage, and checks the same facts. It then restarts the host on the same database and resumes again, and checks that the database file survives the restart. After each resume it checks that the launcher, the game panel and the world map have no horizontal scroll and no edge overflow. See `docs/VALIDATION.md`.
- Run the Chromium creation, travel and field check on Windows: the required **Windows Python suite and launcher (Python)** job now sets up Bun 1.4.2 and runs `tests/ui-lore-edit-browser.cjs` on `windows-latest` after the Python suite and launcher smoke test, so the main play path gets a real browser test on Windows. The job keeps its name because the name is a required status check. See `docs/VALIDATION.md`.
- Require the Windows job on `main`: **Windows Python suite and launcher (Python)** is the sixth required status check under the GitHub Actions app. The rule still enforces all six for administrators, so a direct push remains rejected. See `docs/VALIDATION.md`.
- Add a Windows job to the Rose checks and fix the failures it exposes: `windows-latest` runs every Python test with Pillow and starts the real `Start-Windows.bat`, then checks its host, page, startup text and saved-worlds path before stopping it. A `.gitattributes` rule keeps recorded file bytes on checkout (with CRLF for the batch launcher), reference reads use UTF-8, and the temporary SQLite tests close their connections before cleanup. The batch launcher now forwards its arguments. The Windows job is now one of six required checks; the other five checks and their names stay. See `docs/VALIDATION.md`.
- Drive the main interface in Chromium, not only the lore page: the existing required browser job now opens **NEW PROJECT** and a starter template by keyboard, checks the creation Tab order and focus rings, creates and starts a world, opens the world map, travels to a coordinate, enters the local field, and checks canvas paint, responsive control stacking, accessible names and the 1/2 cursor keys at 1440×900 and 390×844. The lore flow still runs at 390 and 320 pixels, and the job keeps its name so the branch-protection context does not change. See `docs/VALIDATION.md`.
- Require the five checks for administrators on `main`: the branch protection rule now enforces every restriction for admins, so a direct push of a new commit is rejected with `5 of 5 required status checks are expected` and changes arrive through a pull request with all five checks green. The checks, their names and the workflow are unchanged. See `docs/VALIDATION.md`.
- Pin the perk layer in the engine-fidelity fixture and the project character-record check: the starting field moves only in the two player character records (`schema` 3 plus an empty `perks` list); see `docs/VALIDATION.md`.
- Add two Academy-style starting perks to Rose's four-attribute character: **Keen Senses** adds one point to checks that use Percept and needs Percept 3 or the percept skill at 2; **Iron Will** reduces the condition penalty by one to a minimum of zero and needs Body 3 or fieldcraft 2. The D20 line and every check record show the perk as its own part. Character creation offers one optional starting perk that must meet its listed requirement; the creator disables an unmet option. `perk <id>` records a further perk after 6 recorded experience; the first is free if creation skipped it but still needs its requirement. Character templates move to schema 3, and schema 1 and 2 records load with an empty perk list; a malformed perk value is cleared.
- Resubmit one page action after a host update in the particles flow: when the host refuses a request because the room revision advanced, the check reads the current revision and sends the same request once, so a 30-second pulse cannot fail the page job. The host guard and every page assertion stay unchanged. The VREX diagnostic comparison repeats only when the host clock advanced during its read-only window.
- Run the five checks once per branch update: the push trigger now runs only for `main`, so a push to a pull request branch starts the pull request run alone instead of a second, duplicate run of the same five checks. Pull requests and pushes to `main` still run the full set, and the required checks on `main` are unchanged.
- Update the visual reference archive check to the 0.19.0 engine version. The new whole-engine job caught the stale 0.18.0 expectation; the check passes on the current engine.
- Run the whole engine on every push to `main` and every pull request, not only the lore checks: **Whole engine Python tests** runs every Python test module with Pillow installed for the monolith checks, and **Whole engine page tests** runs the seven isolated interface flows, the survey page checks and the visual reference archive under Node 22 with the optional native canvas. All five jobs are required on `main`, so a pull request cannot merge while an engine check or a lore check fails; administrators are now enforced too. Push and pull request runs no longer cancel each other, so a cancelled required check cannot hold a merge. A probe pull request with a red **Whole engine Python tests** check showed `mergeable_state: blocked`; see `docs/VALIDATION.md`.
- Run every lore check on every push to `main` and every pull request with one GitHub Actions workflow: the Python host rules, the supplied lore record and its map-wide briefings, the Bun page script, and the Chromium edit, JPEG removal and delete layout check. A regression in any of them fails the run without a manual command. The three jobs became the first required checks on `main`; the whole-engine jobs joined the same rule later in this release, so a pull request cannot merge while any of the five fails; administrators are now enforced too.
- Add a repeatable Chromium check for lore edit, JPEG removal and two-click delete at 390px and 320px. It starts its own temporary host and browser profile, checks the host records and removed image route, and guards against horizontal overflow and full-width action buttons.
- Add host-only edit and delete for lore-pack entries: the host can change a title or text, keep or remove the saved JPEG, and delete an entry with its image. A failed record write keeps the prior pack, remote clients stay read-only, and the page asks for a second click before a delete.
- Use one browser module, `rose/static/survey-format.js`, for Rose-survey v1 validation in the game panel and the trace page; both pages load it before their own script, and the checks, refusals and display-only behavior are unchanged.
- Pin the whole starting field for the shipped **Balanced survey** project: one reference record covers the 37 × 25 atlas, all 28 landmark routes, public works, local scenes and the starting actors. A test rebuilds the field twice and compares it to a committed fixture; a tool writes or checks the fixture.
- Add the first drawing-to-map slice: a local continental trace/export page, a validated `Rose-survey` v1 format with a Python validator and CLI, and focused tests. A trace records normalized geometry and provenance only; it creates no route, destination, metric transform or world save.
- Load an exported `Rose-survey` into the game's continental panel as a display-only map: validate v1 in the browser at 4 MiB and 1–200 features, redraw its geometry and paper contour, and keep every route, destination and saved world unchanged; a rejected file leaves the current map in place.
- Choose the withdrawal sector that leaves the construct farthest behind: flee scores each passable exit by the hex distance from the construct to the boundary hex the player would step through, keeps the engine's direction order for ties, and uses the first listed candidate when no exit is farther than standing still, instead of always crossing through the first candidate.
- Settle a legacy save that held more than one live encounter on load: the encounter in the lowest-coordinate sector resumes, and every other one closes as suspended, returns its construct to watchful and releases its participants' guard and overwatch stances, so an older save cannot keep the skipped-cycle bug alive.
- Keep one live encounter in the world: engaging while another is unresolved is refused with that reason on the control, and a crossing into a hostile sector leaves its construct waiting instead of opening a second fight, so closing the only encounter advances the ecological cycle again.
- Release every participant's combat stance when an encounter closes, and clear a stale overwatch or guard when the next one begins: a watcher who withdrew or whose ally ended the fight no longer keeps a blocked Overwatch control and a free charge-free shot in the following encounter.
- Remove the unused pre-AP combat handler in `combat.py`: every combat action already resolves in `tactical.py`, and the duplicate could only have struck without initiative or action points and left a construct marked engaged with no live encounter.
- Turn both sides toward each other when an encounter begins, with the construct facing the player who started it, so an unset facing or a different first player cannot grant a free rear attack on the opening strike.
- Preview both attacks before committing: the field shows distance, AP, scrap, target defense, the resolver's real bonus, hit chance, expected damage, cover, height and the first blocking hex; committed actions retain a structured receipt with the D20 result.
- Add a sight and cover overlay, a saved six-way facing modifier (`combat.facing_bonus`, 0–2, default 1, raising the engine to twenty-three variables), and a turn strip with round, health, AP and the construct's intent.
- Add overwatch: reserve one scrap and the ranged AP cost, then fire when the construct begins its turn in a visible line; the stance clears on the owner's next turn.
- Let crystallin fire crack adjacent stone cover and eventually break it into walkable rubble, and let wounded constructs below 15 health give up their approach for better cover or a broken line.
- Keep local exploration memory: hexes within three of a unit stay surveyed, distant hexes are dimmed and marked UNEXPLORED, and walking reveals the next ring.
- Spend 3 XP on `train <skill>` to raise a proficiency by one to its maximum of 3.
- Let a resting camp or a sector crossing draw a roving construct from the same seeded sector/tick roll. Rovers now move between surveyed sectors on the world pulse, including idle pulses, without entering any sector that already holds a threat or any player’s sector, expire after a quiet interval, leave landmarks safe from crossing, rest and movement draws, keep the starting field station out of both draws and movement on either map layout, leave a negotiated truce standing when a rest or crossing would otherwise draw, reveal adjacent tracks to trained observers, and yield a frame instead of a cache; sight is memoised per observer, rule and terrain signature without saving the cache.

- Open the interface on an engine menu: **NEW PROJECT** for field creation, **SAVED PROJECT** for recorded rooms, stored drafts and session resume.
- Add the `Rose-project` v1 creation template: seed, profile, all twenty-one variables and an optional character record in one bounded document.
- Add a new-world template menu with five starter projects, a browser draft, export and validated import; rejected files retain the current draft.
- Let the host create a world from a validated project document and refuse requests that mix a project with seed, profile or rules.
- Add join links (`/j/<room code>`) that fill and submit the room code, remember the last explorer name, and a launcher QR of the recorded room, drawn locally with a reachable host address.
- Resume the seat a browser already holds when its join link reopens, instead of joining as a second explorer and losing the old character; an unrecognised seat is dropped and the link joins fresh.

- Make cover and elevation tactical: hex cover and elevation apply through `combat.cover_bonus` and `combat.high_ground` in guard, melee and crystallin resolution, raising the engine to twenty-one variables; the launcher offers all of them and the hex readout shows both.

- Name the hiding hex in a blocked readout: the readout shows the first rock, structure or high-ground hex on the sight line instead of only reporting that the view is blocked.

- Show line of sight in the hex readout: a selected hex reports whether the world's `combat.sight_rise` rule leaves it visible from your position, using the same test as a shot.

- Move the line-of-sight threshold into the rules: `combat.sight_rise` (1–3, default 2) sets how far clear of the sight line a hex must stand to block it or be seen over, raising the engine to twenty-two variables; the launcher offers it and the docs describe it.

- Make height matter to line of sight: ground far above the line between two hexes blocks it and rock far below is seen over, while every other line of sight stays as it was.

# 0.19.0 — 2026-10-18

- Share a stable regional content grammar across Thorns, Stem and Rose.
- Persist dialogue variation and bounded local witness memory.
- Keep source character histories, supplies and access under existing authority.
- Add regression checks for state fidelity and save compatibility.

# 0.18.0

- Compile all 80 images, 44 lore records and 58 biome facts into a traceable art-direction register with source hashes, evidence boundaries and retained variants.
- Add eleven regional briefs, 110 unit production recipes and 43 qualitative product briefs.
- Apply a reversible material-aware RGB finish to current rendered structures and rocks, preserving alpha, shadows, actors, live power and saved simulation.
- Add a linked authoring guide, matched native renderer comparison, current-region narration context and public blueprint summary.

# Rose change record

## 0.17.1 — Reviewed visual reference corpus

Preserve 93 uploaded PNG names as 80 unique original payloads, with byte/pixel hashes, individual review notes, source-conflict register and eight authoring briefs. A searchable archive previews one original on request and retains full-size links without JavaScript. Four established regions receive scoped material, light and scale guidance through the existing optional narrator context. Unlabeled studies, framework sheets and battle scenarios stay outside live scene generation. Separately supplied Designer is complete; the historical ZIP recovery remains partial. Existing prepared art, numerical physics and navigation remain unchanged.

## 0.17.0 — Weather-driven surfaces and canopy care

Add persistent material wetness, deposited dust and fabric-lashing strain from the shared climate. Paid washing and canopy bracing retain local range, skill/context/reputation, stock, ownership and survival costs. Existing material wear reflects maintained lashings. Prepared surfaces retain exact alpha and anchors while wet/dust color and a registered AETHER fabric patch respond to weather. Pause, held clocks, Reduced/System motion and remote/percept viewing retain their boundaries. Existing sprite source bytes, art manifests and numerical physics kernels are unchanged.


## 0.16.0 — Source-grounded biome context

Recover 13 complete DOCX and four complete test images from the truncated lore transport upload, preserve exact bytes and numbered source extracts, and index 11 biome profiles, 58 sourced facts and 43 individual product specifications. Existing regional prose and the optional narrator use scoped context; NPC biome briefings retain Rapport/teaching checks and character history. A reference archive displays source profiles and images. Unplaced geography, draft titles, unknown composition and unfinished prose retain their status. Existing prepared art and numerical physics kernels are unchanged.


## 0.15.0 — Physics interaction animations

- Added bounded, saved action cues with serial consumption, six-direction facing, prepared footsteps, terrain-elevation interpolation and clip timing tied to committed movement.
- Added attack/contact sequencing, confirmed-hit recoil and material shudder. Shared guard damage reacts to one attacker clip; misses retain paid attack motion without hit effects. Collapse settles prepared fragments into the existing debris and successful clearance emits a brief dust response.
- Added curated solver-pose sequences for fitted pumps, presses and dampers. Moving hardware follows recorded positions, holds the last sample and parks on shutdown; numerical measurements stay off screen and rendering adds no simulation steps.
- Shared current prepared frames across drawing, inspection, bounds, occlusion and solid-pixel picking. Added saved System/Full/Reduced field motion, pause/resume and remote/void playback boundaries.
- Repaired zero-duration overworld arrival interpolation, which could produce invalid marker coordinates when full motion was enabled.
- Added 19 host behavior cases and focused HTTP/native animation controls, including restoration of prior-save hardware poses without a new solver step. Original art sources and numerical physics/VREX/optical/research code are retained. Prepared-surface settling remains a visual prototype rather than rigid-body debris.

## 0.14.0 — Material aging, weapon wear and destruction

- Added six persistent material profiles with fractional weather exposure, deduplicated clocks and finite recovery budgets for buildings, construction, rock props and registered gear.
- Added weapon-use wear and reduced damage at low condition; failed tools lose combat eligibility and mod benefits. Paid repair/replacement retains individual identities through uninstall/reinstall, and NPC maintenance uses personal stock.
- Collapsed works lose links, sight obstruction and neighboring cover. Rubble blocks the footprint until checked, once-only clearance opens it for travel and paid reconstruction. Existing repair/maintenance cannot resurrect ruins. Private commissions retain owner authority.
- Connected mechanical fatigue to structural failure without changing the hidden numerical physics/optical/VREX modules or issuing energy refunds. Saves migrate lazily without retroactive wear.
- Added the gear panel, individual material menus and condition records. Derived fractures and low debris share actual prepared pixels, bounds, inspection and solid-alpha picking; original asset/source bytes remain retained.
- Passed 372 Python tests, including 37 new material behavior cases. Live-host/native controls and release receipts are documented in the material guide and validation record.

## 0.13.3 — Solid monolith infrastructure scale

- Associated water, power and relay service modules with closed original 3D monument cores in all four regions. Their opaque rendered heights are approximately 3.81, 4.81 and 5.72 character heights respectively.
- Retained human-scale service hardware and physical aprons. Composed frames share solid-pixel selection, player occlusion, the appearance inspector and staged construction bounds; projected shadows remain outside picking masks.
- Added twelve parameterized meshes and twenty-four prepared condition frames using a separate software 3D rasterizer, fixed camera and locked v6 palette. Original Blender models and all existing sprite PNGs remain unchanged.
- Passed 335 Python tests and the full HTTP/native interface flow. Matched regional fixtures retain all 113 navigation paths each and unchanged host state. The composition cache is bounded at twenty-four frames.

## 0.13.2 — Continuous local scenery

- Replaced the hex-shaped field cutout and circulation-cell paint with continuous regional terrain, seeded detail and worn paths to reachable building aprons.
- Replaced cell-clipped ground light with continuous elliptical pools and blocker shadows. Bounded caches retain two terrain views and thirty-two ground-light masks.
- Removed automatic entry selection. Structure labels follow hover, selection or Reveal; outside-domain clicks explain onward World Map travel.
- Retained seven supplied screenshots unchanged, including three sculptural dialogue-head views. Added an original portrait brief with explicit pending asset work.
- Passed 330 Python tests and the full HTTP/native interface flow. Matched scenes preserve 127 sampled picks and 113 navigation paths in each of two regions. Source meshes, sprite bytes, physics and VREX remain preserved.

## 0.13.1 — Physics and graphical fidelity audit

- Corrected rail mobility across collisions, positional correction, forces, dashpots and work receipts. Added independent oblique-impact and constraint-reaction controls.
- Rejected invalid ownership entries, off-rail geometry, zero rails and underflowing masses. Assembly shutdown preserves static geometry and authored dynamic angles and rejects external loading before mutation.
- Combined overlapping practical light colors and clipped ground pools using the same solid-hex visibility rule as actor spill.
- Joined registered path cells with rounded surface strips while retaining movement, AP, route previews and alpha picking.
- Passed 330 Python tests and all nine isolated device controls. The full HTTP/native interface flow passes; matched before/after fixtures retain 127 sampled picks per region and unchanged host state.
- Added a fidelity report with explicit character, terrain, construction, interior and portrait production gaps. Existing Blender sources, prepared sprite banks and the upstream VREX model retain their prior implementation.

## 0.13.0 - Local physics emulation systems update

- Integrated a bounded planar rigid-body solver following the supplied Millington and Coumans guides: registered springs/forces, shape inertia and torque, sorted broadphase, primitive narrowphase, contact impulses, friction, axial constraints and quiet spring groups.
- Added pumps, construction presses and vibration dampers to physical workshop menus. Installation and operation retain contextual skills, reputation, resource costs and survival cycles. Source water and construction escrow remain authoritative.
- Connected only newly committed VREX passive-load output to downstream motion, with monotonic receipts and a combined ownership audit. An optional observer leaves the retained RK4 core and upstream numerical results unchanged.
- Kept solver state, numerical telemetry, test controls and correlations off screen. Full saves retain them; authenticated development exports and isolated metered controls remain available.
- Added segmented network/tether/mechanism and identity-scoped particle cross-correlations with declared lag sign, insufficient-variation and irregular-sampling outcomes.
- Retained the coarse press control failure; refined the downstream timestep from 1/128 to 1/256 without changing the 1 percent error limit or editing heat. All nine refined application controls pass.
- Passed 321 Python tests, including 34 new mechanics/application regressions. Art, source fixtures and the existing regional spectrum/CRT renderer are preserved. See `docs/VALIDATION.md` for interface evidence and scope.

## 0.12.1 — Background physics presentation

- Removed VREX panels, charts, controls, exports and system-audit UI from gameplay, including workshop menus and help.
- Omitted internal state, observations, reports and measurement journals from ordinary snapshots before copying them. Saved records and authenticated development exports remain available.
- Kept the numerical solver, energy ownership, world-cycle stepping, finite limits and save behavior unchanged.
- Removed technical VREX material from normal NPC briefing selection and narrator context; the optional intent model cannot propose engineering actions.
- Verified that ordinary play advances hidden measurements and that off-screen development tests retain live state. See docs/VALIDATION.md for current results.

## 0.12.0 — VREX systems update

- Implemented source-bound finite RK4 Duffing oscillators, a modulated tether, passive load, paid bounded gain and an owned return channel. Integrated work counters and an uncorrected energy residual preserve accounting.
- Added particle-ID joins, motion/phase/amplitude/energy observations, distinct temporal clocks, wrapped rate estimates and a temporal offset comparator. Sampling and redepositing preserve measurement identity.
- Added bounded stimulus settings, workshop and inspector controls, graph perturbation/recovery, twenty-state extension and eight-drive limits. Actions use character/context/reputation checks.
- Added measured null, convergence, topology, detuning, seed, size, disabled-coupling and metered-duration tests. Bench runs retain live storage and resources; changed configurations mark earlier reports stale.
- Added persistent records and read-only export, same-cycle shutdown, paid restart, revision guards and import isolation. Updated active interface, source mapping and lore to systems terminology.
- Preserved supplied reference bytes and Blender/sprite assets. See docs/VALIDATION.md for results and limits.

## 0.11.0

- Read and visually reviewed the complete twelve-page VREX v3 systems reference. Retained its unchanged PDF, all twenty-two equation mappings, evidence classes, legacy candidate, aims, work packages and decision gates. Added seven registered resonance lore records.
- Added scoped workshop research audits with actual energy residuals, source/seed/field/operator/version/units, a bounded persistent journal and read-only JSON export. Cold, balanced and invalid ledgers remain distinct; unimplemented research gates stay Not Run.
- Integrated shared resonance into selected-workshop Look/Skill/Use actions: read, spectrum/mode tuning, paid excitation and checked quench. Each menu request retains the selected building ID and faction context.
- Unified physical prerequisites across local menus, the inspector and typed controls. Tuning, excitation and manual quenching require an adjacent maintained workshop. A live reservoir must be quenched before rebinding to another workshop.
- Replaced stale connection assumptions with the current power-link network. Reconcile source failures after utility wear and companion work in the same cycle. Shutdown retains source/settings, converts stored energy to heat and never restarts from repair alone.
- Added attributable optical ledgers without treating optical work as maintenance-contract proof. Preserved stale-revision refusal, archive-capacity observations and bounded long targets for constructed workshops.
- Preserved workshop drafts across polls and object selection, synchronized menu/selection controls, retained focus and native dropdown navigation. Field/seat/world changes clear old drafts.
- Passed 256 Python tests, including 17 new workshop cases and 10 research cases, and the full live HTTP/interface/native-canvas flow. The current source and sprite bank remain byte-identical to 0.10.0. Added an actual field/instrument repair-and-restart preview. Full browser layout, Windows, LAN and audible playback remain unverified.

## 0.10.0

- Recovered the small blue faceted projection JPEG, added an in-game reference link and adapted its cyan motif in the live particle instrument.
- Indexed all ten new references and recorded exact file identities, focused review coverage, duplicate paper exports and scientific/game boundaries.
- Added a finite optical reservoir with paid public input, material line response, decaying emission, heat, capacity and thermal/offline/manual controller quenching. Existing particle forces and kinetic measurements remain independent.
- Added adjacent workshop tuning through Light/context/standing checks, programmed alternating and boundary-modulated responses, a 48-cycle signal and a conserved optical energy ledger. Host save/reload retains these records; object imports cannot inject energy.
- Connected maintained source workshops to condition- and blocker-aware scene spill and bounded habitat growth/stress. Retained the existing pre-rendered body/scenery bake and alpha masks.
- Added five lore records and a map-wide resident resonance topic; the optional narrator receives current rig observations. Pending tuning selectors survive polls.
- Passed 229 Python cases plus live host/interface/native-canvas flows. Full browser/Windows/audio/LAN/local-model and human balance checks remain outside completed verification.

## 0.9.0

- Registered the available past and present design commentary in 32 status-bearing lore records, including alias and provisional-name handling. Added resident dialogue for void, particles, administration and the Great Web; optional narration receives actual ecology, active construction and percept measurements.
- Adapted the supplied Aurora particle model into saved individual IDs, pair interactions, resonance, formation references, form degradation/reactivation and owned sample transfers. Preserves particle mass and identity through radiant transformations instead of deleting constituents. Added field/single-particle export and an isolated fractal readout.
- Added tangible branching `void_null` text expeditions with Life-String protection, finite Immunix, contextual NullSurvey checks, strain, retained anchors and recorded returns usable after supplies run out. Baseline work and restricted administrative scopes remain host-validated.
- Raised the particle JSON request envelope from 64 KiB to 192 KiB while retaining ordinary request limits. Added validated paused-host Aurora/Rose imports with bounded numeric values, all-or-nothing batch validation, source-identity retention and duplicate rejection. Archive capacity refuses new materialization while preserving baseline exploration and existing return paths.
- Added persistent soil health, detritus, erosion and planted growth/wilt/decay. Care consumes real water/litter; suitable established growth restores cover and condition frames reflect dry gardens and impaired utilities.
- Added six physical construction blueprints with scrap escrow, foundation/frame/finishing stages, path-preserving placement, contributor records, storm exposure and single-refund cancellation. Completion registers a real node and network link. Repair-assigned companions approach and contribute during their existing work/rest cycles.
- Converted the larger drawing into nineteen selectable cartographic features with three confirmed anchors, marked interpretations, accessible source photograph and guarded existing-approach selection. Preserved approximate Africa/planetary framing without invented distances or monument dimensions.
- Added 34 physical regional practical fixtures and stronger surface response across 92 freshly rendered environment frames. Four lighting profiles range from druid jade/amber to cyber cyan/rose. Runtime spill follows actual fixture, condition, network and blocker state; display modes preserve alpha, shadows, picking and mechanics.
- Composed 1,152 checksum-pinned raw body frames with the new environment bake. Learned a shared v6 palette; current body RGB can differ, while body raw renders, geometry, registration and alpha remain preserved. Archived exact v5 source and atlas bytes.
- Verified 211 Python cases, live HTTP/interface expedition/import flow, native-canvas ecology/lighting/picking and independent repeat-render pixels. Corrected asynchronous preview decoding, mutable-source comparison panels and instrument canvas dimensions. Full browser layout, Windows launch, live audio/LAN and human balance remain unverified; see docs/VALIDATION.md.

## 0.8.0

- Inspected all 22 supplied Fallout 2 Mapper / Pixote prefab index sheets, including Walls-003 and Walls-004. Added a sheet-by-sheet reference audit with file identities and explicit implemented/future coverage.
- Refined original regional buildings with fitted cladding, material wear, window pane/hood detail, roof repairs, counter boards, wrapping, shelter repairs and service fittings. Eroded platform edges and small apron rubble soften the original regular bases.
- Reworked regional rocks into irregular eroded masses and scree. Replaced oversized ground scatter with finer periodic granular relief and small regional details.
- Added four regional path textures over the existing authoritative path tiles. Clipped hexes share one global pattern origin; cached patterns avoid constructing them for every tile and redraw. Earlier styles retain their prior fallback.
- Newly rendered 92 environment/ground frames, composed with 1,152 verified unchanged body frames: 46 source models, 1,244 raw frames, 120 indexed PNG atlases and 132 game entries. The inherited palette keeps all body/treatment PNG bytes identical to 0.7.
- Preserved the complete 0.7 source, scripts, manifest, receipts and previews. Body dependency fingerprints include the area fill, all supported material nodes, geometry and pose curves; receipts retain the actual archived body-source provenance.
- Added atomic image publication and a complete 408-image integrity check after regenerating an incomplete preview.
- Expanded registration, preservation, body-provenance, path and native-canvas checks. The HTTP smoke flow accepts a very short world journey that has already arrived before the repaint, while retaining exact destination and explicit-entry checks. See docs/VALIDATION.md for completed results and platform limits.

## 0.7.0

- Refined anatomical faces, eyelids, lips and fingers; replaced disconnected-looking leg and boot segments with tailored trousers and continuous, rounded leather footwear. Added material-specific wood grain, woven fabric, handled cloth, seams and practical architectural detail.
- Increased native body/scenery/ground cell dimensions by 50% on each axis. An inverse 2/3 drawing scale retains world placement and foot registration. The fixed camera, all eight actions, six facings, visual designations and mechanics remain intact.
- Added sixteen graded shadow-opacity slots inside the common 256-entry palette. Opaque colors occupy the remaining 239 entries; transparent index zero remains reserved. Palette treatments preserve every alpha value.
- The Detailed bank now uses its baked shadows without an extra oval placeholder under people, structures or obstacles. Earlier styles and missing-sprite fallbacks retain their previous presentation.
- Tuned Soft Phosphor to an 800 × 496 field buffer with less glow and scanline opacity. Labels and picking remain native; Sharp Pixels and CRT Off still bypass the display pass.
- Added an enlarged read-only view of the selected person's, building's or obstacle's actual current field appearance.
- Preserved the complete individual-v3 source, receipts and atlas bytes before the fresh fidelity bake. See docs/VALIDATION.md for verification and production limits.

## 0.6.0

- Replaced the shared traveler default with five original anatomical body families: Wayfarer, Archivist, Artisan, Mediator and Metal-kin. Each has all eight field actions in six facings, with distinct proportions, faces, clothing and costume equipment.
- Modeled four regional constructions for each of seven infrastructure functions, with rendered healthy/worn clips. Added regional solid obstacles and modeled floor relief: roots and leaf litter, street plates and cable scraps, broken clay and mineral shards.
- Baked 1,240 raw Blender frames from 42 source models. Exported 116 indexed PNGs and 128 game entries in one 256-entry palette. The 74 additional tone atlases are palette treatments, not additional meshes; alpha pixels and registration remain identical.
- Added stable seed/actor-ID visual designation, sector-qualified structure identity and a validated rendered presentation choice in comprehensive creation. Old templates use Automatic; changes to stats, pronouns, travel or recruitment do not change the chosen body except an explicit creation edit.
- Drawing, bounds, alpha picking and occlusion now resolve the same selected variant and current condition frame. Earlier art banks retain role/function fallbacks. Decorative costume gear grants no equipment, resources or authority.
- Preserved the original and grounded-v2 source recipes and atlas bytes. Added independent model render shards with strict source/settings/coverage checks before merging.
- Expanded scenery cells to 192 × 224 transparent margins while retaining 32 pixels per world unit, unchanged foot offsets and collision cells. Corrected market wear hidden behind its counter. Body reuse retains exact archived source/renderer provenance and a dependency comparison.
- Bounded sprite loading to six concurrent decodes across art banks while sharing cached URLs. This removes the connection-queue delays caused by requesting the expanded bank all at once; failed decodes release their slots and report the missing asset.
- Expanded verification for save migration, stable identity, all profile/region registrations, silhouettes, tone alpha, rendered wear and native field picking. See `docs/VALIDATION.md` for completed results and platform limits.

## 0.5.0

- Documented hidden local hexes, default one-AP steps, actual route-cost counting, cube-distance range checks, line of sight, mapped interaction distances and the separate continuous overworld.
- Rebuilt all 399 default 3D sprite frames with grounded brown/olive/gray surfaces, broad weathering, dull metal, warm neutral lighting and restrained biolight. The current set uses a separately locked v2 palette.
- Preserved the original 3D source, recipe and indexed atlas bytes as Original 3D / Archive; material-prefab and vector styles also remain selectable. Camera origins, clips, scales and projection retain their original registration.
- Added selectable Soft Phosphor and Sharp Pixels profiles. CRT Off fully bypasses the field-only compositor; text and selection outlines are painted afterward, while picking/geometry remain native. Buffers are reused; motion and storage fallbacks remain supported.
- Fixed HTTP serving for the existing audio module and added routes for display and archived art. The interface check now fetches every advertised script from the real server.
- Fixed a palette-learning variable collision that blocked explicit palette rebuilds; a regression verifies opaque source-color selection.
- Added original-pack integrity, registration and native display checks, with 150 Python tests and expanded real-HTTP/native-canvas validation. Browser layout and Windows launch remain unverified.
- Added an art/display guide with checked historical references and an explicit sculptural portrait production plan. Portrait atlases, voice acting and lip sync are future assets.

## 0.4.0

- Added Move/Interact/Target modes, right-click cycling, one-click movement, default Look/Talk, held object actions and keyboard/touch alternatives.
- Added sensory registered observations with Perception/context/standing checks. Look spends no AP or supplies, preserves journeys and remains available in combat and labelled remote observation.
- Added read-only target-bound Look/Use/Item/Skill catalogues with training, difficulty, costs and blocked reasons. Mapped resident dialogue verifies the selected source character.
- Added alpha-aware picking, sampled prop/character occlusion, faded click-through, discovery controls and separated labels. Collision and line of sight remain authoritative.
- Added voluntary companion make-room requests: one free adjacent physical step and one companion energy after a contextual Community check.
- Added opt-in original procedural audio cues with short envelopes, bounded panning and cleanup. New pages start muted.
- Verified 147 Python tests and expanded real-HTTP/interface, native sprite-pixel and mocked audio-node checks. Live browser, touch and sound testing remain outstanding; see `docs/LOCAL-INTERACTION-GUIDE.md`.

## 0.3.0

- Added original editable 3D meshes, procedural worn materials, a fixed orthographic camera and world-space sunlight. The 31.33° elevation matches the local field's 0.52 ground compression.
- Baked 399 Blender Cycles frames: six directions of eight traveler/construct actions, seven infrastructure families, rocks and four ground relief samples. Fixed cell dimensions and projected origins replace per-frame foot recentering in this style.
- Exported fourteen indexed PNG atlases with one locked 256-entry palette, including transparent index zero, RGB dithering and spatially fixed alpha coverage.
- Added Pre-rendered / Palette graphics as the new-client default. Material prefabs and original vectors remain selectable; each raster style has its own manifest and image bank.
- Included the editable `.blend`, pose keyframes, source catalog, render/export commands and a tool that rerenders artist-edited geometry without rebuilding it.
- Added asset registration/color checks and expanded the real-HTTP/native-canvas flow to decode and switch all three styles. Validation details are recorded in `docs/3D-SPRITE-PIPELINE.md`.

# Rose 0.2.1

- Repaired twelve quality-of-life and assurance findings. Recovery/withdrawal clear obsolete journeys; resume validates the route from the actual sector; opening the active world map preserves travel.
- Isolated automatic-update faults per world, exposed a recovery notice, and made failed SQLite writes roll back their transaction.
- Serialized polling, rejected stale/session-mismatched responses, canceled local routes on disconnect, and reset view motion/selection per room and seat. An already submitted action can still finish on the host.
- Preserved open NPC records, unsubmitted task/supply choices, menu nodes and keyboard focus during refresh. Invalid character templates retain the current draft.
- Added read-only combat prerequisites to snapshots and contextual control feedback for turns, AP, range, equipment, care and physical approaches. Busy unlock preserves those restrictions.
- Handled blocked storage, corrupt sessions, unreadable responses and timeout fallback; retained input after failed requests. Separated travel announcements from frequent coordinates and clarified vital-meter direction/care thresholds.
- Verified 124 Python tests and expanded real-HTTP/DOM/native-canvas checks. See `docs/QUALITY-AND-ASSURANCE-AUDIT.md` for evidence and live validation still required.

## 0.2.0

- Separated continuous overworld travel from bodily isometric hex movement. Click any accessible land point, including unexplored ground; named locations and numeric points use the same host-authoritative journey.
- Added fractional world position, weighted eight-way routing, exact stops, redirection, terrain time, survival interruption, encounter entry, onward-route retention and explicit local entry at arrival.
- Added per-player discovery, visited return destinations and a separate converted-drawing cartography overlay.
- Integrated original CRT material sprites: nine environment prefabs, four regional ground materials, 24 directional walk frames and 36 action poses. Preserved the original vector style, source, manifest and preview.
- Added an audit mapping the two supplied Fallout PDFs to implemented controls, inherited RPG systems and remaining production work.
- Verified 114 Python tests, real-HTTP interface behavior, all sprite/texture loads and both native canvas views. Full browser layout and Windows launch remain unverified.

## 0.1.0

First separate engine foundation for the third game, Rose, derived from Stem 0.3.

- Added nineteen validated framework variables, three new-world generation profiles and saved rule copies.
- Added seeded structure placement, regional prefab materials, connected utility networks, finite public stores, production, consumption, shortfalls, wear, repairs and maintenance agreements.
- Added persistent local axial-hex scenes, collision, occupancy, physical approaches, NPC following and autonomous structure work.
- Added same-scene AP combat, initiative, range, line of sight, cover, guard support, care, physical withdrawal and once-only encounter resolution.
- Added a CRT field interface with original finite vector poses and a replaceable PNG/WebP sprite manifest.
- Retained source-world geography, the accessible original map photographs, comprehensive character creation, transparent checks, dialogue history, survival and up to two companion agreements.
- Added public blueprint export, an offline generation command, a 28-site example and configuration/extension documentation.
- Verified 94 Python tests, the real-HTTP interface flow, exact blueprint reuse and native canvas drawing. Full browser layout, Windows launch and live model inference remain unverified.
