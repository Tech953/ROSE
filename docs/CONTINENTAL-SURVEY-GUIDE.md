# Rose 0.9 — Converted continental survey

The larger `01-10154.jpg` is converted into selectable canvas cartography, rather than displayed only as a reference photograph. Open **World Map → Continental Percept / Larger Drawing**. Select a feature with the keyboard selector or the map to read its origin and confidence. The original photograph remains available beside the converted view.

Nineteen registered features represent three confirmed regional anchors and sixteen interpreted forest, built-form, ridge, water, channel and monument features. Coordinates are normalized to the supplied 1152 × 1536 photograph. The drawn paper contour is retained. Image-up follows the photograph; no rotation is silently presented as geographic north.

| Confirmed anchor | Author's location | Existing prototype connection |
| --- | --- | --- |
| ENACT_HILLS | Upper left | Selects the established `foothills` approach, FOOTHILL CUSP. Travel still requires the route button and normal checks. |
| RED>GATE> | Lower right; supplied as `red<gate<` | Selects the `red_gate` observation-line approach. It does not unlock restricted interior access. |
| PLATEAU<SCARLET< | Lower right; supplied as `scarlet>plateau>` | Preserved as a confirmed continental anchor; no invented route or prototype coordinates. |

The remaining labels describe interpreted drawing forms, rather than asserting new canonical towns, routes or species. Spiral and fork motifs remain symbolic monuments. Possible arcane shell/mollusk relationships from the later voice commentary remain hypotheses; the drawing alone does not establish their origin.

## Scale and continuity

Africa is retained as the closest approximate size comparison. The environment is perceived against the square coverage of a planet, through an infi-particulate meta-expansion percept. Monument sizes defy comprehension. The survey contains no metric transform, GPS projection, exact area or distance conversion. Symbol size cannot be read as monument height or footprint.

The author's `void_space inhibit` phrasing describes perceptual limits of the reference. Later commentary explicitly makes `void_null` tangible and traversable. Blank cartography therefore means unmapped information, rather than a new physical prohibition. Rose provides a prepared branching `void_null` text expedition separately from baseline atlas routes; the larger drawing does not grant extra permissions or unlimited runtime storage.

The existing travel atlas remains a finite 37 × 25 survey with named destinations and continuous selection of accessible land points. The larger map is a converted source survey layered into that interface. It is not silently stretched over the prototype grid. Only the two explicit approach links connect the maps, and selecting one prepares a destination without moving the player, revealing a place or spending a turn.

Mezzes and the southern expansion described in the commentary remain recorded lore awaiting their southern map. No southern metropolis geometry is fabricated in this release.

## Source and extension

`reference/maps/continental-reference.jpg` retains the supplied photograph. `static/continental-survey.json` stores nineteen normalized feature geometries, confidence, descriptions, scale language and approach links. `static/survey.js` draws the converted view and feature highlighting, and validates a local Rose-survey import for display only. The exported `Rose-continental-survey.png` is actual native-canvas output from these records.

New canonical labels and routes can be assigned to traced features without repainting the source image. An eventual continent-to-world projection needs explicit landmarks, passability and a chosen scale model; it should not infer exact distances from this symbolic photograph.

## Load an exported survey in the game

Open **World Map → Continental Percept / Larger Drawing → Load exported Rose-survey** and choose the `Rose-survey.json` downloaded by the trace page. The browser validates the whole document with the v1 bounds: 4 MiB at most, 1–200 features, normalized geometry, no unknown fields, no metric transform and approach links that exist in the served landmark register. A refused file states its reason and leaves the current map in place. The trace page keeps its smaller 1 MiB import limit; the game import follows the authoritative format limit in `rose/survey.py`.

An imported document replaces the continental view in browser memory only. It adds no route, selects no destination, spends no turn and changes no saved world. Its recorded approach links appear in the feature description as not applied, even when they name an established landmark. The panel draws the normalized geometry and printed-page contour; it does not load or upload the source photograph. Reload the page to restore the supplied drawing.

## Trace and export the drawing

Open **World Map → Continental Percept / Larger Drawing → Trace / export Rose-survey**, or `http://localhost:8778/survey-trace.html`. The local page loads the supplied photograph and converts the existing nineteen-feature schema 1 record into a Rose-survey v1 document in browser memory.

| Tool | Action |
| --- | --- |
| **SELECT** | Click a feature's vertex to select it. |
| **ADD POLYGON** | Click 3–64 vertices around a form, then **CLOSE POLYGON**. Polygons close automatically. |
| **ADD POINT** | Click once to add a point feature. |
| **SET PAPER CORNERS** | Click the four printed-page corners in order. They outline the page; they do not transform the drawing. |
| **UNDO VERTEX / CANCEL** | Remove the last pending vertex, or clear the pending trace. |
| **DELETE FEATURE** | Remove the selected feature from the working document. |
| **VALIDATE AND EXPORT** | Check the whole document and download `Rose-survey.json`. |
| **Import Rose-survey JSON** | Validate a file up to 1 MiB and replace the working document. |
| **RELOAD SUPPLIED TRACE** | Discard unexported edits and rebuild the supplied nineteen-feature record. |

The feature panel edits the selected feature's name, kind, confidence, description and supplied aliases. Only an anchor offers an **established approach**; the choices come from the playable atlas, so the page cannot invent a destination. New traces start as `Untitled polygon N` or `Untitled point N` and must be named before export.

Nothing is uploaded and nothing is written to the host. Exporting a survey creates no route, unlocks no destination, spends no turn and changes no saved world. The page is the first bounded slice: it has no automatic image interpretation, freehand brush, vertex dragging, colour segmentation or projection into sector coordinates.

## Rose-survey v1

```json
{
  "format": "Rose-survey",
  "version": 1,
  "title": "Continental percept / ENACT to RED",
  "source": "User-supplied 01-10154.jpg and subsequent scale clarifications",
  "drawing": {
    "url": "/continental-reference.jpg",
    "width": 1152,
    "height": 1536,
    "paper_corners": [[103, 98], [1045, 103], [1118, 1431], [63, 1448]]
  },
  "coordinates": "Normalized source-image coordinates; image-up follows the supplied photograph. No geographic projection, GPS or metric scale.",
  "scale": {
    "comparison": "Africa is the closest approximate size comparison supplied by the author.",
    "planetary_context": "The environment is perceived against the square coverage of the planet; this is not an exact area measurement.",
    "percept": "infi-particulate meta-expansion percept",
    "boundary": "void_space inhibit",
    "monuments": "Monument sizes defy comprehension; icon size is symbolic, not physical.",
    "metric_transform": null
  },
  "travel": "Only named approach links select an existing destination. Other inferred features do not create routes or unlock destinations.",
  "features": [
    {
      "id": "enact-hills",
      "name": "ENACT_HILLS",
      "geometry": "point",
      "kind": "anchor",
      "confidence": "user-confirmed upper-left region",
      "description": "Upper-left regional anchor, confirmed by the supplied map description. Select its established FOOTHILL CUSP approach in the route atlas. This does not establish a continent-to-sector coordinate transform.",
      "points": [[0.27951, 0.12044]],
      "approach_landmark": "foothills"
    }
  ]
}
```

| Field | Rule |
| --- | --- |
| `format`, `version` | Exactly `Rose-survey`, integer `1`. Booleans are rejected. |
| `title` | 1–120 printable characters. |
| `source` | 0–300 printable characters. |
| `drawing.url` | Local absolute path on this host, such as `/continental-reference.jpg`; remote URLs and `..` segments are refused. |
| `drawing.width`, `drawing.height` | Integers 1–20,000 source pixels. |
| `drawing.paper_corners` | Exactly four `[x, y]` pixel pairs inside the drawing that enclose an area. |
| `coordinates` | 1–400 printable characters describing the coordinate model. |
| `scale` | Optional prose fields limited to 400 characters each. `metric_transform` must be `null` or omitted; a survey cannot claim a metric transform. |
| `travel` | 1–400 printable characters stating what the survey can and cannot connect. |
| `features` | 1–200 objects. |
| `features[].id` | Lowercase letters, digits and single hyphens; starts with a letter or digit; unique; at most 64 characters. |
| `features[].name` / `confidence` / `description` | 1–80 / 1–120 / 0–400 printable characters. |
| `features[].geometry` | `polygon` or `point`. |
| `features[].points` | Normalized `[x, y]` numbers from 0 to 1. A point has exactly one; a polygon has 3–64. A repeated adjacent vertex, or a polygon repeating its first vertex at the end, is refused. |
| `features[].kind` | `forest`, `settlement`, `ridge`, `water`, `channel`, `anchor` or `monument`. |
| `features[].approach_landmark` | Optional, anchors only, and must name an existing playable landmark. |
| `features[].aliases` | Optional list of at most eight non-empty strings, 1–80 characters each, without duplicates. |

Unknown fields are refused at every level, so a forged `route`, `permissions` or `inventory` field is never silently dropped. One browser module, `rose/static/survey-format.js`, performs these v1 checks for both the game panel and the trace page before import or export; each page loads it before its own script. `rose/survey.py` is the authoritative validator.

## Command line

```sh
cd rose
python3 tools/survey.py validate Rose-survey.json
python3 tools/survey.py convert static/continental-survey.json --output Rose-survey.json
```

The conversion preserves all nineteen supplied features, their normalized geometry, confidence, descriptions, aliases and two established approach links. It changes no playable atlas, route or saved world.

## Verification

```sh
cd rose
python3 -m unittest discover -s tests -p 'test_survey.py'
node tests/ui-survey-trace.cjs && node tests/ui-survey-import.cjs
```

`test_survey.py` covers the conversion of the supplied drawing, JSON round trips, every format bound, forged fields, the CLI, the served page, scripts and approach register, the trace page/script contract, the game page/script contract, the game import limits, the 4 MiB file refusal, and the shared format module's order on both pages. `ui-survey-trace.cjs` loads the shared format module and the trace module without a browser, checks the same validation and legacy conversion, and asserts that the trace uses the shared check. `ui-survey-import.cjs` loads a real exported document, checks the 4 MiB and 200-feature limits, checks that a refused file leaves the current map in place, checks that an approach-bearing import waits for the landmark register, and checks that imported `red_gate` and `enact-hills` links never reach the route callback. The modelled checks do not exercise the native file picker. A packaged-Chromium exercise of the trace page selected a feature by a canvas vertex click, traced a polygon and a point, set four paper corners, exported, and re-imported the result at 1440 pixels wide. The layout at 760 and 390 pixels wide had no clipping or horizontal overflow, and the console had no error. The browser's file-save step was suppressed, and the exported JSON was captured for re-import. Run the two `.cjs` checks with Node, or with the bundled Bun runtime when Node is not installed.
