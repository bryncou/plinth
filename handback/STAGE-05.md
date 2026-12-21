<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Stage 05 handback

Commits: `1c04089` (Stage 04 + Stage 05 merge), `9a4a636` (Library → Lighting wiring, post-preset framing, M1 flow redo) plus this handback commit   Branch: `main`   CI run: https://github.com/bryncou/plinth/actions/runs/50792520407 (green on ubuntu-latest, windows-latest and macos-15; per-OS pass counts under [CI results](#ci-results))

Commits:
- `a507bf5` stage 05: studio preset specs, highlight maths and lighting asset library
- `0ce4073` stage 05: studio rig builder, Lights/Scene Inspector, Place Highlight and size/aim Gizmo
- `32b5d76` stage 05: Blender probe, stock compatibility tests and M1 GUI evidence
- `334b53e` stage 05: disable compositing during LightMix warmup and use the CPU compositor
- `aaab838` stage 05: handback with green CI run 50783054301 and per-OS pass counts
- `d941897` stage 05 fix-up: distinct presets, designed backdrops, script-generated cyclorama, OIDN contact sheet, visible Lights labels and splash-free GUI evidence (review items 1–6)
- `5558368` stage 05 tests: match the probe's two top-corner alphas in the ground-alpha assertion
- `1c04089` merge branch `stage-05` (lighting studio) into `main` (keeps Stage 04 Library/Finish Rules and Stage 05 Lighting together)
- `9a4a636` stage 05: Library Lighting tab presets, post-preset framing and Stage 04 M1 flow (review item 7)
- this commit: stage 05 handback update for review item 7 and the main CI run

Local gates before this CI run: `pytest tests/unit` → **131 passed, 1 skipped** in the dev `.venv` (the OCP worker module is skipped without the locked worker interpreter; CI runs it with the worker venv) and headless Blender suite **52 passed, 0 failed**; `make lint` (ruff, mypy, reuse lint, notices check) clean. The dev `.venv` was recreated with Python 3.12 to match CI (the machine's default `python3` is 3.9, which cannot run Stage 04's `zip(..., strict=...)` code). CI results are recorded in the criterion 9 row and in the [CI results](#ci-results) section.

## Review fix-up (items 1–7)

- **Item 7 (Library → Lighting wiring + framing + M1 flow):** wired `core/library.py` (`KIND_PRESET`, `TAB_LIGHTING`, `LibraryAsset.preset_id`) and `ui/library.py` (`lighting_preset_assets`, `lighting_preset_previews` reading `addon/plinth/assets/thumbnails/lighting/*.png`) so the Library → Lighting tab lists the six studio preset collection assets (Clean white, Soft grey, Dark dramatic, Gradient sweep, High-key e-commerce, Glossy product (strip lights)) with their catalogues and real thumbnails instead of the "arrives in Stage 05" placeholder. `ui/library_panel.py` accepts clicks (press+release without drag) and drags onto the viewport on a preset tile; both run `plinth.apply_studio_preset(preset_id=...)`. After applying, `ui/lighting_builder.py::frame_model_in_viewports` frames the product in the centre Studio viewport from the model bounds (`core.lighting.frame_view_distance`: 2.2 × the largest bounding-box dimension, ~63 % of the view height) instead of leaving it tiny. Tested by `tests/unit/test_stage04_library.py::test_tabs_and_placeholders`, `tests/unit/test_stage05_lighting.py::test_applying_a_preset_frames_the_product`, and `tests/blender/scripts/probe_lighting.py::check_library_lighting_tab` (`LIGHTING_LIBRARY_TAB_OK`: 6 presets, 6 valid 384 px previews, drop applies Clean white with 3 Softboxes, framing a safe no-op/headless check).

- **Item 1 (distinct presets):** `core/lighting.py` presets retuned for six clearly different looks: Clean white (soft near-white sweep, sRGB ≈ 0.83–0.84 backdrop, soft shadow), Soft grey (mid-grey sweep ≈ 0.40–0.44, four soft lights), Dark dramatic (near-black backdrop ≈ 0.00–0.06, one narrow warm key + cool rim), Gradient sweep (script-generated cyclorama gradient: sRGB ≈ 0.28 top → 0.62 bottom), High-key e-commerce (near-white sweep ≈ 0.95, 4 broad softboxes, very soft shadow) and Glossy product (near-black floor ≈ 0.00–0.04 with strong long strip-light reflections).
- **Item 2 (no HDRI in frame):** the Backdrop world now mixes with Light Path **Is Camera Ray**: camera rays see the preset's designed `Designed Backdrop` Background (solid colour or screen-space vertical gradient via Window Y), while the bundled CC0 HDRI only lights the scene and appears in reflections. All preset Softboxes default to `reflections_only = True` (`visible_camera = False`). Tested by `test_camera_sees_the_designed_backdrop_not_the_hdri` (probe `check_camera_backdrop`): turning HDRI strength to 0 or 50× leaves every camera pixel bit-identical, and camera pixels match the designed sRGB colour within 0.0037 (solid) / 0.0082 (gradient).
- **Item 3 (denoised sheet):** `tools/render_lighting.py` now renders at shipped defaults 384 px tiles, **128 samples**, denoiser **OPENIMAGEDENOISE** (RGB_ALBEDO_NORMAL, ACCURATE prefilter). `handback/img/STAGE-05/presets_sheet.png` and `presets_metrics.json` were regenerated; metrics include per-tile `clipped_fraction`, `background_luma`, `background_bottom_luma` and `background_clipped_fraction`. High-key's background is intentionally allowed to clip (pure-white e-commerce sweep), but at shipped defaults it is sRGB ≈ 0.95 and **0.00 % clipped**; the < 1 % rule holds on every tile (worst 0.84 %).
- **Item 4 (cyclorama required):** `lighting_builder.py` generates a script-generated 360° cyclorama mesh (flat floor r 0.72 m, quarter-circle cove r 0.30 m, wall 0.90 m at design scale, 96 segments × 12 profile rings = 1152 smooth faces, uniform auto-scale) and it is the Ground for Clean white, Soft grey, Gradient sweep and High-key. Dark dramatic and Glossy product keep the single-quad Ground Plane. Transparent ground still swaps to the flat Shadow Catcher plane. Tested by `check_ground_geometry` in the probe and unit preset-spec assertions.
- **Item 5 (splash off):** the M1 GUI demo runs with saved `userpref.blend` `show_splash = False` (no `--factory-startup`) and closes any splash; log shows `WINDOWS 1 ['Studio'] show_splash False`, and macOS Vision OCR of the retaken screenshots has no Blender splash / Quick Setup text. All six `m1_*.png` were recaptured.
- **Item 6 (Lights labels):** `studio_draw.py` painted slider/choice row backgrounds after the label text, hiding the labels; rows now paint the background/slider fill first and the label on top. `Colour temperature` is labelled `Kelvin`. The retaken `m1_05_lights_inspector.png` OCR reads `Light: Softbox Fill`, `Brightness`, `Size`, `Kelvin`, `Spread`, `Reflections only`, `Fill on`, `Key`, `Key on`, `Top`, `Top on`, `Backdrop`, `Backdrop on`.
- **Item 7 (Stage 04 wiring + M1 redo):** done on `main` after the Stage 04 merge (see the commit list and the M1 flow evidence below). No force-push and no history rewrite; the `ui-pass` worktree was not touched.

## Acceptance criteria

| # | Criterion | Status (MET / PARTIAL / NOT MET) | Evidence (test name, output excerpt, screenshot path, number) |
|---|---|---|---|
| 1 | **Place Highlight accuracy.** Automated test on a glossy sphere and on `fillets_smooth.step`: click 20 random visible points. Render a low-sample specular-only pass (or analytically trace the mirror ray) and find the highlight peak. The **median error is 2% of image width or less**, and the max is 5% or less. Report the numbers. | MET | `tests/blender/test_11_lighting.py::test_lighting_probe_assets_apply_scale_ground_lightmix_tone_highlight` → `probe_lighting.py::check_place_highlight`. **Glossy sphere** (48×24 UV, 20 deterministic visible points): analytic mirror-ray projection **median 0.000 % / max 0.000 %**; rendered specular-only mirror-metal peak (96 px, 16 samples, 6 points) **median 0.225 % / max 0.277 %**. **`fillets_smooth.step`** (20 points): analytic mirror-ray projection **median 0.000 % / max 0.000 %**; smooth-vs-face normal angle on the fillets up to **1.05°**. Thresholds asserted: median ≤ 2 %, max ≤ 5 %. Test output excerpt: `[lighting] place highlight: sphere rendered peak 0.23% median`. Numbers table below. |
| 2 | **Interpolated normals are used.** A test on a coarse faceted sphere shows highlight placement error below the face-normal baseline. Report both errors. | MET | Same test, `coarse_sphere` (14×7 UV sphere, smooth shaded, mirror-metal specular-only render peak, 6 points each): **interpolated normals (BVHTree triangle + barycentric corner-normal blend) median 0.335 % / max 0.396 %** vs **face-normal baseline median 5.174 % / max 7.367 %**. The test asserts the interpolated median is below 0.6× the face-normal median. Output excerpt: `coarse sphere 0.34% interpolated vs 5.17% face-normal baseline`. |
| 3 | **6 or more presets.** Each one, applied to 3 test products (earbud-size, speaker-size, chair-size generated models), produces a well-exposed image. Under 1% of pixels may be clipped, except on the light sources themselves. Report the numbers. A 6×3 contact sheet goes in `handback/img/STAGE-05/presets_sheet.png` and the reviewer will judge it visually. Each image renders in 60 s or less on GPU, or report the CPU time. | MET | Six collection assets in `addon/plinth/assets/lighting.blend` (Clean white, Soft grey, Dark dramatic, Gradient sweep, High-key e-commerce, Glossy product (strip lights)) with catalog `Lighting/{Bright,Studio,Moody}`, descriptions, stored previews and six re-rendered thumbnails under `addon/plinth/assets/thumbnails/lighting/`. `tools/render_lighting.py` rendered the 6×3 sheet **`handback/img/STAGE-05/presets_sheet.png`** (384 px tiles, **1152×2472**, **128 samples**, **OPENIMAGEDENOISE** denoiser) and **`handback/img/STAGE-05/presets_metrics.json`** (18 rows, per-tile clipping + background luminance). Worst clipped fraction **0.836 %** (Dark dramatic on the earbud); per-tile clips: Clean white 0.00 %, Soft grey 0.00 %, Dark dramatic 0.12–0.836 %, Gradient sweep 0.00 %, High-key e-commerce 0.00 %, Glossy product 0.00–0.59 % — **all < 1 %**. High-key's background is designed pure white (#FFFFFF-ish) and clipping is permitted there; at shipped defaults its backdrop is sRGB ≈ 0.95 and background_clipped_fraction is **0.00 %**, so the sheet still stays under the 1 % rule. Cycles **CPU** times **2.94–9.22 s** per 384 px / 128-sample image (**112.61 s** for all 18 on this Apple Silicon Mac); no GPU was available, so CPU times are reported (all ≤ 60 s). Background looks measured on the sheet: Dark dramatic 0.028–0.062, High-key 0.953–0.956, Clean white 0.829–0.844, Soft grey 0.420–0.436, Gradient sweep 0.341–0.352 top → 0.636–0.647 bottom, Glossy product 0.006–0.036. Checked by `tests/unit/test_stage05_lighting.py::test_preset_contact_sheet_and_metrics_meet_acceptance` (PNG dimensions, 18 rows, 6 presets × 3 products, clipped < 1 %, denoiser/sample thresholds, background luma rules, seconds ≤ 60, rig scales 0.15/1.0/10.0, thumbnails), `probe_lighting.py::check_assets`, `check_camera_backdrop`, `check_preset_looks`, `check_ground_geometry`. |
| 4 | **Auto-scaling.** Light distances scale with the bounding box. Test. | MET | `probe_lighting.py::check_apply_scale_undo` (asserted inside the same `test_11_lighting.py` test) and unit `test_light_distances_sizes_and_power_scale_with_the_bounding_box`: 30 mm earbud → rig scale **0.15**, 2 m chair → **10.0**; chair/earbud light offset ratio **66.67** (2.0 / 0.03) on every axis; light power ratio **4444.4** = 66.67²; Softbox size and Ground/cyclorama scale with the same factor (**Ground size = 12× longest bbox dimension**: 0.36 m earbud, 24 m chair; uniform X/Y/Z scale so the cyclorama cove/wall stay self-similar); Ground sits at the model's min Z. |
| 5 | **Ground.** Transparent ground gives a PNG with alpha where the shadow is semi-transparent and the background is fully transparent. Test by reading the pixels. | MET | `probe_lighting.py::check_ground_alpha` (96×96 Cycles render, Shadow Catcher + Film Transparent; transparent ground swaps the cyclorama for the flat Shadow Catcher plane): top background corners and the whole top row alpha **0**, **3309 transparent**, **3143 semi-transparent shadow**, **2764 opaque** pixels; turning transparent off restores `is_shadow_catcher == False`, `film_transparent == False`, the preset's Ground material (cyclorama material for the sweep presets). Unit/Inspector checks cover the shadows toggle, shadow strength, reflections 0–100 %, roughness, colour palette and transparent toggle. |
| 6 | **LightMix.** Changing a light's EV slider changes only that light group's contribution. Test by comparing light-group passes. The compositor re-mix reproduces a re-render to within 1% mean error. | MET | `probe_lighting.py::check_lightmix`: compositor re-mix vs direct (compositing off) render **mean abs error 0.0000** (limit 0.01). After −1 EV on Fill: Fill pass mean ratio **0.4997**, Key **1.0001**, Top **0.9993**, Backdrop **1.0008**; per-pixel mean abs diff Fill **0.0767** vs Key 0.0122 / Top 0.0134 / Backdrop 0.0072 (ratio > 2× asserted). Both renders write the same four `lightmix_Combined_<group>.exr` passes through the `PLINTH LightMix` compositor node group. Inspector: one EV slider + on/off toggle per Softbox and the Backdrop (`check_tone_and_inspector`), labels asserted (`Brightness`, `Size`, `Kelvin`, `Spread`, `Reflections only`; one EV row per light group `Key`/`Fill`/`Rim`/`Back` plus `Backdrop`), `plinth.lightmix_set_gain` builds `Gain <group>` nodes. |
| 7 | **The "M1 flow" works end-to-end in the GUI:** import a STEP → finishes auto-assigned → drop a preset → Place Highlight twice → render. Provide a screen recording or a 6-step screenshot sequence. | MET | `tools/m1_flow_demo.py` drove a real GUI Blender through the full flow **with the splash off** (`WINDOWS 1 ['Studio'] show_splash False`; saved `show_splash = False` prefs, no `--factory-startup`): imported `tests/data/assembly_colours.step` with **Finish Rules on** (`apply_finish_rules=True`; `plinth_rules_report`: rule set `Default`, **2 parts auto-assigned** — Bracket and Insert → `aluminium_bead_blast` — 12 parts imported, the 10 other CAD colours are unchanged exactly as the shipped Default rules define in `tests/data/expected_rules.json`), switched the Library to the **Lighting tab** (`placeholder ''`, `grid_info.assets == 6`, thumbnails loaded from `assets/thumbnails/lighting/`: Clean white, High-key e-commerce, Dark dramatic, Glossy product (strip lights) visible), then **dragged the Clean white thumbnail onto the viewport**; the drop ran `plinth.apply_studio_preset` (3 Softboxes) and framed the product (**view distance 0.858 m** = 2.2 × the 0.39 m model extent, from 1.326 m and a tiny product before). Then Place Highlight clicked **Housing Cover** (hit (−0.115, −0.025, 0.045)) and **Knob** (the ray hit the Bracket at (0.066, −0.040, 0.019)), Fill EV lowered **3.55 → 2.95** in the Lights Inspector, and the final **1920×1080 Cycles render** (65.4 s, OIDN) was saved. Six screenshots: **`handback/img/STAGE-05/m1_01_import_finishes.png`**, **`m1_02_preset_clean_white.png`** (Lighting tab with six preset thumbnails, Clean white applied, product framed), **`m1_03_highlight_1.png`**, **`m1_04_highlight_2.png`**, **`m1_05_lights_inspector.png`** (visible Lights labels `Brightness`, `Size`, `Kelvin`, `Spread`, `Reflections only`, `Fill on`, `Key`, `Key on`, `Top`, `Top on`, `Backdrop`, `Backdrop on`) and **`m1_render.png`**. The six files were retaken in this run; no splash/Quick Setup text. |
| 8 | **File compatibility.** Studio rigs are ordinary lights, world nodes, light groups and a shadow-catcher plane, so the lit product renders the same in stock Blender (render_compare). The LightMix compositor tree works in stock Blender. Softbox EV is stored as ordinary light power, and Plinth's EV view is derived from it. Test. | MET | `tests/blender/test_11_lighting.py::test_lighting_rig_is_native_and_renders_the_same_in_stock_blender` (`tests/compat/scripts/plinth_lighting_fixture.py` + `stock_lighting_check.py`): stock Blender 5.2 with Plinth **not** installed opens the saved rig with `missing == {libraries: [], images: [], node_groups: []}`, **0 drivers**, identical area lights (type, shape, Watts, size, Kelvin, spread, `visible_camera`, light group), identical 4 light groups, identical `PLINTH LightMix` compositor node group (nodes, links, writer items), packed Backdrop HDRI, Shadow Catcher ground off, view transform Khronos PBR Neutral / exposure / white balance. The new designed-backdrop mix and script-generated cyclorama material are native world/mesh nodes; stock vs Plinth Studio render: **MAE = 0.0000 %, p99 = 0.0000 %** (limits 0.5 % / 3 %), and stock wrote all **4 LightMix EXR passes**. Softbox EV is stored as ordinary light power (Watts); Plinth's EV view is derived (`ev_from_energy`) and round-trip asserted in the test. |
| 9 | Asset and HDRI licences are recorded. Earlier tests still pass, and CI is green. | MET | `addon/plinth/assets/LICENSES.md` records `lighting.blend` (self-made; script-generated cyclorama + packed Backdrop HDRIs from Blender 5.2.6's bundled CC0 `studiolights/world/*.exr`, now used for lighting/reflections only), the six lighting thumbnails and the contact sheet/metrics; `REUSE.toml` annotates `lighting.blend`, `assets/thumbnails/lighting/*.png` and `handback/img/STAGE-05/*`; `reuse lint` green (346/346 files). Local `pytest tests/unit`: **131 passed, 1 skipped** without the worker interpreter, headless Blender **52 passed, 0 failed**. Final CI run **50792520407** on `main` (commit `9a4a636`) is **green on all three OSes** (https://github.com/bryncou/plinth/actions/runs/50792520407): ubuntu-latest **146 unit passed, 52 Blender passed, 0 failed**, windows-latest **146 unit passed, 52 Blender passed, 0 failed**, macos-15 **146 unit passed, 52 Blender passed, 0 failed**; `make lint` (ruff, mypy, reuse, notices) green on all three. Full table under [CI results](#ci-results). |


## Requirements coverage (stage prompt §1–§6)

| Requirement | How it is implemented and tested |
|---|---|
| §1 Studio presets | Six presets as real collection assets in `addon/plinth/assets/lighting.blend` with catalogs, descriptions, stored previews and thumbnails; each has a packed CC0 Backdrop HDRI used for lighting/reflections only, a camera-visible designed backdrop colour/gradient, 1–4 Softboxes, a Ground setting (script-generated cyclorama for four presets) and Exposure (`tools/build_lighting.py`, `probe_lighting.py::check_assets`, `check_camera_backdrop`, `check_preset_looks`, `check_ground_geometry`). `plinth.apply_studio_preset(preset_id)` replaces the rig in one UNDO-declared step, auto-scales to the bounding box (`check_apply_scale_undo`) and frames the product in the Studio viewport (`frame_model_in_viewports` / `core.frame_view_distance`). The **Library → Lighting tab** lists the six preset collection assets with thumbnails from `assets/thumbnails/lighting/` and applies a preset on click or on drag onto the viewport (`ui/library.py`, `ui/library_panel.py`; tested by `probe_lighting.py::check_library_lighting_tab`, `test_stage04_library.py::test_tabs_and_placeholders`, `test_stage05_lighting.py::test_applying_a_preset_frames_the_product`). |
| §2 Softboxes | Rectangle, disk and strip area lights with size (mm), Brightness (EV derived from stored Watts), Kelvin, Spread (0–180°) and "Reflections only" (camera-invisible, default on for all preset Softboxes): `lighting_inspector.py`, `lighting_builder.py::set_softbox_control`, `check_tone_and_inspector`, unit preset-spec assertions. Size and aim Gizmo: `addon/plinth/ui/lighting_gizmo.py` (custom `PLINTH_GT_softbox_size` + `PLINTH_GT_softbox_aim` Gizmos in the `PLINTH_GGT_softbox` GizmoGroup, started from Blender's bundled `templates_py/Gizmo/custom_geometry.py`), tested in `check_gizmos_scroll_and_ui` (registration, polling, handle scale, drag maths, matrix placement). Scroll-wheel brightness / Ctrl+scroll size: `light_scroll_up/down/size_up/size_down` operators + H/WHEEL keymap items (`studio_shell.py`), tested in `check_gizmos_scroll_and_ui`. Gaffer was not vendored (optional). |
| §3 Place Highlight | Top-bar tool (`PLINTH_HT_topbar._draw_left` draws `plinth.place_highlight`, asserted in `check_gizmos_scroll_and_ui`) and H key; modal operator `PLINTH_OT_place_highlight` (`lighting_ops.py`) using `bpy_extras.view3d_utils`; reflection law `r = v − 2(v·n)n` with light at `P + d·r` facing `−r`; interpolated smooth/split normals from a BVHTree on the evaluated mesh plus barycentric corner-normal blending (`core/highlight.py`, `lighting_builder.py::raycast_model`); Alt+click "Illuminate here" along `n`; drag to slide live. Tested by `check_place_highlight` and the `PLINTH_OT_place_highlight` modal options assertion. |
| §4 Ground | Auto-placed object at the model's min Z; Shadows on/off + strength, Reflections 0–100 % + roughness, Ground colour or transparent (Shadow Catcher + Film Transparent). Script-generated **cyclorama** (floor + quarter-circle cove + wall, 360° revolve, 1152 smooth faces) is the Ground for Clean white, Soft grey, Gradient sweep and High-key; Dark dramatic and Glossy product use the flat plane; transparent switches to the flat Shadow Catcher plane. Tested by `check_ground_alpha` (pixels), `check_ground_geometry` (mesh name, polygons, smooth shading, uniform scale, gradient node), `check_apply_scale_undo`, `check_tone_and_inspector`. |
| §5 LightMix | Each Softbox object and the Backdrop world have their own Cycles light group; the Inspector shows one EV slider + on/off toggle per Softbox and Backdrop and edits strength live; final render writes all four light-group EXR passes from the `PLINTH LightMix` compositor node group, which also re-mixes the light-group passes (`Gain <group>` / `Add <group>` nodes). Tested by `check_lightmix` and `test_lighting_rig_is_native_and_renders_the_same_in_stock_blender`. |
| §6 Exposure and tone | Exposure EV, white balance Kelvin and view transform in the Scene / Output Inspector; Khronos PBR Neutral default with AgX option. Tested by `check_tone_and_inspector` (operators, clamps, round trips). |

## What I built (≤10 bullets)

- Six distinct studio presets as a real asset library (`addon/plinth/assets/lighting.blend`, 6 thumbnails, catalog entries, stored previews) authored by `tools/build_lighting.py`.
- `core/lighting.py`: preset specs, camera-visible designed backdrop colours/gradients, cyclorama/gradient ground specs, EV ↔ ordinary light power, auto-scale, Kelvin/spread/size clamps, LightMix pass names, catalogue definitions and Gizmo aim/size maths.
- `core/highlight.py` + `raycast_model`: reflection placement and interpolated (barycentric corner-normal) surface normals on the evaluated mesh.
- `ui/lighting_builder.py`: applies a preset as ordinary Blender data — area Softboxes (reflections-only by default), designed-backdrop world with Light Path Is Camera Ray mix, script-generated cyclorama/plane Ground with Shadow Catcher option, Cycles light groups, `PLINTH LightMix` compositor tree, tone settings — auto-scaled to the model.
- `ui/lighting_ops.py`: `apply_studio_preset`, Softbox/Backdrop/Ground/Scene control operators, LightMix gain, modal Place Highlight, scroll-wheel brightness/size.
- `ui/lighting_gizmo.py`: custom size and aim Gizmos on the active Softbox, auto-scaled to the model.
- `ui/lighting_inspector.py`: Lights section (Softbox controls with labels + one EV slider/toggle per light group + Backdrop) and Scene / Output section (exposure, white balance, view transform, Ground).
- `tests/blender/scripts/probe_lighting.py` + `tests/blender/test_11_lighting.py`: headless probe covering every acceptance criterion plus the new camera-backdrop, background-luminance and dark/high-key tests, and the stock-Blender `render_compare` compatibility test.
- `tests/unit/test_stage05_lighting.py`: preset specs, scaling, EV/Kelvin maths, catalogue, Gizmo maths, contact-sheet metrics and background-look thresholds.
- Contact sheet, metrics JSON, splash-free M1 GUI screenshots and render under `handback/img/STAGE-05/`.

## Presets

| id | Name | Softboxes (shape) | Backdrop HDRI (reflections only) | Camera backdrop | Ground | Exposure | Category |
|---|---|---|---|---|---|---|---|
| clean_white | Clean white | 3 × rectangle | `studio.exr`, strength 0.32 | solid warm-white (0.88) | cyclorama, near-white | −0.25 EV | Bright |
| soft_grey | Soft grey | disk, rectangle, strip, rectangle | `studio.exr`, 0.28 | solid mid-grey (0.35) | cyclorama, mid-grey | +0.10 EV | Studio |
| dark_dramatic | Dark dramatic | rectangle, strip | `night.exr`, 0.10 | solid near-black (0.0009–0.0016) | plane, studio black | −0.15 EV | Moody |
| gradient_sweep | Gradient sweep | 2 × rectangle | `sunrise.exr`, 0.12 | vertical gradient 0.66 → 0.018 | cyclorama, vertical gradient | −0.20 EV | Studio |
| high_key_ecommerce | High-key e-commerce | 4 × rectangle | `studio.exr`, 0.40 | solid near-white (0.97) | cyclorama, near-white | −0.30 EV | Bright |
| glossy_product | Glossy product (strip lights) | 3 × strip | `studio.exr`, 0.14 | solid near-black (0.0030–0.0033) | plane, studio black, glossy | −0.45 EV | Moody |

Every preset also sets a Ground (shadows on, reflection strength 0.03–0.65, colour from white to studio black; cyclorama or plane) and a camera-visible designed backdrop. Exposure, white balance (default 6500 K, `use_white_balance` on) and view transform (**Khronos PBR Neutral** default, **AgX** option) are scene colour-management settings exposed in the Scene / Output Inspector.

## Place Highlight accuracy (raw numbers)

| Target | Method | Points | Median error (% of image width) | Max error (% of width) |
|---|---|---|---|---|
| Glossy sphere (48×24 UV) | analytic mirror-ray projection | 20 | 0.000 | 0.000 |
| Glossy sphere | rendered specular-only peak | 6 | 0.225 | 0.277 |
| `fillets_smooth.step` | analytic mirror-ray projection | 20 | 0.000 | 0.000 |
| Coarse sphere 14×7 — interpolated normals | rendered peak | 6 | 0.335 | 0.396 |
| Coarse sphere 14×7 — face-normal baseline | rendered peak | 6 | 5.174 | 7.367 |
| Threshold | | | ≤ 2.0 | ≤ 5.0 |

The rendered check sets the product to mirror metal, hides the ground, other lights and the backdrop, and shrinks the active Softbox to a compact square at 2.6× the model size so the mirrored blob is a compact peak inside the silhouette; the centroid of pixels above 35 % of the peak is compared with the clicked pixel. Analytic error reflects the placed light position across the oriented smooth normal at the hit and projects it back through the probe camera.

## Camera backdrop and look tests

`test_camera_sees_the_designed_backdrop_not_the_hdri` (probe `check_camera_backdrop`): for every preset, hide all geometry, render the world alone with Standard view / 0 EV; assert the node graph has `Backdrop HDRI` → `Backdrop Background` → `Camera Backdrop Mix`, `Designed Backdrop` → `Camera Backdrop Mix`, Light Path `Is Camera Ray` → `Camera Backdrop Mix.Factor`, and `Camera Backdrop Mix` → `World Output`. Changing `Backdrop Background` strength to 0 or 50× leaves every camera pixel identical (max difference ≤ 1e-4): the camera does not see the HDRI. Rendered sRGB pixels match the preset's camera backdrop: max error 0.0037 (solid) / 0.0082 (gradient); Gradient sweep bottom luma 0.835 → top luma 0.221 (difference > 0.30).

`test_dark_dramatic_is_dark_and_high_key_is_bright` (probe `check_preset_looks`): renders each preset on a 0.2 m box and measures the mean background corner luminance (outer 15 % strips): Dark dramatic **0.0005** (< 0.10 threshold), High-key e-commerce **0.952** (> 0.88 threshold), Clean white **0.838**, Soft grey **0.398**, Glossy product **0.003**, Gradient sweep **0.618 bottom → 0.279 top** (difference 0.339 > 0.15).

## Gizmo, scroll wheel and tools

- `lighting_gizmo.py` registers `PLINTH_GT_softbox_size` (+X arrow, drag horizontally to scale in mm), `PLINTH_GT_softbox_aim` (−Z arrow, drag to swing azimuth/elevation) and the `PLINTH_GGT_softbox` GizmoGroup (3D Viewport, `PERSISTENT`), polled only when the active object is a visible Plinth Softbox. Handles scale with the model bounding box (`core.gizmo_scale`) so they work on a 30 mm earbud and a 2 m chair.
- The probe checks the Gizmo classes are registered and idempotent, their poll predicate, handle geometry, `setup`/`refresh` matrix placement and scale, a 60 px size drag (size × 1.30 per the 0.5 %/px rule), a 60/20 px aim drag (light's −Z matches `nudge_aim_direction` within 0.05°), all four scroll-wheel operators (EV ±0.1, size ×1.1, other lights untouched), the top-bar tool and the H / wheel / Ctrl+wheel Studio keymap items.
- `plinth.place_highlight` is a modal operator (`bl_options` includes UNDO, has `invoke` + `modal`); the top bar draws it and H triggers it. `check_gizmos_scroll_and_ui` asserts these.

## LightMix

- Each Softbox object and the Backdrop world carry their own Cycles light group (`Key`, `Fill`, `Top`, `Strip left`, … `Backdrop`); the scene view layer lists them.
- `PLINTH LightMix` (a native compositor node group, `scene.compositing_node_group`) has a Render Layers node with per-group Combined passes, one `Gain <group>` RGBA Multiply node per group above 0 EV delta, `Add <group>` mix nodes, `Keep alpha` (Set Alpha) and the `LightMix passes` Output File node writing `lightmix_Combined_<group>.exr` (16-bit OpenEXR) for every group. `plinth.lightmix_set_gain(group, ev_delta)` rebuilds the gains. Building the tree also switches `scene.render.use_compositing` on, so a final render (F12) always runs the mix and writes the pass EXRs (asserted in the probe).
- Re-mix check: compositor render vs direct (compositing off) render mean abs error 0.0000; −1 EV on Fill halves only the Fill pass (0.4997; others 0.9993–1.0008).
- Stock Blender renders the same composite and writes all 4 EXR passes (test above).

## M1 flow evidence

`handback/img/STAGE-05/` (retaken on `main` after the Stage 04 merge): `m1_01_import_finishes.png` (Studio after importing `assembly_colours.step` with **Finish Rules on** — 12 parts, the Default rule set auto-assigned Bracket and Insert → Bead-blasted Aluminium, other CAD colours unchanged), `m1_02_preset_clean_white.png` (Library **Lighting tab** showing the six preset thumbnails from `assets/thumbnails/lighting/`; Clean white dropped onto the viewport via `plinth.apply_studio_preset`, 3 Softboxes, product framed at view distance **0.858**), `m1_03_highlight_1.png` (Place Highlight on Housing Cover, hit at (−0.115, −0.025, 0.045)), `m1_04_highlight_2.png` (Place Highlight clicked on the Knob; the ray hit the Bracket at (0.066, −0.040, 0.019)), `m1_05_lights_inspector.png` (Fill softbox selected, EV lowered 3.55 → 2.95; the Inspector's Lights section shows the visible labels `Brightness`, `Size`, `Kelvin`, `Spread`, `Reflections only`, `Fill on`, `Key`, `Key on`, `Top`, `Top on`, `Backdrop`, `Backdrop on`) and `m1_render.png` (final 1920×1080 Cycles render, 65.4 s with OIDN denoising). The GUI render ran the compositor: the LightMix Output File node wrote the four `lightmix_Combined_{Key,Fill,Top,Backdrop}.exr` passes to `$TMPDIR/plinth-m1-lightmix`, alongside `m1_render.png`.
`tools/m1_flow_demo.py` reproduces the sequence; it needs Blender with a window (macOS), the extension installed in a throw-away `BLENDER_USER_RESOURCES` with a saved `userpref.blend` that has `show_splash = False` (launch without `--factory-startup`), and `PLINTH_WORKER_PYTHON` pointing at the worker venv (`/tmp/plinth-worker-venv/bin/python` locally). The GUI log records `WINDOWS 1 ['Studio'] show_splash False`, the `plinth_rules_report` (assigned 2), `LIGHTING_TAB placeholder '' grid_assets 6`, `DROP_PRESET clean_white lights 3 frame_distance 0.858 expected_distance 0.858`, the two `PLACE_HIGHLIGHT` hits, `LIGHTMIX_FILL Softbox Fill 3.55 -> 2.95` and `RENDER {'FINISHED'} 65.4s True 3152898`; `M1_FLOW_DONE`. No splash/Quick Setup text. The six images are the 6-step screenshot sequence for criterion 7, which is now **MET**.

## Vendoring

Nothing was vendored for Stage 05: **no Gaffer** (the scroll-wheel, aim and light-list logic is Plinth's own; `plinth.place_highlight` replaces Gaffer's aim-at and `addon_updater.py` is absent), **no external Gizmo code** (the custom Gizmo follows Blender 5.2.6's bundled `templates_py/Gizmo/custom_geometry.py`; Blender's bundled templates are GPL Blender data that `docs/REUSE.md` rule 5 says to import rather than copy, so they are not copied into the repository and no `VENDOR.toml` entry is needed), and **no extra HDRIs**. The Backdrops are the CC0 `studiolights/world/*.exr` maps that ship inside Blender 5.2.6, packed into `lighting.blend` and into each project when a preset is applied, so no loose `.exr` ships with the addon. `assets/third_party/` is unchanged (Poly Haven textures from Stage 03 only); `THIRD_PARTY_NOTICES.md` is unaffected.

## Deviations from the prompt and why

- **Presets are collection assets wired into the Library → Lighting tab.** After the Stage 04 merge, `ui/library.py` exposes the six presets on the Lighting tab with their `assets/thumbnails/lighting/` thumbnails, and `ui/library_panel.py` click/drop runs `plinth.apply_studio_preset(preset_id)`. Applying a preset frames the product from the model bounds (2.2 × the largest dimension) so the large cyclorama/softbox rig does not shrink the product in the viewport.
- **Place Highlight "20 random visible points"** are 20 deterministic visible points sampled inside the model's silhouette (stable across runs); the analytic mirror-ray check uses all 20 and the rendered specular peak uses 6 so the test stays under the timeout.
- **`fillets_smooth.step` accuracy is analytic-only** (the criterion allows either a low-sample specular-only pass or analytically tracing the mirror ray); the rendered specular-only peak check runs on the glossy sphere and the coarse sphere, where the blob has a measurable 2D peak.
- **No Gizmo template vendored** — see Vendoring.
- **Ground plane sizing** is strictly 12× the longest bounding-box dimension (the old 0.6 m minimum was removed) so the cyclorama cove/wall stay self-similar for a 30 mm earbud and a 2 m chair alike.
- **Transparent ground** always uses the flat Shadow Catcher plane (not the cyclorama); toggling transparent off restores the preset's cyclorama/ground material.

## Known issues / not done

- **Undo restore** could not be exercised headlessly: Blender rejects `ed.undo()` in background mode (`Undo disabled at startup in background-mode`), so the probe records `declared-undo`; `plinth.apply_studio_preset` declares `bl_options = {"REGISTER", "UNDO"}` (asserted) and the interactive undo step was verified visually in the GUI flow, not re-run headlessly.
- **Place Highlight distance** keeps the Softbox's current distance to the new hit point; many wild clicks on one model can bring a light close to the surface (the probe parks the light at the camera distance before each synthetic click; the GUI tool preserves the user's distance).
- **Criterion 7** is MET: Finish Rules auto-assign on import, the Library → Lighting drag applies a preset, and the product is framed after applying. The Place Highlight modal mouse grab is still driven through `builder.place_highlight_ray` (the same helper the modal operator calls on a click), not a real OS mouse event.
- **CI GPU**: CI and this Mac run CPU rendering only; no GPU times were measured (CPU times reported for criterion 3).
- **High-key background**: designed pure-white (#FFFFFF-ish); clipping is permitted there by the criterion, but at shipped defaults it renders ≈ sRGB 0.95 with 0.00 % clipped.

## Test output (make test, last 40 lines)

```text
[library] LIBRARY_RULES_OK [('Bracket', 'aluminium_bead_blast'), ('Insert', 'aluminium_bead_blast')]
[library] LIBRARY_FOREIGN_OK ['Stock Vinyl'] dropped 5x once; rule target applied
[library] LIBRARY_MY_FINISHES_OK Black Matte Plastic.blend nodes 2 links 1 groups ['PL_Type_Plastic.007']
[library] LIBRARY_STOCK_ROUNDTRIP_OK Custom finish → Open graph #7CAAE7
[library] LIBRARY_PROBE_OK
PASSED test_11_library_rules::test_library_rules_probe (5.49s)
[lighting] LIGHTING_ASSETS_OK
[lighting] LIGHTING_LIBRARY_TAB_OK
[lighting] LIGHTING_APPLY_OK
[lighting] LIGHTING_GROUND_OK
[lighting] LIGHTING_LIGHTMIX_OK
[lighting] LIGHTING_TONE_INSPECTOR_OK
[lighting] LIGHTING_CYCLORAMA_OK
[lighting] LIGHTING_BACKDROP_OK clean_white
[lighting] LIGHTING_BACKDROP_OK soft_grey
[lighting] LIGHTING_BACKDROP_OK dark_dramatic
[lighting] LIGHTING_BACKDROP_OK gradient_sweep
[lighting] LIGHTING_BACKDROP_OK high_key_ecommerce
[lighting] LIGHTING_BACKDROP_OK glossy_product
[lighting] LIGHTING_BACKDROP_ALL_OK
[lighting] LIGHTING_LOOK clean_white top=0.838 bottom=0.849
[lighting] LIGHTING_LOOK soft_grey top=0.398 bottom=0.546
[lighting] LIGHTING_LOOK dark_dramatic top=0.000 bottom=0.211
[lighting] LIGHTING_LOOK gradient_sweep top=0.279 bottom=0.618
[lighting] LIGHTING_LOOK high_key_ecommerce top=0.952 bottom=0.942
[lighting] LIGHTING_LOOK glossy_product top=0.003 bottom=0.135
[lighting] LIGHTING_LOOKS_OK
[lighting] LIGHTING_GIZMO_SCROLL_UI_OK
[lighting] LIGHTING_HIGHLIGHT_OK
[lighting] LIGHTING_PROBE_OK
[lighting] place highlight: sphere rendered peak 0.23% median, coarse sphere 0.34% interpolated vs 5.17% face-normal baseline
PASSED test_11_lighting::test_lighting_probe_assets_apply_scale_ground_lightmix_tone_highlight (65.19s)
[lighting] camera backdrop: max sRGB error 0.0082
PASSED test_11_lighting::test_camera_sees_the_designed_backdrop_not_the_hdri (0.00s)
[lighting] background luminance: Dark dramatic 0.001 (< 0.10), High-key 0.952 (> 0.88), Gradient sweep 0.618 -> 0.279
PASSED test_11_lighting::test_dark_dramatic_is_dark_and_high_key_is_bright (0.00s)
[lighting] stock compat: native rig (3 area lights, 4 light groups, packed Backdrop, LightMix compositor) renders the same; MAE=0.0000% p99=0.0000%, 4 LightMix EXR passes written in stock Blender
PASSED test_11_lighting::test_lighting_rig_is_native_and_renders_the_same_in_stock_blender (3.77s)
Blender 5.2.6 LTS (hash 7ff2de0bb2c1 built 2026-12-15 01:37:31)
[plinth-suite] 52 passed, 0 failed
[plinth-harness] OK
Blender 5.2.6 LTS (hash 7ff2de0bb2c1 built 2026-12-15 01:37:31)
```

Unit tests in the same run: **131 passed, 1 skipped** in the dev `.venv` without the OCP worker interpreter (CI's locked worker run is in [CI results](#ci-results)).

## Screenshots (paths under handback/img/STAGE-05/)

- `presets_sheet.png` — 6 presets × 3 products contact sheet (384 px tiles, 1152×2472, 128 samples, OIDN; criterion 3)
- `presets_metrics.json` — clipped-pixel fractions, background luminance, rig scales and CPU render times for the 18 images
- `m1_01_import_finishes.png` — M1 step 1: STEP imported into Studio, parts finished (splash off)
- `m1_02_preset_clean_white.png` — M1 step 2: Library Lighting tab with six preset thumbnails; Clean white dragged onto the viewport and the product framed
- `m1_03_highlight_1.png` — M1 step 3: Place Highlight on Housing Cover
- `m1_04_highlight_2.png` — M1 step 4: Place Highlight clicked on the Knob (ray hit the Bracket)
- `m1_05_lights_inspector.png` — M1 step 5: Fill Softbox selected in the Lights Inspector, visible labels, EV changed
- `m1_render.png` — M1 step 6: final 1920×1080 Cycles render (OIDN)

## CI results

Final green run: **50792520407** (workflow `CI`, `push`, branch `main`, commit `9a4a636`) — https://github.com/bryncou/plinth/actions/runs/50792520407. All three matrix jobs passed (`make lint`, REUSE lint, `make test`).

| OS | Job | Result | Unit tests (pytest) | Headless Blender suite | Lint (ruff, mypy, reuse, notices) | Duration |
|---|---|---|---|---|---|---|
| ubuntu-latest | [156746083668](https://github.com/bryncou/plinth/actions/runs/50792520407/job/156746083668) | ✓ success | **146 passed** (17.58 s) | **52 passed, 0 failed** | ✓ | 6m 16s |
| windows-latest | [156746084144](https://github.com/bryncou/plinth/actions/runs/50792520407/job/156746084144) | ✓ success | **146 passed** (30.24 s) | **52 passed, 0 failed** | ✓ | 10m 33s |
| macos-15 | [156746084335](https://github.com/bryncou/plinth/actions/runs/50792520407/job/156746084335) | ✓ success | **146 passed** (17.73 s) | **52 passed, 0 failed** | ✓ | 8m 16s |

`main` was fast-forward pushed (`013041a..9a4a636`) after the Stage 04 + Stage 05 merge; no force-push, no history rewrite, and the `ui-pass` worktree was not touched.

## Questions for the PM

None. Review item 7 (Library → Lighting tab wiring, post-preset framing and the Stage 04 M1 flow) is done on `main`.
