<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Variants prototype (Material tab)

Spec: **Stage 06 §3** (Variants / colourways), layout spec §2.4 / §5.5.

- `variants.py` — `PLINTH_PT_variants` (`bl_context="material"`, `bl_order=-10`),
  `PLINTH_UL_variants` (fixed-size swatches + name), `PLINTH_UL_variant_assignments`
  ("Changes" swatch + part key), operators add / duplicate / delete / move / colourway
  builder / add or remove assignment.
- `shot.py` — three example colourways (`Black / Sand`, `Sage / Orange`, `Black / Grey`),
  generated swatch PNGs via the preview-icon cache.
- `screenshot.png` — Material tab with the swatch list, Changes section and variant names.

Drop-in: `register()` then bind to the real Variant collection (keys are `plinth_part_key`,
never object names; finishes are `plinth_finish_id` / `asset:<library>/<name>` / material
name).

## Property → real Blender target

| Placeholder | UI | Real drop-in target |
| --- | --- | --- |
| `plinth_name` | variant name | Variant metadata name; auto-generated names from the colourway builder (e.g. `Black / Orange`) |
| `plinth_assignments` | Changes list | mapping `part key → finish reference`; optional per-part visibility |
| `plinth_part_key` | Part Key | `object["plinth_part_key"]` (Stage 02 B-rep part key) |
| `plinth_finish_ref` | Finish | `plinth_finish_id` or `asset:<library>/<material name>`, or an existing material datablock name |
| `plinth_hidden` | Hidden | per-part `hide_render` / `hide_viewport` for the variant |
| `plinth_active_index` / `plinth_active_assignment_index` | selection | UI selection only |
| swatch preview icon | swatch | finish preview cache (`bpy.utils.previews` / `icon_id` from the finish library, Stage 04) |

## Operators

| Operator | Prototype | Real drop-in |
| --- | --- | --- |
| `plinth.staging_variants_add` | Adds empty variant | capture current finishes as a new Variant |
| `plinth.staging_variants_duplicate` | Copies assignments | duplicate variant |
| `plinth.staging_variants_delete` | Removes variant | delete variant, restore active finishes |
| `plinth.staging_variants_move` | Reorders | reorder chips |
| `plinth.staging_variants_colourway` | Reports placeholder | colourway builder: pick parts × finishes to generate N variants |
| `plinth.staging_variants_add_assignment` / `remove_assignment` | Edits mapping rows | assign/unassign finish for the active variant |

## Limits / notes

- Variants key on `plinth_part_key`, so they survive Update Geometry (Stage 07 §2); the
  prototype stores plain strings.
- Swatch colours are example data in `shot.py` only; panel code uses `label(icon_value=...)`
  (a fixed 1× icon size in every row) or the `MATERIAL` icon and theme colours.
- "Changes" shows part key → finish reference (not object/material names), matching the
  two-way rule: finishes resolve to native material assignments in the .blend. The hidden
  flag is edited by the `Hidden` checkbox for the active Change; rows add no extra glyph.
- Panels set `use_property_decorate = False` so no keyframe decorator dots are drawn.

Run: `Blender --factory-startup --python staging/panels/variants/shot.py`.
