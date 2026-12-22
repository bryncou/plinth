<!--
SPDX-FileCopyrightText: 2026 Plinth contributors
SPDX-License-Identifier: GPL-3.0-or-later
-->

# Region render panel prototype (Image tab + toolbar / top-bar draw hooks)

Drop-in native Blender panel and header/menu draw functions for the Region
render controls. No add-on code imports this folder.

- **Spec:** layout spec §2.4 (Image tab: `space.context = "OUTPUT"`,
  unpinned), §5.4 (Region render row: `view3d.render_border`,
  `render.use_border`, `border_*`, `use_crop_to_border`, pixel readout),
  §2.2 (toolbar strip **Region** toggle), §2.0 (top bar Render dropdown
  "Render region only"), Stage 01b-v3 Step C item 4 ("Region render panel
  (toggle, crop, and left/top/width/height in pixels)") and Stage 06 §5
  (Render region test render; region is a per-Shot setting, ignored by queue
  jobs unless ticked).
- **Panel / draw code:** `region_render.py` (`PLINTH_PG_staging_region_render`,
  `PLINTH_STAGING_OT_region_render`, `draw_toolbar_region`,
  `draw_topbar_render_menu`, `PLINTH_PT_region_render`).
- **Shot:** `shot.py`, using the shared `../render_shot.py`.
- **Screenshot:** `screenshot.png`, 532×1267.

## What is in the prototype

`PLINTH_PT_region_render` (**Region render**, `bl_context = "output"`)

- **Header toggle** — `draw_header` checkbox bound to `plinth_use_region_render`
  (KeyShot-style on/off header checkbox); the panel title is "Region render".
- **Crop to region** checkbox — `plinth_crop_to_region`.
- **Pixel readout** — read-only rows **Left**, **Top**, **Width**, **Height**
  in pixels, in Blender's property-split columns. The body is dimmed while
  the region toggle is off.

Header / menu draw functions (not Panels, because the spec puts the toggle in
the toolbar strip and the Render dropdown in the top bar):

- `draw_toolbar_region(layout, context)` — call from the Studio's
  `VIEW3D_HT_header.draw` replacement where layout spec §2.2 puts **Region**
  (after the Camera selector, before Place highlight). Draws a **Region**
  button with the built-in `BORDERMOVE` icon that runs Blender's own
  `view3d.render_border` modal (drag the box in camera view); the button is
  depressed while `render.use_border` is on.
- `draw_topbar_render_menu(layout, context)` — call from the top-bar Render
  dropdown's draw to add the **Render region only** item (`RENDER_STILL`
  icon). It invokes `plinth_staging.region_render`, which is disabled (poll
  False) while the region is off.

`PLINTH_STAGING_OT_region_render` (**Render region only**) sets
`render.use_crop_to_border = True` and invokes Blender's `render.render`
(`INVOKE_DEFAULT`) with the current Output preset; it is the Stage 06
test-render flow using Blender's own camera border, never a custom renderer.

The Image tab screenshot shows the region panel only; the toolbar strip and
top-bar functions are hooks for the Studio's existing header/menu draws and
do not add areas or overlays of their own.

## Properties and Blender data targets

The placeholder group is `scene.plinth_staging_region_render`
(`PLINTH_PG_staging_region_render`), registered on `bpy.types.Scene`. Its
properties are getters/setters that proxy the real `scene.render` border
settings, so the panel works standalone and stays in sync when the user draws
or resets a region with `view3d.render_border` or Blender's own tools.

| Property | UI / unit / default | Real Blender data target |
|---|---|---|
| `plinth_use_region_render` | Header toggle "Region render"; Bool, default False (`render.use_border` default) | `scene.render.use_border` (get/set). Turning it off clears `render.use_border`, which restores the full frame (Stage 06 acceptance 8). |
| `plinth_crop_to_region` | Crop to region checkbox; Bool, default False (`render.use_crop_to_border` default) | `scene.render.use_crop_to_border` (get/set). Cropping only takes effect while `render.use_border` is on. Kept when the region toggle is turned off so the user's choice returns next time. |
| `plinth_region_left` | Left readout, pixels (Int, read-only) | Computed from `render.border_min_x` / `border_max_x` × effective width (`render.resolution_x × resolution_percentage / 100`), rounded; top-left origin. |
| `plinth_region_top` | Top readout, pixels (Int, read-only) | Computed from `render.border_max_y` and the effective height: `res_y − round(max_y × res_y)`; Blender's border `min/max_y` are 0..1 with a bottom-left origin, the readout is top-left. |
| `plinth_region_width` | Width readout, pixels (Int, read-only) | `round(max_x × res_x) − round(min_x × res_x)`. |
| `plinth_region_height` | Height readout, pixels (Int, read-only) | `round(max_y × res_y) − round(min_y × res_y)`. |

Readout maths (`_region_pixels`): corners are normalised (`min_x = min(border_min_x, border_max_x)`,
`max_x = max(...)`, same for Y), clamped to 0..1, multiplied by the effective
resolution (including `resolution_percentage`), and rounded to whole pixels
so reversed corners and 50% resolution still read correctly. No readout value
is stored; they follow Blender's own border.

### Operators and draw hooks

| Prototype operator / function | UI | Real target / Stage 06 behaviour |
|---|---|---|
| `plinth_staging.region_render` (`PLINTH_STAGING_OT_region_render`) | "Render region only" (top bar Render dropdown via `draw_topbar_render_menu`, `RENDER_STILL` icon) | Poll: `scene.render.use_border`. Execute: sets `render.use_crop_to_border = True` for the test image and calls `bpy.ops.render.render("INVOKE_DEFAULT")` with the current Output preset (Stage 06 §5 "Render region" test render). The real drop-in routes this through the Output preset / queue settings; queue jobs ignore the region unless the user ticks it. |
| `draw_toolbar_region(layout, context)` | **Region** button in the toolbar strip (`BORDERMOVE` icon, depressed while `render.use_border`) | Runs Blender's own `view3d.render_border` modal, which draws the border box in camera view and sets `render.use_border` + `border_min/max_*`. Hook into the Studio's `VIEW3D_HT_header.draw` replacement at layout spec §2.2's position (after Camera, before Place highlight). |
| `draw_topbar_render_menu(layout, context)` | **Render region only** item in the Render dropdown | Hook into the top-bar Render dropdown draw (spec §2.0); the operator poll disables the item while the region is off. |

## Blender limits and flags

- **Native border only:** the prototype uses `render.use_border`,
  `border_min_x/y`, `border_max_x/y` and `use_crop_to_border`; no custom
  renderer and no `gpu`/`blf` overlay.
- **Per-Shot storage is Stage 06 metadata:** the prototype reads/writes the
  live `scene.render` border (what Blender renders). Stage 06 stores the
  region per Shot; on Shot switch the real drop-in writes the Shot's border
  values into `scene.render` (or keeps the active Shot synced) so stock
  Blender opens the active Shot state. Turning the region off restores the
  full frame.
- **Queue jobs:** Stage 06 §5 says queue jobs ignore the region unless the
  user ticks it. That option belongs to the queue / Shot metadata and is not
  in this panel prototype; the "Render region only" operator is the
  in-process test render.
- **Toolbar icon:** Blender has no dedicated render-region icon in the icon
  set; the prototype uses the built-in `BORDERMOVE` icon for the strip button
  and `RENDER_STILL` for the Render dropdown item.
- **Top bar and toolbar strip are existing Studio draws:** the screenshot
  captures the Image tab panel (the shared harness screenshots the Properties
  area). The two draw functions are meant to be called from the Studio's
  existing header/menu draws; they add one button/item each and never wrap the
  strip.
- **Pixel readout origin:** Blender's border is 0..1 bottom-left; the panel
  shows left/top/width/height from the top-left in effective pixels
  (`resolution × resolution_percentage`). With a half-width × half-height
  region (a quarter of the frame area), the readout is half the frame width
  and half the height; with 50% resolution it halves again.
- **No drivers, no colour literals:** the panel is plain Blender render
  properties; everything renders the same in stock Blender without Python.

## How to drop it in

1. Keep `PLINTH_PT_region_render` with `bl_space_type = "PROPERTIES"`,
   `bl_region_type = "WINDOW"`, `bl_context = "output"` in the Image tab
   (Output context, unpinned). The Studio's `bl_app_override` whitelist keeps
   Blender's `RENDER_PT_format` / `RENDER_PT_output`; the screenshot harness
   unregisters the `bl_ui` output panels as the stand-in.
2. Replace the proxy getters/setters in `PLINTH_PG_staging_region_render`
   with the Stage 06 per-Shot storage: the Shot holds the region toggle, crop
   flag and `border_min/max_x/y`; switching Shot writes them into
   `scene.render.use_border`, `border_*` and `use_crop_to_border` (native
   Blender state, so stock Blender opens the active Shot). The readout maths
   stays the same and reads the effective resolution.
3. Hook `draw_toolbar_region(layout, context)` into the Studio's
   `VIEW3D_HT_header.draw` replacement (layout spec §2.2) right after the
   Camera selector: it draws Blender's own `view3d.render_border` button, so
   dragging the box in camera view updates the real border; the button is
   depressed while `render.use_border` is on.
4. Hook `draw_topbar_render_menu(layout, context)` into the top-bar Render
   dropdown (spec §2.0) after Render. Keep the operator's poll on
   `render.use_border`; Stage 06 routes "Render region only" through the
   current Output preset and adds the queue tick that lets queue jobs honour
   the region.
5. Keep the readout labels (`Left`, `Top`, `Width`, `Height`, `px`) and the
   header toggle + Crop to region checkbox; do not add a second toolbar row
   (layout spec §2.2: one row only).

## Run the screenshot

```sh
/Applications/Blender.app/Contents/MacOS/Blender --factory-startup \
  --python staging/panels/region_render/shot.py
```

`shot.py` registers `region_render.py`, sets a 1920×1080 frame at 100%
resolution, sets the Blender render border to `border_min_x = 0.25`,
`border_max_x = 0.75`, `border_min_y = 0.25`, `border_max_y = 0.75` (a centred
half-width × half-height region, a quarter of the frame area), turns
`render.use_border` and `render.use_crop_to_border` on, and saves
`screenshot.png` of the Image tab (`space.context = "OUTPUT"`). The readout
shows Left 480 px, Top 270 px, Width 960 px, Height 540 px. The shared harness
hides Blender's own `bl_ui` Output panels for the capture and turns off hover
tooltips.
