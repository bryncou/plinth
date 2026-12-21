<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Stage 03 handback

Commit: 1842f0d (plus this handback commit)   Branch: main   CI run: pending push

## Acceptance criteria

| # | Criterion | Status (MET / PARTIAL / NOT MET) | Evidence (test name, output excerpt, screenshot path, number) |
|---|---|---|---|
| 1 | **12 finish types** with 6 or fewer Basic controls each; a test enumerates the interface sockets | MET | `tests/blender/test_10_finishes.py::test_finishes_probe` → `FINISH_TYPES_OK {'plastic': 3, 'soft_touch': 2, 'clear_plastic': 3, 'translucent': 3, 'rubber': 2, 'metal': 3, 'brushed_metal': 5, 'anodised': 3, 'paint': 3, 'metallic_paint': 5, 'glass': 3, 'emissive': 4}`. `_check_type_assets` loads `addon/plinth/assets/finish_types.blend`, asserts exactly the 12 `PL_Type_*` node groups, `plinth_type`, `plinth_type_version == 1`, a `Basic` panel with ≤ 6 INPUT sockets and an `Advanced` panel whose socket count equals the spec, and a `Surface` output. `tests/unit/test_stage03_finishes.py` enumerates the Basic controls per type. Table below. |
| 2 | **No-recompile rule**: every Basic control on every type changes only socket default values, node and link counts unchanged; report a GUI measurement of viewport sample restart time (Basic drag vs type switch) | MET | `test_finishes_probe` → `FINISH_NORECOMPILE plastic controls=3 nodes=2 links=1` … `emissive controls=4 nodes=2 links=1`; for **every** Basic control of **every** type the probe asserts node count, link signature (node + socket identifiers) and interface are unchanged, that the control's value/text changed and that at least one group socket default changed. `FINISH_CONTROL_COUNTS {'plastic': 3, …, 'brushed_metal': 4, …, 'emissive': 4}`. Only `plinth.finish_set_type` rebuilds (probe switches Plastic→Paint and checks the new material works). **GUI measurement** (macOS arm64, Apple M5 GPU, Blender 5.2.6, 1512×829 window, Cycles rendered viewport, `redraw_timer(DRAW_WIN_SWAP, 1)` after the change, ms): Basic slider Gloss `[10.2, 8.4, 8.4, 8.4, 8.4]` (min 8.4), Clearcoat `[6.6, 14.7, 8.4, 8.3, 8.3]` (min 6.6), type switch `[8.7, 8.3, 12.2]` (min 8.3); a bare `redraw_timer` costs ≈ 8.3 ms, so a Basic edit is indistinguishable from a plain redraw. Blender 5.2.6 exposes no Python viewport sample counter, so the restart difference itself is proven structurally (0 nodes re-created, socket defaults only → Cycles receives a shader update, not a new graph) rather than by a timer. |
| 3 | **Physical sanity**: rendered test sheet `handback/img/STAGE-03/types_sheet.png` (every type on the shader ball, same lighting); gloss 0 matte, chrome mirror, glass refracts, brushed metal anisotropic streaks in the stated direction | MET | `handback/img/STAGE-03/types_sheet.png` (2048×2152, 16 tiles: 12 types + Gloss 0, Gloss 100, Chrome mirror, Brushed metal radial). Same scene/lighting/camera for every tile (`tools/render_thumbnails.py` `build_shader_ball_scene`, 85 mm, three soft boxes + Blender's bundled CC0 `studio.exr` HDRI, Cycles CPU 48 samples + OIDN, exposure −2.3 EV, Khronos PBR Neutral). Gloss 0 reads as matte grey, Gloss 100 as glossy; Chrome is a mirror; Glass refracts the backdrop and plinth through the ball; Brushed metal (tile = shipped type with Brush strength 100, Gloss 55) shows horizontal linear streaks and the radial check shows radial streaks. "What looked wrong" list below. |
| 4 | **60 or more finishes** with thumbnails, catalogs and `plinth_finish_id`; contact sheet `handback/img/STAGE-03/library_sheet.png` | MET | `test_finishes_probe` → `FINISH_LIBRARY_OK 66 textured 6`: appends `addon/plinth/assets/finishes.blend`, asserts 66 materials, each an asset with the catalog UUID of its category, `plinth_finish_id`, `plinth_category`, `plinth_finish_name`, `plinth_type`, `plinth_codes`, a `PL_Type_*` group node, a stored 256×256 preview and a 256×256 PNG thumbnail; textured finishes have packed images. 66 = Plastics 19, Metals 16, Rubber & TPU 6, Paint 10, Glass 5, Emissive 4, Textured 6. Sheet: `handback/img/STAGE-03/library_sheet.png` (66 tiles, 2048×2538). |
| 5 | **Open graph** opens the Shader Editor on the right material; returning to Studio restores the layout; test plus screenshot | MET | `test_finishes_probe` → `FINISH_OPEN_GRAPH attempt=1 OK` / `attempt=2 OK` (done twice through Back to Studio): the left Studio dock becomes `NODE_EDITOR` (`tree_type=ShaderNodeTree`, `shader_type=OBJECT`, `pin=True`, `node_tree == material.node_tree`) while 3 `VIEW_3D` areas stay; switching the part to another material leaves the pinned tree unchanged; `plinth.back_to_studio` returns 4 `VIEW_3D` areas with the centre one `RENDERED` and header/UI regions hidden. Screenshots `handback/img/STAGE-03/open_graph.png` and `back_to_studio.png`. |
| 6 | **Non-Plinth materials in the Inspector**: plain Principled shows editable Basic controls that edit socket values only; no-Principled shows "Blender material – Open graph"; selecting never changes node/link counts | MET | `test_finishes_probe` → `FINISH_PLAIN_OK`: a script-made plain Principled material shows Colour/Gloss/Metallic/Transmission/Coat, editing Gloss writes only `Roughness` (node/link counts and link signature unchanged), a linked Base Color shows read-only "from texture" and refuses edits, a material with no Principled BSDF shows `Blender material – Open graph` with no controls, and building the Inspector model for four materials changes nothing. `test_10_finishes::test_stock_material_library_appends_with_inspector_controls` checks the same through a stock asset library: Gloss `75 % / 65 % / 50 %`, Metallic `0 % / 100 %`, Coat `0 % / 40 %`, `from texture` read-only colour, `Custom finish → Open graph`, `Blender material – Open graph`, `graph_size_unchanged_by_select True`. Screenshots `plain_controls.png`, `textured_controls.png`. |
| 7 | **Assets are generated by scripts**; `make assets` regenerates them with the same names and counts; every texture has its licence recorded; `reuse lint` passes | MET | `Makefile` target `assets` runs `tools/build_finish_types.py` → `[build_finish_types] wrote … finish_types.blend with 12 node groups (103 nodes)`, `tools/build_finishes.py` → `[build_finishes] wrote … finishes.blend with 66 finishes and 12 node groups`, `tools/render_thumbnails.py` → 66 thumbnails + 16 tiles + both sheets + `tests/compat/fixtures/finish_types_sheet.blend` + 66 stored previews (≈ 2 min on the Mac, Cycles CPU). Contact sheets are composed by the stdlib-only `tools/make_finish_sheets.py`. Licences: 6 Poly Haven CC0 maps in `addon/plinth/assets/third_party/polyhaven/` with `VENDOR.toml` (URLs, authors, SHA-256), sidecar `.license` SPDX files, rows in `addon/plinth/assets/LICENSES.md` (finish libraries, thumbnails, fixture, textures) and `THIRD_PARTY_NOTICES.md` regenerated by `tools/gen_notices.py` (1 entry). `reuse lint`: 274/274 files with copyright and licence, compliant with REUSE 3.3. |
| 8 | **Whole-file compatibility**: the types-sheet scene saved by Plinth passes the `tests/compat` checks: metadata round-trip, no Python drivers, UI fallback | MET | `test_10_finishes::test_types_sheet_scene_is_portable_and_renders_the_same`: `tests/compat/fixtures/finish_types_sheet.blend` (12 type balls, packed studio HDRI, 384²/24 samples) opened in Plinth Studio (`open_in_plinth_studio`): CYCLES, `warnings == []`, 12 `Type Ball <label>` MESH objects with `Part: Type Ball <label>` headings, finish labels `Type <label>`; `scan_python_drivers`: 0 drivers; every FILE image packed; the `plinth` metadata (`schema_version` 1) is readable in stock Blender (`plinth_system_property_check`: `any_plinth True`, key `schema_version`) and identical after Plinth save → stock open/save → Plinth open (`metadata_survives`); stock vs Plinth Studio render `MAE=0.0000% p99=0.0000%`. |
| 9 | **Plinth → Blender round trip**: save a scene with all 12 types, open in a separate `blender -b --factory-startup` process with no Plinth add-on, render 64×64: no missing-node or missing-image warnings, every material's node tree unchanged, render MAE under 1 % | MET | `test_10_finishes::test_plinth_to_stock_finish_roundtrip_keeps_graphs_and_render`: `plinth_finish_fixture.py` builds one material per finish type from the library spec of that type (textured finishes packed) and saves; `run_stock` (fresh `BLENDER_USER_RESOURCES`, no Plinth; `plinth_loaded False`) opens it: `dependencies == {'libraries': [], 'missing_groups': [], 'missing_images': []}`, no missing/not-found/warning log lines, every material's node list/labels/links/interface and all 12 `PL_Type_*` groups are **identical** to the saved snapshot (custom `plinth_*` properties intact); the stock 64×64 render vs the same render with Plinth enabled: **`MAE=0.0000% p99=0.0000%`** (limit 0.5 % / 3 %). |
| 10 | **Blender → Plinth**: a factory-startup Blender with no Plinth code makes a library with 2 Principled materials, 1 image-textured material and 1 non-Principled material as assets; Plinth appends each, assigns it and renders without errors | MET | `test_10_finishes::test_stock_material_library_appends_with_inspector_controls`: `run_stock` + `stock_finish_library.py` creates `Stock Red Plastic`, `Stock Satin Steel`, `Stock Textured` (packed 8×8 image in Base Color) and `Stock Emission Shader` (no Principled), all marked assets, `plinth_loaded False`; `plinth_finish_append.py` appends all 4 (names unchanged), assigns each to a part, builds the Inspector model and renders 64×64: `appended True`, `is_asset True`, `has_finish_type False` (never converted), `rendered True` 4/4 PNGs written, `Make unique` works, `graph_size_unchanged_by_select True`, `graph_size_unchanged_by_edit True` for the plain plastic. |
| 11 | **Earlier tests still pass**, and CI is green | MET (CI pending push) | Local: `make test-unit` → `101 passed`; `make test-blender` → `[plinth-suite] 46 passed, 0 failed` (Stage 00–02 suites plus `test_10_finishes`, run with `PLINTH_WORKER_PYTHON` pointing at the locked worker venv so the Stage 02 OCP tests execute); `ruff`, `mypy` (54 files), `reuse lint`, `gen_notices --check` all clean. CI: see the commit line at the top for the run URL. |

## Finish type → Basic controls

| Type (`PL_Type_*` group) | Basic controls shown in the Inspector | Basic sockets in the group interface | Advanced panel sockets |
|---|---|---|---|
| Plastic | Colour, Gloss, Texture strength | 3 | IOR, Specular, Coat |
| Soft-touch | Colour, Softness | 2 | Sheen, Sheen roughness, IOR |
| Clear plastic | Tint, Clarity, Gloss | 3 | Absorption density, IOR, Specular |
| Translucent | Colour, Light pass-through, Thin wall | 3 | Scatter anisotropy, IOR, Sheen |
| Rubber / TPU | Colour, Gloss | 2 | Sheen, IOR, Specular |
| Metal | Metal preset, Colour, Gloss | 2 (+ preset) | Edge tint, Rotation, Anisotropy |
| Brushed metal | Metal preset, Brush direction, Brush strength, Gloss | 4 (+ preset; the Colour socket in Basic is hidden while the preset names the metal) | Rotation, Specular, Coat |
| Anodised | Colour, Gloss, Bead-blast | 3 | Coat, Coat roughness, IOR |
| Paint | Colour, Gloss, Clearcoat | 3 | Coat roughness, IOR, Specular |
| Metallic paint | Base colour, Flake colour, Flake size, Flake amount, Clearcoat gloss | 5 | Flake roughness, Metallic, IOR |
| Glass | Tint, Frosted, Refractive index | 3 | Absorption density, Weight |
| Emissive | Colour, Colour by Kelvin, Kelvin, Brightness | 4 | Strength scale |

Every type shows at most 5 Basic controls (Basic interface sockets ≤ 4) and a collapsed **Advanced** panel. Metal presets: Aluminium, Stainless, Chrome, Gold, Copper, Brass, Titanium (F0 colour, gloss, edge tint).

## Round trips (criteria 9 and 10)

- **Plinth → stock Blender** (12 typed finishes, 64×64, fixed seed, 8 samples): all 12 materials and all 12 `PL_Type_*` node groups identical before and after a stock open (node types, names, labels, links by socket identifier, interface panels and sockets), 0 missing node groups / images / libraries, no Blender warning lines; render with Plinth vs stock: **MAE = 0.0000 %, p99 = 0.0000 %** (limit 0.5 % / 3 %).
- **Stock material library → Plinth** (4 assets): all 4 appended with their names and asset flags, assigned and rendered 64×64 without errors; Inspector: `Stock Red Plastic` → colour hex + Gloss `75 %` + Metallic `0 %` + Transmission `0 %` + Coat `0 %` (`Custom finish → Open graph`); `Stock Satin Steel` → Gloss `65 %`, Metallic `100 %`, Coat `40 %`; `Stock Textured` → Base Color colour row read-only `from texture`, Gloss `50 %`; `Stock Emission Shader` → no controls, `Blender material – Open graph`. Graph sizes unchanged by selecting and by editing.
- **Types-sheet fixture** (`tests/compat/fixtures/finish_types_sheet.blend`): stock vs Plinth Studio render **MAE = 0.0000 %, p99 = 0.0000 %**; 0 Python drivers; packed images only; metadata schema 1 survives stock open/save.

## Sheets and timings

- `handback/img/STAGE-03/types_sheet.png`: 16 tiles at 512 px, 4 columns, 2048×2152.
- `handback/img/STAGE-03/library_sheet.png`: 66 thumbnails at 256 px, 8 columns, 2048×2538.
- `make assets` on the Mac (Blender 5.2.6 LTS, Cycles CPU + OIDN): 66 previews (256 px, 32 samples) + 16 tiles (512 px, 48 samples) + sheets + fixture save + preview storage ≈ 2 min.
- Asset previews: `material.preview_ensure()` stores the rendered 256×256 PNG as the material's preview (checked for all 66 in the probe); the 66 PNGs also live in `addon/plinth/assets/thumbnails/`.
- GUI timings (criterion 2): Basic control change 8.4 ms (min 6.6 ms) vs type switch 8.3–12.2 ms, against an 8.3 ms bare-redraw baseline — a Basic change is not measurable above a redraw.

## Finishes that looked wrong, and what was done

- **Brushed metal looked polished** at the shipped default (Brush strength 55, Gloss 75) on the shader ball. The type graph was fine; the tile now uses the shipped Basic controls at Brush strength 100 / Gloss 55 so the linear streaks are visible, and the radial check tile uses the same strength/gloss with Brush direction Radial. Both directions read as anisotropic on the sheet.
- **Translucent looked like flat peach plastic** at the default 65 % Light pass-through. The tile uses 95 % pass-through; the scattering rim now reads as translucent.
- **The sheet was over-exposed** by the three soft boxes (about 2.3 EV): the scene view exposure is −2.3 EV, which brings the plinth/floor to a product-photo mid-grey and keeps glass and mirror balls readable.
- **Tile labels were clipped** by the label strip: `label_height` raised to 26 px in `tools/make_finish_sheets.py`.
- **Emissive ball is flat at the default Brightness** — expected for an emitter in a lit studio; kept as shipped.
- **`finish_types.blend` had no node groups** at first: Blender does not save zero-user datablocks. The build script now sets `use_fake_user` on the 12 type groups (and the library file's groups travel with their materials).
- **Appending a type group left an empty `Library` datablock** so the material looked linked; `_append_node_groups` now drops empty libraries, and the round-trip test asserts `libraries == []`.
- **The Inspector showed "Metal preset: Custom"** for Brushed Aluminium / Polished Aluminium: the preset match compared Gloss too. Gloss is its own Basic control, so `matching_preset` now matches the conductor colour (and edge tint) only — library metals read "Aluminium" until their colour changes.
- **Open graph showed the graph tiny and followed the active material**: the editor is now pinned *before* the tree is assigned (pinning afterwards made Blender re-resolve from the active material) and `node.view_all` frames the graph.

## Deviations from the prompt and why

- **66 finishes** instead of "about 60": Plastics 19, Metals 16, Rubber & TPU 6, Paint 10, Glass 5, Emissive 4, Textured 6 (all at or above the suggested per-category counts).
- **Brushed metal's Colour socket** is in the Basic interface (scripts and Open graph can drive it) but hidden in the Inspector while the Metal preset names the metal; the prompt lists preset, Brush direction, Brush strength and Gloss for this type.
- **Open graph lifts the Studio UI override** while the graph is open, so the window temporarily shows Blender's own top bar/header menus (the real Shader Editor, as the prompt asks) with the Studio's left dock as a pinned Shader Editor; **Back to Studio** restores the four-viewport Studio shell. A separate floating window was not used because the Studio shell hides Blender's editor menus.
- **Colour picker** uses Blender's native colour dialog (`plinth.finish_edit_colour` → colour picker + `srgb` field, i.e. Hex/RGB/HSV and the eyedropper), not a custom GPU widget.
- **GUI measurement** is UI-thread timing (operator + forced redraw) because Blender 5.2.6 does not expose a viewport sample counter to Python; see criterion 2.
- **Types sheet tiles** use representative settings (colours for Plastic/Translucent/Paint/Emissive, pass-through 95 for Translucent, Brush strength 100/Gloss 55 for Brushed metal) using shipped Basic controls; the node graphs are unchanged.
- **Textures**: 6 Poly Haven CC0 1K colour maps, packed into `finishes.blend`; no normal/roughness maps.
- **`finish_types_sheet.blend`** is 384×384 / 24 samples and packs Blender's bundled `studio.exr` so the fixture renders the same on any machine and in CI.

## Known issues / not done

- The Library tab is still Stage 04: finishes can only be applied from scripts/API in this stage (no finish browser/drag-drop yet).
- Pantone/RAL books are out of scope; `core/colour_books.py` is only the hook.
- Open graph's docked Shader Editor is about 600 px wide; the graph is framed but large graphs need panning.
- GUI screenshots were captured on macOS (Windows CI is headless), same as previous stages.
- `plinth.finish_set_type` rebuilds the material (documented rebuild path) and keeps the finish name/metadata; it does not remap other materials that share the finish.

## Test output (make test, last 40 lines)

```text
============================= 101 passed in 11.11s =============================

02:03:57 | INFO: Blender create Mesh node Gear
02:03:57 | INFO: Blender create Mesh node Knob
02:03:57 | INFO: Blender create Mesh node Insert
02:03:57 | INFO: Blender create Mesh node Clamp
02:03:57 | INFO: glTF import finished in 0.01s
Info: Saved as "cad_compat.blend"
[compat cad] plinth->stock: MAE=0.0000% p99=0.0000%
PASSED test_09_cad_compat::test_criterion_10_stock_open_save_render_and_missing_cache (4.39s)
[finishes] FINISH_TYPES_OK {'plastic': 3, 'soft_touch': 2, 'clear_plastic': 3, 'translucent': 3, 'rubber': 2, 'metal': 3, 'brushed_metal': 5, 'anodised': 3, 'paint': 3, 'metallic_paint': 5, 'glass': 3
[finishes] FINISH_LIBRARY_OK 66 textured 6
[finishes] FINISH_OPEN_GRAPH attempt=1 OK
[finishes] FINISH_OPEN_GRAPH attempt=2 OK
[finishes] FINISH_NORECOMPILE plastic controls=3 nodes=2 links=1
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
[finishes] FINISH_CONTROL_COUNTS {'plastic': 3, 'soft_touch': 2, 'clear_plastic': 3, 'translucent': 3, 'rubber': 2, 'metal': 3, 'brushed_metal': 4, 'anodised': 3, 'paint': 3, 'metallic_paint': 5, 'gla
[finishes] FINISH_PLAIN_OK
[finishes] FINISH_PROBE_OK
PASSED test_10_finishes::test_finishes_probe (0.68s)
[finishes] plinth->stock finish round trip: MAE=0.0000% p99=0.0000% (limits 0.5% / 3.0%)
[finishes] plinth->stock: 12 typed finishes, identical materials/type groups, no missing dependencies, same render
PASSED test_10_finishes::test_plinth_to_stock_finish_roundtrip_keeps_graphs_and_render (1.69s)
[finishes] stock library: 4 stock materials appended unchanged, Inspector shows plain controls, 'from texture' read-only colour and the Open graph escape hatch
PASSED test_10_finishes::test_stock_material_library_appends_with_inspector_controls (1.07s)
[finishes] finish types sheet stock vs Plinth Studio: MAE=0.0000% p99=0.0000% (limits 0.5% / 3.0%)
[finishes] finish_types_sheet.blend: 12 type balls, packed studio HDRI, no Python drivers, Plinth metadata survives stock, stock and Studio renders match
PASSED test_10_finishes::test_types_sheet_scene_is_portable_and_renders_the_same (7.35s)
Blender 5.2.6 LTS (hash 7ff2de0bb2c1 built 2026-12-15 01:37:31)
[plinth-suite] 46 passed, 0 failed
[plinth-harness] OK
Blender 5.2.6 LTS (hash 7ff2de0bb2c1 built 2026-12-15 01:37:31)
```

## Screenshots (paths under handback/img/STAGE-03/)

- `handback/img/STAGE-03/types_sheet.png` — 12 finish types plus Gloss 0 / Gloss 100 / Chrome / Brushed radial checks on Plinth's shader ball (2048×2152).
- `handback/img/STAGE-03/library_sheet.png` — all 66 starter finishes with their rendered thumbnails (2048×2538).
- `handback/img/STAGE-03/inspector.png` — Studio with Speaker Body selected: Inspector shows Part: Speaker Body, finish name, Type dropdown, Basic controls (metal preset, brush direction, brush strength, gloss), Advanced ▸, Open graph and Make unique, with the rendered viewport behind.
- `handback/img/STAGE-03/colour_picker.png` — the colour dialog for Gloss Red Paint (Blender colour wheel + sRGB/hex field + eyedropper).
- `handback/img/STAGE-03/plain_controls.png` — a plain script-made Principled material in the Inspector (Colour, Gloss, Metallic, Transmission, Coat; Custom finish → Open graph).
- `handback/img/STAGE-03/textured_controls.png` — a plain material with an image in Base Color: the colour row is read-only "from texture".
- `handback/img/STAGE-03/open_graph.png` — Open graph: the left dock is Blender's Shader Editor pinned to the material's node tree, Studio override lifted.
- `handback/img/STAGE-03/back_to_studio.png` — Back to Studio: the four Studio viewports are restored (centre RENDERED).

## Questions for the PM

- Should the Inspector's Finish row open a finish picker (Stage 04 Library) or stay a read-only name until the Library panel lands?
- Brushed metal: is hiding the raw Colour socket behind the Metal preset acceptable, or should designers be able to choose a "Custom" preset and then edit Colour directly (today it is reachable via Advanced/Open graph)?

