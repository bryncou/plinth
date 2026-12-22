<!--
SPDX-FileCopyrightText: 2026 Plinth contributors
SPDX-License-Identifier: GPL-3.0-or-later
-->

# Image tab panel prototype

Drop-in native Blender panels for the Plinth additions to the Image tab
(Output context). No add-on code imports this folder.

- **Spec:** layout spec §2.4 (Image tab: `space.context = "OUTPUT"`, unpinned,
  keeps `RENDER_PT_format` and `RENDER_PT_output`) and §5.4 (Image tab
  controls); Stage 05b requirement 5 (Image tab).
- **Panel code:** `image.py` (`PLINTH_PG_staging_image`,
  `PLINTH_OT_staging_curve_reset`, `PLINTH_PT_image_curve`, `PLINTH_PT_image`,
  and the `PLINTH_PT_image_*` section panels).
- **Shot:** `shot.py`, using the shared `../render_shot.py`.
- **Screenshot:** `screenshot.png`, 532×1558 (the shot joins the Outliner into
  the Properties editor so the whole tab fits in one capture; the real Studio
  column scrolls).

## What is in the prototype

`PLINTH_PT_image_curve` (**Curve**, Output tab)

- Header checkbox: Blender's own `view_settings.use_curve_mapping` (same as
  Blender's Color Management → Curves panel).
- Header button **Reset** (`plinth_staging.curve_reset`, `LOOP_BACK` icon).
- Five curve shortcut sliders: Shadows, Midtones, Lights, Whites, Highlights.
- Response: Linear / Low contrast / High contrast.
- Blender's own curve widget: `template_curve_mapping(view_settings,
  "curve_mapping", type="COLOR", levels=True)`.

`PLINTH_PT_image` (**Plinth Image**) carries the **"Shows in renders"** note,
then one panel per KeyShot-style section, each with an on/off checkbox in its
panel header (`draw_header`):

- **Contrast** — slider `plinth_contrast`.
- **Saturation** — slider `plinth_saturation`.
- **Vibrance** — slider `plinth_vibrance`.
- **Denoise blend** — slider `plinth_denoise_blend` (label "Blend").
- **Bloom** — sliders Intensity, Radius, Threshold.

Blender's own `RENDER_PT_format` (resolution, aspect, format presets),
`RENDER_PT_output` and the colour-management widget
(`template_colormanaged_view_settings`) are not re-implemented here; the
Studio keeps Blender's panels for those and only adds the Plinth panels above.
Image styles (Stage 10) and the histogram (Blender limit, not planned) are out
of scope.

## Properties and Blender data targets

The placeholder group is `scene.plinth_staging_image`
(`PLINTH_PG_staging_image`), registered on `bpy.types.Scene`. Property names
are prefixed `plinth_` to match the other staging panels; the drop-in renames
them to Plinth's real image settings / compositor group inputs.

### Curve shortcuts

Five fixed points on the **combined** curve `view_settings.curve_mapping.curves[3]`
(Blender's `CurveMapping.curves` order is 0=R, 1=G, 2=B, 3=Combined). The
placeholder curve is the real `scene.view_settings.curve_mapping`, because a
`bpy.types.CurveMapping` cannot be a `PointerProperty` on a `PropertyGroup`.

| Property | Label | Unit / range / default | Point x | Data target and mapping |
|---|---|---|---|---|
| `plinth_curve_shadows` | Shadows | % −100…100, default 0 | 0.10 | `view_settings.curve_mapping.curves[3]` point at x=0.10; `y = clamp(x + value/100 × 0.5, 0, 1)` |
| `plinth_curve_midtones` | Midtones | % −100…100, default 0 | 0.30 | same curve, point at x=0.30 |
| `plinth_curve_lights` | Lights | % −100…100, default 0 | 0.50 | same curve, point at x=0.50 |
| `plinth_curve_whites` | Whites | % −100…100, default 0 | 0.70 | same curve, point at x=0.70 |
| `plinth_curve_highlights` | Highlights | % −100…100, default 0 | 0.90 | same curve, point at x=0.90 |

- The update callback `_rebuild_curve_shortcuts()` removes the interior points
  and re-adds the five fixed points, keeps the two endpoints, calls
  `curve_mapping.update()`, and turns `view_settings.use_curve_mapping` on when
  a shortcut becomes non-zero. **No drivers:** the curve is ordinary scene data
  and renders the same in stock Blender (layout spec §0 rule 5).
- `PLINTH_OT_staging_curve_reset` (`plinth_staging.curve_reset`, label
  **Reset**, header button) sets all five shortcut properties to 0% and
  rebuilds the five points at their identity coordinates (x, x). The two
  endpoints and the rest of the colour management settings are untouched.
- The widget's Black Level / White Level fields are Blender's own
  `curve_mapping.black_level` / `white_level`; the widget's own small Reset
  button is Blender's native curve reset.
- **Prototype-only UI:** the curve widget is drawn with `column.scale_y = 0.5`
  and the note is in the Plinth Image header so all labels fit one screenshot
  without scrolling. In the real column the widget uses its default height
  and the tab scrolls normally.

### Response curve

| Property | Values | Data target |
|---|---|---|
| `plinth_response_curve` | `LINEAR` Linear, `LOW_CONTRAST` Low contrast, `HIGH_CONTRAST` High contrast; default Linear | `view_settings.look` when the view transform has contrast looks (AgX: Linear → `None`, Low contrast → `AgX - Low Contrast`, High contrast → `AgX - High Contrast`). With Khronos PBR Neutral / Filmic / Standard (only `None`), write the Low/High contrast points into `view_settings.curve_mapping` and enable `use_curve_mapping`. Stored in the scene; renders identically in stock Blender. |

### Plinth Image compositor sections

Stage 05b's **Plinth Image** compositor group is chained after Stage 05's
LightMix tree. Blender 5.2 stores the scene compositor tree on
`scene.compositing_node_group` (a `CompositorNodeTree`; the old
`scene.node_tree` is gone). Each section's header checkbox enables/disables its
node or group input; the amount drives the matching Plinth Image group input
(or the node inside the group when no input is exposed). Exact node names and
the contrast maths belong to Stage 05b; the paths below are the targets the
drop-in wires to.

| Property | UI | Unit / range / default | Blender data target |
|---|---|---|---|
| `plinth_use_contrast` | Contrast header checkbox | bool, default on | Plinth Image group / its Color Balance node: mute or enable (bypass when off) |
| `plinth_contrast` | Contrast slider | % −100…100, default 0 (neutral) | `scene.compositing_node_group.nodes["Plinth Image"].inputs["Contrast"]` (Color Balance, 0% neutral) |
| `plinth_use_saturation` | Saturation header checkbox | bool, default on | Plinth Image Hue/Saturation node: enable / mute |
| `plinth_saturation` | Saturation slider | % 0…200, default 100 (unchanged) | `…nodes["Plinth Image"].inputs["Saturation"]`; Hue/Saturation Value = amount / 100 (100% = 1.0) |
| `plinth_use_vibrance` | Vibrance header checkbox | bool, default on | Plinth Image vibrance branch: enable / mute |
| `plinth_vibrance` | Vibrance slider | % 0…100, default 0 | `…nodes["Plinth Image"].inputs["Vibrance"]`; **approximation** — saturation weighted by (1 − current saturation); Blender has no Vibrance node |
| `plinth_use_denoise_blend` | Denoise blend header checkbox | bool, default on | Cycles denoise: `scene.cycles.use_denoising` plus `scene.cycles.denoising_store_passes = True` for the Noisy Image pass; off bypasses the mix |
| `plinth_denoise_blend` | Blend slider | % 0…100, default 50 | Mix factor between the denoised image and the Noisy Image pass in the Plinth Image tree (100% = fully denoised) |
| `plinth_use_bloom` | Bloom header checkbox | bool, default off | Glare node in the Plinth Image tree: enable / mute; `inputs["Type"].default_value = "Bloom"` |
| `plinth_bloom_intensity` | Intensity slider | % 0…100, default 50 | Glare `inputs["Strength"].default_value = amount / 100` (100% = 1.0, Blender's default) |
| `plinth_bloom_radius` | Radius slider | % 0…100, default 50 | Glare `inputs["Size"].default_value = amount / 100` (50% = 0.5, Blender's default) |
| `plinth_bloom_threshold` | Threshold slider | % 0…200, default 100 | Glare `inputs["Threshold"].default_value = amount / 100` (100% = 1.0, scene-linear, Blender's default) |

In Blender 5.2 the Glare node's Type is a menu input socket
(`node.inputs["Type"].default_value = "Bloom"`; `"Fog Glow"` and `"Streaks"`
are the other values), and Bloom uses `Strength`, `Size` and `Threshold`.

**"Shows in renders":** the prototype draws this note in the `PLINTH_PT_image`
panel header (`draw_header_preset`) because the viewport-compositor preview is
Stage 05b spike 2 and is not decided yet. In the drop-in, keep the note under
the `Plinth Image` header if the spike shows the live view cannot preview these
compositor effects; remove it if it can.

## Blender limits and flags

- **No live histogram behind the curve:** Blender has no histogram of the live
  viewport; a histogram of the last F12 render is possible (Image Editor
  scopes) but is not planned for the prototype (spec §5.4; ask Bryn if it
  matters).
- **Vibrance** is an approximation in the compositor; there is no Vibrance
  node.
- **Live viewport preview:** Contrast, Saturation, Vibrance, Denoise blend and
  Bloom live in the compositor; whether they show in the live viewport depends
  on `shading.use_compositor = 'CAMERA'` working with Cycles and LightMix in
  5.2 (Stage 05b spike 2). Hence "Shows in renders".
- **Curve shortcuts replace hand-added interior points** on the combined
  curve when a slider is moved; the endpoints are never moved. The shortcut
  range is −100…100% where ±100% moves a point ±0.5 in curve height.
- **CurveMapping can't be a PropertyGroup pointer**, so the placeholder curve
  is the real `view_settings.curve_mapping` (the final target too).
- **Screenshot-only layout:** `join_outliner=True`, `column.scale_y = 0.5` on
  the curve widget, and the note in the header are for the captured area; the
  real Studio column scrolls. The real drop-in uses the default curve height
  and the note under the header.

## How to drop it in

1. Replace `PLINTH_PG_staging_image` / `scene.plinth_staging_image` with
   Plinth's real image settings group (or bind the properties directly to the
   Plinth Image compositor group inputs); drop the `plinth_staging_` prefixes
   and keep the units/ranges above.
2. Point `_rebuild_curve_shortcuts()` and the Reset operator at Stage 05b's
   curve manager; keep the update callbacks (no drivers). Rename
   `plinth_staging.curve_reset` to Plinth's operator id.
3. Wire `plinth_response_curve` to `view_settings.look` for AgX and to the
   curve presets for view transforms without looks.
4. Wire the five section checkboxes and amounts to the Plinth Image compositor
   group (`scene.compositing_node_group`), the Cycles denoiser and the Glare
   node; decide the "Shows in renders" note from Stage 05b spike 2.
5. Register the panels in the add-on's UI module, keep
   `bl_space_type = "PROPERTIES"`, `bl_region_type = "WINDOW"`,
   `bl_context = "output"`, and make sure the Studio whitelist keeps
   `RENDER_PT_format` and `RENDER_PT_output` above the Plinth panels. Restore
   the default curve widget height and move the note under the `Plinth Image`
   header if desired.
6. Keep the panel order: `PLINTH_PT_image_curve` (Curve), then
   `PLINTH_PT_image` (Plinth Image header/note), then `PLINTH_PT_image_contrast`,
   `_saturation`, `_vibrance`, `_denoise_blend`, `_bloom`.

## Run the screenshot

```sh
/Applications/Blender.app/Contents/MacOS/Blender --factory-startup \
  --python staging/panels/image/shot.py
```

`shot.py` registers `image.py`, sets AgX, enables the curve mapping, sets the
example values (Shadows 15%, Midtones 8%, Lights −5%, Whites −12%, Highlights
−20%, Response Low contrast, Contrast 25%, Saturation 120%, Vibrance 30%,
Denoise blend 50%, Bloom 60% / 40% / 85%) and saves `screenshot.png` of the
Output tab. The shared harness unregisters Blender's own `bl_ui` panels for
the tab (the Studio whitelist stand-in) and joins the Outliner into the
Properties editor for a tall capture.
