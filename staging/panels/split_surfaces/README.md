<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Split Surfaces / part context menu and split-mode panel prototype

Spec: **Stage 07 §4** (Split surfaces), **Stage 07 §1** (Re-tessellate), **Stage 06 §4**
(Material Link/Unlink), **Stage 08 §3** (Copy/Paste labels).

The final UX is a **right-click menu on a part** plus a small split-mode panel:

- `PLINTH_MT_part_context` — a real `bpy.types.Menu` appended to the 3D Viewport object
  context menu (`VIEW3D_MT_object_context_menu.append(...)` in `register()`, removed in
  `unregister()`). Top-level entries each appear once: `Split Surfaces…`, separator,
  `Material ▸`, `Labels ▸`, `Re-tessellate ▸`, separator, `Update Geometry…`.
  - `PLINTH_MT_part_material` — `Link`, `Unlink`.
  - `PLINTH_MT_part_labels` — `Copy`, `Paste`.
  - `PLINTH_MT_part_retessellate` — `Draft`, `Standard`, `High`, `Ultra`, `Custom…`.
- `PLINTH_PT_split_mode` (`bl_context="object"`, `bl_order=-10`) — small Object-tab panel
  shown only while split mode is active (`poll` on `plinth_split_active`): `Split Angle`,
  `Picked Faces` count and the `Split` / `Done` buttons.
- Shared draw functions `draw_part_context_menu`, `draw_material_menu`,
  `draw_labels_menu`, `draw_retessellate_menu`; operators `plinth.staging_split_*`
  report placeholders.
- `shot.py` — example part (`Speaker Body`, `plinth_part_key = "speaker/body"`), split
  mode on with 3 picked faces. Saves `screenshot.png` (the `PLINTH_MT_part_context`
  menu opened over the 3D Viewport with `wm.call_menu` from a timer) and
  `screenshot_split_mode.png` (Object tab split-mode panel).

Menu screenshot: popup menus are not included in `bpy.ops.screen.screenshot_area`, but a
full-window `bpy.ops.screen.screenshot` does show the open menu once an area capture has
forced the popup to render. `shot.py` passes `menu_shot=("PLINTH_MT_part_context", ...)`
to `render_shot.run(...)`; see `../render_shot.py`.

## State → real Blender target

| Placeholder | UI | Real drop-in target |
| --- | --- | --- |
| `plinth_target_part` | Part / menu target | active/clicked part object (`object["plinth_part_key"]`); tool runs on that object |
| `plinth_split_active` | split mode on/off | modal split tool active state (poll of `PLINTH_PT_split_mode`); set by `Split Surfaces…`, cleared by `Done` / Esc |
| `plinth_split_angle` | Split Angle | modal split tool threshold (`unit="ROTATION"`, default 30°, range 1–89°); grows the connected face region under the angle (B-rep faces preferred via Stage 02 per-face IDs, else angle-delimited flood fill) |
| `plinth_selected_faces` | Picked Faces count | count of picked face regions (click = add region, Shift-click = add another, click again = remove); highlight in viewport |
| `plinth_retessellate_quality` | Re-tessellate quality | worker quality sent to re-mesh from `object["plinth_brep_path"]`; swap mesh data in place, apply to every instance sharing the mesh |
| Material > Link / Unlink | submenu operators | Link: assign the active part's material slot by slot; Unlink: per-part `material.copy()` named `<material> (<part name>)`, slot by slot; keep unused material with fake user if confirmed |
| Labels > Copy / Paste | submenu operators | Stage 08 label stack copy/paste (shared images) |
| Update Geometry… | operator | opens the Update Geometry review dialog (`../update_geometry/`) |
| Split | operator | separates the picked region with `bmesh` into a new part with child key `<parent key>/split:<n>`, keeping its B-rep face IDs so Update Geometry re-creates the split; new part gets its own unlinked material copy; one undo step per Split |
| Done | operator | closes the split tool; Esc cancels with no change |

## Operators

| Operator | Prototype | Real drop-in |
| --- | --- | --- |
| `plinth.staging_split_surfaces` | Turns split mode on and reports | `Split Surfaces…`: start modal split tool on the clicked part |
| `plinth.staging_split_apply` | Reports picked face count | `Split` button: separate picked region into a new part, one undo step |
| `plinth.staging_split_done` | Clears split mode and picked count | `Done`: close tool (Esc cancels) |
| `plinth.staging_split_retessellate` | Reports chosen quality | worker re-meshes from `plinth_brep_path` and swaps mesh data in place (keeps transforms, material slots, modifiers, custom split normals, UVs; applies to shared-mesh instances) |
| `plinth.staging_split_material` | Reports Link/Unlink | material link/unlink as above |
| `plinth.staging_split_labels` | Reports Copy/Paste | copy/paste the label stack (shared images) |
| `plinth.staging_split_update_geometry` | Reports placeholder | opens the Update Geometry review dialog after a dry run |

## Limits / notes

- The mesh split, material copy, label transfer and re-tessellation are placeholders; the
  prototype defines the menu/panel structure, state and operator entry points.
- There is no permanent part panel: `PLINTH_PT_split_mode` is polled on
  `plinth_split_active` and disappears when split mode ends.
- Panels set `use_property_decorate = False` so no keyframe decorator dots are drawn;
  menus draw no decorators. Split Angle is a positive rotation slider (not signed).

Run: `Blender --factory-startup --python staging/panels/split_surfaces/shot.py`.
