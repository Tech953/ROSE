# Engine fidelity baseline

Added 9 December 2026. This slice pins the field that the shipped **Balanced survey** `Rose-project` builds before any seat joins. Later engine work can then prove that it did not move the baseline, or name the field that moved on purpose.

## What it pins

The reference project is the published `balanced-survey` starter: seed `rose-balanced-survey`, profile `balanced` and all 23 resolved variables. `rose/fidelity.py` builds it with `world.new_world`, visits the spawn and all 28 named landmarks, and records:

- the 37 × 25 atlas grid: terrain, passability, region, travel cost and landmark;
- the spawn route and each landmark route from the spawn;
- each site's full generated cell, public works and 127-tile local scene, including landmark descriptions, palettes and prepared visual fields;
- the full starting actor records, including their generated biographies.

The spawn is also the THORNS landmark at `(-10, 3)`, so the 29 site records cover 28 unique cells under two names. The fixture `rose/tests/fidelity-baseline.json` stores one count and one SHA-256 for each of the 118 sections. It stores the project document too. It does not store a save.

## Run it

```sh
cd rose
python3 -m unittest discover -s tests -p 'test_fidelity_baseline.py'
python3 tools/fidelity_baseline.py
```

The test rebuilds the field twice and asserts that the two records are equal. It then compares the current field to the fixture. A mismatch names the changed sections in a stable order, for example `landmark:gale:scene: changed (pinned 127, current 126)`, with short hashes. A fixture whose overall hash, format or version does not match its own sections is refused. The tool prints one line when the baseline matches.

## Update the baseline

Update only after you verify that an engine change is intended:

```sh
python3 tools/fidelity_baseline.py --write
git diff tests/fidelity-baseline.json
```

Review the section names and counts, not only the overall hash. Commit the fixture with the engine change that moved it.

## Boundaries

- The baseline is the generated field, not a player's save. Seats, tokens, inventory, turns and repairs are outside it.
- It does not compare rendered pixels or browser output. It hashes the generated starting records, so an intended change to a generated actor biography, landmark description, scene palette or prepared visual field also moves the fixture.
- It does not connect the continental survey to the atlas. `Rose-survey` remains display-only.
- It contains no random timing, no host state and no network input, so the same project must rebuild the same record on every run. The test proves that for every run.
