<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Stage 01c handback

Base Stage 01c commits: `0c1d478` (CI run `50321333877`), `8ac272c` (CI run `50322648219`).
Fix-up commit: `0c8eb44`   Branch: main   CI run: https://github.com/bryncou/plinth/actions/runs/50664688241

## Acceptance criteria

| # | Criterion | Status (MET / PARTIAL / NOT MET) | Evidence (test name, output excerpt, screenshot path, number) |
|---|---|---|---|
| 1 | **Plinth → stock.** Plinth-saved file (Stage 01 sample product scene) opens in stock Blender without console errors; stock Cycles render matches Plinth's render: MAE ≤ 0.5%, p99 ≤ 3% | MET | `test_06_file_compat::test_plinth_to_stock_opens_with_layout_no_drivers_and_same_render`: stock open with UI in a clean user dir, no Plinth installed; console has no `Traceback` or `Error:`; Layout workspace present with `VIEW_3D`, 6 `VIEW_3D` areas total (Studio 4 + Layout + others); independent stock check reports `python_drivers == []`; render compare at 256×256, seed 0, 64 samples, CPU, denoise off: **MAE 0.0000%, p99 0.0000%** (limits 0.5% / 3.0%). |
| 2 | **Stock → Plinth.** `stock_scene.blend` opens in Plinth Studio; all objects visible in scene tree; Cycles render matches stock; saving untouched leaves data blocks (apart from documented workspace exception), custom properties and render unchanged | MET | `test_06_file_compat::test_stock_to_plinth_shows_every_object_and_same_render`: all 6 objects present (`Stock Plate` MESH, `Stock Curve` CURVE, `Stock Text` FONT, `Stock Geometry Nodes` MESH, `Stock Area Light` LIGHT, `Stock Camera` CAMERA); scene tree helper returns all 6; curve/text Inspector = `Blender object`; `Stock Custom Finish` = `Custom finish → Open graph`; engine stays `CYCLES`; **MAE 0.0000%, p99 0.0000%**. `test_stock_scene_saved_untouched_keeps_ids_custom_props_and_render`: custom properties identical, scene/object data identical; ID diff only adds `Studio` workspace + `Studio` screen (documented exception); saved schema version **0** and stock `scene.plinth` system property absent; stock render **MAE 0.0000%, p99 0.0000%**. Stock→Plinth render compare uses the `plinth_studio` Studio-load runner. |
| 3 | Metadata survives a stock round-trip | MET | `test_06_file_compat::test_metadata_survives_stock_roundtrip`: prepared `scene["plinth_test_metadata"]` dict and `object.plinth.part_key`/`fingerprint`; Plinth save → stock open+save → Plinth open; snapshot identical (raw custom props and object pointer fields, schema 1). |
| 4 | No Python drivers in Plinth-saved sample files; lint test runs in CI; arrived Python drivers are flagged, not removed | MET | `test_06_file_compat::test_python_driver_lint_saved_file_has_none`: independent stock-Blender scan of Plinth-saved sample file → `driver_count: 0`. Fix-up: `test_plinth_project_python_driver_is_kept_and_warned` (Plinth project Python driver kept unchanged, warning list/console, stock scan finds 1) and `test_ordinary_file_drivers_and_absolute_path_are_never_changed` (simple expression allowed, Python driver flagged and kept, schema 0, stock check no `scene.plinth`). |
| 5 | UI fallback works: stock Blender opens Plinth file with UI loaded and sees working Layout workspace; test + screenshots | MET | `test_06_file_compat::test_plinth_to_stock_opens_with_layout_no_drivers_and_same_render` (Layout present, `VIEW_3D` in Layout, `view3d_areas >= 1`) and `test_save_hook_adds_factory_layout_when_missing` (ordinary file with Studio workspace and no Layout → save → stock check Layout + `VIEW_3D`, schema 0, no `scene.plinth`). Screenshots `handback/img/STAGE-01c/stock_open.png` (Layout active), `stock_first_open.png` (exact stock first open, Studio tab active, four plain usable viewports, product visible), and `stock_studio_tab.png` (Layout active with Studio tab visible); see Fix-up. |


| 6 | Missing externals: deleted B-rep cache and label image produce no exception; file renders with normal missing-texture pink; Plinth warning lists missing files | MET | `test_06_file_compat::test_missing_externals_warn_and_render_without_exception`: fixture has `//missing_label.png` and `object.plinth.brep_cache = "//missing_part.brep"`; output contains `Plinth warning: missing external files: //missing_label.png, //missing_part.brep`, no `Traceback`; `missing`/`last_missing` list both; render `FINISHED`; missing-texture pink pixels **2605 / 4096** (64×64). |
| 7 | Schema guard: file with current + 1 opens with Plinth data read-only and warning | MET | `test_06_file_compat::test_newer_schema_warns_read_only_and_keeps_blender_editable`: fixture schema 2 (current 1); output contains `newer than this Plinth supports` and `Plinth data is read-only`; `read_only: true`; Blender object location editable (`blender_edit_ok: true`); saving preserves schema 2; reopen still `read_only: true`, schema 2. |
| 8 | EEVEE file: Switch to Cycles banner shown and no automatic switch | MET | `test_06_file_compat::test_eevee_file_is_respected_and_has_switch_banner_operator`: open EEVEE scene variant in Plinth Studio → `engine_after_open: BLENDER_EEVEE`; `switch_label: Switch to Cycles`; GPU banner callable; `plinth.switch_to_cycles` exists, returns `FINISHED`, and only then `engine_after_switch: CYCLES`. |
| 9 | Retrofit: if later stages exist, they pass criteria 1–4; report violations fixed | MET (N/A) | No Stage 02 or later feature code exists in this repository; retrofit has nothing to inspect. The shared harness/fixture and rule docs are in place for later stages. |
| 10 | Earlier tests still pass; CI green on 3 OSes; compat tests run on all 3 OSes | MET | Local `make lint` exit 0 (ruff, mypy, REUSE 117/117, notices current); local `make test` exit 0: **54 unit passed**, **26 Blender passed, 0 failed**. CI run `50664688241` for fix-up commit `0c8eb44`: `ubuntu-latest`, `windows-latest`, `macos-15` all `success`; each ran `make lint`, `reuse lint`, and `make test` (including `test_06_file_compat`). Base runs `50321333877`/`50322648219` were also green. |

## Render-compare numbers (256×256, seed 0, 64 samples, CPU, denoise off, adaptive off)

| Comparison | Test | MAE | p99 | Limits |
|---|---|---|---|---|
| Plinth-saved startup: stock open vs Plinth render | `test_plinth_to_stock_opens_with_layout_no_drivers_and_same_render` | 0.0000% | 0.0000% | 0.5% / 3% |
| `stock_scene.blend`: stock render vs Plinth Studio-load render (`plinth_studio`) | `test_stock_to_plinth_shows_every_object_and_same_render` | 0.0000% | 0.0000% | 0.5% / 3% |
| `stock_scene.blend`: original vs saved untouched by Plinth (stock render) | `test_stock_scene_saved_untouched_keeps_ids_custom_props_and_render` | 0.0000% | 0.0000% | 0.5% / 3% |

## What Plinth adds to a file, and when (data footprint)

| Data | Location | When it is written | Notes |
|---|---|---|---|
| `schema_version` | registered `scene.plinth` PropertyGroup | Starter template is generated with schema 1; save hook writes the installed schema only for Plinth projects (unless read-only) | Ordinary files stay schema 0 and a stock-Blender check confirms no `scene.plinth` system property is written. Metadata reads use `bl_system_properties_get()` so ordinary files are not touched. Registered group is preserved by stock Blender. Newer-schema files are not overwritten (read-only). |
| `read_only` | `scene.plinth` runtime property (`SKIP_SAVE`) | `load_post` when a file's schema is newer | Runtime-only; never persisted; Blender data stays editable. Operators that write Plinth metadata check it in `poll()` and explain why disabled. |
| `cycles.device` | native Cycles render setting (`scene.cycles.device`) | When Studio activation opens an existing user file whose device is CPU and a GPU is available (and template Startup defaults on fresh launch) | **Documented load-time render exception:** only `cycles.device` changes CPU→GPU on machines with a GPU; engine, world/materials, samples, view transform and all other data stay unchanged (verified by the custom-HDRI test). Stock render comparisons force CPU. |
| `part_key`, `fingerprint`, `brep_cache` | registered `object.plinth` PropertyGroup | Lazily, only when a feature (or a test) sets them | Adopt/open creates none; `object.plinth` exists as an RNA placeholder only. |
| `plinth_*` raw ID props | e.g. `scene["plinth_test_metadata"]` | Only when a future feature (or test) writes them | None created by adopting an ordinary `.blend`; stock open/re-save preserves them. |
| `Studio` workspace + screen | `bpy.data.workspaces` / `screens` | Appended from the bundled template when an ordinary file opens in Plinth Studio and lacks it | Documented UI exception; saved only if the user saves while Studio is shown. Stock Layout workspace is never repainted. |
| `Layout` workspace + screen | `bpy.data.workspaces` / `screens` | Generated in `startup.blend`; save hook appends standard factory Layout when missing for Plinth projects, and for ordinary files only when the file contains the Studio workspace | No Layout is added to an ordinary file without Studio. Copied from factory settings via `addon/plinth/assets/factory_layout.blend`. |
| Packed HDRI / images | image datablock packed data | Startup packs the bundled CC0 `studio.exr`; **Save as package** packs existing external images/HDRIs | Makes stock rendering portable across OSes; runtime still resolves the installed HDRI at `open_studio`. |
| Relative external paths | image `filepath`, `object.plinth.brep_cache` | Save hook relativizes existing absolute paths for Plinth projects only; Save as package sets relative paths for remaining external files | Ordinary saves do not rewrite paths. Missing files keep their unresolved path and are reported on load. |

## What I built (≤10 bullets)

- **Rule and documentation:** added "File compatibility" (principle 8) to `docs/BRIEF.md`, section 12 with all design constraints to `docs/CONVENTIONS.md`, a short user guide `docs/FILE_COMPATIBILITY.md`, and Stage 01c architecture notes.
- **`plinth` metadata scaffold:** `ui/plinth_props.py` registers `scene.plinth` (`schema_version`, runtime `read_only`) and lazy `object.plinth` placeholder (`part_key`, `fingerprint`, `brep_cache`); pure `core/migrations.py` and `core/compat.py` hold classification, migrations, driver/path/finish helpers.
- **Save/load compatibility hooks:** persistent `save_pre`/`load_post` in `ui/file_compat.py`; ordinary saves never rewrite schema, paths or drivers (only Layout fallback for a Studio workspace); Plinth projects write schema (unless read-only), sync state and relativize external paths; Python drivers are flagged (not removed); load migrates older schemas, warns/marks newer schemas read-only, reports missing externals and Python drivers, and keeps an active warning list for Studio/stock UI popups. `sync_saved_state` is the documented on-save hook point for Stage 06 Shots/Variants.
- **Adopt-on-open behavior:** ordinary files keep engine, world, camera, materials, custom properties and objects; Studio workspace is the only UI addition (only when shown/saved); all object types appear in the Scene tree helper; unsupported types show `Blender object`; non-Plinth materials show `Custom finish → Open graph`; EEVEE/Workbench files get a visible `Switch to Cycles` banner and one-click operator instead of silent engine changes.
- **File menu / operators:** `plinth.open_blend` (`Open .blend…`), native `wm.append` (`Append from .blend…`) and `plinth.save_as_package` (`Save as package`, packs external images/HDRIs) in the stock File menu and Studio Project menu; `plinth.switch_to_cycles`.
- **Startup/template:** `tools/make_startup.py` appends the factory Layout workspace, marks the scene schema 1, packs the bundled CC0 studio HDRI, keeps mirror in sync; template version bumped to **1.0.2**; `tools/make_layout.py` generates `assets/factory_layout.blend` from Blender factory settings; asset/licence/REUSE entries added.
- **Reusable compat harness:** `tests/compat/` with `run_stock` (clean user dir, no Plinth), `run_plinth`, `render_compare` (PNG decoder + MAE/p99), `metadata_survives`, `stock_snapshot`, and helper scripts; stock-generated fixture `fixtures/stock_scene.blend` (custom node material mesh, curve, text, Geometry Nodes, area light, packed environment world, Cycles scene + EEVEE scene variant).
- **Compatibility acceptance tests:** `tests/blender/test_06_file_compat.py` covers all criteria plus Layout save-hook fallback, stock console cleanliness, schema persistence, external image packing, non-destructive ordinary saves (simple + Python drivers, absolute path, schema 0, no `scene.plinth`), kept/warned Plinth-project Python drivers, custom-world/AgX preservation with only GPU device change, and Studio-mode render compare.
- **Unit tests:** `tests/unit/test_compat_core.py` covers migration classification/upgrade, Python driver and path helpers, finish labels, docs/rule presence, fixture/asset existence; existing Stage 01 tests updated for Layout workspace and `Blender object` heading.
- **Screenshots:** `handback/img/STAGE-01c/stock_open.png` (before fix-up), plus fix-up `stock_first_open.png` and `stock_studio_tab.png` from clean stock Blender with UI loaded, no Plinth installed.


## Deviations from the prompt and why

- **Re-tessellate UI is Stage 02/07 work.** Stage 01c ships the optional `object.plinth.brep_cache` path metadata, missing-cache detection/warning and render-without-cache behavior, but there is no Re-tessellate operator yet to enable/disable. When the importer stage adds it, it should be disabled with a clear message when the cache is absent.
- **No Shots/Variants yet, so the on-save state sync is a hook point.** `sync_saved_state(scene)` is called by `save_pre` for every scene but is a no-op in Stage 01c; Stage 06 replaces it with native scene camera/Finish assignments so stock Blender needs no load hook. No Shots/Variants are invented in this stage.
- **Python drivers are flagged, not removed (fix-up).** Blender's `save_pre` cannot cancel a save, so raising would only log and write the file anyway; instead Plinth never modifies drivers in any file, records the offenders in the warning list/console (`Plinth warning: Python drivers found (flagged, not removed): ...`) and keeps them. Plinth's own features never create Python drivers, and the lint test still requires zero Python drivers in Plinth-saved sample files. Simple expressions (`driver.is_simple_expression`, e.g. `sin(frame)*0.1`) are allowed. `verify_no_python_drivers()` remains available for callers that want a raise.
- **Ordinary files are never stamped with a schema (fix-up).** Only Plinth projects get `scene.plinth.schema_version` written on save; ordinary files stay schema 0 and are not given a `scene.plinth` system property at all. Metadata reads use `bl_system_properties_get()` so reading does not instantiate the registered pointer group. The Layout fallback only runs for Plinth projects or ordinary files that contain the Studio workspace. Stock Blender preserves registered metadata through open/re-save without exposing it as an ID custom-property key.
- **`plinth.open_studio` uses the `filepath=` form of `read_homefile` (fix-up).** Calling `read_homefile(app_template=...)` directly inside the add-on operator triggered a Blender 5.2.6 `wm_operator_reports` crash in repeated probes (and `open_mainfile` would leave filepath pointing at the installed `startup.blend`). `plinth.open_studio` instead calls `wm.read_homefile(filepath=<installed startup.blend>, load_ui=True)` (untitled, `bpy.data.filepath == ""`) and then activates the template UI via `bl_app_template_utils.activate`; repeated probe runs and the GUI check are stable.
- **Loaded user files switch only `cycles.device` to GPU (fix-up).** This is documented in `docs/FILE_COMPATIBILITY.md` as the one exception to "change nothing on open": when Studio loads a file whose device is CPU and a GPU is available, only `scene.cycles.device` becomes GPU; the custom-HDRI test verifies world nodes/links, 64 samples, AgX, engine and all other snapshot fields stay unchanged. `ensure_studio_backdrop()` leaves a custom world without the `plinth_backdrop` marker untouched.
- **Bundled studio HDRI is packed in generated `startup.blend`.** Stage 01 resolved `studio.exr` at runtime; Stage 01c also packs it in the generated startup (still resolving the runtime datafile on `open_studio`) so a Plinth-saved sample opens and renders identically in stock Blender on Linux, Windows and macOS. `startup.blend` grows from 81 KB to 177 KB.
- **Factory Layout asset is generated from Blender's factory settings.** `tools/make_layout.py` writes only the factory `Layout` workspace/screen to `addon/plinth/assets/factory_layout.blend` (149 KB), which `make_startup.py` and `save_pre` append. It is recorded in `assets/LICENSES.md` and `REUSE.toml`.
- **`object.plinth` placeholder includes `part_key`, `fingerprint` and `brep_cache`.** These are registered but not populated on adopt/open; no metadata is created lazily until a later feature needs it.
- **Adopted-file Studio workspace addition is documented.** Opening an ordinary `.blend` in Plinth Studio appends the bundled `Studio` workspace/screen in memory so the Studio UI is usable; if the user saves while it is shown, that workspace/screen is the documented UI exception. Opening with Plinth disabled/stock never adds it.
- **Retrofit:** Stage 02+ features do not exist yet, so there were no later-stage tests to retrofit.

## Known issues / not done

- **Re-tessellate and Shots/Variants** arrive in later stages; their UI/hooks are placeholders as described above.
- **B-rep cache is not packed by Save as package.** It remains optional external metadata and is relativized when present; missing cache still opens/renders and warns.
- **Blender prints its normal missing-image messages during the missing-externals probe** (`WARNING Image file ... does not exist`, `ERROR Failed to load 1 image files`, Cycles) and renders the expected pink missing-texture pixels; there is no Python exception and the Plinth warning lists both missing paths. This is Blender's own behavior, not a test failure.
- **Stock screenshots are macOS-only** (Windows/Linux CI runs headlessly), same as Stage 01. They were captured with clean temporary `BLENDER_USER_RESOURCES` directories without Plinth installed. `stock_first_open.png` shows stock Blender's untouched first open of a Plinth file saved with Studio active (Studio tab active, four plain stock 3D viewports with the product visible; the docked Plinth panels are absent because Plinth is not installed—usable, not blank). `stock_studio_tab.png` shows stock Blender with Layout active and the Studio tab visible. Splash was suppressed via a stock-saved `show_splash=False` preference so the first-open file view is visible before any click.
- **Stock UI warning popup is skipped in background mode.** The active warning list and console lines are still populated and tested headlessly; the timer-scheduled `window_manager.popup_menu` runs only in the GUI (Studio uses its top-bar warning button instead).
- **No external `BLENDER_USER_RESOURCES` leak:** compat scripts and harness always use temporary clean user directories for stock runs and the harness temporary user for Plinth runs; the developer's real Blender prefs are not touched.


## Test output (make test, last 40 lines)

Local repo path abbreviated as `<repo>` where relevant (the local checkout folder name must not
appear in the product repo). Local `make lint`: exit 0 (REUSE 117/117). Local `make test`: exit 0,
**54 unit passed**, **26 Blender passed, 0 failed**.

```text
PASSED test_02_hello::test_hello_operator_runs_headless (0.00s)
PASSED test_02_hello::test_hello_operator_is_undoable_and_registered (0.00s)
PASSED test_02_hello::test_hello_panel_is_an_n_panel_in_plinth_category (0.00s)
PASSED test_03_cycles_render::test_cycles_is_available_and_selectable (0.00s)
00:00.776  render           | Saved: '/var/folders/nl/pjztgftx0rxc1kcpwpxs3th00000gn/T/plinth-render-test-sdn3q2rg/default_cube.png'
[cycles-test] 64x64, 4 samples, CPU rendered in 0.05s
PASSED test_03_cycles_render::test_headless_cpu_render_of_default_cube_completes_under_60s (0.06s)
PASSED test_04_startup::test_committed_startup_has_studio_shell_sample_scene_and_defaults (0.94s)
PASSED test_04_startup::test_regenerating_startup_is_deterministic_and_matches_committed (2.37s)
PASSED test_05_studio::test_fresh_install_studio_shell_probe (0.50s)
[compat] plinth->stock: MAE=0.0000% p99=0.0000% (limits 0.5% / 3.0%)
PASSED test_06_file_compat::test_plinth_to_stock_opens_with_layout_no_drivers_and_same_render (3.64s)
[compat] stock->plinth (Studio): MAE=0.0000% p99=0.0000% (limits 0.5% / 3.0%)
PASSED test_06_file_compat::test_stock_to_plinth_shows_every_object_and_same_render (2.16s)
[compat] stock untouched re-save: MAE=0.0000% p99=0.0000% (limits 0.5% / 3.0%)
PASSED test_06_file_compat::test_stock_scene_saved_untouched_keeps_ids_custom_props_and_render (4.06s)
[compat] metadata survived Plinth save -> stock open/save -> Plinth open (schema=1)
PASSED test_06_file_compat::test_metadata_survives_stock_roundtrip (1.95s)
[compat] python-driver lint: 0 Python drivers in Plinth-saved sample files
PASSED test_06_file_compat::test_python_driver_lint_saved_file_has_none (0.97s)
[compat] Plinth project Python driver kept unchanged and flagged with warning
PASSED test_06_file_compat::test_plinth_project_python_driver_is_kept_and_warned (1.01s)
[compat] missing externals warned and rendered; pink-ish pixels=2605/4096
PASSED test_06_file_compat::test_missing_externals_warn_and_render_without_exception (1.17s)
[compat] schema guard: newer schema warned, Plinth data read-only, Blender data editable, schema preserved
PASSED test_06_file_compat::test_newer_schema_warns_read_only_and_keeps_blender_editable (1.49s)
[compat] EEVEE respected on open; Switch to Cycles operator switched on click
PASSED test_06_file_compat::test_eevee_file_is_respected_and_has_switch_banner_operator (0.98s)
[compat] save hook added standard Layout workspace with VIEW_3D (ordinary file with Studio workspace; no schema stamp)
PASSED test_06_file_compat::test_save_hook_adds_factory_layout_when_missing (2.48s)
[compat] File menu/operators OK: Open .blend, native Append, Save as package packed external image
PASSED test_06_file_compat::test_file_menu_entries_open_append_and_save_as_package (0.51s)
[compat] ordinary file kept both drivers, absolute image path and schema 0 in stock UI and Studio; Python driver flagged with warning
PASSED test_06_file_compat::test_ordinary_file_drivers_and_absolute_path_are_never_changed (4.95s)
[compat] custom HDRI world/64 samples/AgX unchanged in Studio; device CPU->GPU (gpu_available=True); backdrop left untouched
PASSED test_06_file_compat::test_custom_hdri_world_and_render_settings_untouched_except_gpu_device (1.56s)
Blender 5.2.6 LTS (hash 7ff2de0bb2c1 built 2026-12-15 01:37:31)
[plinth-suite] 26 passed, 0 failed
[plinth-harness] OK
Blender 5.2.6 LTS (hash 7ff2de0bb2c1 built 2026-12-15 01:37:31)
```

## Screenshots (paths under handback/img/STAGE-01c/)

- `handback/img/STAGE-01c/stock_open.png` — stock Blender GUI (no Plinth installed) opening the Plinth-saved studio file with UI loaded, switched to the standard **Layout** workspace: stock `File/Edit/Render/Window/Help`, `Layout` + `Studio` workspace tabs, Outliner with the product objects, Properties Scene/Camera, `Camera Perspective` viewport. OCR confirms all of the above.

## Questions for the PM

None.


## Fix-up (Stage 01c review pass)

Commits and CI:

- Fix-up implementation + screenshots: `0c8eb44` (`stage 01c: fix-up non-destructive saves, GPU launch and warnings`). CI run `50664688241` (https://github.com/bryncou/plinth/actions/runs/50664688241): `ubuntu-latest`, `windows-latest`, `macos-15` all `success`.
- Fix-up handback: `41f7645` (`stage 01c: document fix-up handback`). CI run `50665992359`: `ubuntu-latest`, `windows-latest`, `macos-15` all `success`.
- Base Stage 01c: `0c1d478` (CI run `50321333877`) and `8ac272c` (CI run `50322648219`), both green on all three OSes.

One line per fix, with the test that proves it:

- **Fix 1 — save hook never changes/deletes ordinary data.** `plinth_props.is_plinth_project()` uses non-instantiating `bl_system_properties_get()` reads; the save hook only ensures `Layout` for an ordinary file that contains the Studio workspace and never writes schema/paths/touches drivers; Plinth projects sync schema/paths/state; `is_python_driver(driver_type, expression, is_simple)` allows simple expressions; Python drivers are flagged, not removed. Tests: `test_06_file_compat::test_stock_scene_saved_untouched_keeps_ids_custom_props_and_render` (schema 0 and no `scene.plinth` system property in stock check), `test_06_file_compat::test_ordinary_file_drivers_and_absolute_path_are_never_changed` (stock UI + Studio; simple + Python driver, absolute image path, schema 0, warning list, stock check no `scene.plinth`), `test_06_file_compat::test_plinth_project_python_driver_is_kept_and_warned` (Plinth schema 1, driver kept, warning, stock scan finds 1), `test_06_file_compat::test_python_driver_lint_saved_file_has_none` (Plinth-saved sample has 0), `test_06_file_compat::test_save_hook_adds_factory_layout_when_missing`, and unit `test_compat_core::test_python_driver_and_path_helpers`.
- **Fix 2 — GPU backend, Studio launch, loaded-file device, backdrop.** `core/devices.choose_backend` uses METAL → OPTIX → CUDA → HIP → ONEAPI; `detect_cycles_device` refreshes/counts non-CPU devices, respects an existing backend, enables chosen devices and falls back to CPU; `_is_template_startup_file()` treats empty filepath + Studio workspace as the template startup; `plinth.open_studio` uses `wm.read_homefile(filepath=..., load_ui=True)` + template activation so `bpy.data.filepath == ""`; user-file activation changes only `scene.cycles.device` CPU→GPU when available; `ensure_studio_backdrop()` returns an unmarked custom world untouched. Tests: unit `test_compat_core::test_device_backend_choice_order`; `test_05_studio::test_fresh_install_studio_shell_probe` (untitled open + fresh `read_homefile(app_template=...)` defaults); `test_06_file_compat::test_custom_hdri_world_and_render_settings_untouched_except_gpu_device` (world node types/links, 64 samples, AgX unchanged; only `cycles.device` changed CPU→GPU on this Mac; backdrop remained custom).
- **Fix 3 — warnings in the UI, not just console.** Module-level `file_compat.ACTIVE_WARNINGS` holds missing externals, newer-schema/read-only and Python-driver warnings; Studio top bar draws `⚠ N file warnings` beside Switch to Cycles (`plinth.show_warnings`) and opens a popup listing each full message; stock UI schedules one timer popup via `window_manager.popup_menu` (skipped in background); console lines remain. Tests: `test_06_file_compat::test_missing_externals_warn_and_render_without_exception` (warning list has both paths; `show_warnings_result: FINISHED`), `test_06_file_compat::test_newer_schema_warns_read_only_and_keeps_blender_editable` (warning list + read-only poll false), `test_06_file_compat::test_ordinary_file_drivers_and_absolute_path_are_never_changed` (driver warning list; Studio operator FINISHED), `test_05_studio` (operator registration).
- **Fix 4 — Studio-mode render compare.** Harness `run_plinth(..., studio=True)` / `render_compare(..., b_runner="plinth_studio")` (and `studio=True` convenience with the default runner) runs `open_studio` → `open_blend` → activation → render settings → render; criterion 2 uses it. Test: `test_06_file_compat::test_stock_to_plinth_shows_every_object_and_same_render`, log line `[compat] stock->plinth (Studio): MAE=0.0000% p99=0.0000%`.
- **Fix 5 — read-only poll rule and screenshots.** Added “Every operator that writes Plinth metadata must check `scene.plinth.read_only` in `poll()` and say why it is disabled.” to `docs/CONVENTIONS.md` §12; `PLINTH_OT_studio_defaults.poll()` checks read-only and sets a message; added the two stock screenshots below. Tests: `test_06_file_compat::test_newer_schema_warns_read_only_and_keeps_blender_editable` (`studio_defaults_poll: false`) and unit `test_compat_core::test_file_compatibility_docs_and_fixture_exist`.


Mac GPU check:

- Backend chosen: **METAL** — `Apple M5 (GPU - 10 cores)`, `use = True`; CPU `Apple M5`, `use = False`.
- Studio scene device: **GPU** (`scene.cycles.device == "GPU"`, `prefs.compute_device_type == "METAL"`).
- Top-bar Render uses `render.render`; the Mac GUI default keymap maps F12 (Screen) to `render.render` (same operator). Ran the operator in the Studio GUI with `--log "cycles,render" --log-level info`:
```text
00:01.654  cycles           | Added device "Apple M5 (GPU - 10 cores)" with id "METAL_Apple M5 (GPU - 10 cores)".
00:01.775  cycles           | Using METAL layout.
00:03.505  cycles           | Using METAL layout.
                            | Path tracing on: Apple M5 (GPU - 10 cores) (Metal) (display) [METAL_Apple M5 (GPU - 10 cores)]
RENDER_RESULT {'FINISHED'} DEVICE_AFTER GPU
```
- F12/top-bar render device: **GPU via Metal** (no CPU fallback; GUI Studio device printed `GPU` and `BACKEND METAL`).

Fix-up screenshots under `handback/img/STAGE-01c/`:

- `stock_first_open.png` (3024×1658) — clean stock Blender with no Plinth installed, opening the Plinth file saved with Studio active, captured before any click: stock `File/Edit/Render/Window/Help`, `Layout` + `Studio` tabs with Studio active, four plain stock 3D viewports showing the product and floor (usable, not blank; Plinth's docked panels are absent because Plinth is not installed).
- `stock_studio_tab.png` (3024×1658) — same stock session switched to Layout, showing the `Studio` tab next to `Layout` plus stock Outliner/Properties and the product.


Updated data-footprint table (adds GPU-device exception; removes schema stamp on ordinary files):

| Data | Location | When it is written | Notes |
|---|---|---|---|
| `schema_version` | registered `scene.plinth` PropertyGroup | Starter template schema 1; save hook writes installed schema only for Plinth projects (unless read-only) | Ordinary files stay schema 0 and a stock check confirms `scene.plinth` is not written; metadata reads use `bl_system_properties_get()`. |
| `read_only` | `scene.plinth` runtime property (`SKIP_SAVE`) | `load_post` for a newer schema | Never persisted; Blender data stays editable; metadata-writing operators check it in `poll()` and say why disabled. |
| `part_key`, `fingerprint`, `brep_cache` | registered `object.plinth` PropertyGroup | Lazily when a feature/test sets them | No metadata created by adopt/open. |
| `plinth_*` raw ID props | e.g. `scene["plinth_test_metadata"]` | Only when a feature/test writes them | Preserved by stock open/re-save. |
| `Studio` workspace + screen | `bpy.data.workspaces` / `screens` | Appended from bundled template when an ordinary file opens in Studio and lacks it | Documented UI exception; saved only if user saves while Studio is shown. |
| `Layout` workspace + screen | `bpy.data.workspaces` / `screens` | Generated in `startup.blend`; save hook appends factory Layout for Plinth projects or ordinary files containing the Studio workspace | No Layout is added to an ordinary file without Studio. |
| `cycles.device` | native `scene.cycles.device` | Studio activation of an existing user file when it says CPU and a GPU is available; template startup also detects GPU | **Documented load-time exception:** only `cycles.device` changes CPU→GPU on GPU machines; world/materials, samples, view transform, engine and other data stay unchanged. Stock compare forces CPU. |
| Packed HDRI / images | image packed data | Startup packs `studio.exr`; Save as package packs external images/HDRIs | Portable stock render on all OSes. |
| Relative external paths | image `filepath`, `object.plinth.brep_cache` | Save hook relativizes existing absolute paths for Plinth projects only; Save as package handles remaining externals | Ordinary saves never rewrite paths; missing files keep their path and warn. |

Fix-up test output (`make test`, last 40 lines):

```text
PASSED test_02_hello::test_hello_operator_runs_headless (0.00s)
PASSED test_02_hello::test_hello_operator_is_undoable_and_registered (0.00s)
PASSED test_02_hello::test_hello_panel_is_an_n_panel_in_plinth_category (0.00s)
PASSED test_03_cycles_render::test_cycles_is_available_and_selectable (0.00s)
00:00.776  render           | Saved: '/var/folders/nl/pjztgftx0rxc1kcpwpxs3th00000gn/T/plinth-render-test-sdn3q2rg/default_cube.png'
[cycles-test] 64x64, 4 samples, CPU rendered in 0.05s
PASSED test_03_cycles_render::test_headless_cpu_render_of_default_cube_completes_under_60s (0.06s)
PASSED test_04_startup::test_committed_startup_has_studio_shell_sample_scene_and_defaults (0.94s)
PASSED test_04_startup::test_regenerating_startup_is_deterministic_and_matches_committed (2.37s)
PASSED test_05_studio::test_fresh_install_studio_shell_probe (0.50s)
[compat] plinth->stock: MAE=0.0000% p99=0.0000% (limits 0.5% / 3.0%)
PASSED test_06_file_compat::test_plinth_to_stock_opens_with_layout_no_drivers_and_same_render (3.64s)
[compat] stock->plinth (Studio): MAE=0.0000% p99=0.0000% (limits 0.5% / 3.0%)
PASSED test_06_file_compat::test_stock_to_plinth_shows_every_object_and_same_render (2.16s)
[compat] stock untouched re-save: MAE=0.0000% p99=0.0000% (limits 0.5% / 3.0%)
PASSED test_06_file_compat::test_stock_scene_saved_untouched_keeps_ids_custom_props_and_render (4.06s)
[compat] metadata survived Plinth save -> stock open/save -> Plinth open (schema=1)
PASSED test_06_file_compat::test_metadata_survives_stock_roundtrip (1.95s)
[compat] python-driver lint: 0 Python drivers in Plinth-saved sample files
PASSED test_06_file_compat::test_python_driver_lint_saved_file_has_none (0.97s)
[compat] Plinth project Python driver kept unchanged and flagged with warning
PASSED test_06_file_compat::test_plinth_project_python_driver_is_kept_and_warned (1.01s)
[compat] missing externals warned and rendered; pink-ish pixels=2605/4096
PASSED test_06_file_compat::test_missing_externals_warn_and_render_without_exception (1.17s)
[compat] schema guard: newer schema warned, Plinth data read-only, Blender data editable, schema preserved
PASSED test_06_file_compat::test_newer_schema_warns_read_only_and_keeps_blender_editable (1.49s)
[compat] EEVEE respected on open; Switch to Cycles operator switched on click
PASSED test_06_file_compat::test_eevee_file_is_respected_and_has_switch_banner_operator (0.98s)
[compat] save hook added standard Layout workspace with VIEW_3D (ordinary file with Studio workspace; no schema stamp)
PASSED test_06_file_compat::test_save_hook_adds_factory_layout_when_missing (2.48s)
[compat] File menu/operators OK: Open .blend, native Append, Save as package packed external image
PASSED test_06_file_compat::test_file_menu_entries_open_append_and_save_as_package (0.51s)
[compat] ordinary file kept both drivers, absolute image path and schema 0 in stock UI and Studio; Python driver flagged with warning
PASSED test_06_file_compat::test_ordinary_file_drivers_and_absolute_path_are_never_changed (4.95s)
[compat] custom HDRI world/64 samples/AgX unchanged in Studio; device CPU->GPU (gpu_available=True); backdrop left untouched
PASSED test_06_file_compat::test_custom_hdri_world_and_render_settings_untouched_except_gpu_device (1.56s)
Blender 5.2.6 LTS (hash 7ff2de0bb2c1 built 2026-12-15 01:37:31)
[plinth-suite] 26 passed, 0 failed
[plinth-harness] OK
Blender 5.2.6 LTS (hash 7ff2de0bb2c1 built 2026-12-15 01:37:31)
```
