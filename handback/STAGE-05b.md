<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Stage 05b handback (backend subset)

Commit: `a15e396` (code, tests, screenshots and Spike 2 result) plus this handback commit   Branch: `stage-05b`   CI run: https://github.com/bryncou/plinth/actions/runs/50858056957

**Scope of this run.** This branch delivers the agreed Stage 05b backend subset only: the Spike 2 result, Requirement 5's Image backend (curve shortcuts, response curve, `Plinth Image` chained after LightMix) and Requirement 6's rounded-edges backend (`plinth_round_mm`, idempotent `Plinth Rounded Edges`, Quality), with unit/headless Blender/stock-compat tests, lint and CI. Spikes 1 and 3, Requirements 1–4 (Plinth Environment group, Environment panels, background modes, ground options, backplates), the Environment migration and all GUI panels/tabs are deferred to after Stage 05c Part A; the criteria table below marks those parts honestly.

## Acceptance criteria

| # | Criterion | Status (MET / PARTIAL / NOT MET) | Evidence (test name, output excerpt, screenshot path, number) |
|---|-----------|----------------------------------|---------------------------------------------------------------|
| 1 | **Spikes reported** with screenshots and the choice made for each (step 0). | PARTIAL | Spike 2 reported with 4 screenshots and a choice: `handback/img/STAGE-05b/spike2_live_compositor_{off,on}.png` (live pair MAE 6.50 %, p99 34.12 %), `spike2_f12_compositor_{off,on}.png` (F12 pair MAE 4.23 %, p99 8.24 %). `tools/spikes_05b.py` drives LightMix + test Color Balance / Hue/Saturation / Glare Bloom with `shading.use_compositor = 'CAMERA'` on GPU: the viewport compositor shows the nodes live; 8 redraws 0.014 s off vs 0.031 s on; F12 GPU 0.41 s (157.36 samples/s) off vs 0.55 s (115.98 samples/s) on, CPU 1.10 s both (58.13 vs 58.25 samples/s); `scene.render.compositor_device = 'CPU'`; F12 compositing had to be set off explicitly for the off render because `apply_studio_preset` turns it on for LightMix. Spike 1 (ground shadows on an opaque background) and Spike 3 (projection dome) are deferred to after 05c Part A. |
| 2 | **Each control does what it says**, tested by rendering a 64×64 probe before and after: Brightness raises mean luminance; Contrast raises the HDRI's standard deviation at fixed mean (±5%); Rotation 180° mirrors the background horizontally; each background mode changes camera pixels but leaves the product's lit pixels the same (HDRI still lights); Flatten ground shows the dome and Size/Height move its horizon; Shadows on/off changes pixels under the product only; Occlusion darkens the contact area; each Image control moves its measure the right way (curve points, saturation, bloom energy above threshold). | PARTIAL | Image controls MET by `test_12_stage05b::test_image_controls_curves_response_and_plinth_image` (probe `probe_stage05b.py`, 64×64 Cycles renders): Midtones +1/−1 mean luma 0.6523 → 0.7025 / 0.5709, reset max diff 0; Contrast luma std 0.1976 → 0.3020 / 0.1235; Saturation chroma 0.4472 → 0.7949 / 0.0621; Vibrance relative chroma gain 8.9 % vivid (left) vs 48.9 % pale (right); Denoise blend raw-vs-denoised MAE 0.01678, 50 % blend 0.00809 (1966 px changed); Bloom dark-region mean 0.1512 → 0.1778, energy gain +0.0266, 4028 px changed above 0.5/255; every section's off switch and Reset are pixel-identical to compositing off (identity max diff 0.0); response High vs Low luma std 0.1945 vs 0.1261 (AgX look) and 0.2292 vs 0.1669 (ACES 1.3 curve preset). Brightness, HDRI Contrast, Rotation, background modes, Flatten ground, Size/Height, Shadows and Occlusion are Environment/ground controls deferred with Requirements 1–4. |
| 3 | **Rounded edges** (Stage 07's criterion 7a, minus the Update Geometry line): a 20 mm cube at radius 1 mm shows a soft highlight band along its edges compared with off (pixel band measurement + screenshot); vertex and triangle counts are unchanged; two parts sharing one material render with different radii; turning the toggle off on every user of a material removes the node. | MET | `test_12_stage05b::test_rounded_edges_highlight_band_shared_material_and_removal`, probe `probe_stage05b.py::check_rounded_edges`, screenshots `handback/img/STAGE-05b/rounded_edges_0mm.png` / `rounded_edges_1mm.png` (192×192). 20 mm cube 0 vs 1 mm: band around projected cube edges (4202 px) MAE 3.197/255, max 175/255, 229 px changed; outside-band MAE 0.0000; mesh counts unchanged (8 verts / 6 quads / 12 tris); Attribute(Object, `plinth_round_m`) → Factor → Bevel Radius, Bump → Bevel Normal → BSDF Normal, one node (idempotent), samples 4/8/16 for Draft/Standard/High (highest quality wins across shared users). Two cubes sharing one material: A at 1 mm changes only A's band (MAE 2.978/255) while B's band moves 0.1404; B at 4 mm changes 380 px of B's band and leaves A's band nearly untouched (B vs A change ratio 117×). Turning off every user removes both nodes and restores all original links; `PL_Type_Plastic` finish-type group covered too; Emission-only material left alone. |
| 4 | **No Python at render time:** no drivers of any kind on the rig, and render tests run with the add-on disabled give the same pixels (Stage 01c `tests/compat`, MAE ≤ 0.5%). | MET | `test_12_stage05b::test_stage05b_is_native_and_renders_the_same_in_stock_blender`: Plinth saves two 20 mm cubes sharing one material (1 mm High, 3 mm Standard), Plinth Image (Contrast 0.6 on, Saturation 0.5 on, Vibrance 0.4 on, Denoise blend 0.25 on, Bloom 1.0/0.6/0.8 on), AgX + `AgX - High Contrast` and five curve-shortcut points. Stock Blender 5.2 (no Plinth installed) opens it with `plinth_loaded: false`, `missing: {libraries: [], images: [], node_groups: []}`, `drivers: []`, identical compositor tree/links/group inputs/settings, material Attribute+Bevel chain (samples 16), object properties, curve points and look; stock-vs-Plinth render MAE 0.0000 %, p99 0.0000 %. A compositor-off copy differs from the compat render by MAE 33.85 %, proving the compat render actually ran the Plinth Image compositor group. Probe and fixture also assert `_count_drivers() == 0` across all datablocks. |
| 5 | **Old files:** a Stage 05 file opens, migrates once, and renders within MAE 0.5% of before at matching settings. | PARTIAL | Stage 05's world/lighting/migration code is unchanged and all existing Stage 05 tests still pass (`test_11_lighting::test_lighting_rig_is_native_and_renders_the_same_in_stock_blender` MAE 0.0000 % p99 0.0000 %; unit suite 155 passed incl. existing migration tests). The new `Plinth Environment` group and its versioned migration are deferred with Requirement 1, so no new Stage 05b old-file migration is exercised yet. |
| 6 | **GUI evidence:** `handback/img/STAGE-05b/` has the Environment, Image and Scene tabs with values visible, plus a 3×2 sheet: HDRI background, colour, backplate, flatten ground on, ground shadows off, rounded edges 0 vs 2 mm. | NOT MET | Deferred: this run builds the backend only (no Environment/Image/Scene panels or GUI evidence session). `handback/img/STAGE-05b/` holds the four Spike 2 screenshots and the backend rounded-edges 0 vs 1 mm renders; the tab screenshots and the 3×2 GUI sheet follow with the UI/Environment work after 05c Part A. |
| 7 | **Earlier tests still pass,** and CI is green on 3 OSes. | CI_PENDING | Local gates: `pytest tests/unit` 155 passed (with locked worker venv / OCP); headless Blender suite 55 passed, 0 failed; `make lint` (ruff, mypy, reuse lint, notices check) clean. CI run https://github.com/bryncou/plinth/actions/runs/50858056957 on commit `a15e396`: CI_RESULTS_PENDING |

**Criterion 3 re-done, 22 Dec 2026.** The 21 Dec renders above were blown out: the lights clipped the cube to pure white, so the 229 changed pixels were outline flicker, not a highlight. The probe scene is now exposed properly and asserts it (every visible face between 0.05 and 0.92 luminance, faces at least 0.05 apart). New numbers for 0 vs 1 mm: band MAE 2.224/255, max 43/255, 1276 of 4202 px changed. Both PNGs are re-rendered. The same change rounds clearcoats (Coat Normal), adds the Scene tab's Rounded edges panel, and keeps rounding when a part's finish changes in Studio. The panel has only been tested headless; it still needs a GUI screenshot (criterion 6).

**Minimum edge angle added, 22 Dec 2026** (Bryn asked for KeyShot's slider). The Bevel node has no angle setting, so the `Plinth Edge Angle` node group measures the edge with Blender's Raycast node, and a Mix node keeps the original normal at shallower edges. It is stored per part as `plinth_round_min_angle` (radians). New parts start at 30°; parts rounded before this have no value and still round every edge. The range is 0-90°. The 05b prompt's line that this is not possible in Blender is out of date.

## What I built (≤10 bullets)

- **Spike 2 result:** viewport compositor with Cycles works on GPU with `shading.use_compositor = 'CAMERA'`; the live viewport shows Stage 05 LightMix plus test Color Balance, Hue/Saturation and Glare (Bloom) nodes (live pair MAE 6.50 %, F12 pair MAE 4.23 %). Cost: 8 redraws 0.014 s off → 0.031 s on; F12 GPU 0.41 s → 0.55 s (157 → 116 samples/s), CPU unchanged at 1.10 s. Nothing broke; the F12 compositor had to be switched off explicitly for the off render because `apply_studio_preset` turns compositing on for LightMix. Choice: keep the compositor path and drive viewport preview from this result (the "Shows in renders" note is not needed on this Mac).
- **Curve shortcuts backend** (`core/image_rig.py`, `ui/image_rig.py`): Shadows, Midtones, Lights, Whites and Highlights sliders move five fixed-x points on `view_settings.curve_mapping.curves[3]` (0.1/0.3/0.5/0.75/0.9, ±0.25 amplitude, endpoints fixed), stored as the native composite curve; Reset returns the curve to linear and switches curve mapping off; operators `plinth.curve_shortcut_set` / `plinth.curve_shortcut_reset` (UNDO).
- **Response curve backend:** Linear / Low contrast / High contrast maps to `view_settings.look` where the view transform has matching looks (`AgX - Low Contrast/High Contrast` on AgX; bare `Low Contrast/High Contrast` on Standard/Khronos PBR Neutral) and to composite-curve presets otherwise (tested on ACES 1.3); operator `plinth.response_curve_set`; stored in `scene["plinth_response_curve"]`.
- **`Plinth Image` compositor group:** 45 built-in nodes / 79 links: Color Balance ASC-CDL Contrast (slope `2**contrast`, pivot 0.18), Hue/Saturation Saturation, per-pixel Vibrance approximation (weighted by 1 − current saturation), Denoise Blend (Mix with the Noisy Image pass), Glare Bloom (Type Bloom, Quality High: intensity/radius/threshold), each section with a `<section> on` group input; 14 interface inputs; chained after LightMix between `Keep alpha` and `Composite` (or a fallback `PLINTH Image` tree with Render Layers when no tree exists), idempotent, declares `view_layer.cycles.denoising_store_passes = True` and links the real Render Layers `Noisy Image` output; operators `plinth.image_set_control` / `plinth.image_reset` (UNDO).
- **Rounded edges backend** (`core/rounded_edges.py`, `ui/rounded_edges.py`): per-object `plinth_round_mm` plus metres companion `plinth_round_m`, quality and last-radius metadata; one idempotent `Plinth Rounded Edges` Bevel shader node + `Plinth Rounded Edges Radius` Attribute node (type Object) per material/BSDF: Attribute → Factor → Bevel Radius, existing bump/normal source → Bevel Normal → BSDF Normal; samples Draft 4 / Standard 8 / High 16 (highest among users of the material); removed when no user has rounding on (original links restored); works on user BSDF materials and inside `PL_Type_*` Plinth finish-type groups; mesh never touched; operators `plinth.round_set`, `plinth.round_quality`, `plinth.round_toggle` (UNDO, any selected parts).
- **Tests:** `probe_stage05b.py` + `test_12_stage05b.py` (headless Blender: 64×64 control renders, band measurement, shared-material renders, finish-group node, stock-compat round trip); `plinth_stage05b_fixture.py` / `stock_stage05b_check.py` / `stock_stage05b_nocomp.py` (compat fixture, stock snapshot, compositor-off proof); unit tests for the pure maths; no panels are registered and no drivers are added.

## Deviations from the prompt and why

- **Backend subset scope:** Spikes 1/3, Requirements 1–4, the Environment migration, GUI panels/tabs and the 3×2 sheet are deferred to after 05c Part A as agreed for this branch; no `docs/DESIGN.md` §5 change was made.
- **Rounded edges Attribute reads metres:** the Attribute node reads the per-object metres companion `plinth_round_m` (kept in sync with `plinth_round_mm = plinth_round_m × 1000`) so the Bevel Radius input receives metres directly without an extra Math node; `plinth_round_mm` remains the user-facing stored value. Stage 07's "Attribute node, type Object → Bevel → BSDF Normal" chain is otherwise unchanged.
- **Denoise blend needs Cycles denoising on:** Blender exposes the Render Layers `Noisy Image` output only when view-layer denoising is enabled. `ensure_plinth_image` declares `denoising_store_passes` and links `Noisy Image` when available; when denoising is off it links the Image output into Noisy Image so the blend is a no-op instead of breaking the tree. The compat fixture turns denoising on; `render_scene.py` later renders with denoising off and both runners stay identical.
- **Response Linear on curve-fallback view transforms:** returns `mode: "look"` with look `None` (since `None` is valid on every transform) and resets any curve preset it previously wrote to identity/off; High and Low use the curve presets on those transforms.
- **CPU compositor for Plinth Image:** `ensure_plinth_image` sets `scene.render.compositor_device = "CPU"` (same reason as the LightMix tree in `ui/lighting_builder.py`): the first CI run showed headless stock Blender on Windows crash with `EXCEPTION_ACCESS_VIOLATION` (WGL/GPU context warnings) rendering the Plinth Image group with the default GPU compositor; with the CPU device the stock render succeeds and stock-vs-Plinth stays MAE 0.0000 %. The compositor-off comparison is 33.85 % (it was 33.97 % with the GPU device on macOS).
- **Spike 2 F12 off render:** `apply_studio_preset` enables F12 compositing for LightMix, so `tools/spikes_05b.py` sets `scene.render.use_compositing = False` for the "off" F12 render; the F12 pair then isolates the test nodes (MAE 4.23 %). Render calls use `'EXEC_DEFAULT'` so the compositor runs headlessly.

## Known issues / not done

- Spikes 1 (ground shadows against opaque backgrounds) and 3 (projection dome) not run yet; deferred to after 05c Part A.
- Requirements 1–4 (Plinth Environment node group, Environment panels, background modes/backplates, ground options, occlusion/shadows controls), the versioned Environment migration in `core/migrations.py`, and all GUI panels/tabs for Environment/Image/Scene are not built in this subset.
- No GUI evidence screenshots yet (criterion 6): `handback/img/STAGE-05b/` has only the Spike 2 pair and rounded-edges 0 vs 1 mm renders.
- `Plinth Image` denoise blend cannot recover a noisy image when Cycles denoising is off (no Noisy Image pass exists); the panel should note or enable denoising alongside the blend.
- Criterion 5 is only covered indirectly by the unchanged Stage 05 tests; a dedicated old Stage 05b file migration test waits on the Environment group.

## Test output (make test, last 40 lines)

```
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
[lighting] Softbox size/aim Gizmo registered; 10 Studio keymap items (H Place Highlight, wheel EV, Ctrl+wheel size)
[lighting] place highlight: sphere rendered peak 0.23% median, coarse sphere 0.34% interpolated vs 5.17% face-normal baseline
PASSED test_11_lighting::test_lighting_probe_assets_apply_scale_ground_lightmix_tone_highlight (54.28s)
[lighting] camera backdrop: max sRGB error 0.0082
PASSED test_11_lighting::test_camera_sees_the_designed_backdrop_not_the_hdri (0.00s)
[lighting] background luminance: Dark dramatic 0.001 (< 0.10), High-key 0.952 (> 0.88), Gradient sweep 0.618 -> 0.279
PASSED test_11_lighting::test_dark_dramatic_is_dark_and_high_key_is_bright (0.00s)
[lighting] stock compat: native rig (3 area lights, 4 light groups, packed Backdrop, LightMix compositor) renders the same; MAE=0.0000% p99=0.0000%, 4 LightMix EXR passes written in stock Blender
PASSED test_11_lighting::test_lighting_rig_is_native_and_renders_the_same_in_stock_blender (4.23s)
[stage05b] STAGE05B_PROBE_OK
[stage05b] image controls: contrast std 0.1976 -> 0.3020/0.1235, saturation chroma 0.447 -> 0.795/0.062, vibrance gains 0.089 vivid vs 0.489 pale, denoise MAE 0.0168, bloom energy +0.0266
PASSED test_12_stage05b::test_image_controls_curves_response_and_plinth_image (3.80s)
[stage05b] rounded edges: 0 vs 1 mm band MAE 3.197/255 (max 175/255, 229 px), outside 0.0000/255; shared material A band 2.978 vs untouched B 0.1404; B 4 mm changes 380 px
PASSED test_12_stage05b::test_rounded_edges_highlight_band_shared_material_and_removal (0.00s)
[stage05b] stock compat: Plinth Image + curve mapping + look + rounded edges are native data; MAE=0.0000% p99=0.0000%, compositor-off diff 33.85% proves the compositor ran
PASSED test_12_stage05b::test_stage05b_is_native_and_renders_the_same_in_stock_blender (5.88s)
Blender 5.2.6 LTS (hash 7ff2de0bb2c1 built 2026-12-15 01:37:31)
[plinth-suite] 55 passed, 0 failed
[plinth-harness] OK
Blender 5.2.6 LTS (hash 7ff2de0bb2c1 built 2026-12-15 01:37:31)
```

(Unit tests earlier in the same `make test` run: `pytest tests/unit` → 155 passed in 10.09 s with the locked worker venv / OCP.)

## Screenshots (paths under handback/img/STAGE-05b/)

- `spike2_live_compositor_off.png`, `spike2_live_compositor_on.png` — live viewport (3024×1658) with the viewport compositor off/on showing LightMix + test Color Balance/Hue/Saturation/Glare Bloom nodes; pixel pair MAE 6.50 %, p99 34.12 %.
- `spike2_f12_compositor_off.png`, `spike2_f12_compositor_on.png` — F12 renders (320×240) with F12 compositing off/on; pixel pair MAE 4.23 %, p99 8.24 %.
- `rounded_edges_0mm.png`, `rounded_edges_1mm.png` — 192×192 Cycles renders of the 20 mm cube at radius 0 vs 1 mm; projected-edge band (4 px) MAE 3.197/255, max 175/255, 229 px changed, outside-band 0.0000.

## Questions for the PM

1. Confirm the deferral order: build 05c Part A (backdrop and camera) next, then return to 05b's Environment requirements, old-file migration and GUI evidence (including criteria 5–6). Should this branch be merged as the 05b backend subset or kept open until the Environment work lands?
2. Spike 2 shows the viewport compositor (`use_compositor = 'CAMERA'`, GPU) works live with LightMix + Color Balance/Hue/Saturation/Glare on this Mac. Should the Image panel enable the viewport compositor automatically when Plinth Image is used, or stay a user toggle?
3. Rounded edges Attribute node reads the metres companion `plinth_round_m` (synced from `plinth_round_mm`); is that acceptable, or do you want the Attribute node to read `plinth_round_mm` with a Math multiply by 0.001 as Stage 07 literally says?
