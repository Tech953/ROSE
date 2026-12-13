# AGENTS.md — Rose (ROSE.engine)

## What this is

Rose 0.19.0 is a saved, complete game project: a Python host (`rose/server.py`) plus a browser UI. It is the third step in the series Thorns → Stem → Rose. It is a standalone game-building engine — not part of Black_Sakura_Project or Ch-IO, and it has no Rebecca feature or reference. Do not add one.

Play locally (Python 3.10+):

```sh
cd rose
python3 server.py
```

Open http://localhost:8778 and keep the server running. See `rose/README.md` for platform and multiplayer details.

## Layout

- `rose/` — every file from `Rose-Engine.zip`, preserved byte for byte. This is the engine: `server.py`, `engine.py`, `adventure.py`, `characters.py`, `generation.py`, `infrastructure.py`, `rules.json`, `static/`, `examples/`, and more.
- `docs/` — indexed guides, audits, and retained validation records (start at `docs/README.md`). Key guides: `docs/ENGINE-GUIDE.md`, `docs/PROJECT-README.md`, `docs/QUALITY-AND-ASSURANCE-AUDIT.md`, `docs/CHANGELOG.md`.
- `docs/shared/` — printable character sheet, creature/stat guide, encounter toolkit.
- `physics-lab/` — the separately developed browser physics lab, with its own tests and hosting manifest. Run it with `cd physics-lab/dist && python3 -m http.server 8780`, then open http://localhost:8780. Validate it with `node tests/validate.mjs` from `physics-lab/`. The lab and the main game are separate saved implementations — including the lab here does not claim completed Rose 0.20 integration.
- `reference-files/` — reference material.
- `upload-manifest.json` — source versions, coverage, and file checksums for the saved 0.19.0 package.

## Working rules

- Preserve the saved implementation. Historical audits keep their original dates and verification limits. Do not rewrite history or re-date audit records.
- Validation culture: this project keeps tests and validation records. New features ship with tests, and you run the relevant validation before reporting work done (for the physics lab: `node tests/validate.mjs`).
- Rock-push safeguard: a rock push must never block the only route through an area. If a change could seal the only path, stop and say so.
- Do not start RadiantAI implementation. That work begins only when the owner says it is ready.
- Do not add Rebecca content or references. Rose has none.
- Do not invent lore. Thorns/Stem lore lives in the reference materials; use what is there, and flag anything that is missing instead of filling it in.
- Inspiration (form, not copying): Creation Engine, No Man's Sky (generation), Fallout / Cyberpunk / Shadowrun (RPG), Pillars of Eternity.

## Current focus

UI, menu, and project-creation templates and formats: a versioned project-creation template format with a new-world template menu, plus tests and docs. Keep templates versioned, keep the menu wired to real template files, and document the format.

## How to finish work here

- Work in this repo and commit with a clear message describing what changed and why.
- Push your branch and open a pull request. `main` enforces all five required checks for administrators too, so a direct push is rejected; the pull request must pass the five checks in `.github/workflows/lore-checks.yml` before it can merge. The owner verifies landed commits against the spec. If you are working in a cloud sandbox, work left in the sandbox is not landed; push it.
- Report what changed, what tests/validation you ran and their result, and what still blocks you. Do not mark work done on a green audit alone.
- Do not publish, tag, release, or build a distributable.
