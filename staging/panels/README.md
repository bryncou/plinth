<!--
SPDX-FileCopyrightText: 2026 Plinth contributors
SPDX-License-Identifier: GPL-3.0-or-later
-->

# Staging panel prototypes

Drop-in native Blender panel prototypes for upcoming Plinth Studio tabs. They
live under `staging/panels/` on branch `panels-staging`; no add-on code imports
this folder, and nothing under `addon/`, `tests/`, `tools/` or `main` is
changed by the prototypes. Each folder is self-contained and binds to
placeholder property groups so a later stage only has to change the data path
to the real Plinth data.

## Index

| Panel | Spec | Screenshot | Status |
|---|---|---|---|
| [environment](environment/) | layout spec §2.4 (Environment tab, `space.context = "WORLD"`, pinned to `scene.world`), §5.1; Stage 05b requirements 1–3 | [screenshot.png](environment/screenshot.png) — 532×1267 | **Done** — Environments `UIList` (New / Duplicate / Remove, HDRI row), Adjustments (Brightness, Contrast), Transform (Size, Height, Rotation; Size/Height greyed unless Flatten ground), Background (mode, colour, backplate), Ground (Shadows + colour, Occlusion, Reflections, Flatten ground, Ground size). New/Duplicate list index follows the name-sorted `bpy.data.worlds`. |
| [image](image/) | layout spec §2.4 (Image tab, `space.context = "OUTPUT"`, unpinned), §5.4; Stage 05b requirement 5 | [screenshot.png](image/screenshot.png) — 532×1558 (Outliner joined for the tall tab) | **Done** — Curve shortcuts (Shadows, Midtones, Lights, Whites, Highlights + Reset) over Blender's real `template_curve_mapping`, Response curve, and Plinth Image sections each with header checkbox: Contrast, Saturation, Vibrance, Denoise blend, Bloom (Intensity, Radius, Threshold), with the "Shows in renders" note. |
| [camera](camera/) | layout spec §2.4 (Camera tab, `space.context = "DATA"`, pinned to `scene.camera.data`), §5.3; Stage 05c camera model (target derived from `plinth_target_distance`, Free Camera as a real camera object); Stage 06 layout note | [screenshot.png](camera/screenshot.png) — 532×1267 | **Done** — Cameras `UIList` (Free camera first, lock icon), Add Camera, From View, Lock camera, Position and orientation (Distance mm, Azimuth, Inclination, Twist, Stay above ground). |
| [rounded_edges](rounded_edges/) | layout spec §2.4 (Scene tab, `space.context = "OBJECT"`, unpinned to the active part), §5.5; Stage 05b requirement 6; Stage 07 §3 | [screenshot.png](rounded_edges/screenshot.png) — 532×1267 | **Done** — Header toggle, Radius (mm) slider, Quality (Draft / Standard / High), "Minimum edge angle: not available" disabled row, and the selected-part count row; acts on every selected mesh part. |
| [part](part/) | layout spec §2.4 (Material tab, `space.context = "MATERIAL"`, unpinned), Stage 06 §4 (Link / Unlink, "Shared by N parts"), Stage 01b-v3 Step C item 4 | [screenshot.png](part/screenshot.png) — 532×1267 | **Done** — Material tab **Part** panel: Finish name, shared/unique state (`Shared by N parts` / `Unique finish` / `No finish on this part`), and **Link** / **Unlink** on the real material slots of selected mesh parts (Stage 06 naming and slot-by-slot behaviour; unit-tested acceptance 9 flow, multi-slot, unique and empty cases). |
| [region_render](region_render/) | layout spec §2.4 (Image tab, `space.context = "OUTPUT"`), §5.4, §2.2 (toolbar strip **Region** toggle), §2.0 (top-bar Render dropdown); Stage 01b-v3 Step C item 4; Stage 06 §5 | [screenshot.png](region_render/screenshot.png) — 532×1267 | **Done** — Image tab **Region render** panel (header toggle, Crop to region, Left / Top / Width / Height pixel readout), plus `draw_toolbar_region` (3D View header hook running `view3d.render_border`) and `draw_topbar_render_menu` ("Render region only" item with the test-render operator); native `render.use_border` / `border_*` / `use_crop_to_border` proxy and readout maths unit-tested. |
| [lighting](lighting/) | layout spec §2.4 (Lighting tab, `space.context = "RENDER"`, unpinned), §5.2; Stage 01b-v3 Step C item 4; Stage 05 lighting model | [screenshot.png](lighting/screenshot.png) — 532×1267 | **Done** — **Studio** (six preset dropdown, Apply, Place Highlight), **Lights** (`UIList` rows `[checkbox] name [EV slider]`, expandable `layout.panel()` per light for Size mm / Kelvin / Spread° / Reflections only), **LightMix** (one EV-delta slider per Stage 05 light group); per-light controls proxy real Blender light data and are unit-tested. |

## Files in each folder

| File | Purpose |
|---|---|
| `<name>.py` | Native `bpy.types.Panel` (and `UIList` / operator / draw-function) classes in Blender's own style, with `register()` / `unregister()`, bound to `scene.plinth_staging_<name>` (plus `object.plinth_staging_light` for the per-light proxy in `lighting`). |
| `shot.py` | GUI Blender screenshot script; registers the panel, sets example values, opens the right Properties tab, saves `screenshot.png`, quits. Uses the shared `../render_shot.py`. |
| `README.md` | Which spec section it implements, every placeholder property with its real Blender data target, Blender limits/flags, drop-in steps, and how to run the shot. |
| `screenshot.png` | Verified GUI screenshot of the Properties area (532×1267; the image tab joins the Outliner into Properties for 532×1558). |
| `screenshot.png.license` | SPDX copyright and license lines for the binary screenshot (REUSE). |

## Shared screenshot harness

`render_shot.py` runs inside the Blender GUI (`--factory-startup --python
staging/panels/<name>/shot.py`):

- `configure()` turns off the splash screen and hover tooltips;
- `hide_blender_panels(context)` unregisters `bl_ui` Properties panels for the
  tab being shown as the Studio whitelist stand-in (Cycles panels poll False
  under the factory EEVEE engine); `RENDER_PT_context` (the Render Engine
  selector) is hidden with a poll override rather than unregistered so the
  Cycles `draw_device` hook stays attached;
- `join_outliner=True` joins the Outliner into Properties for tall tabs (the
  Image tab; the real Studio column scrolls);
- `_apply_pin` pins to a world (`environment`) or camera data (`camera`) where
  the spec requires it; the other tabs are unpinned;
- a timer sequence sets values, redraws the window three times with
  `temp_override(window=win)`, captures the Properties area with
  `bpy.ops.screen.screenshot_area`, then quits.

Run any shot with:

```sh
/Applications/Blender.app/Contents/MacOS/Blender --factory-startup \
  --python staging/panels/<name>/shot.py
```

## Conventions and verification

- Every file has SPDX headers (`SPDX-FileCopyrightText: 2026 Plinth
  contributors`, `SPDX-License-Identifier: GPL-3.0-or-later`); screenshots
  have matching `screenshot.png.license` files.
- Blender built-in icons only; no `gpu` / `blf` drawing; no colour literals
  used as styling; native Blender widgets (`use_property_split`,
  `use_property_decorate`, `layout.prop(..., slider=True)`, `draw_header`
  checkboxes, `draw_header_preset` buttons, `UIList`, `layout.panel()`);
  no drivers and no Python needed at render time.
- Units follow `docs/CONVENTIONS.md`: mm, degrees, % and EV in the UI; metres,
  radians and Watts stored in Blender data. Each panel README has the full
  property → Blender data target table.
- Verified: `py_compile` on every `.py`; GUI screenshot runs in Blender 5.2.2
  with OCR checks that every label is visible and nothing is ellipsized; unit
  checks for the Part Link/Unlink flow, Region render readout/proxy, Lighting
  per-light proxies/UIList filter/presets, and the Environment world-list
  index.
- `reuse lint` was run with the repo's `.venv` (`python -m reuse lint` from the
  worktree): **compliant** — 376 / 376 files with copyright and license
  information, 0 missing licenses (CC0-1.0, GPL-3.0-or-later in use).
- Known limits are listed per panel README; the main ones are placeholders for
  Stage 05b compositor wiring (Image), Stage 05c orbit maths (Camera),
  Stage 06 per-Shot region storage and queue tick (Region render), Stage 06
  orphan prompt and Select linked button (Part), Stage 05 preset rig builder /
  Place Highlight / LightMix compositor wiring (Lighting), and the Bevel
  shader's missing minimum edge angle (Rounded edges).

---

## Stage 06-08 panel prototypes (panels-0608; their shot.py files use render_shot_0608.py)

<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Staging panel prototypes

Drop-in, Blender-native `bpy.types.Panel` / `UIList` / `Menu` prototypes for the upcoming
Plinth stages. Nothing here is imported by the add-on; each folder is standalone and
registers its own classes with an idempotent `register()` / `unregister()` pair.

Every prototype binds its placeholder state to a `scene.plinth_staging_*` PropertyGroup.
The tables in each folder's README map every placeholder property to the real Blender data
target the drop-in must read/write. No UI colour literals are used in panel code (only
built-in icons, theme colours and the units from `scene.unit_settings`).

| Prototype | Spec | Blender tab | Screenshot | Status |
| --- | --- | --- | --- | --- |
| [shots](shots/README.md) | Stage 06 §2, layout spec §2.4 / §5.3–5.4 | Camera (`data`) | `shots/screenshot.png` | Prototype, screenshot OCR-verified |
| [variants](variants/README.md) | Stage 06 §3, layout spec §2.4 / §5.5 | Material (`material`) | `variants/screenshot.png` | Prototype, screenshot OCR-verified |
| [output](output/README.md) | Stage 06 §5, layout spec §5.4 / §5.6 | Image (`output`) | `output/screenshot.png`, `output/screenshot_queue.png` | Prototype, screenshots OCR-verified |
| [labels](labels/README.md) | Stage 08 §1 / §3, layout spec §2.4 | Material (`material`) | `labels/screenshot.png` | Prototype, screenshot OCR-verified |
| [split_surfaces](split_surfaces/README.md) | Stage 07 §1 / §4, Stage 06 §4, Stage 08 §3 | 3D Viewport object right-click menu + Object split-mode panel | `split_surfaces/screenshot.png`, `split_surfaces/screenshot_split_mode.png` | Prototype, screenshots OCR-verified |
| [update_geometry](update_geometry/README.md) | Stage 07 §1 / §2 | Review dialog (Scene `scene` preview panel) | `update_geometry/screenshot.png` | Prototype, screenshot OCR-verified |

## Screenshot runner

`render_shot.py` is the shared runner. Each `<name>/shot.py` calls `render_shot.run(...)`:

```sh
/Applications/Blender.app/Contents/MacOS/Blender --factory-startup \
    --python staging/panels/shots/shot.py
```

What the runner does:

1. Loads the panel module by path and inserts it into `sys.modules` (Blender resolves
   type hints through `sys.modules`, which `from __future__ import annotations` needs).
2. Sets metric units: `METRIC`, `MILLIMETERS`, `DEGREES` — matching the Plinth startup
   scene, so `unit="LENGTH"` shows mm, `unit="CAMERA"` shows lens mm, etc.
3. Calls the script's `configure(scene, module)` to fill `scene.plinth_staging_*` and
   generate preview PNGs in the temp dir (`write_example_png`, `load_preview_icons`).
4. Switches the Properties editor to the required `context` tab, and unregisters Blender's
   other `PROPERTIES` panels (keeping `PROPERTIES_PT_options`); they are re-registered on
   quit. This emulates the Plinth Studio whitelist so the staging panel sits at the top
   of the tab.
5. Parks the OS cursor over the viewport (`CGWarpMouseCursorPosition` via ctypes on
   macOS) so hover tooltips stay out of the shot, redraws, captures with
   `bpy.ops.screen.screenshot_area` in a `temp_override(window, screen, area)` and quits.
6. Optional `extra_shots=[(path, configure), ...]` capture further states of the same
   panel (used by Output for the expanded Render Queue).
7. Optional `menu_shot=(menu_idname, path)` opens a registered `bpy.types.Menu` with
   `bpy.ops.wm.call_menu` from a timer after the panel shots and saves a full-window
   `bpy.ops.screen.screenshot` that includes the open menu (used by split_surfaces for
   `PLINTH_MT_part_context`). An area capture first forces the popup menu to render; the
   area image itself does not include the menu and is overwritten by the full-window one.

The script only needs GUI Blender (`--factory-startup`); no add-on, no assets. The
screenshots are 532 × 1267 (the default Properties column on the reference machine).

## Known Blender limits found while prototyping

- `unit="LENGTH"` values are stored in metres and displayed in `length_unit`; `size_mm`
  therefore holds metres (38 mm = 0.038).
- `UILayout.panel(idname, default_closed)` returns `(header, body)`; body is `None` while
  collapsed. `layout.panel_prop(group, open_prop)` binds the open state to a property.
- `PropertyGroup` `StringProperty(subtype="DIR_PATH")` rejects the `//` blend-relative
  prefix (`RuntimeWarning: does not support blend relative "//" prefix`), so the
  placeholder uses `renders/`; the real drop-in writes `scene.render.filepath`, which
  does support `//renders/`.
- Preview thumbnails: `bpy.utils.previews.new()` → `collection.load(name, path, "IMAGE")`
  → `icon_id` drawn with `row.template_icon(icon_value=..., scale=1.0)`. Keep the
  collection alive for as long as its icon ids are used.
- `bpy.ops.screen.screenshot_area` captures only the area framebuffer; popup menus and
  dialogs are not included. A full-window `bpy.ops.screen.screenshot` does include an open
  `Menu` popup once an area capture has forced it to render (used by
  `split_surfaces/shot.py`); `invoke_props_dialog` still opens a separate dialog window
  that is not captured, so the update_geometry prototype renders the same draw function
  in a Scene-tab panel for its screenshot.
- Every panel sets `use_property_decorate = False` (no keyframe decorator dots) and draws
  signed values with `slider=False` so they appear as plain number fields instead of
  sliders filling from the left.
- `reuse`, `ruff`, `mypy` and `.venv` are not installed on the prototype machine; see the
  handback notes for what could not be run locally.
