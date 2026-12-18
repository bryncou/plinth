<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Stage 01c handback

Commit: 0c1d478   Branch: main   CI run: https://github.com/bryncou/plinth/actions/runs/50321333877

## Acceptance criteria

| # | Criterion | Status (MET / PARTIAL / NOT MET) | Evidence (test name, output excerpt, screenshot path, number) |
|---|---|---|---|
| 1 | **Plinth → stock.** Plinth-saved file (Stage 01 sample product scene) opens in stock Blender without console errors; stock Cycles render matches Plinth's render: MAE ≤ 0.5%, p99 ≤ 3% | MET | `test_06_file_compat::test_plinth_to_stock_opens_with_layout_no_drivers_and_same_render`: stock open with UI in a clean user dir, no Plinth installed; console has no `Traceback` or `Error:`; Layout workspace present with `VIEW_3D`, 6 `VIEW_3D` areas total (Studio 4 + Layout + others); independent stock check reports `python_drivers == []`; render compare at 256×256, seed 0, 64 samples, CPU, denoise off: **MAE 0.0000%, p99 0.0000%** (limits 0.5% / 3.0%). |
| 2 | **Stock → Plinth.** `stock_scene.blend` opens in Plinth Studio; all objects visible in scene tree; Cycles render matches stock; saving untouched leaves data blocks (apart from documented workspace exception), custom properties and render unchanged | MET | `test_06_file_compat::test_stock_to_plinth_shows_every_object_and_same_render`: all 6 objects present (`Stock Plate` MESH, `Stock Curve` CURVE, `Stock Text` FONT, `Stock Geometry Nodes` MESH, `Stock Area Light` LIGHT, `Stock Camera` CAMERA); scene tree helper returns all 6; curve/text Inspector = `Blender object`; `Stock Custom Finish` = `Custom finish → Open graph`; engine stays `CYCLES`; **MAE 0.0000%, p99 0.0000%**. `test_stock_scene_saved_untouched_keeps_ids_custom_props_and_render`: custom properties identical, scene/object data identical; ID diff only adds `Studio` workspace + `Studio` screen (documented exception); saved schema version 1; stock render **MAE 0.0000%, p99 0.0000%**. |
| 3 | Metadata survives a stock round-trip | MET | `test_06_file_compat::test_metadata_survives_stock_roundtrip`: prepared `scene["plinth_test_metadata"]` dict and `object.plinth.part_key`/`fingerprint`; Plinth save → stock open+save → Plinth open; snapshot identical (raw custom props and object pointer fields, schema 1). |
| 4 | No Python drivers in any Plinth-saved file; lint test runs in CI | MET | `test_06_file_compat::test_python_driver_lint_saved_file_has_none`: independent stock-Blender scan of Plinth-saved file → `driver_count: 0`; save hook test adds a `SCRIPTED` driver, saves, emits `Plinth warning: Python drivers are not allowed... removed before saving`, `before_count: 1`, `after_count: 0`; stock scan after save → 0. |
| 5 | UI fallback works: stock Blender opens Plinth file with UI loaded and sees working Layout workspace; test + screenshot | MET | `test_06_file_compat::test_plinth_to_stock_opens_with_layout_no_drivers_and_same_render` (Layout present, `VIEW_3D` in Layout, `view3d_areas >= 1`) and `test_save_hook_adds_factory_layout_when_missing` (seed without Layout → save → stock check Layout + `VIEW_3D`). Screenshot `handback/img/STAGE-01c/stock_open.png` (2880×1658): stock Blender GUI, no Plinth installed, `File/Edit/Render/Window/Help`, `Layout` and `Studio` workspace tabs, `Layout` active, Outliner lists Backdrop Floor/Shot Camera/Speaker Body/Driver/Tweeter, Properties Scene/Camera, `Camera Perspective` viewport. |


| 6 | Missing externals: deleted B-rep cache and label image produce no exception; file renders with normal missing-texture pink; Plinth warning lists missing files | MET | `test_06_file_compat::test_missing_externals_warn_and_render_without_exception`: fixture has `//missing_label.png` and `object.plinth.brep_cache = "//missing_part.brep"`; output contains `Plinth warning: missing external files: //missing_label.png, //missing_part.brep`, no `Traceback`; `missing`/`last_missing` list both; render `FINISHED`; missing-texture pink pixels **2605 / 4096** (64×64). |
| 7 | Schema guard: file with current + 1 opens with Plinth data read-only and warning | MET | `test_06_file_compat::test_newer_schema_warns_read_only_and_keeps_blender_editable`: fixture schema 2 (current 1); output contains `newer than this Plinth supports` and `Plinth data is read-only`; `read_only: true`; Blender object location editable (`blender_edit_ok: true`); saving preserves schema 2; reopen still `read_only: true`, schema 2. |
| 8 | EEVEE file: Switch to Cycles banner shown and no automatic switch | MET | `test_06_file_compat::test_eevee_file_is_respected_and_has_switch_banner_operator`: open EEVEE scene variant in Plinth Studio → `engine_after_open: BLENDER_EEVEE`; `switch_label: Switch to Cycles`; GPU banner callable; `plinth.switch_to_cycles` exists, returns `FINISHED`, and only then `engine_after_switch: CYCLES`. |
| 9 | Retrofit: if later stages exist, they pass criteria 1–4; report violations fixed | MET (N/A) | No Stage 02 or later feature code exists in this repository; retrofit has nothing to inspect. The shared harness/fixture and rule docs are in place for later stages. |
| 10 | Earlier tests still pass; CI green on 3 OSes; compat tests run on all 3 OSes | MET | Local `make lint` exit 0 (ruff, mypy, REUSE 106/106, notices current); local `make test` exit 0: **53 unit passed**, **23 Blender passed, 0 failed**. CI run `50321333877` for commit `0c1d478`: `ubuntu-latest`, `windows-latest`, `macos-15` all `success`; each ran `make lint`, `reuse lint`, and `make test` (including `test_06_file_compat`). |

## Render-compare numbers (256×256, seed 0, 64 samples, CPU, denoise off, adaptive off)

| Comparison | Test | MAE | p99 | Limits |
|---|---|---|---|---|
| Plinth-saved startup: stock open vs Plinth render | `test_plinth_to_stock_opens_with_layout_no_drivers_and_same_render` | 0.0000% | 0.0000% | 0.5% / 3% |
| `stock_scene.blend`: stock render vs Plinth render | `test_stock_to_plinth_shows_every_object_and_same_render` | 0.0000% | 0.0000% | 0.5% / 3% |
| `stock_scene.blend`: original vs saved untouched by Plinth (stock render) | `test_stock_scene_saved_untouched_keeps_ids_custom_props_and_render` | 0.0000% | 0.0000% | 0.5% / 3% |

## What Plinth adds to a file, and when (data footprint)

| Data | Location | When it is written | Notes |
|---|---|---|---|
| `schema_version` | registered `scene.plinth` PropertyGroup | Starter template is generated with schema 1; save hook stamps the installed schema on Plinth saves | Required schema bookkeeping; registered group is preserved by stock Blender and does not appear as an ID custom-property key in the ID-list/custom-property diff. Newer-schema files are not overwritten (read-only). |
| `read_only` | `scene.plinth` runtime property (`SKIP_SAVE`) | `load_post` when a file's schema is newer | Runtime-only; never persisted; Blender data stays editable. |
| `part_key`, `fingerprint`, `brep_cache` | registered `object.plinth` PropertyGroup | Lazily, only when a feature (or a test) sets them | Adopt/open creates none; `object.plinth` exists as an RNA placeholder only. |
| `plinth_*` raw ID props | e.g. `scene["plinth_test_metadata"]` | Only when a future feature (or test) writes them | None created by adopting an ordinary `.blend`; stock open/re-save preserves them. |
| `Studio` workspace + screen | `bpy.data.workspaces` / `screens` | Appended from the bundled template when an ordinary file opens in Plinth Studio and lacks it | Documented UI exception; saved only if the user saves while Studio is shown. Stock Layout workspace is never repainted. |
| `Layout` workspace + screen | `bpy.data.workspaces` / `screens` | Generated in `startup.blend`; save hook appends standard factory Layout if missing | Stock-friendly fallback; copied from factory settings via `addon/plinth/assets/factory_layout.blend`. |
| Packed HDRI / images | image datablock packed data | Startup packs the bundled CC0 `studio.exr`; **Save as package** packs existing external images/HDRIs | Makes stock rendering portable across OSes; runtime still resolves the installed HDRI at `open_studio`. |
| Relative external paths | image `filepath`, `object.plinth.brep_cache` | Save hook relativizes existing absolute paths; Save as package sets relative paths for remaining external files | Missing files keep their unresolved path and are reported on load. |

## What I built (≤10 bullets)

- **Rule and documentation:** added "File compatibility" (principle 8) to `docs/BRIEF.md`, section 12 with all design constraints to `docs/CONVENTIONS.md`, a short user guide `docs/FILE_COMPATIBILITY.md`, and Stage 01c architecture notes.
- **`plinth` metadata scaffold:** `ui/plinth_props.py` registers `scene.plinth` (`schema_version`, runtime `read_only`) and lazy `object.plinth` placeholder (`part_key`, `fingerprint`, `brep_cache`); pure `core/migrations.py` and `core/compat.py` hold classification, migrations, driver/path/finish helpers.
- **Save/load compatibility hooks:** persistent `save_pre`/`load_post` in `ui/file_compat.py`; save ensures factory Layout, writes schema, strips and warns about Python (`SCRIPTED`) drivers, relativizes existing external paths; load migrates older schemas, warns and marks newer schemas read-only, reports missing images/B-rep cache, and changes nothing for ordinary files. `sync_saved_state` is the documented on-save hook point for Stage 06 Shots/Variants.
- **Adopt-on-open behavior:** ordinary files keep engine, world, camera, materials, custom properties and objects; Studio workspace is the only UI addition (only when shown/saved); all object types appear in the Scene tree helper; unsupported types show `Blender object`; non-Plinth materials show `Custom finish → Open graph`; EEVEE/Workbench files get a visible `Switch to Cycles` banner and one-click operator instead of silent engine changes.
- **File menu / operators:** `plinth.open_blend` (`Open .blend…`), native `wm.append` (`Append from .blend…`) and `plinth.save_as_package` (`Save as package`, packs external images/HDRIs) in the stock File menu and Studio Project menu; `plinth.switch_to_cycles`.
- **Startup/template:** `tools/make_startup.py` appends the factory Layout workspace, marks the scene schema 1, packs the bundled CC0 studio HDRI, keeps mirror in sync; template version bumped to **1.0.2**; `tools/make_layout.py` generates `assets/factory_layout.blend` from Blender factory settings; asset/licence/REUSE entries added.
- **Reusable compat harness:** `tests/compat/` with `run_stock` (clean user dir, no Plinth), `run_plinth`, `render_compare` (PNG decoder + MAE/p99), `metadata_survives`, `stock_snapshot`, and helper scripts; stock-generated fixture `fixtures/stock_scene.blend` (custom node material mesh, curve, text, Geometry Nodes, area light, packed environment world, Cycles scene + EEVEE scene variant).
- **Compatibility acceptance tests:** `tests/blender/test_06_file_compat.py` covers all criteria plus Layout save-hook fallback, stock console cleanliness, schema persistence, external image packing, and save-hook driver stripping.
- **Unit tests:** `tests/unit/test_compat_core.py` covers migration classification/upgrade, Python driver and path helpers, finish labels, docs/rule presence, fixture/asset existence; existing Stage 01 tests updated for Layout workspace and `Blender object` heading.
- **Screenshot:** `handback/img/STAGE-01c/stock_open.png` from clean stock Blender with UI loaded, no Plinth installed, Layout workspace active.


## Deviations from the prompt and why

- **Re-tessellate UI is Stage 02/07 work.** Stage 01c ships the optional `object.plinth.brep_cache` path metadata, missing-cache detection/warning and render-without-cache behavior, but there is no Re-tessellate operator yet to enable/disable. When the importer stage adds it, it should be disabled with a clear message when the cache is absent.
- **No Shots/Variants yet, so the on-save state sync is a hook point.** `sync_saved_state(scene)` is called by `save_pre` for every scene but is a no-op in Stage 01c; Stage 06 replaces it with native scene camera/Finish assignments so stock Blender needs no load hook. No Shots/Variants are invented in this stage.
- **Save hook strips Python drivers instead of only raising.** Blender's `save_pre` cannot cancel a save: raising only logs a traceback and writes the file anyway (verified in a probe). To guarantee criterion 4 ("no Python drivers in any Plinth-saved file"), `strip_python_drivers()` removes `SCRIPTED` drivers before writing and prints a clear `Plinth warning: Python drivers are not allowed... removed before saving`; simple variable/average/sum/min/max drivers are untouched. `verify_no_python_drivers()` remains available for callers that want a raise.
- **Schema stamping is always done as required, but is invisible to custom-property diffs.** The save hook writes `scene.plinth.schema_version` as a registered PropertyGroup field (requirement 3). Stock Blender keeps that registered property data through open/re-save, while it does not appear as an ID custom-property key; the untouched-save test therefore sees unchanged ID lists/custom properties and only the documented Studio workspace/screen addition. The Layout workspace is appended when missing; stock files that already have Layout gain nothing.
- **Bundled studio HDRI is packed in generated `startup.blend`.** Stage 01 resolved `studio.exr` at runtime; Stage 01c also packs it in the generated startup (still resolving the runtime datafile on `open_studio`) so a Plinth-saved sample opens and renders identically in stock Blender on Linux, Windows and macOS. `startup.blend` grows from 81 KB to 177 KB.
- **Factory Layout asset is generated from Blender's factory settings.** `tools/make_layout.py` writes only the factory `Layout` workspace/screen to `addon/plinth/assets/factory_layout.blend` (149 KB), which `make_startup.py` and `save_pre` append. It is recorded in `assets/LICENSES.md` and `REUSE.toml`.
- **`object.plinth` placeholder includes `part_key`, `fingerprint` and `brep_cache`.** These are registered but not populated on adopt/open; no metadata is created lazily until a later feature needs it.
- **Adopted-file Studio workspace addition is documented.** Opening an ordinary `.blend` in Plinth Studio appends the bundled `Studio` workspace/screen in memory so the Studio UI is usable; if the user saves while it is shown, that workspace/screen is the documented UI exception. Opening with Plinth disabled/stock never adds it.
- **Retrofit:** Stage 02+ features do not exist yet, so there were no later-stage tests to retrofit.

## Known issues / not done

- **Re-tessellate and Shots/Variants** arrive in later stages; their UI/hooks are placeholders as described above.
- **B-rep cache is not packed by Save as package.** It remains optional external metadata and is relativized when present; missing cache still opens/renders and warns.
- **Blender prints its normal missing-image messages during the missing-externals probe** (`WARNING Image file ... does not exist`, `ERROR Failed to load 1 image files`, Cycles) and renders the expected pink missing-texture pixels; there is no Python exception and the Plinth warning lists both missing paths. This is Blender's own behavior, not a test failure.
- **Stock screenshot is macOS-only** (Windows/Linux CI runs headlessly), same as Stage 01. The screenshot was captured with a clean temporary `BLENDER_USER_RESOURCES` without Plinth installed; macOS state-suppression defaults were reverted afterwards.
- **Python driver stripping changes data if a file has a Python driver**; the alternative (refusing the save) is not possible from `save_pre`. The warning tells the user exactly which drivers were removed.
- **No external `BLENDER_USER_RESOURCES` leak:** compat scripts and harness always use temporary clean user directories for stock runs and the harness temporary user for Plinth runs; the developer's real Blender prefs are not touched.


## Test output (make test, last 40 lines)

Local repo path abbreviated as `<repo>` where relevant (the local checkout folder name must not
appear in the product repo). Local `make lint`: exit 0. Local `make test`: exit 0, **53 unit
passed**, **23 Blender passed, 0 failed**.

```text
PASSED test_01_environment::test_blender_version_matches_tools_pin (0.00s)
PASSED test_01_environment::test_extension_is_installed_in_temporary_user_folder (0.00s)
PASSED test_01_environment::test_extension_registers_operator_and_panel (0.00s)
PASSED test_01_environment::test_register_and_unregister_are_idempotent (0.00s)
PASSED test_01_environment::test_enable_disable_enable_has_no_console_errors_or_warnings (0.53s)
Info: Hello from Plinth
PASSED test_02_hello::test_hello_operator_runs_headless (0.00s)
PASSED test_02_hello::test_hello_operator_is_undoable_and_registered (0.00s)
PASSED test_02_hello::test_hello_panel_is_an_n_panel_in_plinth_category (0.00s)
PASSED test_03_cycles_render::test_cycles_is_available_and_selectable (0.00s)
00:00.864  render           | Saved: '/var/folders/nl/pjztgftx0rxc1kcpwpxs3th00000gn/T/plinth-render-test-ikrqec03/default_cube.png'
[cycles-test] 64x64, 4 samples, CPU rendered in 0.05s
PASSED test_03_cycles_render::test_headless_cpu_render_of_default_cube_completes_under_60s (0.05s)
PASSED test_04_startup::test_committed_startup_has_studio_shell_sample_scene_and_defaults (1.05s)
PASSED test_04_startup::test_regenerating_startup_is_deterministic_and_matches_committed (2.66s)
PASSED test_05_studio::test_fresh_install_studio_shell_probe (0.55s)
[compat] plinth->stock: MAE=0.0000% p99=0.0000% (limits 0.5% / 3.0%)
PASSED test_06_file_compat::test_plinth_to_stock_opens_with_layout_no_drivers_and_same_render (4.04s)
[compat] stock->plinth: MAE=0.0000% p99=0.0000% (limits 0.5% / 3.0%)
PASSED test_06_file_compat::test_stock_to_plinth_shows_every_object_and_same_render (2.48s)
[compat] stock untouched re-save: MAE=0.0000% p99=0.0000% (limits 0.5% / 3.0%)
PASSED test_06_file_compat::test_stock_scene_saved_untouched_keeps_ids_custom_props_and_render (3.78s)
[compat] metadata survived Plinth save -> stock open/save -> Plinth open (schema=1)
PASSED test_06_file_compat::test_metadata_survives_stock_roundtrip (2.07s)
[compat] python-driver lint: 0 Python drivers in Plinth-saved files; hook strips
PASSED test_06_file_compat::test_python_driver_lint_saved_file_has_none (2.15s)
[compat] missing externals warned and rendered; pink-ish pixels=2605/4096
PASSED test_06_file_compat::test_missing_externals_warn_and_render_without_exception (1.21s)
[compat] schema guard: newer schema warned, Plinth data read-only, Blender data editable, schema preserved
PASSED test_06_file_compat::test_newer_schema_warns_read_only_and_keeps_blender_editable (1.56s)
[compat] EEVEE respected on open; Switch to Cycles operator switched on click
PASSED test_06_file_compat::test_eevee_file_is_respected_and_has_switch_banner_operator (1.06s)
[compat] save hook added standard Layout workspace with VIEW_3D
PASSED test_06_file_compat::test_save_hook_adds_factory_layout_when_missing (1.56s)
[compat] File menu/operators OK: Open .blend, native Append, Save as package packed external image
PASSED test_06_file_compat::test_file_menu_entries_open_append_and_save_as_package (0.54s)
Blender 5.2.6 LTS (hash 7ff2de0bb2c1 built 2026-12-15 01:37:31)
[plinth-suite] 23 passed, 0 failed
[plinth-harness] OK
Blender 5.2.6 LTS (hash 7ff2de0bb2c1 built 2026-12-15 01:37:31)
```

## Screenshots (paths under handback/img/STAGE-01c/)

- `handback/img/STAGE-01c/stock_open.png` — stock Blender GUI (no Plinth installed) opening the Plinth-saved studio file with UI loaded, switched to the standard **Layout** workspace: stock `File/Edit/Render/Window/Help`, `Layout` + `Studio` workspace tabs, Outliner with the product objects, Properties Scene/Camera, `Camera Perspective` viewport. OCR confirms all of the above.

## Questions for the PM

None.

