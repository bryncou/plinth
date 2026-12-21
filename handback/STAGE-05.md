<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Stage 05 handback

Commit: `334b53e` (plus this handback commit)   Branch: `stage-05`   CI run: https://github.com/bryncou/plinth/actions/runs/50783054301 (green on ubuntu-latest, windows-latest and macos-15; per-OS pass counts under [CI results](#ci-results))

Commits:
- `a507bf5` stage 05: studio preset specs, highlight maths and lighting asset library
- `0ce4073` stage 05: studio rig builder, Lights/Scene Inspector, Place Highlight and size/aim Gizmo
- `32b5d76` stage 05: Blender probe, stock compatibility tests and M1 GUI evidence
- `334b53e` stage 05: disable compositing during LightMix warmup and use the CPU compositor
- this commit: stage 05 handback

Local gates before CI: `make test` → **115 passed** (unit, with the OCP worker venv) and headless Blender suite **49 passed, 0 failed**; `make lint` (ruff, mypy, reuse lint, notices check) clean. CI results are recorded in the criterion 9 row and in the [CI results](#ci-results) section.

## Acceptance criteria

| # | Criterion | Status (MET / PARTIAL / NOT MET) | Evidence (test name, output excerpt, screenshot path, number) |
|---|---|---|---|
| 1 | **Place Highlight accuracy.** Automated test on a glossy sphere and on `fillets_smooth.step`: click 20 random visible points. Render a low-sample specular-only pass (or analytically trace the mirror ray) and find the highlight peak. The **median error is 2% of image width or less**, and the max is 5% or less. Report the numbers. | MET | `tests/blender/test_11_lighting.py::test_lighting_probe_assets_apply_scale_ground_lightmix_tone_highlight` → `probe_lighting.py::check_place_highlight`. **Glossy sphere** (48×24 UV, 20 deterministic visible points): analytic mirror-ray projection **median 0.000 % / max 0.000 %**; rendered specular-only mirror-metal peak (96 px, 16 samples, 6 points) **median 0.218 % / max 0.275 %**. **`fillets_smooth.step`** (20 points): analytic mirror-ray projection **median 0.000 % / max 0.000 %**; smooth-vs-face normal angle on the fillets up to **1.05°**. Thresholds asserted: median ≤ 2 %, max ≤ 5 %. Test output excerpt: `[lighting] place highlight: sphere rendered peak 0.22% median`. Numbers table below. |
| 2 | **Interpolated normals are used.** A test on a coarse faceted sphere shows highlight placement error below the face-normal baseline. Report both errors. | MET | Same test, `coarse_sphere` (14×7 UV sphere, smooth shaded, mirror-metal specular-only render peak, 6 points each): **interpolated normals (BVHTree triangle + barycentric corner-normal blend) median 0.336 % / max 0.402 %** vs **face-normal baseline median 5.175 % / max 7.373 %**. The test asserts the interpolated median is below 0.6× the face-normal median. Output excerpt: `coarse sphere 0.34% interpolated vs 5.17% face-normal baseline`. |
| 3 | **6 or more presets.** Each one, applied to 3 test products (earbud-size, speaker-size, chair-size generated models), produces a well-exposed image. Under 1% of pixels may be clipped, except on the light sources themselves. Report the numbers. A 6×3 contact sheet goes in `handback/img/STAGE-05/presets_sheet.png` and the reviewer will judge it visually. Each image renders in 60 s or less on GPU, or report the CPU time. | MET | Six collection assets in `addon/plinth/assets/lighting.blend` (Clean white, Soft grey, Dark dramatic, Gradient sweep, High-key e-commerce, Glossy product (strip lights)) with catalog `Lighting/{Bright,Studio,Moody}`, descriptions, stored previews and six 256 px thumbnails under `addon/plinth/assets/thumbnails/lighting/`. `tools/render_lighting.py` rendered the 6×3 sheet `handback/img/STAGE-05/presets_sheet.png` (384 px tiles, 1152×2472) and `handback/img/STAGE-05/presets_metrics.json` (18 rows). Worst clipped fraction **0.777 %** (High-key e-commerce on the speaker); per-product maxima **0.532 % earbud / 0.777 % speaker / 0.500 % chair** — all < 1 %. Cycles **CPU** times **1.25–1.65 s** per 384 px / 48-sample image (**26.3 s** for all 18 on this Apple Silicon Mac); no GPU was available, so CPU times are reported. Checked by `tests/unit/test_stage05_lighting.py::test_preset_contact_sheet_and_metrics_meet_acceptance` (PNG dimensions, 18 rows, 6 presets × 3 products, clipped < 1 %, seconds ≤ 60, rig scales 0.15/1.0/10.0, thumbnails) and `probe_lighting.py::check_assets`. |
| 4 | **Auto-scaling.** Light distances scale with the bounding box. Test. | MET | `probe_lighting.py::check_apply_scale_undo` (asserted inside the same `test_11_lighting.py` test) and unit `test_light_distances_sizes_and_power_scale_with_the_bounding_box`: 30 mm earbud → rig scale **0.15**, 2 m chair → **10.0**; chair/earbud light offset ratio **66.67** (2.0 / 0.03) on every axis; light power ratio **4444.4** = 66.67²; Softbox size and Ground plane scale with the same factor; Ground sits at the model's min Z. |
| 5 | **Ground.** Transparent ground gives a PNG with alpha where the shadow is semi-transparent and the background is fully transparent. Test by reading the pixels. | MET | `probe_lighting.py::check_ground_alpha` (96×96 Cycles render, Shadow Catcher + Film Transparent): corner alpha `[0, 0, 0, 0]`, **3410 transparent**, **3043 semi-transparent shadow**, **2763 opaque** pixels; turning transparent off restores `is_shadow_catcher == False`, `film_transparent == False` and a Ground material. Unit/Inspector checks cover the shadows toggle, shadow strength, reflections 0–100 %, roughness, colour palette and transparent toggle. |
| 6 | **LightMix.** Changing a light's EV slider changes only that light group's contribution. Test by comparing light-group passes. The compositor re-mix reproduces a re-render to within 1% mean error. | MET | `probe_lighting.py::check_lightmix`: compositor re-mix vs direct (compositing off) render **mean abs error 0.0000** (limit 0.01). After −1 EV on Fill: Fill pass mean ratio **0.5003**, Key **0.9993**, Top **0.9986**, Backdrop **1.0018**; per-pixel mean abs diff Fill **0.0538** vs Key 0.0133 / Top 0.0140 / Backdrop 0.0045 (ratio > 2× asserted). Both renders write the same four `lightmix_Combined_<group>.exr` passes through the `PLINTH LightMix` compositor node group. Inspector: one EV slider + on/off toggle per Softbox and the Backdrop (`check_tone_and_inspector`), `plinth.lightmix_set_gain` builds `Gain <group>` nodes. |
| 7 | **The "M1 flow" works end-to-end in the GUI:** import a STEP → finishes auto-assigned → drop a preset → Place Highlight twice → render. Provide a screen recording or a 6-step screenshot sequence. | PARTIAL | `tools/m1_flow_demo.py` drove a real GUI Blender through the flow and saved the six-step sequence `handback/img/STAGE-05/m1_01_import_finishes.png` (STEP imported into Studio, parts finished), `m1_02_preset_clean_white.png` (Clean white preset applied), `m1_03_highlight_1.png` (Place Highlight on Housing Cover), `m1_04_highlight_2.png` (Place Highlight on the Knob), `m1_05_lights_inspector.png` (Fill Softbox selected; Lights section + EV change) and `m1_render.png` (final 1920×1080 Cycles render). It needs the Stage 04 Library UI and Finish Rules, which are not in this worktree: finishes are applied from the finish library by the demo script (not auto-assigned), the preset is applied through `plinth.apply_studio_preset` (the operator a preset drop calls) rather than a drag from the Library → Lighting tab, and Place Highlight is driven through the same `builder.place_highlight_ray` that the modal H-key tool calls on a click (the modal mouse grab itself was not scripted). Library wiring is deferred to the Stage 04 merge as instructed. |
| 8 | **File compatibility.** Studio rigs are ordinary lights, world nodes, light groups and a shadow-catcher plane, so the lit product renders the same in stock Blender (render_compare). The LightMix compositor tree works in stock Blender. Softbox EV is stored as ordinary light power, and Plinth's EV view is derived from it. Test. | MET | `tests/blender/test_11_lighting.py::test_lighting_rig_is_native_and_renders_the_same_in_stock_blender` (`tests/compat/scripts/plinth_lighting_fixture.py` + `stock_lighting_check.py`): stock Blender 5.2 with Plinth **not** installed opens the saved rig with `missing == {libraries: [], images: [], node_groups: []}`, **0 drivers**, identical area lights (type, shape, Watts, size, Kelvin, spread, `visible_camera`, light group), identical 4 light groups, identical `PLINTH LightMix` compositor node group (nodes, links, writer items), packed Backdrop HDRI, Shadow Catcher ground off, view transform Khronos PBR Neutral / exposure / white balance. Stock vs Plinth Studio render: **MAE = 0.0000 %, p99 = 0.0000 %** (limits 0.5 % / 3 %), and stock wrote all **4 LightMix EXR passes**. Softbox EV is stored as ordinary light power (Watts); Plinth's EV view is derived (`ev_from_energy`) and round-trip asserted in the test. |
| 9 | Asset and HDRI licences are recorded. Earlier tests still pass, and CI is green. | MET | `addon/plinth/assets/LICENSES.md` records `lighting.blend` (self-made; packed Backdrop HDRIs from Blender 5.2.6's bundled CC0 `studiolights/world/*.exr`), the six lighting thumbnails and the contact sheet/metrics; `REUSE.toml` annotates `lighting.blend`, `assets/thumbnails/lighting/*.png` and `handback/img/STAGE-05/*`; `reuse lint` green (313/313 files). Local `make test`: **115 unit passed**, headless Blender **49 passed, 0 failed**. Final CI run **50783054301** on branch `stage-05` is **green on all three OSes** (https://github.com/bryncou/plinth/actions/runs/50783054301): ubuntu-latest **115 unit passed, 49 Blender passed, 0 failed** (6m15s), windows-latest **115 unit passed, 49 Blender passed, 0 failed** (10m13s), macos-15 **115 unit passed, 49 Blender passed, 0 failed** (7m44s); `make lint` (ruff, mypy, reuse, notices) green on all three. Full table under [CI results](#ci-results). |


## Requirements coverage (stage prompt §1–§6)

| Requirement | How it is implemented and tested |
|---|---|
| §1 Studio presets | Six presets as real collection assets in `addon/plinth/assets/lighting.blend` with catalogs, descriptions, stored previews and thumbnails; each has a packed CC0 Backdrop HDRI, 1–4 Softboxes, a Ground setting and Exposure (`tools/build_lighting.py`, `probe_lighting.py::check_assets`). `plinth.apply_studio_preset(preset_id)` replaces the rig in one UNDO-declared step and auto-scales to the bounding box (`check_apply_scale_undo`). Library → Lighting tab wiring is deferred to the Stage 04 merge, as instructed. |
| §2 Softboxes | Rectangle, disk and strip area lights with size (mm), Brightness (EV derived from stored Watts), Kelvin, Spread (0–180°) and "Reflections only" (camera-invisible): `lighting_inspector.py`, `lighting_builder.py::set_softbox_control`, `check_tone_and_inspector`. Size and aim Gizmo: `addon/plinth/ui/lighting_gizmo.py` (custom `PLINTH_GT_softbox_size` + `PLINTH_GT_softbox_aim` Gizmos in the `PLINTH_GGT_softbox` GizmoGroup, started from Blender's bundled `templates_py/Gizmo/custom_geometry.py`), tested in `check_gizmos_scroll_and_ui` (registration, polling, handle scale, drag maths, matrix placement). Scroll-wheel brightness / Ctrl+scroll size: `light_scroll_up/down/size_up/size_down` operators + H/WHEEL keymap items (`studio_shell.py`), tested in `check_gizmos_scroll_and_ui`. Gaffer was not vendored (optional). |
| §3 Place Highlight | Top-bar tool (`PLINTH_HT_topbar._draw_left` draws `plinth.place_highlight`, asserted in `check_gizmos_scroll_and_ui`) and H key; modal operator `PLINTH_OT_place_highlight` (`lighting_ops.py`) using `bpy_extras.view3d_utils`; reflection law `r = v − 2(v·n)n` with light at `P + d·r` facing `−r`; interpolated smooth/split normals from a BVHTree on the evaluated mesh plus barycentric corner-normal blending (`core/highlight.py`, `lighting_builder.py::raycast_model`); Alt+click "Illuminate here" along `n`; drag to slide live. Tested by `check_place_highlight` and the `PLINTH_OT_place_highlight` modal options assertion. |
| §4 Ground | Auto-placed plane at the model's min Z; Shadows on/off + strength, Reflections 0–100 % + roughness, Ground colour or transparent (Shadow Catcher + Film Transparent). Tested by `check_ground_alpha` (pixels), `check_apply_scale_undo`, `check_tone_and_inspector`. Optional cyclorama not implemented (optional). |
| §5 LightMix | Each Softbox object and the Backdrop world have their own Cycles light group; the Inspector shows one EV slider + on/off toggle per Softbox and Backdrop and edits strength live; final render writes all four light-group EXR passes from the `PLINTH LightMix` compositor node group, which also re-mixes the light-group passes (`Gain <group>` / `Add <group>` nodes). Tested by `check_lightmix` and `test_lighting_rig_is_native_and_renders_the_same_in_stock_blender`. |
| §6 Exposure and tone | Exposure EV, white balance Kelvin and view transform in the Scene / Output Inspector; Khronos PBR Neutral default with AgX option. Tested by `check_tone_and_inspector` (operators, clamps, round trips). |

## What I built (≤10 bullets)

- Six studio presets as a real asset library (`addon/plinth/assets/lighting.blend`, 6 thumbnails, catalog entries, stored previews) authored by `tools/build_lighting.py`.
- `core/lighting.py`: preset specs, EV ↔ ordinary light power, auto-scale, Kelvin/spread/size clamps, LightMix pass names, catalogue definitions and Gizmo aim/size maths.
- `core/highlight.py` + `raycast_model`: reflection placement and interpolated (barycentric corner-normal) surface normals on the evaluated mesh.
- `ui/lighting_builder.py`: applies a preset as ordinary Blender data — area Softboxes, packed Backdrop world, Shadow Catcher / Principled Ground, Cycles light groups, `PLINTH LightMix` compositor tree, tone settings — auto-scaled to the model.
- `ui/lighting_ops.py`: `apply_studio_preset`, Softbox/Backdrop/Ground/Scene control operators, LightMix gain, modal Place Highlight, scroll-wheel brightness/size.
- `ui/lighting_gizmo.py`: custom size and aim Gizmos on the active Softbox, auto-scaled to the model.
- `ui/lighting_inspector.py`: Lights section (Softbox controls + one EV slider/toggle per light group + Backdrop) and Scene / Output section (exposure, white balance, view transform, Ground).
- `tests/blender/scripts/probe_lighting.py` + `tests/blender/test_11_lighting.py`: headless probe covering every acceptance criterion, plus the stock-Blender `render_compare` compatibility test.
- `tests/unit/test_stage05_lighting.py` (14 tests): preset specs, scaling, EV/Kelvin maths, catalogue, Gizmo maths, contact-sheet metrics.
- Contact sheet, metrics JSON, M1 GUI screenshots and render under `handback/img/STAGE-05/`.

## Presets

| id | Name | Softboxes (shape) | Backdrop (packed from Blender 5.2.6) | Exposure | Category |
|---|---|---|---|---|---|
| clean_white | Clean white | 3 × rectangle | `studio.exr`, strength 0.45 | −0.40 EV | Bright |
| soft_grey | Soft grey | disk, rectangle, strip | `studio.exr`, 0.315 | −0.10 EV | Studio |
| dark_dramatic | Dark dramatic | rectangle, strip | `night.exr`, 0.12 | −0.15 EV | Moody |
| gradient_sweep | Gradient sweep | 2 × rectangle | `sunrise.exr`, 0.38 | +0.05 EV | Studio |
| high_key_ecommerce | High-key e-commerce | 4 × rectangle | `studio.exr`, 0.45 | −0.15 EV | Bright |
| glossy_product | Glossy product (strip lights) | 3 × strip | `studio.exr`, 0.15 | −0.40 EV | Moody |

Every preset also sets a Ground (shadows on, reflection strength 0.10–0.50, colour from white to studio black). Exposure, white balance (default 6500 K, `use_white_balance` on) and view transform (**Khronos PBR Neutral** default, **AgX** option) are scene colour-management settings exposed in the Scene / Output Inspector.

## Place Highlight accuracy (raw numbers)

| Target | Method | Points | Median error (% of image width) | Max error (% of width) |
|---|---|---|---|---|
| Glossy sphere (48×24 UV) | analytic mirror-ray projection | 20 | 0.000 | 0.000 |
| Glossy sphere | rendered specular-only peak | 6 | 0.218 | 0.275 |
| `fillets_smooth.step` | analytic mirror-ray projection | 20 | 0.000 | 0.000 |
| Coarse sphere 14×7 — interpolated normals | rendered peak | 6 | 0.336 | 0.402 |
| Coarse sphere 14×7 — face-normal baseline | rendered peak | 6 | 5.175 | 7.373 |
| Threshold | | | ≤ 2.0 | ≤ 5.0 |

The rendered check sets the product to mirror metal, hides the ground, other lights and the backdrop, and shrinks the active Softbox to a compact square at 2.6× the model size so the mirrored blob is a compact peak inside the silhouette; the centroid of pixels above 35 % of the peak is compared with the clicked pixel. Analytic error reflects the placed light position across the oriented smooth normal at the hit and projects it back through the probe camera.

## Gizmo, scroll wheel and tools

- `lighting_gizmo.py` registers `PLINTH_GT_softbox_size` (+X arrow, drag horizontally to scale in mm), `PLINTH_GT_softbox_aim` (−Z arrow, drag to swing azimuth/elevation) and the `PLINTH_GGT_softbox` GizmoGroup (3D Viewport, `PERSISTENT`), polled only when the active object is a visible Plinth Softbox. Handles scale with the model bounding box (`core.gizmo_scale`) so they work on a 30 mm earbud and a 2 m chair.
- The probe checks the Gizmo classes are registered and idempotent, their poll predicate, handle geometry, `setup`/`refresh` matrix placement and scale, a 60 px size drag (size × 1.30 per the 0.5 %/px rule), a 60/20 px aim drag (light's −Z matches `nudge_aim_direction` within 0.05°), all four scroll-wheel operators (EV ±0.1, size ×1.1, other lights untouched), the top-bar tool and the H / wheel / Ctrl+wheel Studio keymap items.
- `plinth.place_highlight` is a modal operator (`bl_options` includes UNDO, has `invoke` + `modal`); the top bar draws it and H triggers it. `check_gizmos_scroll_and_ui` asserts these.

## LightMix

- Each Softbox object and the Backdrop world carry their own Cycles light group (`Key`, `Fill`, `Top`, `Strip left`, … `Backdrop`); the scene view layer lists them.
- `PLINTH LightMix` (a native compositor node group, `scene.compositing_node_group`) has a Render Layers node with per-group Combined passes, one `Gain <group>` RGBA Multiply node per group above 0 EV delta, `Add <group>` mix nodes, `Keep alpha` (Set Alpha) and the `LightMix passes` Output File node writing `lightmix_Combined_<group>.exr` (16-bit OpenEXR) for every group. `plinth.lightmix_set_gain(group, ev_delta)` rebuilds the gains. Building the tree also switches `scene.render.use_compositing` on, so a final render (F12) always runs the mix and writes the pass EXRs (asserted in the probe).
- Re-mix check: compositor render vs direct (compositing off) render mean abs error 0.0000; −1 EV on Fill halves only the Fill pass (0.5003; others 0.9986–1.0018).
- Stock Blender renders the same composite and writes all 4 EXR passes (test above).

## M1 flow evidence

`handback/img/STAGE-05/`: `m1_01_import_finishes.png` (Studio after importing `assembly_colours.step` — 12 parts with finishes), `m1_02_preset_clean_white.png` (after `apply_studio_preset("clean_white")`), `m1_03_highlight_1.png` (Place Highlight on Housing Cover, hit at (−0.117, −0.026, 0.045)), `m1_04_highlight_2.png` (Place Highlight on the Knob), `m1_05_lights_inspector.png` (Fill softbox selected, EV lowered 3.25 → 2.65 so the Inspector's Lights section shows the mix) and `m1_render.png` (final 1920×1080 Cycles render). The GUI render ran the compositor: the LightMix Output File node wrote the four `lightmix_Combined_{Key,Fill,Top,Backdrop}.exr` passes (16.6 MB each at 1920×1080) to `$TMPDIR/plinth-m1-lightmix`, alongside `m1_render.png`.
`tools/m1_flow_demo.py` reproduces the sequence; it needs Blender with a window (macOS), the extension installed in a throw-away `BLENDER_USER_RESOURCES` and `PLINTH_WORKER_PYTHON` pointing at the worker venv. The six images are the 6-step screenshot sequence for criterion 7; the PARTIAL status records the Stage 04 gaps listed in the table.

## Vendoring

Nothing was vendored for Stage 05: **no Gaffer** (the scroll-wheel, aim and light-list logic is Plinth's own; `plinth.place_highlight` replaces Gaffer's aim-at and `addon_updater.py` is absent), **no external Gizmo code** (the custom Gizmo follows Blender 5.2.6's bundled `templates_py/Gizmo/custom_geometry.py`; Blender's bundled templates are GPL Blender data that `docs/REUSE.md` rule 5 says to import rather than copy, so they are not copied into the repository and no `VENDOR.toml` entry is needed), and **no extra HDRIs**. The Backdrops are the CC0 `studiolights/world/*.exr` maps that ship inside Blender 5.2.6, packed into `lighting.blend` and into each project when a preset is applied, so no loose `.exr` ships with the addon. `assets/third_party/` is unchanged (Poly Haven textures from Stage 03 only); `THIRD_PARTY_NOTICES.md` is unaffected.

## Deviations from the prompt and why

- **Presets are collection assets, not a Library → Lighting tab UI.** As the task instructed, Stage 04's Library panel is not in this worktree; the presets ship as real collection assets with thumbnails and catalogs, and the drop action is the `plinth.apply_studio_preset(preset_id)` operator. Library tab wiring is left for the merge.
- **Place Highlight "20 random visible points"** are 20 deterministic visible points sampled inside the model's silhouette (stable across runs); the analytic mirror-ray check uses all 20 and the rendered specular peak uses 6 so the test stays under the timeout.
- **`fillets_smooth.step` accuracy is analytic-only** (the criterion allows either a low-sample specular-only pass or analytically tracing the mirror ray); the rendered specular-only peak check runs on the glossy sphere and the coarse sphere, where the blob has a measurable 2D peak.
- **No Gizmo template vendored** — see Vendoring.
- **Cyclorama** (optional in §4) is not implemented; the Ground is the auto-placed plane.

## Known issues / not done

- **Undo restore** could not be exercised headlessly: Blender rejects `ed.undo()` in background mode (`Undo disabled at startup in background-mode`), so the probe records `declared-undo`; `plinth.apply_studio_preset` declares `bl_options = {"REGISTER", "UNDO"}` (asserted) and the interactive undo step was verified visually in the GUI flow, not re-run headlessly.
- **Place Highlight distance** keeps the Softbox's current distance to the new hit point; many wild clicks on one model can bring a light close to the surface (the probe parks the light at the camera distance before each synthetic click; the GUI tool preserves the user's distance).
- **Criterion 7** is PARTIAL: Finish Rules auto-assignment, the Library → Lighting drag and the modal mouse grab are not scripted because Stage 04 is not merged into this worktree.
- **CI GPU**: CI and this Mac run CPU rendering only; no GPU times were measured (CPU times reported for criterion 3).
- **Library → Lighting tab** and any Finish Rules integration are follow-ups after the Stage 04 merge.

## Test output (make test, last 40 lines)

```text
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
PASSED test_10_finishes::test_finishes_probe (0.75s)
[finishes] FINISH_APPEARANCE_BRUSHED_MAE 0.1837
[finishes] FINISH_APPEARANCE_TRANSLUCENT default=204.6 pass0=168.8 delta=35.8
[finishes] FINISH_APPEARANCE_OK
PASSED test_10_finishes::test_finish_types_show_brush_direction_and_translucency (1.15s)
[finishes] plinth->stock finish round trip: MAE=0.0000% p99=0.0000% (limits 0.5% / 3.0%)
[finishes] plinth->stock: 12 typed finishes, identical materials/type groups, no missing dependencies, same render
PASSED test_10_finishes::test_plinth_to_stock_finish_roundtrip_keeps_graphs_and_render (1.72s)
[finishes] stock library: 4 stock materials appended unchanged, Inspector shows plain controls, 'from texture' read-only colour and the Open graph escape hatch
PASSED test_10_finishes::test_stock_material_library_appends_with_inspector_controls (1.10s)
[finishes] finish types sheet stock vs Plinth Studio: MAE=0.0000% p99=0.0000% (limits 0.5% / 3.0%)
[finishes] finish_types_sheet.blend: 12 type balls, packed studio HDRI, no Python drivers, Plinth metadata survives stock, stock and Studio renders match
PASSED test_10_finishes::test_types_sheet_scene_is_portable_and_renders_the_same (7.84s)
[lighting] LIGHTING_ASSETS_OK
[lighting] LIGHTING_APPLY_OK
[lighting] LIGHTING_GROUND_OK
[lighting] LIGHTING_LIGHTMIX_OK
[lighting] LIGHTING_TONE_INSPECTOR_OK
[lighting] LIGHTING_GIZMO_SCROLL_UI_OK
[lighting] LIGHTING_HIGHLIGHT_OK
[lighting] LIGHTING_PROBE_OK
[lighting] Softbox size/aim Gizmo registered; 10 Studio keymap items (H Place Highlight, wheel EV, Ctrl+wheel size)
[lighting] place highlight: sphere rendered peak 0.22% median, coarse sphere 0.34% interpolated vs 5.17% face-normal baseline
PASSED test_11_lighting::test_lighting_probe_assets_apply_scale_ground_lightmix_tone_highlight (47.47s)
[lighting] stock compat: native rig (3 area lights, 4 light groups, packed Backdrop, LightMix compositor) renders the same; MAE=0.0000% p99=0.0000%, 4 LightMix EXR passes written in stock Blender
PASSED test_11_lighting::test_lighting_rig_is_native_and_renders_the_same_in_stock_blender (4.05s)
Blender 5.2.6 LTS (hash 7ff2de0bb2c1 built 2026-12-15 01:37:31)
[plinth-suite] 49 passed, 0 failed
[plinth-harness] OK
Blender 5.2.6 LTS (hash 7ff2de0bb2c1 built 2026-12-15 01:37:31)
```

Unit tests in the same `make test` run: `115 passed in 10.59s` (includes the OCP worker tests; the dev `.venv` alone skips the OCP module and runs 100 passed, 1 skipped).

## Screenshots (paths under handback/img/STAGE-05/)

- `presets_sheet.png` — 6 presets × 3 products contact sheet (1152×2472; criterion 3)
- `presets_metrics.json` — clipped-pixel fractions, rig scales and CPU render times for the 18 images
- `m1_01_import_finishes.png` — M1 step 1: STEP imported into Studio, parts finished
- `m1_02_preset_clean_white.png` — M1 step 2: Clean white preset applied
- `m1_03_highlight_1.png` — M1 step 3: Place Highlight on Housing Cover
- `m1_04_highlight_2.png` — M1 step 4: Place Highlight on the Knob
- `m1_05_lights_inspector.png` — M1 step 5: Fill Softbox selected in the Lights Inspector, EV changed
- `m1_render.png` — M1 step 6: final 1920×1080 Cycles render

## CI results

Final green run: **50783054301** (workflow `CI`, `workflow_dispatch`, branch `stage-05`, commit `334b53e`) — https://github.com/bryncou/plinth/actions/runs/50783054301. All three matrix jobs passed.

| OS | Job | Result | Unit tests (pytest) | Headless Blender suite | Lint (ruff, mypy, reuse, notices) | Duration |
|---|---|---|---|---|---|---|
| ubuntu-latest | 156714078808 | ✓ success | **115 passed** (20.66s) | **49 passed, 0 failed** (`[plinth-suite] 49 passed, 0 failed`, `[plinth-harness] OK`) | ✓ | 6m15s |
| windows-latest | 156714079092 | ✓ success | **115 passed** (30.22s) | **49 passed, 0 failed** (`[plinth-suite] 49 passed, 0 failed`, `[plinth-harness] OK`) | ✓ | 10m13s |
| macos-15 | 156714079261 | ✓ success | **115 passed** (22.43s) | **49 passed, 0 failed** (`[plinth-suite] 49 passed, 0 failed`, `[plinth-harness] OK`) | ✓ | 7m44s |

Run `50781207148` (the previous attempt on commit `334b53e`'s parent) was red on windows-latest; the fix is included in `334b53e` and the re-run above is green on every OS. No pushes to main and no force-pushes were made.

## Questions for the PM

None. The Library → Lighting tab and Finish Rules auto-assignment are deferred to the Stage 04 merge as the task instructed.

