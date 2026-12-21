<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Split Surfaces / part context menus prototype

Spec: **Stage 07 §4** (Split surfaces), **Stage 07 §1** (Re-tessellate), **Stage 06 §4**
(Material Link/Unlink), **Stage 08 §3** (Copy/Paste labels).

The final UX is the **right-click menu on a part** in the Outliner and viewport, so the
prototype is `bpy.types.Menu` draw functions (no permanent Panel in the add-on sense):

- `PLINTH_MT_part_menu` — "Part" context menu: `Split Surfaces…`, separator, submenus
  `Re-tessellate`, `Material`, `Labels`, separator, `Update Geometry…`.
- `PLINTH_MT_part_re_tessellate` — Draft / Standard / High / Ultra / Custom…
- `PLINTH_MT_part_material` — Unlink, Link
- `PLINTH_MT_part_labels` — Copy Labels, Paste Labels
- Shared draw functions `draw_part_menu`, `draw_retessellate_menu`, `draw_material_menu`,
  `draw_labels_menu`; operators `plinth.staging_split_*` report placeholders.
- `PLINTH_PT_part_menu_preview` (`bl_context="object"`, `bl_order=-10`) renders the same
  draw functions (with submenus expanded) for `screenshot.png`.

Why a preview panel: Blender menus are separate popup windows, and
`bpy.ops.screen.screenshot_area` captures only the area framebuffer — a popup is not in
`screenshot_area` output (a full-window `screen.screenshot` also missed it in testing).
The menu classes are registered and can be called with `bpy.ops.wm.call_menu(name=...)`
or attached from an add-on via `menu_func`.

## State → real Blender target

| Placeholder | UI | Real drop-in target |
| --- | --- | --- |
| `plinth_target_part` | Right-click part | active/clicked part object (`object["plinth_part_key"]`); tool runs on that object |
| `plinth_split_angle` | Split Angle | modal split tool threshold (`unit="ROTATION"`, default 30°, range 1–89°); grows region of connected faces under the angle (B-rep faces preferred via Stage 02 per-face IDs, else angle-delimited flood fill) |
| `plinth_selected_faces` | Picked Faces | count of picked face regions (click = add region, Shift-click = add another, click again = remove); highlight in viewport |
| `plinth_retessellate_quality` | Quality | worker quality sent to re-mesh from `object["plinth_brep_path"]`; swap mesh data in place, apply to every instance sharing the mesh |
| Material > Unlink | operator | per-part `material.copy()` named `<material> (<part name>)`, slot by slot; keep unused material with fake user if confirmed |
| Material > Link | operator | assign the active part's material slot by slot |
| Copy/Paste Labels | operator | Stage 08 label stack copy/paste (shared images) |
| Update Geometry… | operator | opens `PLINTH_OT_staging_update_geometry` review dialog (see `../update_geometry/`) |

## Split Surfaces modal tool (real drop-in notes)

- "Split" separates the picked region with `bmesh` into a new part with child key
  `<parent key>/split:<n>`, keeping its B-rep face IDs so Update Geometry re-creates the
  split on new geometry; new part gets its own unlinked copy of the material; one undo step
  per Split. "Done" closes the tool; Esc cancels with no change.
- `Split` and `Done` buttons in the prototype preview are operators
  `plinth.staging_split_surfaces` / `plinth.staging_split_done`; the split itself is not
  implemented in the prototype.
- The preview screenshot shows the preview panel at the default Properties width; all
  labels fit (`Picked Faces`, `Split Angle`, submenu entries).

Run: `Blender --factory-startup --python staging/panels/split_surfaces/shot.py`.
