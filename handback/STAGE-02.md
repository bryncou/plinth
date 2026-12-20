<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Stage 02 handback

Commit: uncommitted working tree (HEAD 32f1a41)   Branch: main   CI run: not run locally

## Acceptance criteria
| # | Criterion | Status (MET / PARTIAL / NOT MET) | Evidence (test name, output excerpt, screenshot path, number) |
|---|---|---|---|
| 1 | Out-of-process STEP/IGES importer service with JSON-lines stdio protocol | MET | `importer_service/plinth_importer/` (`__main__.py`, `worker.py`, `xcaf.py`, `pipeline.py`); `test_worker_stdio_protocol_and_cli` and `test_worker_protocol_handles_ping_errors_and_shutdown_without_occt` pass: `ping`, `import`, `not_found`, `shutdown` return one JSON object per line; OCCT diagnostics stay on stderr. |
| 2 | STEP and IGES reading through OCP XCAF with units converted to metres | MET | STEP: `test_pipeline_small_fixtures_match_expected` (simple, assembly, inch, fillets); `units_inch.step` bbox `4.0 × 3.0 × 2.0 mm`, units `inch`; IGES: `simple_box.igs` fixture and pipeline test pass with bbox `100.0 × 60.0 × 40.0 mm`, name `Simple Box`, colour `#4080C0`. |
| 3 | GLB output with part/assembly hierarchy and one mesh per part definition | MET | Assembly pipeline test: `object_count=16`, `mesh_count=12`, `empty_count=4`, `part_count=12`, `part_definition_count=9`; GLB has 16 nodes and 9 meshes; Blender test checks `Housing Base` parent `Housing`, `Face Plate` parent `Housing`, `Drive` parent `Mechanism`, four `Clamp` occurrences share one mesh datablock. |
| 4 | Per-part and per-face colours become named materials | MET | `Face Plate` definition has 6 faces / 3 colours (`#2980B9`, `#27AE60`, `#8E44AD`); GLB materials named `CAD #2980B9` etc.; Blender test confirms `Face Plate` has those 3 material slots and `Clamp` material `CAD #D35400`; simple box material `CAD #4080C0`. |
| 5 | Stable part keys and fingerprints / B-rep cache | MET | Sidecar/GLB tests: 12 unique `part_key`s, 9 definitions keyed by `definition_id`; `fingerprint` equals SHA-256 of `brep/<definition_part_key>.brep`; four `Clamp` nodes share one `definition_id`, one B-rep cache path and one fingerprint; `test_big_assembly_counts_hierarchy_and_performance` passes `object_count=5051`, `part_count=5000`, `part_definition_count=10`, `Tile 0` 500 occurrences on 1 mesh. |
| 6 | `TM_brep_faces` B-rep face IDs survive Blender's glTF importer | MET | `gltf.py` writes `extensionsUsed: ["TM_brep_faces"]` with per-triangle `faceIndices`; `test_pipeline_small_fixtures_match_expected` verifies accessor count == triangle count and face IDs in range; Blender `test_07_cad_import` verifies `plinth_brep_face` FACE INT attribute on `Face Plate` has 12 values covering all 6 B-rep faces. |
| 7 | Quality presets and per-import overrides | MET | `quality.py` presets `draft`/`standard`/`high`/`ultra` (relative linear deflection × part bbox, angular degrees); `test_quality_presets_and_overrides_change_mesh`: ultra triangles > draft triangles, `linear_mm=0.05` gives `linear_deflection_m == 0.00005`; worker/CLI `--quality`, `--linear-mm`, `--angular-deg` tested. |
| 8 | Add-on import operator, File > Import menu and drag-and-drop FileHandler | MET | `PLINTH_OT_import_cad` (`plinth.import_cad`), `PLINTH_FH_cad` with `.step/.stp/.iges/.igs`, `TOPBAR_MT_file_import` entry `STEP / IGES CAD…`; Blender tests `test_cad_extension_registered_and_operator_declared` and `test_cad_import_operator_finishes_and_imports_simple_box` pass; `PLINTH_FH_cad.bl_import_operator == "plinth.import_cad"`. |
| 9 | Sandboxed failure/timeout handling; add-on never imports OCCT | MET | `client.py` launches worker in a subprocess, returns `WorkerError` on crash/timeout without raising inside Blender; `test_addon_client_one_shot_and_persistent` covers one-shot, persistent `WorkerClient` and missing-file error; `test_importer_service_skeleton` confirms `plinth_importer` has no `bpy`. |


## What I built (≤10 bullets)
- `plinth_importer`: out-of-process OCP/XCAF STEP + IGES reader with assembly hierarchy, instancing, per-part and per-face RGB colours, file-unit detection and conversion to metres.
- JSON-lines stdio worker and one-shot CLI (`--stdio`, `--ping`, `--version`, `--quality`, `--linear-mm`, `--angular-deg`, `--no-brep`, `--compact`), with stderr isolation for OCCT diagnostics.
- Direct GLB 2.0 writer converting CAD Z-up to glTF Y-up, one mesh per part definition, per-colour primitives, analytic normals, UVs, `plinth_*` extras and `TM_brep_faces` face IDs.
- Sidecar JSON with counts, names, colours, bounding boxes, definitions, part keys, fingerprints, quality settings and metadata nodes; OCCT B-rep cache per definition.
- Quality preset system with bbox-relative linear deflection and angular deflection, plus CLI/operator overrides.
- Add-on stdio client with timeout/crash handling, persistent `WorkerClient`, environment/Python discovery, and auto-located bundled `importer_service/`.
- Blender glTF `glTF2ImportUserExtension` hooks decoding `TM_brep_faces` into a per-face `plinth_brep_face` attribute, copying extras to `object.plinth`, and merging duplicate definition meshes.
- `plinth.import_cad` operator with quality controls, File > Import menu entry and drag-and-drop `FileHandler` for STEP/IGES.
- Committed generated fixtures (`tests/data`: simple box STEP/IGES, assembly colours, inch units, smooth fillets, 5,000-part big assembly) and `expected.json` generated independently of the importer.
- Unit tests (pure Python and OCP-backed, skipped when OCP is unavailable), headless Blender tests, updated importer README, architecture/REUSE notes and generated third-party notices.

## Deviations from the prompt and why
- The worker uses OCP (`cadquery-ocp-novtk` 8.0.1.1.0) directly rather than invoking cascadio at runtime; cascadio 0.1.1 was used as the reference for the `TM_brep_faces` extension layout. This was needed to write one reusable mesh per part definition, per-face colours and exact face IDs without an extra conversion step.
- STEPper Reborn informed the XCAF hierarchy/colour/name/UV approach but no STEPper source is vendored; the implementation is original GPL-3.0-or-later code in `importer_service/plinth_importer/`.
- Added an IGES fixture and IGES reader path alongside STEP because the stage goal covers STEP/IGES; `tests/data/gen_cad.py` generates `simple_box.igs` in addition to the STEP fixtures.

## Known issues / not done
- No GUI screenshot: Stage 02 is a headless worker plus importer operator/drag-drop; validation is by the headless Blender suite and JSON/GLB inspection. Drag-and-drop `FileHandler` is registered and its operator/extensions are asserted headlessly, but a real desktop drag gesture was not exercised.
- The B-rep cache uses OCCT's `BRepTools.Write_s`; if it fails a deterministic JSON fallback blob keeps the cache/fingerprint path working, but Stage 07 will need to handle that fallback explicitly.
- The worker relies on the caller's timeout and subprocess isolation for safety; no OS-level memory rlimit is set (portable across macOS/Windows/Linux).
- Update-geometry face matching (Stage 07) is not implemented here; this stage only writes stable face IDs, fingerprints and B-rep cache paths.

## Test output (make test, last 40 lines)
```
PASSED test_06_file_compat::test_stock_to_plinth_shows_every_object_and_same_render (2.38s)
[compat] stock untouched re-save: MAE=0.0000% p99=0.0000% (limits 0.5% / 3.0%)
PASSED test_06_file_compat::test_stock_scene_saved_untouched_keeps_ids_custom_props_and_render (4.00s)
[compat] metadata survived Plinth save -> stock open/save -> Plinth open (schema=1)
PASSED test_06_file_compat::test_metadata_survives_stock_roundtrip (1.93s)
[compat] python-driver lint: 0 Python drivers in Plinth-saved sample files
PASSED test_06_file_compat::test_python_driver_lint_saved_file_has_none (0.99s)
[compat] Plinth project Python driver kept unchanged and flagged with warning
PASSED test_06_file_compat::test_plinth_project_python_driver_is_kept_and_warned (1.09s)
[compat] missing externals warned and rendered; pink-ish pixels=2605/4096
PASSED test_06_file_compat::test_missing_externals_warn_and_render_without_exception (1.18s)
[compat] schema guard: newer schema warned, Plinth data read-only, Blender data editable, schema preserved
PASSED test_06_file_compat::test_newer_schema_warns_read_only_and_keeps_blender_editable (1.46s)
[compat] EEVEE respected on open; Switch to Cycles operator switched on click
PASSED test_06_file_compat::test_eevee_file_is_respected_and_has_switch_banner_operator (1.11s)
[compat] save hook added standard Layout workspace with VIEW_3D (ordinary file with Studio workspace; no schema stamp)
PASSED test_06_file_compat::test_save_hook_adds_factory_layout_when_missing (2.47s)
[compat] File menu/operators OK: Open .blend, native Append, Save as package packed external image
PASSED test_06_file_compat::test_file_menu_entries_open_append_and_save_as_package (0.66s)
[compat] ordinary file kept both drivers, absolute image path and schema 0 in stock UI and Studio; Python driver flagged with warning
PASSED test_06_file_compat::test_ordinary_file_drivers_and_absolute_path_are_never_changed (4.80s)
[compat] custom HDRI world/64 samples/AgX unchanged in Studio; device CPU->GPU (gpu_available=True); backdrop left untouched
PASSED test_06_file_compat::test_custom_hdri_world_and_render_settings_untouched_except_gpu_device (1.41s)
PASSED test_07_cad_import::test_cad_extension_registered_and_operator_declared (0.00s)
23:31:07 | INFO: Data are loaded, start creating Blender stuff
23:31:07 | INFO: Blender create Mesh node Housing Base
23:31:07 | INFO: Blender create Mesh node Housing Cover
23:31:07 | INFO: Blender create Mesh node Face Plate
23:31:07 | INFO: Blender create Mesh node Bracket
23:31:07 | INFO: Blender create Mesh node Shaft
23:31:07 | INFO: Blender create Mesh node Gear
23:31:07 | INFO: Blender create Mesh node Knob
23:31:07 | INFO: Blender create Mesh node Insert
23:31:07 | INFO: Blender create Mesh node Clamp
23:31:07 | INFO: glTF import finished in 0.01s
PASSED test_07_cad_import::test_cad_import_assembly_creates_parts_metadata_and_face_ids (0.49s)
23:31:07 | INFO: Data are loaded, start creating Blender stuff
23:31:07 | INFO: Blender create Mesh node Simple Box
23:31:07 | INFO: glTF import finished in 0.00s
Info: Imported simple_box.step: 1 parts, 0 assemblies
PASSED test_07_cad_import::test_cad_import_operator_finishes_and_imports_simple_box (0.40s)
Blender 5.2.6 LTS (hash 7ff2de0bb2c1 built 2026-12-15 01:37:31)
[plinth-suite] 29 passed, 0 failed
[plinth-harness] OK
```
Additional OCP-backed unit run: `tests/unit/test_stage02_pure.py` + `tests/unit/test_stage02_ocp.py` → `13 passed`; base unit run without OCP → `61 passed, 1 skipped`. `make lint` passes (ruff, mypy, reuse 142/142 files, notices check).

## Screenshots (paths under handback/img/STAGE-02/)
None — Stage 02 is a headless worker and importer operator/drag-drop feature; validated by headless Blender and unit tests rather than a GUI screenshot.

## Questions for the PM
None.


| 10 | Repo fixtures and automated tests/documentation | MET | `tests/data/gen_cad.py` regenerates 5 STEP + 1 IGES + `expected.json`; `tests/unit/test_stage02_pure.py`, `tests/unit/test_stage02_ocp.py` (13 passed with OCP env; skipped cleanly without OCP), `tests/blender/test_07_cad_import.py`; `make lint` (ruff, mypy, reuse, notices check) passes; full headless Blender suite `29 passed, 0 failed`. |
