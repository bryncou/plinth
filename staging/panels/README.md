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
