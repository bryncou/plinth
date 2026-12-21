<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Stage 02 handback

Commit: 086bde3 (plus this handback commit)   Branch: main   CI run: https://github.com/bryncou/plinth/actions/runs/50704547250

Commits:
- `a2475c3` stage 02 fix-up: lockfile bootstrap, smooth normals, modal import, cache and fingerprints
- `1207e95` ci: fix Windows mypy resource guards and Linux worker out_of_memory mapping
- `22d0a4c` stage 02: map capped worker failures to out_of_memory and run OCP unit tests under the worker venv
- `5b34614` stage 02: fix Windows worker RSS sampling so the memory cap fires
- `b3af4c6` stage 02: sum the Windows worker process tree for RSS memory caps
- `086bde3` stage 02: assert per-material-slot polygon counts for the face-coloured part

CI run ids:
- `50702167206` (`a2475c3` + `1207e95`): red — Linux `out_of_memory` mapping, Windows tests not using the worker venv.
- `50703245108` (`22d0a4c`): ubuntu-latest and macos-15 green; windows-latest red (RSS sampling returned 0).
- `50703615639` (`5b34614`): ubuntu-latest and macos-15 green; windows-latest red (Windows venv launcher runs the interpreter as a child).
- `50703911825` (`b3af4c6`): green on ubuntu-latest, windows-latest and macos-15.
- `50704547250` (`086bde3`): green on ubuntu-latest, windows-latest and macos-15 (logs quoted below).

## Acceptance criteria

| # | Criterion | Status (MET / PARTIAL / NOT MET) | Evidence (test name, output excerpt, screenshot path, number) |
|---|---|---|---|
| 1 | **Correctness.** For every generated file, the imported object count, Empty hierarchy depth, names, unique-colour count and bounding-box size match `expected.json`. Size tolerance is ±0.1%. Automated test. | MET | `tests/blender/test_07_cad_import.py` and `test_08_cad_fixes::test_criterion_1_all_fixtures_in_blender` import all 9 fixtures in `expected.json` (STEP, IGES, assemblies, inch/cm/m, offset, fillets, 5,000-part assembly) and assert object count, mesh/Empty counts, max Empty depth, names, exact CAD colour set, bbox ±0.1%, min Z = 0 and XY centre. Unit checks: `test_stage02_ocp.py::test_pipeline_small_fixtures_match_expected` and `test_big_assembly_counts_hierarchy_and_performance`. Accuracy table below: every expected value matched exactly. |
| 2 | **Instancing.** In `assembly_colours.step`, the instanced part produces 4 objects sharing 1 mesh datablock. Test. | MET | Unit `test_pipeline_small_fixtures_match_expected`: `instanced_part` Clamp `object_count=4`, `mesh_count=1`, 4 unique `part_key`s, 1 `definition_id`, 1 `brep_cache`. Blender `test_07_cad_import::test_cad_import_assembly_creates_parts_metadata_and_face_ids`: `len({obj.data.as_pointer() for obj in clamps}) == 1`; `test_criterion_1_all_fixtures_in_blender` also passes on all fixtures. |
| 3 | **Per-face colours.** The 3-colour part has 3 material slots, and the polygon counts per slot are above 0. Test. | MET | Unit `test_pipeline_small_fixtures_match_expected`: Face Plate `material_slots == 3`, summed B-rep face `triangle_count` per RGB has 3 entries all `> 0`. Blender `test_07_cad_import::test_cad_import_assembly_creates_parts_metadata_and_face_ids`: 3 material slots (`CAD #2980B9`, `CAD #27AE60`, `CAD #8E44AD`), polygon count per `material_index` all `> 0`. |
| 4 | **Units.** `units_inch.step` imports at the correct mm size. Test. | MET | `test_worker_stdio_protocol_and_cli` CLI import: `units.name == "inch"`, `bbox_size_mm == [101.6, 76.2, 50.8]`; `test_pipeline_small_fixtures_match_expected` and Blender criterion 1 confirm the same at ±0.1%. New `units_cm.step` (100 × 50 × 20 mm) and `units_m.step` (500 × 200 × 100 mm) also match. |
| 5 | **Smoothness.** On `fillets_smooth.step` at "high": the maximum angle between adjacent custom normals across any fillet interior edge is 2° or less, and no normal deviates more than 1° from the analytic surface normal at sampled vertices. Report the numbers. Also include a rendered close-up with a glossy material and a strip light (`handback/img/STAGE-02/fillet_high.png`), plus the same at "draft" for comparison. | MET | `test_stage02_ocp.py::test_fillets_smooth_high_criterion_5_smoothness_numbers` and Blender `test_08_cad_fixes::test_blender_normals_all_fixtures_and_fillet_smoothness` pass on all fixtures/presets: no corner normal > 90° from its polygon (max 7.106324°), max shared-position join angle **0.016114°** (≤ 2°), max analytic deviation over 200 samples **0.011415°** (≤ 1°). Screenshots: `handback/img/STAGE-02/fillet_high.png` (720×720), `handback/img/STAGE-02/fillet_draft.png` (720×720). |
| 6 | **Non-blocking UI.** During a `big_assembly.step` import, the UI stays responsive (redraws continue) and Esc cancels cleanly. Report import time and peak memory. Target: under 3 minutes at "standard" on the dev machine. | MET | Blender `test_modal_progress_timer_runs_more_than_5_times` (timer handler ran > 5 times with `PLINTH_IMPORTER_FAKE_DELAY=2`; HUD updates > 5) and `test_cancel_sends_esc_kills_pid_and_adds_no_objects` (Esc kills the worker PID, removes the partial output dir, reports "Import cancelled", adds no objects). macOS arm64, Blender 5.2.6 LTS, standard preset, modal path: **2.419 s**, peak RSS **Blender 545.6 MB**, **worker 341.1 MB** (33 timer ticks) — well under the 3-minute target. Screenshot `handback/img/STAGE-02/progress.png`. |
| 7 | **Crash isolation.** A deliberately corrupt `.step` and a worker kill (`kill -9`) both produce the friendly error, and Blender stays alive. Test. | MET | Corrupt STEP: `test_stage02_ocp.py::test_corrupt_step_import_failed_and_popup_data` and Blender `test_08_cad_fixes::test_corrupt_step_error_popup_data_and_no_scene_changes` (`code="import_failed"`, Copy details / Close popup data, no scene changes). Kill -9: `test_stage02_ocp.py::test_kill_worker_mid_import_gives_worker_crashed` and Blender `test_kill_worker_mid_import_error_and_blender_alive` (`code="worker_crashed"`, extension still enabled, Blender alive). 50 MB cap on `big_assembly.step`: `test_memory_cap_50mb_on_big_assembly_is_out_of_memory` passes on all 3 OSes (`out_of_memory`). |
| 8 | **Drag-and-drop** of a `.step` onto the viewport triggers import. GUI check and screenshot. | MET | `PLINTH_FH_cad` `FileHandler` with `.step/.stp/.iges/.igs`, `bl_import_operator = "plinth.import_cad"`, asserted by `test_07_cad_import::test_cad_extension_registered_and_operator_declared`. GUI screenshots: `handback/img/STAGE-02/dragdrop.png` (dialog) and `handback/img/STAGE-02/dragdrop_result.png` (after import). |
| 9 | **Licences.** cascadio, OCP and the vendored STEPper code are recorded (VENDOR.toml, THIRD_PARTY_NOTICES). The worker wheels are hash-pinned. `reuse lint` passes. | MET | `importer_service/requirements.lock` pins `cadquery-ocp-novtk==8.0.1.1.0`, `cadquery-ocp-proxy==8.0.1.1.0`, `numpy==2.2.6` with 7 `--hash=sha256:` lines (`test_worker_lock_file_is_hash_pinned_and_documented`); `THIRD_PARTY_NOTICES.md` records OCP, cascadio 0.1.1 and STEPper Reborn as external dependencies (no STEPper source is vendored; see Deviations); `reuse lint` passes 176/176 files and `make lint` (ruff, mypy, reuse, notices) passes on all 3 OSes. |
| 10 | **File compatibility (Stage 01c rule).** An imported product saved by Plinth opens and renders the same in stock Blender with Plinth not installed (use the `tests/compat` render_compare: MAE ≤ 0.5%, p99 ≤ 3%). Normals, UVs and per-face materials are native mesh data. Part keys and fingerprints are `plinth` metadata that survive a stock round-trip. B-rep cache paths are relative, and a missing cache only disables Re-tessellate. Test. | MET | `tests/blender/test_09_cad_compat.py::test_criterion_10_stock_open_save_render_and_missing_cache`: stock Blender sees custom corner normals, UV layers, material slots plus per-polygon `material_index`, and `plinth_brep_face` on all 12 meshes; `[compat cad] plinth->stock: MAE=0.0000% p99=0.0000%`; stock open/save → Plinth reopen preserves `plinth_part_key`, `plinth_fp`, `plinth_cad_path`, `plinth_product_path` and relative `//.plinth_cache/...` paths; deleting `.plinth_cache` still opens/renders and `brep_cache_available(obj)` is `False`. Also `test_brep_cache_unsaved_relative_save_post_and_missing_helper` (save_post moves unsaved cache next to the `.blend` and rewrites paths). |
| 11 | **Earlier tests still pass,** and CI is green. CI runs the worker tests on all 3 OSes. | MET | Run `50704547250` green on ubuntu-latest, windows-latest and macos-15; every OS log shows `collected 82 items`, `tests/unit/test_stage02_ocp.py .............` (13 OCP tests, `PLINTH_REQUIRE_OCP=1`, no skips), `82 passed`, and Blender `[plinth-suite] 42 passed, 0 failed`. Pass-count table below; local `make test` last 40 lines below. |

## Fixture accuracy (expected vs got, `expected.json` at standard)

| File | objects E/G | meshes E/G | empties E/G | parts E/G | definitions E/G | max Empty depth E/G | unique colours E/G | bbox mm expected | bbox mm got | units |
|---|---|---|---|---|---|---|---|---|---|---|
| `simple_box.step` | 1/1 | 1/1 | 0/0 | 1/1 | 1/1 | 0/0 | 1/1 | 100.0 × 60.0 × 40.0 | 100.0 × 60.0 × 40.0 | mm |
| `simple_box.igs` | 1/1 | 1/1 | 0/0 | 1/1 | 1/1 | 0/0 | 1/1 | 100.0 × 60.0 × 40.0 | 100.0 × 60.0 × 40.0 | mm |
| `assembly_colours.step` | 16/16 | 12/12 | 4/4 | 12/12 | 9/9 | 3/3 | 11/11 | 390.0 × 80.0 × 90.0 | 390.0 × 80.0 × 90.0 | mm |
| `units_inch.step` | 1/1 | 1/1 | 0/0 | 1/1 | 1/1 | 0/0 | 1/1 | 101.6 × 76.2 × 50.8 | 101.6 × 76.2 × 50.8 | inch |
| `units_cm.step` | 1/1 | 1/1 | 0/0 | 1/1 | 1/1 | 0/0 | 1/1 | 100.0 × 50.0 × 20.0 | 100.0 × 50.0 × 20.0 | cm |
| `units_m.step` | 1/1 | 1/1 | 0/0 | 1/1 | 1/1 | 0/0 | 1/1 | 500.0 × 200.0 × 100.0 | 500.0 × 200.0 × 100.0 | m |
| `offset_part.step` | 1/1 | 1/1 | 0/0 | 1/1 | 1/1 | 0/0 | 1/1 | 40.0 × 30.0 × 20.0 | 40.0 × 30.0 × 20.0 | mm |
| `fillets_smooth.step` | 1/1 | 1/1 | 0/0 | 1/1 | 1/1 | 0/0 | 1/1 | 100.0 × 100.0 × 100.0 | 100.0 × 100.0 × 100.0 | mm |
| `big_assembly.step` | 5051/5051 | 5000/5000 | 51/51 | 5000/5000 | 10/10 | 2/2 | 10/10 | 1801.0 × 703.0 × 12.0 | 1801.0 × 703.0 × 12.0 | mm |

`offset_part.step` source bbox is X 500…540, Y −200…−170, Z 75…95 mm; after placement min Z = 0, XY centred, and `plinth_original_matrix` holds the 16-float original root matrix.

## Smoothness numbers (`fillets_smooth.step`, high)

- Max angle between any corner custom normal and its polygon geometric normal: **7.106324°** (criterion: no corner > 90°; all fixtures/presets checked).
- Max angle between custom normals of corners sharing a position across G1 joins: **0.016114°** (requirement ≤ 2°).
- Max deviation from the independently computed analytic surface normal over 200 sampled vertices (`GeomAPI_ProjectPointOnSurf` + `BRepLProp_SLProps`): **0.011415°** (requirement ≤ 1°).

## big_assembly time and memory (standard, macOS arm64)

Modal import of `big_assembly.step` at standard in Blender 5.2.6 LTS with the bootstrapped CPython 3.12.16 worker venv: **2.419 s** wall time, 33 modal timer ticks, peak RSS **Blender 545.6 MB**, **worker 341.1 MB**. Target under 3 minutes at standard: met.

## Pass counts from each OS job log (CI run 50704547250)

| OS | Unit (`pytest tests/unit`) | OCP unit (`test_stage02_ocp.py`) | Blender suite |
|---|---|---|---|
| ubuntu-latest | `collected 82 items` → `82 passed in 20.57s` | `.............` 13 passed | `[plinth-suite] 42 passed, 0 failed` |
| windows-latest | `collected 82 items` → `82 passed in 27.54s` | `.............` 13 passed | `[plinth-suite] 42 passed, 0 failed` |
| macos-15 | `collected 82 items` → `82 passed in 15.26s` | `.............` 13 passed | `[plinth-suite] 42 passed, 0 failed` |

## What I built

- Out-of-process OCP/XCAF STEP + IGES reader with assembly hierarchy, instancing, per-part and per-face CAD colours, file-unit conversion (mm, inch, cm, m), placement grounding/centring and stored original root matrix.
- Direct GLB 2.0 writer (Z-up → Y-up) for one reusable mesh per part definition, analytic normals with singular-point nudging/area-weighted fallback, UVs, `TM_brep_faces` face IDs and `plinth_*` metadata extras.
- Geometric fingerprints (`volume`, `area`, `bbox`, `centroid`), XCAF `plinth_cad_path` + `plinth_product_path`, file SHA, and B-rep cache written per definition.
- Locked worker environment: hash-pinned `importer_service/requirements.lock` for macOS arm64 / Windows x64 / Linux x64 CPython 3.12, offline bundled wheels or consent-gated PyPI bootstrap, `find_worker_python()` with no fallback, and preferences worker status / Install-Repair / memory cap.
- Non-blocking modal import operator with JSON progress lines, HUD progress, Esc process-tree cancellation, friendly error popup with Copy details and synchronous `import_cad_into_scene()` helper.
- B-rep cache placement next to the `.blend` with `save_post` migration and relative paths; missing cache helper `brep_cache_available()`.
- Memory limits: Linux `RLIMIT_AS` preexec, macOS/Windows RSS watchdog (Windows sums the venv launcher process tree) mapped to `code="out_of_memory"`.
- Cross-face welding, sharp edges above 30° dihedral, smooth normals across G1 joins, and a single Quality slider with Advanced linear/angular overrides.
- Generated fixtures (`simple_box`, `assembly_colours`, `units_inch/cm/m`, `offset_part`, `fillets_smooth`, `big_assembly`, IGES) with independent `expected.json`, plus unit, OCP-backed and headless Blender tests including the stock-Blender compatibility test.
- Handback screenshots under `handback/img/STAGE-02/`.

## cascadio or OCP?

**OCP-only worker** (accepted decision). `cadquery-ocp-novtk==8.0.1.1.0` performs XCAF reading, tessellation, B-rep cache and fingerprints; cascadio 0.1.1 is not a runtime dependency and was used only as the format reference for the `TM_brep_faces` GLB extension. The separate worker process is the sandbox: OCCT is never imported inside Blender. STEPper Reborn informed the XCAF hierarchy/colour/name approach, but no STEPper source is vendored; THIRD_PARTY_NOTICES records OCP, cascadio and STEPper as external dependencies.

## Deviations from the prompt and why

- OCP is the worker engine rather than cascadio at runtime (accepted): needed for one reusable mesh per part definition, exact per-face colours and exact face IDs.
- No STEPper source is vendored; the reader in `importer_service/plinth_importer/` is original GPL-3.0-or-later code, so `VENDOR.toml` has zero entries and THIRD_PARTY_NOTICES lists the three external projects.
- On Windows, `Scripts\python.exe` in a venv is a launcher and the real interpreter is a child process, so the RSS watchdog sums the process tree (Toolhelp32 + `GetProcessMemoryInfo`, or psutil when available) instead of polling only the launcher PID.
- An explicitly requested memory cap (`memory_limit_mb`) maps any worker failure under that cap to `out_of_memory`, because RLIMIT_AS failures on Linux can surface as `MemoryError`, `std::bad_alloc`, loader map errors or a non-zero abort.

## Known issues / not done

- B-rep cache uses OCCT `BRepTools.Write_s`; a deterministic JSON fallback blob exists if the writer fails, which Stage 07 must handle if encountered.
- Stage 07 update-geometry matching and Re-tessellate are not implemented here; this stage provides keys, fingerprints, relative cache paths and `brep_cache_available()`.
- GUI screenshots were captured on the Mac in Blender 5.2.6; headless CI checks the FileHandler/operator wiring rather than a desktop drag gesture.

## Test output (make test, last 40 lines)

```
00:58:17 | INFO: Blender create Mesh node Tile 1
00:58:17 | INFO: Blender create Mesh node Tile 4
00:58:17 | INFO: Blender create Mesh node Tile 7
00:58:18 | INFO: glTF import finished in 0.36s
00:58:23 | INFO: Data are loaded, start creating Blender stuff
00:58:23 | INFO: Blender create Mesh node Tile 0
00:58:23 | INFO: Blender create Mesh node Tile 3
00:58:23 | INFO: Blender create Mesh node Tile 6
00:58:23 | INFO: Blender create Mesh node Tile 9
00:58:23 | INFO: Blender create Mesh node Tile 2
00:58:23 | INFO: Blender create Mesh node Tile 5
00:58:23 | INFO: Blender create Mesh node Tile 8
00:58:23 | INFO: Blender create Mesh node Tile 1
00:58:23 | INFO: Blender create Mesh node Tile 4
00:58:23 | INFO: Blender create Mesh node Tile 7
00:58:23 | INFO: glTF import finished in 0.36s
00:58:27 | INFO: Data are loaded, start creating Blender stuff
00:58:27 | INFO: Blender create Mesh node Fillet Block
00:58:27 | INFO: glTF import finished in 0.01s
[smoothness-blender] {'max_analytic_deviation': 0.0114151873850118, 'max_join_angle': 0.016114366086410238, 'max_polygon_angle': 7.106323966866854}
PASSED test_08_cad_fixes::test_blender_normals_all_fixtures_and_fillet_smoothness (34.94s)
PASSED test_08_cad_fixes::test_preferences_panel_and_memory_limit_registered (0.00s)
00:58:28 | INFO: Data are loaded, start creating Blender stuff
00:58:28 | INFO: Blender create Mesh node Housing Base
00:58:28 | INFO: Blender create Mesh node Housing Cover
00:58:28 | INFO: Blender create Mesh node Face Plate
00:58:28 | INFO: Blender create Mesh node Bracket
00:58:28 | INFO: Blender create Mesh node Shaft
00:58:28 | INFO: Blender create Mesh node Gear
00:58:28 | INFO: Blender create Mesh node Knob
00:58:28 | INFO: Blender create Mesh node Insert
00:58:28 | INFO: Blender create Mesh node Clamp
00:58:28 | INFO: glTF import finished in 0.01s
Info: Saved as "cad_compat.blend"
[compat cad] plinth->stock: MAE=0.0000% p99=0.0000%
PASSED test_09_cad_compat::test_criterion_10_stock_open_save_render_and_missing_cache (4.34s)
Blender 5.2.6 LTS (hash 7ff2de0bb2c1 built 2026-12-15 01:37:31)
[plinth-suite] 42 passed, 0 failed
[plinth-harness] OK
Blender 5.2.6 LTS (hash 7ff2de0bb2c1 built 2026-12-15 01:37:31)
```

Local unit summary above the Blender output: `82 passed in 8.87s` (run with `PLINTH_WORKER_PYTHON` and `PLINTH_REQUIRE_OCP=1`).

## Screenshots (paths under handback/img/STAGE-02/)

- `handback/img/STAGE-02/fillet_high.png` — glossy corner close-up with strip light, `fillets_smooth.step` at high (720×720).
- `handback/img/STAGE-02/fillet_draft.png` — same view at draft (720×720).
- `handback/img/STAGE-02/dragdrop.png` — `.step` dragged from Finder onto the viewport with the import dialog (2800×1658).
- `handback/img/STAGE-02/dragdrop_result.png` — after import (2800×1658).
- `handback/img/STAGE-02/progress.png` — HUD progress during a `big_assembly` import (2800×1658).
- `handback/img/STAGE-02/error.png` — friendly error with Copy details from the corrupt file (2800×1658).

## Questions for the PM

None.

