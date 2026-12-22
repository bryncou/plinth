<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Environment tab panels (prototype)

- **Spec:** layout spec §2.4 (Environment tab) and §5.1 (Environment tab controls);
  Stage 05b requirements 1–3.
- **Files:** `environment.py` (drop-in UI + placeholder properties), `shot.py` (GUI
  screenshot script), `screenshot.png` (example values, splash off).
- **Tab:** Properties editor, `space.context = 'WORLD'`, pinned `pin_id = scene.world`
  (the spec's `WORLD` tab). `bl_context = "world"`.
- **Screenshot:** `screenshot.png` — Properties area, 532×1267, example values set.

## What it contains

| Blender panel | Header | Contents |
|---|---|---|
| `PLINTH_PT_environments` | Environments | `PLINTH_UL_environments` `UIList` over `bpy.data.worlds` (active row = `scene.world`), header buttons New (`ADD`), Duplicate (`DUPLICATE`), Remove (`REMOVE`), and the HDRI image row with an open-file button. |
| `PLINTH_PT_environment_adjustments` | Adjustments | Brightness (EV slider), Contrast (%). |
| `PLINTH_PT_environment_transform` | Transform | Size (mm), Height (mm) — greyed unless Flatten ground — and Rotation (°). |
| `PLINTH_PT_environment_background` | Background | Mode dropdown (Lighting environment / Colour / Backplate) and the matching colour or backplate-image row. |
| `PLINTH_PT_environment_ground` | Ground | Shadows checkbox + colour swatch, Occlusion (%), Reflections (%), Flatten ground, Ground size (%). |

All controls use `layout.prop(..., slider=True)` where a slider fits,
`use_property_split` / `use_property_decorate`, native `draw_header_preset` buttons
for the list header, and Blender's built-in icons only (`ADD`, `DUPLICATE`, `REMOVE`,
`FILEBROWSER`, `WORLD`, `INFO`). No `gpu` / `blf` drawing, no colour literals used as
styling, no drivers or operators that write render data behind the scene's back.

## Properties and real Blender data targets

The prototype binds to `scene.plinth_staging_environment`
(`PLINTH_PG_staging_environment`). On drop-in, change the data path to the real
`scene.plinth.environment` (or read the world directly); the identifiers, units and
ranges are already the ones below.

| Placeholder property | UI | Units / range / soft range | Real Blender target |
|---|---|---|---|
| `plinth_active_index` | list selection | int index | mirrors `scene.world`; list over `bpy.data.worlds` |
| `plinth_brightness_ev` | Brightness | EV, 0–10, soft 0–5, default 0 | `world.node_tree.nodes['Plinth Environment'].inputs['Brightness']` (Background Strength; Stage 05 Backdrop EV slider becomes this) |
| `plinth_contrast` | Contrast | %, 0–100, soft 25–75, default 50 = neutral | `world.node_tree.nodes['Plinth Environment']` per-channel Math Power nodes: `mid·(c/mid)^k`; `mid` = HDRI mean luminance stored at load, k = `contrast / 50` |
| `plinth_size_mm` | Size (mm) | mm, 100–20000, soft 500–5000, default 2000 | projection dome mesh radius in the Studio collection (metres = mm / 1000); only active when Flatten ground is on |
| `plinth_height_mm` | Height (mm) | mm, −5000–5000, soft −1000–1000, default 0 | projection dome floor Z in the Studio collection (metres = mm / 1000) |
| `plinth_rotation_deg` | Rotation (°) | degrees, 0–360, default 0 | `world.node_tree.nodes['Plinth Environment']` Mapping node Z rotation (radians = radians(deg)) |
| `plinth_background_mode` | Background | enum: `LIGHTING`, `COLOUR`, `BACKPLATE` | `world.node_tree.nodes['Plinth Environment']` camera-ray mix (Light Path → Is Camera Ray, three choices) |
| `plinth_background_colour` | Colour | linear RGB 0–1, default 0.8 grey | Background colour node in the camera-ray branch (placeholder data default only) |
| `plinth_backplate_image` | Backplate | Image datablock | Image Texture node image in the camera-ray branch (Window coordinates) |
| `plinth_hdri_image` | HDRI | Image datablock | Environment Texture node image (packed or relative path) |
| `plinth_shadows` | Shadows | bool, default on | ground object `is_shadow_catcher` (Stage 05 ground flags) |
| `plinth_shadow_colour` | Shadows colour | linear RGB 0–1, default white = neutral | compositor multiply tint on the Shadow Catcher pass |
| `plinth_occlusion` | Occlusion | %, 0–100, default 50 | Ambient Occlusion node in the ground material (distance from product size) |
| `plinth_reflections` | Reflections | %, 0–100, default 35 | Stage 05 `GroundSpec.reflections` (0–1; % / 100), ground material |
| `plinth_flatten_ground` | Flatten ground | bool, default off | projection dome `hide_render` / `hide_viewport` in the Studio collection |
| `plinth_ground_size` | Ground size | %, 25–400, soft 50–300, default 100 | ground plane object scale relative to Stage 05's auto-scale (12× bounding box); also grows with camera distance |

Percent properties store 0–100 with `subtype="PERCENTAGE"` so Blender itself appends
`%` in the field. Millimetres are stored in mm (the properties are named `_mm`),
degrees in degrees, exposure/brightness in EV; the real wiring converts to Blender's
scene units (metres / radians) when writing the node/object values.

## Blender limits

- **No finite world and no world ground projection.** Cycles worlds are infinite, so
  Size and Height only do anything with **Flatten ground** on, which shows the
  camera-only projection dome. Size/Height are greyed out otherwise (the spec's
  `Size, Height` limit).
- **Backplate fills camera view.** In free view the backplate fills the viewport; the
  HDRI still lights the scene in every mode.
- **Ground shadows with an opaque background** need Stage 05b's spike result:
  shadow-catcher visibility and shadow tint live in the ground object and compositor.
- **Live viewport compositor** for shadow tint / occlusion depends on
  `shading.use_compositor = 'CAMERA'` on a GPU; otherwise they show in F12 renders.
- The prototype's `PLINTH_STAGING_OT_image_open` file dialog is a placeholder for the
  real `image.open` / Environment Texture image button; it loads the image into the
  placeholder group only. On drop-in wire it to the Environment Texture node (or the
  Stage 05b "open HDRI" operator).
- Cycles panels are left out of the screenshot: the staging shot uses factory EEVEE
  and unregisters `bl_ui`'s world panels to emulate Studio's whitelist.
- `bpy.data.worlds` is name-sorted, not creation-ordered, so New and Duplicate set
  `plinth_active_index` with `list(bpy.data.worlds).index(world)` rather than
  `len(bpy.data.worlds) - 1`; the list highlight always follows the active world.

## How to drop it in

1. Copy the classes from `environment.py` into the add-on's UI module (rename
   `plinth_staging.*` operators to `plinth.*` and the placeholder group to the real
   `scene.plinth` group; the panel classes already follow the `PLINTH_` conventions).
2. Replace `scene.plinth_staging_environment` reads with the Stage 05b `Plinth
   Environment` world node group / ground / dome accessors in `core/lighting.py` and
   `ui/lighting_builder.py`.
3. Keep the panels `bl_context = "world"` and the Environment tab's
   `space.context = 'WORLD'`, `space.pin_id = scene.world` from the Studio tab table
   (§2.4). The Environments list is a `UIList` over `bpy.data.worlds`; in Studio it
   sits above Blender's whitelisted `CYCLES_WORLD_PT_surface` / `...settings` panels.
4. The Stage 05b migration should keep the same identifiers so saved files keep their
   values; the placeholder defaults match the spec's units and ranges.
5. Add `screenshot.png` to the handback and re-run `shot.py` after the data path
   change to confirm the panel still draws.

