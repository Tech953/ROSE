# Project creation templates and formats

Added 4 December 2026. This guide covers the **Rose-project v1** creation template, the new-world template menu and the host path that creates a world from one. It changes no saved world, simulation rule or prepared asset.

## Three separate formats

| Format | Written by | Carries | Never carries |
| --- | --- | --- | --- |
| `Rose-character` v3 (imports Rose/Stem v2–v3, THORNS v1) | **COMPREHENSIVE CHARACTER CREATION → EXPORT TEMPLATE** | One character creation record with an optional starting perk that meets its listed requirement | Possessions, credentials, XP, world state |
| `Rose-project` v1 (new) | **NEW WORLD → EXPORT PROJECT TEMPLATE** | Seed, generation profile, all twenty-three variables and the current creation record | An existing world save, seat tokens, earned progress |
| `Rose-infrastructure-blueprint` v1 | **EXPORT INFRASTRUCTURE** | Seed, rules, local tiles and public works of a running world | Session tokens and character records |

A project template is the *new-field* counterpart of a character template: it describes a field you can create, not one you have already played.

## The new-world menu

The engine menu's **NEW PROJECT** path holds the **NEW WORLD / PROJECT TEMPLATES AND INFRASTRUCTURE** panel. **SAVED PROJECT** offers the recorded room, a saved session and the stored project and character drafts instead of the template panel. The panel adds:

- **Starter project** — the menu published by the host (`GET /catalog` → `engine.projects`).
- **APPLY TEMPLATE** — fills the project name, seed, generation profile, all twenty-three variables and, when present, the character creation fields. Nothing is created until **ENTER THE FIELD** is submitted, so every value can be reviewed or edited first.
- **SAVE PROJECT DRAFT / LOAD PROJECT DRAFT** — a browser `localStorage` draft. Storage failure is reported and never blocks play.
- **EXPORT PROJECT TEMPLATE** — downloads `Rose-project.json` built from the visible fields.
- **Import Rose project template** — accepts `.json` up to 64 KiB.

Applying a starter or a file never starts a world, spends supplies or changes an existing save.

## Starter projects

| Id | Label | Seed | Profile | Additional variables |
| --- | --- | --- | --- | --- |
| `balanced-survey` | Balanced survey | `rose-balanced-survey` | balanced | none |
| `frontier-crossing` | Frontier crossing | `rose-frontier-crossing` | frontier | none |
| `settlement-works` | Settlement works | `rose-settlement-works` | settlement | none |
| `quiet-study` | Quiet study | `rose-quiet-study` | balanced | population 4, hostility 6, infrastructure density 35, trigger distance 1 |
| `hazard-frontier` | Hazard frontier | `rose-hazard-frontier` | frontier | starting condition 38, hostility 60, trigger distance 3 |

A starter uses a fixed seed, so applying it twice produces the same initial layout. Change the seed field for a fresh field with the same settings.

## Format

```json
{
  "format": "Rose-project",
  "version": 1,
  "name": "Frontier crossing",
  "description": "Thin public works, few residents and longer walks between maintained places.",
  "seed": "rose-frontier-crossing",
  "profile": "frontier",
  "rules": { "schema": 1, "generation": {}, "infrastructure": {}, "combat": {} },
  "character": {}
}
```

| Field | Rule |
| --- | --- |
| `format` | Must be exactly `Rose-project`. |
| `version` | Integer `1`. Booleans are rejected. |
| `name` | 1–80 printable characters after trimming. Required. |
| `description` | 0–400 printable characters. |
| `seed` | 0–80 printable characters. An empty seed lets the host choose one. |
| `profile` | `balanced`, `frontier` or `settlement`. |
| `rules` | Rose engine schema 1. Partial groups are allowed; unknown variables, unknown groups, booleans and out-of-range integers are rejected. Explicit values win over profile defaults. |
| `character` | Optional character creation record, validated exactly like a character template. |

Unknown top-level keys are refused, so a forged field such as `permissions` or `inventory` is never silently dropped.

Export always writes the fully resolved rules (all twenty-three variables), so a shared template reproduces its field independently of the host's own `rules.json` defaults.

## Host creation path

`POST /api` with `op: "create"` accepts either the usual `seed`/`profile`/`rules` fields or one validated `project` document:

```sh
curl -s http://localhost:8778/api -H 'Content-Type: application/json' \
  -d '{"op":"create","name":"Scout","build":"NanoClad Scout","project":'"$(cat Rose-project.json)"'}'
```

The host validates the document again, then uses its seed, profile and rules, and its character record when the request supplies none. Sending a project together with `seed`, `profile` or `rules` is refused rather than silently preferring one side. An invalid project creates no world.

## Rejection and draft retention

An imported file is checked before any field changes:

- format, version, name, description, seed, profile and every variable against the displayed bounds;
- unknown fields and non-object character records;
- files above 64 KiB.

A rejected import leaves the previous project draft untouched and states the reason in the panel's status line. Character fields retain their own rollback rule from character-template import.

## Verification

```sh
python3 -m unittest discover -s tests -v -p 'test_projects.py'
node tests/ui-smoke.cjs --core
```

`tests/test_projects.py` covers every starter document, JSON round trips, forged and oversized imports, character validation and the `op: "create"` path including the mixed-request refusal. `tests/ui-projects.cjs` runs inside the real HTTP interface flow and covers the published menu, starter apply, export shape, four rejected imports with draft retention, the 64 KiB limit, a valid import with creation choices and the browser draft round trip.

## Limits

- A template transfers creation choices only; it never imports a world, a seat, resources or reputation.
- The menu is data from the host: a client renders whatever `engine.projects` lists and never invents a profile or variable.
- The interface checks are modeled semantic DOM over the real host, not a full browser layout test.
