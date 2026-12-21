<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Stage 04 handback

Commit: 610567e (code + tests + screenshots, Stage 04 review fixes) + this handback commit   Branch: main   CI run: https://github.com/bryncou/plinth/actions/runs/50787788261 — green on ubuntu-latest, windows-latest, macos-15

## Acceptance criteria

| # | Criterion | Status (MET / PARTIAL / NOT MET) | Evidence (test name, output excerpt, screenshot path, number) |
|---|---|---|---|
| 1 | Dropping a finish onto a part changes **only that part**, or only the slot under the cursor for multi-slot parts. Automated test that simulates the drop operator with a hit location. GUI check with a GIF or screenshot sequence. | MET | `tests/blender/test_11_library_rules.py::test_library_rules_probe` → `tests/blender/scripts/probe_library.py::check_drops`: `plinth.drop_finish(asset="plastic_white_gloss", object_name="Part A")` changes Part A only (Part B untouched, Part A gets `plinth_finish_locked=True`); `drop_finish(asset="aluminium_bead_blast", use_hit_location=True, hit_location=…)` with the hit point on a face of slot 2 of a 3-slot cube leaves `['Slot0', 'Slot1', 'Bead-blasted Aluminium']`. Depsgraph: after `drop_finish` the evaluated object has the new material (`evaluated_a.data.materials[0].get("plinth_finish_id") == "plastic_white_gloss"` and `evaluated_a.material_slots[0].material.name == part_a.data.materials[0].name`), for single-slot and for the 3-slot hit-location drop (`LIBRARY_DROPS_EVAL_OK White Gloss Plastic`). Unit: `tests/unit/test_stage04_library.py::test_drop_on_part_replaces_only_that_slot`. GUI: `tests/blender/gui/gui_stage04.py::s_drop_part` drags the `plastic_red_gloss` tile from the panel onto Housing Cover → `DROP1_HIT Housing Cover face 10` / `DROP_PART_ONLY_OK Housing Cover Red Gloss Plastic toast 'Dropped: Red Gloss Plastic'`, and asserts the other 11 parts kept their slots. The centre **RENDERED** view shows the product (`VIEW_AFTER_FRAME RENDERED location [0.0, 0.0, 0.045] distance 0.492 product_px {'width': 511.6, 'height': 188.0}`) and the before/after pair differs in the rendered viewport: `DROP_PART_VIEW_DIFF {"changed": 159842, "viewport_px": 2515344, ...}`. `perform_drop` now calls `part.data.update_tag()`, `part.update_tag()`, `assigned.update_tag()`, `view_layer.update()` and `area.tag_redraw()` so the dropped finish appears live. Screenshots `handback/img/STAGE-04/drop_part_before.png` → `handback/img/STAGE-04/drop_part.png` (panel: search `plastic_red_gloss`, thumbnail selected, toast in the status line). |
| 2 | Shift-drop changes all parts sharing the finish, and Alt-drop makes it unique. Test. | MET | `probe_library.py::check_drops`: `drop_finish(asset="plastic_black_matte", object_name="Part A", mode="linked")` changes Part A **and** Part B (both were `plastic_white_gloss`) and leaves Part C's `Slot0`; `drop_finish(asset="plastic_red_gloss", object_name="Part B", mode="unique")` gives Part B a private `Red Gloss Plastic (unique)` with `plinth_unique_copy=True`, `Red Gloss Plastic` still exists, exactly one unique copy. → `LIBRARY_DROPS_OK ['White Gloss Plastic'] Red Gloss Plastic (unique)`. Unit: `test_shift_drop_is_linked_across_every_part_using_that_finish`, `test_alt_drop_makes_a_unique_copy_for_that_part_only`, `test_modifier_mode_shift_alt_and_both`. GUI: `SHIFT_DROP Insert face 5` → `SHIFT_LINKED_OK Bracket+Insert -> white gloss, else untouched toast 'Dropped on 2 parts: White Gloss Plastic'`; `ALT_DROP Housing Base face 2 {"name": "Yellow Gloss Plastic (unique)", "finish_id": "plastic_yellow_gloss", …, "unique": true}` → `ALT_UNIQUE_OK`. Rendered viewport before/after diffs: `DROP_SHIFT_VIEW_DIFF {"changed": 108063, ...}`, `DROP_ALT_VIEW_DIFF {"changed": 160387, ...}`. Screenshots `handback/img/STAGE-04/drop_shift_before.png` → `drop_shift.png` and `drop_alt_before.png` → `drop_alt.png`. |
| 3 | **No duplicates.** Dropping the same finish 10 times leaves exactly 1 material with that `plinth_finish_id`. Test. | MET | `probe_library.py::check_drops`: 10× `drop_finish(asset="plastic_white_gloss", object_name="Part A")` → materials with `plinth_finish_id == "plastic_white_gloss"` == `['White Gloss Plastic']` (printed as `LIBRARY_DROPS_OK ['White Gloss Plastic'] …`). Foreign (non-Plinth) material asset dropped 5× → `LIBRARY_FOREIGN_OK ['Stock Vinyl'] dropped 5x once; rule target applied` (reuse keyed by asset library + asset name). |
| 4 | One undo step per drop. Test using undo history length, or verified manually in the GUI. Explain which. | MET | **Verified in the GUI**, not by history length: the undo stack belongs to a GUI session (the headless `-b` suite has no window to undo in) and Blender exposes no undo-history length to Python. `tests/blender/gui/gui_stage04.py::s_undo_redo`: a real drag-drop from the panel onto Housing Cover (`Red Gloss Plastic` → `Blue Satin Plastic`), then **one** `bpy.ops.ed.undo` → `UNDO_RESULT {'FINISHED'} [{"name": "Red Gloss Plastic", …}]` / `UNDO_OK a single undo reverts the whole drop`, then `bpy.ops.ed.redo` → `REDO_RESULT … Blue Satin Plastic` / `REDO_OK`. Alt-drop undo (review should-fix 6) is tested in the same step: `ALT_UNDO_DROP [Blue Satin Plastic] -> [Yellow Gloss Plastic (unique).001]`, then one `bpy.ops.ed.undo` → `ALT_UNDO_RESULT {'FINISHED'} [{"name": "Blue Satin Plastic", "finish_id": "plastic_blue_satin", …}] orphan_unique_copies ['Yellow Gloss Plastic (unique)']` (the orphan/other unique copy is acceptable) → `ALT_UNDO_OK one undo restores the previous finish on the part after an Alt-drop`, `GUI_DONE`. `core/drops.py::perform_drop` calls `push_undo()` once at the end of the whole drop; `plinth.drop_finish` / `plinth.pick_finish` no longer declare their own `UNDO` flag (that gave two steps). |
| 5 | **Finish Rules on `assembly_colours.step`** (Stage 02 data): with the default rules, the expected mapping in `tests/data/expected_rules.json` is reproduced exactly. Manual overrides survive "Apply rules now". Test. | MET | `probe_library.py::check_rules`: imports `tests/data/assembly_colours.step` with `apply_rules=True` and asserts the assignments list `== expected["expected_assignments"]` (part, slot, `cad_colour`, rule index, pattern, finish id and name) and that `expected_unchanged` parts still hold `CAD <hex>` slots → `LIBRARY_RULES_OK [('Bracket', 'aluminium_bead_blast'), ('Insert', 'aluminium_bead_blast')]`. The CAD colours are recorded per part at import (`plinth_cad_colours`, Face Plate `['#2980B9', '#27AE60', '#8E44AD']`) so rules re-run on stored CAD colours. Manual override: `drop_finish(plastic_red_gloss)` on Insert → `apply_rules_now()` → `skipped_locked == ['Bracket', 'Insert']`, `assigned == 0`; `apply_rules_now(force=True)` → `assigned == 2`, `unlocked == ['Bracket', 'Insert']`. Presets: `finish_rules_preset_add/set/add/remove` round trip; `plinth_rules_json` stored on the scene (10 default rules). Unit: `test_default_rules_reproduce_expected_rules_fixture`, `test_locked_parts_are_skipped_unless_forced`, `test_first_matching_rule_wins_and_order_matters`, `test_targets_finish_id_and_asset_reference`. GUI import with rules on: `RULES_REPORT {"assigned": 2, "assignments": [{"colour": "#7F8C8D", "finish_id": "aluminium_bead_blast", "material": "Bead-blasted Aluminium", "part": "Bracket", …}, {"colour": "#95A5A6", … "part": "Insert" …}]}`. Screenshot `handback/img/STAGE-04/rules.png` (Scene ▸ Finish Rules). |
| 6 | Colour matching uses ΔE (CIE76 or CIEDE2000) with tolerance, not exact hex. There are unit tests in `core/` with no bpy. | MET | `addon/plinth/core/colour.py` (Lab, CIE76, CIEDE2000, `#RRGGBB±ΔE` pattern parsing); `addon/plinth/core/rules.py` matches colour rules through `colour.match_colour_pattern`. `tests/unit/test_stage04_rules.py::test_ciede2000_matches_sharma_reference_pairs`, `test_cie76_is_euclidean_lab_distance`, `test_lab_round_trip_and_hex_delta_e`, `test_delta_e_matching_uses_tolerance_not_exact_hex` (near `#1A1A1A` inside tolerance matches, the same colour outside tolerance does not), `test_parse_colour_pattern_forms`. No bpy imported by `core/colour.py` / `core/rules.py`. |
| 7 | Library search returns results in under 100 ms for 60 assets, and thumbnails display. Screenshot `handback/img/STAGE-04/library.png`. | MET | `LIBRARY_REGISTERED 66 finishes; search 0.08 ms` (probe); GUI `SEARCH_TIMING 0.057 ms per search over 66 assets`; unit `tests/unit/test_stage04_library.py::test_search_matches_all_terms_best_first_and_is_fast_for_60_assets` (60-asset index, 100 ms budget). Previews: `probe_library.py::check_registration` asserts every one of the 66 finishes has a valid 256×256 preview image with ≥16 quantised colours and luminance variance ≥100; the GUI probes **all 66** preview textures and their draw: `PREVIEW_TEXTURES 66 of 66 missing [] errors []` (`_texture_for(key)` returns a texture and `_draw_texture(...)` draws it; any draw failure is recorded in `last_draw_error()` and the step asserts `DRAW_ERROR_AFTER_LIBRARY ''` / `DRAW_ERROR_FINAL ''`). Root causes fixed: `GPUTexture(..., format="RGBA8", data=...)` needed a FLOAT `gpu.types.Buffer`, and the textured-quad batch called `batch_for_shader(shader, "TRI", ..., indices=[...])`, which raised in Blender 5.2 (`"TRI"` is invalid and `GPUIndexBuf` rejects a flat int sequence) and silently fell back to flat swatches — it is now `"TRIS"` with six vertices and no index buffer. `library.png` shows the **Metals** catalog (`CATALOG_METALS 4 ['Anodised Black', 'Anodised Blue', 'Anodised Red', 'Anodised Silver']`) with rendered shader-ball previews. Panel layout in the GUI: `LAYOUT tabs ['Finishes', 'Lighting', 'Backdrops', 'Textures'] folders 7 thumbs 4 tree 5 grid {'columns': 2, 'tile_w': 223.4, 'tile_h': 247.3, 'thumb': 207.4, 'gap': 16.0, 'assets': 66}` — 4 preview tiles visible of 66, the rest by mouse wheel: GUI step `s_grid_scroll` → `GRID_SCROLL 574.5 max 7643.7 ['Display Glow', 'LED White', 'Red Indicator', 'Warm White LED'] -> ['Lens Glass', 'Smoked Glass']` and `GRID_SCROLL_RESET` back to the first four at scroll 0. Controls no longer overlap (review must-fix 4): `LAYOUT_CONTROLS flat [27.9, 466.8, 167.6, 39.9] size_label [211.4, 466.8, 112.0, 39.9] slider [339.4, 472.7, 230.7, 27.9]` and `LAYOUT_NO_OVERLAP Folders button, size label and slider do not overlap` (the label width comes from `blf.dimensions`). Screenshot `handback/img/STAGE-04/library.png`. |
| 8 | **File compatibility.** Finish Rule sets and `plinth_finish_locked` are `plinth` metadata that survive a stock round-trip. Materials a stock user assigns in stock Blender are picked up by Plinth on reopen and shown as their finish or as a Blender material. Nothing breaks. Test. | MET | `probe_library.py::check_stock_roundtrip` (run inside `test_library_rules_probe`): a scene with preset "Round Trip" + a dropped/locked part is saved, re-saved by a stock `blender -b --factory-startup` with no Plinth add-on (`stock_rules_roundtrip.py`), which also assigns a plain `Stock Vinyl` material; the snapshot asserts `plinth_addons == []`, `rules_set == "Round Trip"`, `plinth_rules_json` name, `locked == {"LockedPart": True}`, finish ids kept. Back in Plinth the preset file is deleted and the file reopened: `current_rule_set(scene)` still resolves "Round Trip" from the stored JSON, `is_part_locked(LockedPart)` True, the stock material is read as asset source `Stock Vinyl` and labelled `Custom finish → Open graph` (colour `#7CAAE7`), `apply_rules_now()` assigns `RulePart` → `plastic_black_matte` and leaves the locked `LockedPart` → `plastic_white_gloss`. → `LIBRARY_STOCK_ROUNDTRIP_OK Custom finish → Open graph #7CAAE7`. |
| 9 | **Foreign libraries.** A test registers a temporary Blender asset library holding two material assets made in factory-startup Blender with no Plinth code. Test that both appear in the Finishes tab; both can be dropped onto a part, and dropping one 5 times leaves one copy; a Finish Rule can target one of them with `asset:`. | MET | `probe_library.py::check_foreign_library` → stock subprocess `tests/blender/scripts/stock_foreign_library.py` builds a temp folder library with two Principled materials (asset-marked, `blender_assets.cats.txt` written, **no Plinth code loaded**) → registered as "Foreign Lab" in `preferences.filepaths.asset_libraries` → `library.refresh_library()`: both assets appear in the Finishes tab under the "Foreign Lab" group; both drop onto cubes (`plinth_asset_name == 'Stock Vinyl'`, no warnings); one dropped 5× → exactly one material copy; a rule with target `asset:Foreign Lab/Stock Vinyl` matches a part with no warnings. → `LIBRARY_FOREIGN_OK ['Stock Vinyl'] dropped 5x once; rule target applied`. Library list entry and folder are removed afterwards. |
| 10 | **Save to My Finishes round trip.** A test saves a Plinth finish with "Save to My Finishes". It then starts a separate `blender -b --factory-startup` with no Plinth add-on, with that folder added as an asset library, and appends the material by asset name. The material must render without errors, with an unchanged node tree. | MET | `probe_library.py::check_my_finishes`: drops `plastic_black_matte` on a cube, runs `bpy.ops.plinth.library_save_finish()` → one asset `Black Matte Plastic` in library "My Finishes", catalog `My Finishes/Saved`, `plinth_finish_id`, valid 256×256 preview, folder holds `Black Matte Plastic.blend` + `blender_assets.cats.txt`; then stock subprocess `stock_my_finishes_check.py` (fresh user dir, no Plinth add-on): `plinth_addons == []`, asset True, catalog UUID matches, preview `[256, 256]`, `signature_matches is True` (node names/types/links identical), a Cycles render of the appended material exists. → `LIBRARY_MY_FINISHES_OK Black Matte Plastic.blend nodes 2 links 1 groups ['PL_Type_Plastic.004']`. |
| 11 | Earlier tests still pass, and CI is green. | MET | Local: `make test-unit` → `131 passed in 10.07s`; `make test-blender` → `[plinth-suite] 48 passed, 0 failed` (`[plinth-harness] OK`), including `test_00`–`test_10` and `test_11_library_rules` with the new `LIBRARY_DROPS_EVAL_OK White Gloss Plastic` and `LIBRARY_SHELF_DRAG_OK replace/linked/unique via plinth.asset_drag Red Gloss Plastic (unique)` markers. `make lint` → `ruff` "All checks passed!", `mypy addon` "Success: no issues found in 62 source files", `reuse lint` compliant, notices up to date. CI: https://github.com/bryncou/plinth/actions/runs/50787788261 — ubuntu-latest, windows-latest, macos-15 all green. |

## Stage 04 review fix-up (FAIL → PASS)

- **Must-fix 1 — rendered viewport updates after a drop.** `ui/drops.py::perform_drop` tags the mesh, object and assigned material (`update_tag()`), calls `view_layer.update()` and tags all areas for redraw. `probe_library.py::check_drops` asserts the **evaluated** depsgraph object has the new material (single-slot and multi-slot hit-location; `LIBRARY_DROPS_EVAL_OK`). The GUI captures a before/after pair for each drop in the centre **RENDERED** view and compares pixels: `DROP_PART_VIEW_DIFF {"changed": 159842}`, `DROP_SHIFT_VIEW_DIFF {"changed": 108063}`, `DROP_ALT_VIEW_DIFF {"changed": 160387}` (viewport 2,515,344 px). `plinth.frame_all` now frames only visible selectable meshes, so the product is 511.6×188.0 px in the rendered centre view instead of a speck.
- **Must-fix 2 — usable screenshots.** The splash is off (`show_splash = False` at script start and stored in the temp user prefs), and every capture shows the rendered product. Re-captured all shots; `drop_part`, `drop_shift`, `drop_alt` each have a `*_before.png` / `*.png` pair proving the change in the rendered view.
- **Must-fix 3 — thumbnails.** Real rendered preview textures now draw in the panel (root cause: `GPUTexture` needed a FLOAT buffer and `batch_for_shader` needed `"TRIS"` with six vertices, not `"TRI"` with an index buffer, which failed silently to swatches). `PREVIEW_TEXTURES 66 of 66 missing [] errors []` (upload + draw for every finish), probe checks 66/66 previews are ≥64 px, ≥16 quantised colours and luminance variance ≥100, and `library.png` shows the Metals catalog with rendered shader-ball previews.
- **Must-fix 4 — panel layout overlap.** The size label is measured with `blf.dimensions` and placed between the Folders button and the slider; `LAYOUT_NO_OVERLAP` asserts the rectangles are ordered without overlap.
- **Should-fix 5 — native Asset Shelf drag path.** `probe_library.py::check_asset_shelf_drag` resolves `Material/<name>` references and drives `bpy.ops.plinth.asset_drag` through replace, linked and unique drops (plus active-mesh fallback and non-material rejection), asserting reuse and the evaluated depsgraph → `LIBRARY_SHELF_DRAG_OK`.
- **Should-fix 6 — undo an Alt-drop.** `gui_stage04.py::s_undo_redo` Alt-drops a unique finish (`Yellow Gloss Plastic (unique).001`), calls one `bpy.ops.ed.undo`, and asserts the part is back to `Blue Satin Plastic` (`ALT_UNDO_OK`); the leftover unique copy is acceptable.
- Also fixed the Blender 5.2 Rule Set `EnumProperty` callbacks (integer indices in get/set) so the Scene ▸ Finish Rules panel produces no console `TypeError` in the GUI run.

## AssetShelf vs Asset Browser decision

**Choice: the asset system stays Blender's, the panel and the drag are ours — a GPU-drawn Library dock
in the Studio template (`addon/plinth/ui/library_panel.py`) fed by `addon/plinth/ui/library.py`,
plus two registered `bpy.types.AssetShelf` classes (`PLINTH_AS_plinth_finishes`,
`PLINTH_AS_my_finishes`) whose `bl_drag_operator` is `plinth.asset_drag`.**

- **Data source is Blender's asset system, unchanged.** The bundled `finishes.blend` is registered as the
  "Plinth Finishes" asset library on enable (and removed on disable); the "My Finishes" plain folder is
  registered the same way; materials from every library in `preferences.filepaths.asset_libraries`
  plus Essentials are listed in place — appended for reading `AssetMetaData` (catalog, description) and
  the stored preview, then removed again so scanning leaves nothing in the user's file. Nothing is
  copied or moved.
- **An Asset Browser area alone loses too much.** It cannot show the Scene tree, the Favourites star,
  the tile-size slider or a single cross-library search box in one dock, and its "All Libraries" view
  cannot group by library *and* keep each library's catalogs as folders the way the prompt asks. It
  also takes over a whole Studio area (the Studio template is a fixed four-3D-Viewport layout that the
  Stage 01–03 tests depend on).
- **An Asset Shelf alone loses more.** A shelf shows one `asset_library_reference` at a time and has no
  search, folders, slider or tree. We still **register** the two shelves (with
  `bl_drag_operator = "plinth.asset_drag"`) so a user who turns the 3D Viewport Asset Shelf on gets the
  native Blender shelf for Plinth Finishes and My Finishes **with our drop semantics** (Shift/Alt, slot
  under the cursor, one undo step).
- **The drag itself must be ours.** Blender's Asset Browser / Asset Shelf drag drops with the asset's
  `import_method` and cannot know about Shift (linked), Alt (unique), the raycast slot under the
  cursor, reuse by `plinth_finish_id`, or a single undo step. Our panel drag calls `plinth.drop_finish`
  with `use_hit_location` and `mode` — the same code path the automated tests call
  (`core/drops.py::plan_drop` → `ui/drops.py::perform_drop`). `plinth.asset_drag` (used by the Asset
  Shelf) forwards to the same `perform_drop`.
- `bpy_extras.asset_utils` was not needed: catalogs, previews and metadata are read from the appended
  materials' `AssetMetaData` / `preview` directly, and `blender_assets.cats.txt` is written by hand for
  the My Finishes folder (it holds one catalog, `My Finishes/Saved`).

## Results of criteria 9 and 10, and adding My Finishes to plain Blender

Criterion 9 (foreign library, fresh stock subprocess, no Plinth):

```
LIBRARY_FOREIGN_OK ['Stock Vinyl'] dropped 5x once; rule target applied
```

Two material assets made in factory-startup Blender appear in the Finishes tab under their own library
("Foreign Lab"), both drop onto parts, five drops leave one material copy, and a rule whose target is
`asset:Foreign Lab/Stock Vinyl` applies with no warnings.

Criterion 10 (Save to My Finishes → stock Blender appends by asset name):

```
LIBRARY_MY_FINISHES_OK Black Matte Plastic.blend nodes 2 links 1 groups ['PL_Type_Plastic.004']
```

The stock process reports `plinth_addons == []`, the asset and its catalog, a 256×256 preview, an
identical node tree signature, and a Cycles render that exists without errors.

**Adding My Finishes to plain Blender (no Plinth):** the library is an ordinary folder of `.blend` files.

1. Open Blender ▸ Edit ▸ Preferences ▸ File Paths ▸ Asset Libraries ▸ **+** (or the **+** in an Asset
   Browser's library selector).
2. Name it e.g. `My Finishes` and set the path to the folder Plinth uses:
   - macOS: `~/Library/Application Support/Blender/5.2/datafiles/plinth/My Finishes`
   - Windows: `%APPDATA%\Blender Foundation\Blender\5.2\datafiles\plinth\My Finishes`
   - Linux: `~/.config/blender/5.2/datafiles/plinth/My Finishes`

   (in Blender press **F3** and run **Open Finishes Folder** — `plinth.library_open_folder` —
   to open it in the file browser).
3. Leave *Relative Path* off and *Import Method* at the default (Append). The folder already holds
   `blender_assets.cats.txt`, so the "Saved" catalog shows up.
4. Open an Asset Browser (or the 3D Viewport Asset Shelf) → "My Finishes" → the saved materials are
   there with their previews; drag or Append them by asset name.

## What I built (≤10 bullets)

- **Library dock** (GPU/blf, left Studio viewport): Finishes / Lighting / Backdrops / Textures tabs
  (the last three are one-line placeholders for their stage / the Textured catalog), catalog folders above the thumbnail
  grid (7 folders, 66 assets), search box (all terms, best match first, 0.06–0.08 ms), tile-size
  slider, Favourites star + filter (JSON in the user config dir), wheel-scrolled grid, status-line
  toast.
- **Blender asset-system integration** (`ui/library.py`): registers "Plinth Finishes" (bundled
  `finishes.blend`) and "My Finishes" (`<datafiles>/plinth/My Finishes`) on enable and removes only
  what it added on disable; lists material assets from every user asset library and Essentials,
  grouped by library, keeping their catalogs; previews decoded from the library files; no files copied.
- **Save to My Finishes**: marks the part's material as an asset with a preview and the
  `My Finishes/Saved` catalog, writes `<name>.blend` into the folder and adds the catalog entry.
- **Drop semantics** (`core/drops.py`, `ui/drops.py`): drop replaces the slot under the cursor (raycast
  on the face hit), Shift-drop replaces the finish on every part using it (linked), Alt-drop makes a
  unique copy; Shift+Alt = unique copy applied linked. Materials are reused by `plinth_finish_id`
  (Plinth) or asset library + asset name (any material asset). One undo step per drop; manual drops
  set `plinth_finish_locked`.
- **Copy/paste finish (eyedropper)**: `plinth.pick_finish` — Shift-click picks up a finish, the next
  Shift-click pastes it into the slot under the cursor; toast `Picked: …` / `Pasted: …`.
- **Finish Rules** (`core/rules.py`, `ui/finish_rules.py`): ordered rule sets matching CAD colour
  (`#RRGGBB±ΔE`, CIE76/CIEDE2000), part name (glob or `re:` regex) or assembly path; targets are a
  finish id or `asset:<library>/<name>`; first match wins; missing target = warning, never a failed
  import; locked parts skipped unless forced (forcing unlocks and re-applies). JSON presets via
  `AddPresetBase`, the default set (10 rules) built in, the active set stored on the scene as
  `plinth_rules_set` / `plinth_rules_json`.
- **Import dialog** gains **Apply Finish Rules** (on by default) and a Rule Set chooser; CAD import
  records each part's CAD colours (`plinth_cad_colours`) so rules can re-run later.
- **Scene properties panel**: Finish Rules list (add/remove), Rule Set chooser, Apply now, Force,
  preset save/load/remove, and the lock state.
- **Scene tree** (`core/scene_tree.py`, in the dock): every object depth-first, click selects (an
  assembly selects its descendant meshes), hide/show eye and isolate toggle per row, finish swatch
  per mesh row, wheel scroll.
- **Tests**: 30 new unit tests (`tests/unit/test_stage04_library.py`, `test_stage04_rules.py`), the
  headless probe `tests/blender/scripts/probe_library.py` (+ `stock_foreign_library.py`,
  `stock_my_finishes_check.py`, `stock_rules_roundtrip.py`) run by `tests/blender/test_11_library_rules.py`,
  and the GUI driver `tests/blender/gui/gui_stage04.py`.

## Deviations from the prompt and why

- **`bpy_extras.asset_utils` is not used** — the Asset Shelf classes and the asset system are; see the
  decision section.
- **GUI evidence is screenshots, not a GIF.** The GUI driver (`tests/blender/gui/gui_stage04.py`) runs
  the real GUI, drives the panel through the same handler the modal input operator calls, asserts the
  material/visibility state and rendered-viewport pixels, and saves screenshots per step
  (`handback/img/STAGE-04/*.png`), including before/after pairs for the three drops.
- **The GUI driver lives outside the headless suite** (it needs a display) and is run by hand; its
  log is quoted in the criteria table and ends with `GUI_DONE` (no `STEP_FAILED`).
- **Criterion 4 is verified in the GUI, not by undo-history length** — see criterion 4.
- **"Apply rules now" also unlocks parts when forced**, and reports `unlocked` in its summary (the
  prompt only says parts are never changed unless forced).
- **Default rule set has 10 rules**: six colour rules (near-black, near-white, four grey-metal colours)
  then `*screw*`, `*bolt*`, `*nut*`, `*washer*` → `stainless_polished`. The grey-metal rules are the
  ones that reproduce `tests/data/expected_rules.json` (`#7F8C8D` → rule 2, `#95A5A6` → rule 4).
- **Lighting, Backdrops and Textures tabs** each show a one-line placeholder: "Lighting library
  arrives in Stage 05", "Backdrop library arrives in Stage 09", "Textures are in the Finishes library
  under Textured" (`core/library.py::TAB_PLACEHOLDERS`). Only the Finishes tab lists assets.
- **`tests/blender/gui/gui_stage04.py` is not in the headless suite** (it needs a display); it is run
  by hand and its log lines are quoted above.

## Known issues / not done

- **Drag from the panel is a press + move + release on a thumbnail tracked by
  `library_panel.handle_event`**; the modal input operator passes the move/release events on with the
  viewport area once the pointer leaves the dock (the GUI driver does the same). The native Asset
  Shelf drag path (`plinth.asset_drag`) is covered by `LIBRARY_SHELF_DRAG_OK`; undoing an Alt-drop
  can leave an unreferenced `(unique)` material copy in the file until reload.
- **Save to My Finishes overwrites** `<name>.blend` when a file with the same name exists; saving a
  different name creates a second file with the same `plinth_finish_id`.
- **Search** matches name, finish id, library, catalog, category and description, not the material's
  node or shader settings.
- **"Open Finishes Folder"** (`plinth.library_open_folder`, My Finishes / rules presets folder) is a
  registered operator reachable from F3 search; it has no button in the panel yet.
- **Grid and tree scroll** reset when the tab or catalog changes.

## Test output (make test, last 40 lines)

From CI run https://github.com/bryncou/plinth/actions/runs/50787788261 (commit 610567e), `ubuntu-latest` job, `make test` step (unit suite 131 passed; headless Blender suite 48 passed, 0 failed), last 40 lines:

```
[finishes] FINISH_NORECOMPILE soft_touch controls=2 nodes=2 links=1
[finishes] FINISH_NORECOMPILE clear_plastic controls=3 nodes=2 links=2
[finishes] FINISH_NORECOMPILE translucent controls=3 nodes=2 links=1
[finishes] FINISH_NORECOMPILE rubber controls=2 nodes=2 links=1
[finishes] FINISH_NORECOMPILE metal controls=3 nodes=2 links=1
[finishes] FINISH_NORECOMPILE brushed_metal controls=4 nodes=2 links=1
[finishes] FINISH_NORECOMPILE anodised controls=3 nodes=2 links=1
[finishes] FINISH_NORECOMPILE paint controls=3 nodes=2 links=1
[finishes] FINISH_NORECOMPILE metallic_paint controls=5 nodes=2 links=1
[finishes] FINISH_NORECOMPILE glass controls=3 nodes=2 links=2
[finishes] FINISH_NORECOMPILE emissive controls=4 nodes=2 links=1
[finishes] FINISH_CONTROL_COUNTS {'plastic': 3, 'soft_touch': 2, 'clear_plastic': 3, 'translucent': 3, 'rubber': 2, 'metal': 3, 'brushed_metal': 4, 'anodised': 3, 'paint': 3, 'metallic_paint': 5, 'glass': 3, 'emissive': 4}
[finishes] FINISH_PLAIN_OK
[finishes] FINISH_PROBE_OK
PASSED test_10_finishes::test_finishes_probe (0.87s)
[finishes] FINISH_APPEARANCE_BRUSHED_MAE 0.1837
[finishes] FINISH_APPEARANCE_TRANSLUCENT default=204.6 pass0=168.8 delta=35.8
[finishes] FINISH_APPEARANCE_OK
PASSED test_10_finishes::test_finish_types_show_brush_direction_and_translucency (3.79s)
[finishes] plinth->stock finish round trip: MAE=0.0000% p99=0.0000% (limits 0.5% / 3.0%)
[finishes] plinth->stock: 12 typed finishes, identical materials/type groups, no missing dependencies, same render
PASSED test_10_finishes::test_plinth_to_stock_finish_roundtrip_keeps_graphs_and_render (2.06s)
[finishes] stock library: 4 stock materials appended unchanged, Inspector shows plain controls, 'from texture' read-only colour and the Open graph escape hatch
PASSED test_10_finishes::test_stock_material_library_appends_with_inspector_controls (1.30s)
[finishes] finish types sheet stock vs Plinth Studio: MAE=0.0000% p99=0.0000% (limits 0.5% / 3.0%)
[finishes] finish_types_sheet.blend: 12 type balls, packed studio HDRI, no Python drivers, Plinth metadata survives stock, stock and Studio renders match
PASSED test_10_finishes::test_types_sheet_scene_is_portable_and_renders_the_same (18.69s)
[library] LIBRARY_ESSENTIALS 0
[library] LIBRARY_REGISTERED 66 finishes; search 0.15 ms
[library] LIBRARY_DROPS_OK ['White Gloss Plastic'] Red Gloss Plastic (unique)
[library] LIBRARY_DROPS_EVAL_OK White Gloss Plastic
[library] LIBRARY_SHELF_DRAG_OK replace/linked/unique via plinth.asset_drag Red Gloss Plastic (unique)
[library] LIBRARY_RULES_OK [('Bracket', 'aluminium_bead_blast'), ('Insert', 'aluminium_bead_blast')]
[library] LIBRARY_FOREIGN_OK ['Stock Vinyl'] dropped 5x once; rule target applied
[library] LIBRARY_MY_FINISHES_OK Black Matte Plastic.blend nodes 2 links 1 groups ['PL_Type_Plastic.007']
[library] LIBRARY_STOCK_ROUNDTRIP_OK Custom finish → Open graph #7CAAE7
[library] LIBRARY_PROBE_OK
PASSED test_11_library_rules::test_library_rules_probe (5.68s)
Blender 5.2.6 LTS (hash 7ff2de0bb2c1 built 2026-12-15 01:35:40)
[plinth-suite] 48 passed, 0 failed
[plinth-harness] OK
Blender 5.2.6 LTS (hash 7ff2de0bb2c1 built 2026-12-15 01:35:40)
```

## Screenshots (paths under handback/img/STAGE-04/)

- `handback/img/STAGE-04/library.png` — Studio with the Library dock open on the **Metals** catalog:
  rendered shader-ball previews for Anodised Black/Blue/Red/Silver, tabs, catalog folders, thumbnail
  grid (4 visible tiles of 66), search box, size slider (label and slider no longer overlap),
  Favourites star, Scene tree, rendered product in the centre viewport.
- `handback/img/STAGE-04/search.png` — search `red gloss` → 2 tiles (`Gloss Red Paint`,
  `Red Gloss Plastic`).
- `handback/img/STAGE-04/favourites.png` — Favourites filter on, only `Red Gloss Plastic`.
- `handback/img/STAGE-04/tab_lighting.png` — Lighting tab placeholder ("Lighting library arrives in
  Stage 05").
- `handback/img/STAGE-04/slider.png` — tile-size slider moved (0.5 → 0.55, thumbnail 110 px).
- `handback/img/STAGE-04/drop_part_before.png` / `drop_part.png` — before/after: drop
  `Red Gloss Plastic` on Housing Cover (toast `Dropped: Red Gloss Plastic`); the RENDERED product
  changes (pixel diff 159,842 px).
- `handback/img/STAGE-04/drop_shift_before.png` / `drop_shift.png` — before/after: Shift-drop on
  Insert changes Insert + Bracket (linked), toast `Dropped on 2 parts: White Gloss Plastic` (pixel
  diff 108,063 px).
- `handback/img/STAGE-04/drop_alt_before.png` / `drop_alt.png` — before/after: Alt-drop on Housing
  Base makes a unique copy, `Yellow Gloss Plastic (unique)`, toast
  `Dropped (unique copy): Yellow Gloss Plastic` (pixel diff 160,387 px).
- `handback/img/STAGE-04/eyedropper.png` — Shift-click paste: Housing Cover's finish pasted onto Gear,
  toast `Pasted: Red Gloss Plastic`.
- `handback/img/STAGE-04/scene_tree.png` — Scene tree: Gear hidden, Housing Base isolated.
- `handback/img/STAGE-04/rules.png` — Scene ▸ Finish Rules panel (rule list, Rule Set chooser,
  presets, Apply/Force, locked parts).
- `handback/img/STAGE-04/studio_final.png` — back in Plinth Studio after the rules panel
  (`BACK_TO_STUDIO {'FINISHED'} ['VIEW_3D', 'VIEW_3D', 'VIEW_3D', 'VIEW_3D']`).

## Questions for the PM

- Should **Save to My Finishes** refuse to overwrite an existing file of the same name, or write
  `<name> (2).blend`?
- Should the **Textures** tab keep pointing at the Textured catalog of the finishes library, or list
  plain image-textured materials from user libraries too?
- Is the default rule set's **six grey-metal colour rules** the right breadth, or should only the two
  colours in `expected_rules.json` be covered and the rest left to user presets?





