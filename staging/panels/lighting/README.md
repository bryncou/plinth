<!--
SPDX-FileCopyrightText: 2026 Plinth contributors
SPDX-License-Identifier: GPL-3.0-or-later
-->

# Lighting tab panels prototype

Drop-in native Blender panels for the Plinth additions to the Lighting tab
(Studio, Lights and LightMix). No add-on code imports this folder.

- **Spec:** layout spec §2.4 (Lighting tab: `space.context = "RENDER"`,
  unpinned; keeps `CYCLES_RENDER_PT_light_paths` and its sub-panels with
  Blender's own presets menu and `CYCLES_RENDER_PT_sampling` collapsed) and
  §5.2 (Lighting tab controls); Stage 01b-v3 Step C item 4; Stage 05's
  lighting model (presets, Softboxes, Place Highlight, LightMix).
- **Panel code:** `lighting.py` (`PLINTH_PG_staging_lightmix`,
  `PLINTH_PG_staging_light`, `PLINTH_PG_staging_lighting`,
  `PLINTH_STAGING_OT_studio_preset_apply`, `PLINTH_STAGING_OT_place_highlight`,
  `PLINTH_UL_lights`, `PLINTH_PT_studio`, `PLINTH_PT_lights`,
  `PLINTH_PT_lightmix`).
- **Shot:** `shot.py`, using the shared `../render_shot.py`.
- **Screenshot:** `screenshot.png`, 532×1267.

## What is in the prototype

`PLINTH_PT_studio` (**Studio**, `bl_context = "render"`)

- **Studio preset** dropdown — six Stage 05 presets: Clean white, Soft grey,
  Dark dramatic, Gradient sweep, High-key e-commerce, Glossy product (strip
  lights) (`plinth_studio_preset`, default `clean_white`).
- **Apply** (`CHECKMARK` icon) — `plinth_staging.studio_preset_apply`: calls
  Stage 05's `plinth.apply_studio_preset(preset_id=...)` when the add-on is
  loaded; in the standalone prototype it records the applied id in the
  placeholder and reports that the Stage 05 rig builder is not loaded.
- **Place Highlight** (`LIGHT` icon) — `plinth_staging.place_highlight`:
  calls Stage 05's `plinth.place_highlight` click-to-place modal when loaded;
  poll needs an active light. The prototype reports that the Stage 05 tool is
  not loaded instead of pretending to raycast.

`PLINTH_PT_lights` (**Lights**, `bl_context = "render"`)

- A `UIList` over `scene.objects` filtered to `LIGHT` objects:
  **one row per light: `[checkbox] name [EV slider]`** (e.g. Key 4.05, Fill
  3.55, Top 3.95). The checkbox is the light's on/off (`plinth_on`), the
  slider is its brightness in EV (`plinth_ev`).
- After the list, one expandable **`layout.panel()` per light** with the
  built-in `LIGHT_AREA` icon: **Size (mm)**, **Kelvin**, **Spread (°)** and
  **Reflections only** only (no duplicate EV field). The active light (the
  `plinth_active_light` row) starts expanded; the others start collapsed.
  The body is dimmed when the light is off.

`PLINTH_PT_lightmix` (**LightMix**, `bl_context = "render"`)

- One EV-delta slider per Stage 05 light group (e.g. Key, Fill, Top,
  Backdrop). The shot sets the light group names and an example Fill −0.30 EV
  balance; an empty collection shows "No light groups".

Blender's own `CYCLES_RENDER_PT_light_paths` (with Blender's Light Paths
presets menu) and `CYCLES_RENDER_PT_sampling` stay in the Lighting tab per
layout spec §2.4; the screenshot harness hides Blender's `bl_ui` render
panels and the Render Engine selector for the capture. **Add light** lives in
the toolbar strip (layout spec §2.2), not in the Lighting tab; Stage 05's
current code has no add-light operator, so it is not prototyped here.

## Properties and Blender data targets

Two placeholder groups are registered:

- `scene.plinth_staging_lighting` (`PLINTH_PG_staging_lighting`) for the
  Lighting tab's UI state; its `plinth_lightmix` collection holds one
  `PLINTH_PG_staging_lightmix` per Stage 05 light group.
- `object.plinth_staging_light` (`PLINTH_PG_staging_light`) on every object;
  its getters/setters proxy the real Blender light **object and light data**
  of the owning `LIGHT` object, so the rows and sub-panels work standalone and
  stay in sync with Blender's own light properties.

### Lighting tab state (`scene.plinth_staging_lighting`)

| Property | UI / unit / range / default | Real Blender data target |
|---|---|---|
| `plinth_studio_preset` | Studio preset dropdown; enum id (`clean_white`, `soft_grey`, `dark_dramatic`, `gradient_sweep`, `high_key_ecommerce`, `glossy_product`), default `clean_white` | Preset id passed to Stage 05's `plinth.apply_studio_preset(preset_id=...)` (`core.lighting.preset(preset_id)`; rig objects/collection carry `plinth_preset_id`). A drop-in can preselect the active rig's `plinth_preset_id`. |
| `plinth_applied_preset` | Hidden prototype record (String, default `""`) | Stage 05's `plinth_preset_id` on the rig collection and Softbox objects (`core.KEY_PRESET_ID`), written by `apply_studio_preset`. |
| `plinth_active_light` | Active Lights row (Int, min 0, default 0; not drawn) | Index of the active light object in `scene.objects` (the UIList's filtered active row). Stage 05's active Softbox (`builder.active_softbox(context)`) / selected light object. |
| `plinth_lightmix[i].plinth_group` | Light group name (String, default `""`) | Stage 05 light group names: `builder.light_group_names(scene)` (softbox `plinth_light_group`, or object `.lightgroup`, plus `Backdrop` when the world has `plinth_backdrop`; also `scene["plinth_lightmix_groups"]` JSON). |
| `plinth_lightmix[i].plinth_ev_delta` | Slider "<group> (EV)"; Float EV, min −6, max 6, soft −4…4, precision 2, default 0 | LightMix compositor gain in `bpy.data.node_groups["PLINTH LightMix"]`: node `Gain <group>`'s colour B socket = `2 ** ev_delta` (`core.remix_gain(ev_delta)`), via `plinth.lightmix_set_gain(group=..., ev_delta=...)` / `builder.set_lightmix_gains`. Gains are stored in tree custom property `plinth_lightmix_gains` (JSON); adjusting them re-mixes the pass EXRs without re-rendering. |

### Per-light controls (`object.plinth_staging_light`)

Units follow `docs/CONVENTIONS.md` (mm, degrees and EV in the UI; metres,
radians and Watts stored). The EV calibration is Stage 05's: energy in Watts
= `2 ** EV × 0.25 W × rig_scale²`, where `rig_scale = obj["plinth_rig_scale"]`
(default 1.0).

| Property | UI / unit / range / default | Real Blender data target |
|---|---|---|
| `plinth_on` | Row checkbox; Bool, default from `plinth_light_on` or `not hide_render` | Object custom property `plinth_light_on` (Stage 05 `core.KEY_LIGHT_ON`) plus `obj.hide_render` and `obj.hide_viewport` = not on. Matches `builder.set_softbox_control(obj, "on")`. |
| `plinth_ev` | Row EV slider; Float EV, min 0, max 10, soft 0…10, precision 2 | `light.energy` (Watts) via Stage 05 `energy_from_ev` / `ev_from_energy`: `energy = 2 ** EV × 0.25 × scale²`; derived EV is clamped to 0…10 for the UI. Matches `softbox_ev(obj)` and `set_softbox_control(obj, "ev")`. |
| `plinth_size_mm` | Sub-panel Size (mm); Float mm, min 10, max 3000, soft 50…2000, precision 0 | `light.size` (metres) = mm / 1000 (`units.mm_to_m`); for non-disk shapes `light.size_y = size × plinth_softbox_aspect` (default 1.0), preserving the softbox aspect. Matches `set_softbox_control(obj, "size")`. |
| `plinth_kelvin` | Sub-panel Kelvin; Float K, min 800, max 20000, soft 1000…12000, precision 0 | `light.use_temperature = True` and `light.temperature` (clamped); getter reads `light.temperature` when `use_temperature` is on, else Stage 05's default 6500 K. Matches `set_softbox_control(obj, "kelvin")`. |
| `plinth_spread_deg` | Sub-panel Spread (°); Float degrees, min 0, max 180, precision 0 | `light.spread` (radians) = `math.radians(degrees)`; getter converts `math.degrees(light.spread)` and clamps 0…180. Matches `set_softbox_control(obj, "spread")`. |
| `plinth_reflections_only` | Sub-panel Reflections only checkbox; Bool, default off | `obj.visible_camera = not value`; sets `visible_glossy = visible_diffuse = True` and custom property `plinth_reflections_only` (Stage 05). Matches `set_softbox_control(obj, "reflections_only")`. |

All per-light values are ordinary Blender data (no drivers, no Python at
render time): stock Blender opens the rig and renders the same image.

### Operators and UIList

| Prototype operator / class | Button / row | Real target / Stage 05 behaviour |
|---|---|---|
| `plinth_staging.studio_preset_apply` | Studio **Apply** (`CHECKMARK`) | `plinth.apply_studio_preset(preset_id=<enum id>)` → `lighting_builder.apply_studio_preset(context, preset_id)`: replaces the rig in one undo step (removes the old rig, appends the preset collection, places/scales Softboxes, Backdrop world, ground, light groups, LightMix compositor tree and tone). The prototype calls the Stage 05 operator when the add-on is loaded, otherwise records the id in `plinth_applied_preset` and reports INFO. |
| `plinth_staging.place_highlight` | Studio **Place Highlight** (`LIGHT`) | Stage 05 `plinth.place_highlight` modal: click the model to place the active Softbox so a highlight lands there (Alt+click to illuminate; drag to slide), using the Stage 05 BVH raycast and interpolated normals. Poll needs an active light; prototype fallback reports INFO when Stage 05 is not loaded. |
| `PLINTH_UL_lights` (UIList) | Lights UIList | Filters `scene.objects` to `obj.type == "LIGHT"`; `draw_item` draws the per-light proxy checkbox (`plinth_on`), object name and EV slider (`plinth_ev`). `plinth_active_light` is the object's index in `scene.objects`; the active light's `layout.panel()` starts expanded. |

## Blender limits and flags

- **Lights list scope:** the prototype lists every `LIGHT` object in
  `scene.objects` (filtered from non-lights), not only Stage 05 Softboxes.
  Plain Blender lights work with the same fields; Stage 05's
  `builder.softbox_objects(scene)` filters by the `plinth_softbox` custom
  property and can be used by the drop-in if the list should show only rig
  lights. `plinth_active_light` is the index in `scene.objects`, not in the
  filtered display list.
- **Preset Apply is Stage 05's builder:** applying a preset replaces the rig,
  collection, Backdrop world, ground, light groups and LightMix tree
  (`apply_studio_preset`). The standalone prototype cannot import the add-on,
  so its fallback only records `plinth_applied_preset`; the drop-in calls
  `plinth.apply_studio_preset` directly. Preset thumbnails, the asset library
  and the `lighting.blend` collection assets are Stage 05's, not rebuilt here.
- **Place Highlight is a modal tool:** it needs the 3D Viewport, a model and
  the Stage 05 raycast (`place_highlight_ray` / `place_highlight_at`); the
  prototype button wires to it when loaded and otherwise reports INFO.
- **EV is derived:** the stored value is ordinary light power
  (`light.energy`, Watts). The UI shows EV using Stage 05's calibration
  (`2 ** EV × 0.25 W × rig_scale²`) and derives `plinth_rig_scale` from the
  object custom property. Stock Blender renders from Watts; there are no
  drivers.
- **Size and aspect:** Size (mm) writes `light.size` in metres; for rectangles
  and strips it also writes `light.size_y = size × plinth_softbox_aspect` so
  the preset's aspect survives. Disk lights ignore `size_y` (Blender's disk
  area light has a single size).
- **Kelvin:** the UI always shows Kelvin; unlike Blender's own light
  Temperature checkbox there is no separate enable toggle in this panel —
  editing Kelvin turns `use_temperature` on, and when it is off the panel
  shows Stage 05's 6500 K default. Spread is stored in radians and shown in
  degrees (0…180).
- **Reflections only:** writes `visible_camera = not value` and keeps
  `visible_glossy` / `visible_diffuse` on, plus the
  `plinth_reflections_only` custom property, matching Stage 05's preset
  Softboxes.
- **LightMix gains are placeholder sliders in the prototype:** Stage 05
  stores the groups in `scene["plinth_lightmix_groups"]` / the
  `PLINTH LightMix` tree and the gains in the tree's `plinth_lightmix_gains`
  JSON, with nodes `Gain <group>`; `plinth.lightmix_set_gain(group, ev_delta)`
  updates them without re-rendering. The drop-in fills `plinth_lightmix` from
  `builder.light_group_names(scene)` and writes each slider through
  `plinth.lightmix_set_gain` (or `set_lightmix_gains`). The compositor tree
  re-mixes the pass EXRs and runs in stock Blender.
- **Quality presets:** Blender's own Light Paths panel and its presets menu
  (`CYCLES_PT_integrator_presets`) plus `CYCLES_RENDER_PT_sampling` stay in
  the Lighting tab per layout spec §2.4; they are not re-implemented here.
  The screenshot harness unhooks `bl_ui` render panels and hides
  `RENDER_PT_context` (Render Engine) with a poll override while leaving the
  Cycles `draw_device` hook attached; Cycles panels are not drawn under the
  factory EEVEE engine.
- **Add light** is in the toolbar strip (layout spec §2.2), not this tab, and
  Stage 05 has no add-light operator in the current code; it is not
  prototyped.
- **Screenshot example:** the Clean white preset's Key/Fill/Top Softboxes
  (Key 4.05 EV, 760 mm, 5700 K, 140°, reflections only; Fill 3.55 EV;
  Top 3.95 EV), a `Body` mesh to exercise the UIList's light filter, and
  LightMix groups Key 0.00, Fill −0.30, Top 0.00, Backdrop 0.00. No drivers,
  no colour literals, built-in icons only.

## How to drop it in

1. Replace `PLINTH_PG_staging_lighting` / `scene.plinth_staging_lighting`
   with Stage 05's data: read the active preset id from the rig's
   `plinth_preset_id` for the dropdown, use `builder.active_softbox(context)`
   (or the selected light object) for the active row, and fill the LightMix
   rows from `builder.light_group_names(scene)` with gains read from the
   `PLINTH LightMix` tree's `plinth_lightmix_gains` JSON.
2. Replace `PLINTH_PG_staging_light` / `object.plinth_staging_light` with
   Stage 05 helpers or keep the same proxy getters/setters: they already
   read/write `plinth_light_on` + `hide_render`/`hide_viewport`,
   `light.energy` (EV), `light.size`/`size_y`, `light.use_temperature` +
   `temperature`, `light.spread`, and `visible_camera`; the matching helpers
   are `softbox_ev`, `set_softbox_control`, `energy_from_ev`,
   `ev_from_energy`, `units.mm_to_m` / `m_to_mm`.
3. Wire the buttons to Stage 05's operators: Apply →
   `plinth.apply_studio_preset(preset_id=...)`; Place Highlight →
   `plinth.place_highlight`; LightMix sliders → `plinth.lightmix_set_gain`
   with `group=item.plinth_group` and `ev_delta=item.plinth_ev_delta`.
4. Register the three panels with `bl_space_type = "PROPERTIES"`,
   `bl_region_type = "WINDOW"`, `bl_context = "render"`; keep the Lighting
   tab unpinned (`space.use_pin_id = False`). The Studio whitelist keeps
   `CYCLES_RENDER_PT_light_paths` (and sub-panels, with Blender's presets
   menu) and `CYCLES_RENDER_PT_sampling` collapsed, hides the Render Engine
   panel and every other render panel; the screenshot harness is the
   stand-in for the capture.
5. Keep the Lights row `[checkbox] name [EV slider]`, the expandable
   `layout.panel()` per light with only Size (mm), Kelvin, Spread (°) and
   Reflections only, and the LightMix sliders; do not add an EV field to the
   sub-panel or an Add light button to the panel.

## Run the screenshot

```sh
/Applications/Blender.app/Contents/MacOS/Blender --factory-startup \
  --python staging/panels/lighting/shot.py
```

`shot.py` registers `lighting.py`, removes the factory objects, creates a
`Body` cube and the Clean white rig's `Key`, `Fill` and `Top` area lights with
their real Blender light data and Stage 05 custom properties, sets the
Lighting tab to `clean_white` with `Key` active (index in `scene.objects`),
fills the LightMix rows (Key 0.00, Fill −0.30, Top 0.00, Backdrop 0.00), and
saves `screenshot.png` of the Lighting tab (`space.context = "RENDER"`). The
shared harness hides Blender's `bl_ui` render panels and the Render Engine
selector for the capture, and turns off hover tooltips.
