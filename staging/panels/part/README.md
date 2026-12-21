<!--
SPDX-FileCopyrightText: 2026 Plinth contributors
SPDX-License-Identifier: GPL-3.0-or-later
-->

# Material tab Part panel prototype

Drop-in native Blender panel for the active part's finish in the Material tab.
No add-on code imports this folder.

- **Spec:** layout spec §2.4 (Material tab: `space.context = "MATERIAL"`,
  unpinned, follows the active part), Stage 06 §4 (Link and Unlink materials,
  "Shared by N parts"), Stage 01b-v3 Step C item 4 (the finish Inspector lives
  in the Material tab).
- **Panel code:** `part.py` (`PLINTH_PG_staging_part`,
  `PLINTH_STAGING_OT_finish_unlink`, `PLINTH_STAGING_OT_finish_link`,
  `PLINTH_PT_part`).
- **Shot:** `shot.py`, using the shared `../render_shot.py`.
- **Screenshot:** `screenshot.png`, 532×1267.

## What is in the prototype

`PLINTH_PT_part` (**Part**, `bl_context = "material"`)

- **Finish** name row — `plinth_finish_name` (StringProperty) on the
  placeholder group, showing the active part's finish name (`ABS` in the shot).
- **Shared / unique state** — a read-only row computed from the active
  material's real users:
  - `Shared by N parts` with the built-in `LINKED` icon when N > 1;
  - `Unique finish` with the built-in `UNLINKED` icon when N = 1;
  - `No finish on this part` with the built-in `INFO` icon when the active
    part has no material.
- **Link** and **Unlink** buttons in one `align=True` row, with the built-in
  `LINKED` / `UNLINKED` icons. Both are ordinary operators on the real
  material slots of the selected mesh parts; no `plinth` data is needed.

The panel is unpinned: it follows the active mesh part and its active material
slot (`obj.material_slots[obj.active_material_index].material`).

### Link and Unlink behaviour (Stage 06 §4)

- **Link** (`plinth_staging.finish_link`): the active mesh part is the source.
  Every other selected mesh part gets the source part's materials **slot by
  slot** (`slot[i].material = source[min(i, len(source) - 1)]`). Only slots
  whose material differs are written; parts with fewer slots take the source
  slots in order, parts with more slots reuse the source's last slot. Enabled
  only when the active part has a material and at least one other mesh part is
  selected.
- **Unlink** (`plinth_staging.finish_unlink`): each selected mesh part gets
  its own single-user copy of every **shared** material in its slots
  (`material.copy()`), named `<material> (<part name>)` and assigned slot by
  slot, so per-face slots stay apart. One copy is made per (part, source
  material) pair, even if the same material is in several slots of that part.
  Materials already unique to their part are left alone. The operation is
  `REGISTER` + `UNDO` (one undo step).
- **Polls:** Unlink is enabled only when the active finish is shared by more
  than one part AND at least one part is selected; Link is enabled only when
  the active part has a finish and another mesh part is selected. Disabled
  buttons use Blender's own greyed look.

This prototype is the Material tab **Part** panel with finish name and
Link / Unlink. The Stage 03 Finish inspector sections (Finish type and basic
controls, Settings, Advanced, Open graph, Save to library…, and the "In this
scene" materials UIList) and Stage 06's "Select linked" button are separate
pieces and not part of this panel.

## Properties and Blender data targets

The placeholder group is `scene.plinth_staging_part`
(`PLINTH_PG_staging_part`), registered on `bpy.types.Scene`.

| Property | UI / unit / default | Real Blender data target |
|---|---|---|
| `plinth_finish_name` | Finish, String, default `Satin Black` | The active part's finish name: `material.name` for the active material slot (or the finish asset's display name from `plinth_finish_id` in the Library). In the prototype the field is a plain editable placeholder; the shot sets it to `ABS` and names the material `ABS`. The drop-in binds it to the active material / finish name (rename writes `material.name`, with Blender's usual unique-name suffix). |
| shared / unique state (not stored) | `Shared by N parts` when N > 1, else `Unique finish`; `No finish on this part` when there is no material | Computed from the scene: count mesh objects (`obj.type == "MESH"`) whose `material_slots` contain the active material (`_shared_part_count`). Use this rather than `material.users`, which also counts the fake user and non-mesh data. Stage 06 §4: the Inspector shows "Shared by N parts" so users can see what a change will hit. |

### Operators

| Prototype operator | Button | Real target / Stage 06 behaviour |
|---|---|---|
| `plinth_staging.finish_link` | Link (`LINKED`) | Material > Link in the Outliner/viewport right-click menus (Stage 01b already adds the menu items; Stage 06 keeps them working with Variants). Active part's finish copied slot by slot to every selected part. The prototype does the real material assignment; add Stage 06's confirmation before throwing away a material left with no users (keep it with a fake user if the user agrees). |
| `plinth_staging.finish_unlink` | Unlink (`UNLINKED`) | Material > Unlink. Each selected part gets its own `material.copy()` named `<material> (<part name>)`, slot by slot. The prototype names the copies the same way; Blender appends `.001` if a copy with that name already exists. The original shared material remains for unselected parts or is left with zero users (no purge and no prompt in the prototype). |

`_selected_mesh_parts(context)` is `context.selected_objects` filtered to
`obj.type == "MESH"`; non-mesh objects are ignored. Active part is
`context.view_layer.objects.active` when it is a mesh.

## Blender limits and flags

- **Shared count scope:** the prototype counts mesh objects in
  `context.scene.objects`. Objects in other scenes and non-mesh users of the
  material are not counted.
- **Orphan handling:** Link does not ask before replacing a target's finish
  and does not purge or fake-user the replaced material; Unlink leaves the
  original material at zero users when every user was selected. Stage 06 §4
  requires the "ask, keep with fake user if yes" prompt in the real operator.
- **Per-face slots:** Unlink works slot by slot on `obj.material_slots`. If a
  mesh's slots are data-linked and shared between several objects, Blender's
  slot link rules still apply (the prototype assigns through the slot, as the
  Stage 06 operator does).
- **Active-slot scope:** the Part panel shows and polls on the active material
  slot. Unlink's execute visits every shared material on the selected parts,
  while its poll enables the button only when the active finish is shared; the
  real right-click menu has no active-finish restriction.
- **No Select linked button:** Stage 06 §4's "Select linked" button that
  selects all parts sharing the finish is not part of this task's Part panel;
  add it beside the shared-count row in the real drop-in.
- **Not prototyped:** Variants recording the result per part key (Stage 06
  §3), the Variants UIList, drag-and-drop finish onto scene tree rows, and the
  Stage 03 finish Inspector sections.
- **No drivers, no Python at render time:** Link / Unlink are native material
  assignment; the finish name and shared state are ordinary Blender data.
- **Screenshot note:** the example uses three-letter names (`Hub` as object
  and mesh data, finish `ABS`) so Blender's own three-segment Properties
  breadcrumb (`Hub > Hub > ABS`) fits the narrow capture column without
  truncation. The shared harness turns off hover tooltips for the shot. In a
  real file with longer names the breadcrumb ellipsizes natively; the Part
  panel labels themselves are not affected.

## How to drop it in

1. Replace `PLINTH_PG_staging_part` / `scene.plinth_staging_part` with the
   active finish lookup: active mesh object → active material slot → material
   (or finish asset); bind the Finish row to `material.name` / the finish
   display name and keep the placeholder out of saved files.
2. Keep `_active_material`, `_shared_part_count`, `_selected_mesh_parts`,
   `PLINTH_STAGING_OT_finish_link` and `PLINTH_STAGING_OT_finish_unlink` (or
   move their bodies into the Stage 06 operators that the Outliner/viewport
   right-click menus also call, so both entry points behave the same).
3. Add Stage 06's user prompt before Link throws away a material left with no
   users; keep the fake user if the user says yes. Keep `REGISTER` + `UNDO` so
   each action is one undo step.
4. Register `PLINTH_PT_part` with `bl_space_type = "PROPERTIES"`,
   `bl_region_type = "WINDOW"`, `bl_context = "material"`; keep the Material
   tab unpinned (`space.use_pin_id = False`). The Studio's `bl_app_override`
   whitelist hides Blender's own material panels; the screenshot harness
   unregisters `bl_ui` panels with `bl_context == "material"` as the
   stand-in.
5. Place the panel alongside the Stage 03 Finish / Settings / Advanced /
   Open graph panels from layout spec §2.4 and add the Stage 06 "Select
   linked" button next to the shared-count row.

## Run the screenshot

```sh
/Applications/Blender.app/Contents/MacOS/Blender --factory-startup \
  --python staging/panels/part/shot.py
```

`shot.py` registers `part.py`, creates the material `ABS` and three cube parts
`Hub`, `Lid`, `Cap` all using it, selects all three with `Hub` active, sets the
placeholder Finish name to `ABS`, and saves `screenshot.png` of the Material
tab (`space.context = "MATERIAL"`). The shared harness hides Blender's own
`bl_ui` material panels for the capture and turns off hover tooltips.
