<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Update Geometry review prototype

Spec: **Stage 07 §2** (Update Geometry dry run + review dialog) and §1 (re-tessellate).

- `update_geometry.py` — `PLINTH_PT_update_geometry` (`bl_context="scene"`, `bl_order=-10`)
  renders the shared review contents; `PLINTH_OT_staging_update_geometry` is the real
  `invoke_props_dialog` entry point calling the same `_draw_update_contents(layout,
  context)`. `PLINTH_UL_update_parts` lists probable / added / removed parts with status
  icon, detail and finish-lock icon; operators pair / unpair / highlight / apply /
  re-tessellate.
- `shot.py` — example dry-run report: matched 18 (exact 14, name 3, shape 1), probable 2
  (`Body` shape 0.84 locked, `Top Cover` shape 0.76), added 1 (`LED Ring`), removed 1
  (`Grille`, kept hidden).
- `screenshot.png` — Scene tab showing the review dialog contents.

Why a panel: `invoke_props_dialog` opens a separate popup window that
`bpy.ops.screen.screenshot_area` does not capture, so the prototype panel renders the
same draw function for the screenshot. Drop-in: call `_draw_update_contents` from the
dialog `draw()` and bind the PG to the dry-run result of `core/matching.py`.

## State → real Blender target

| Placeholder | UI | Real drop-in target |
| --- | --- | --- |
| `plinth_source_path` | STEP File | same or new `.step` path for the dry run (worker compares against `plinth_brep_path` / imported B-rep cache) |
| `plinth_count_exact` | Matched (exact) | count of exact `plinth_part_key` matches |
| `plinth_count_name` | Matched (name) | product-name path matches, occurrence index ignored |
| `plinth_count_shape` | Matched (shape) | geometric fingerprint matches (volume, area, bbox dims, centroid relative to assembly), score ≥ 0.9 |
| `plinth_count_probable` | Probable | shape score 0.7–0.9, needs confirmation |
| `plinth_count_added` | Added | new parts; get Finish Rules (Stage 04) on Apply |
| `plinth_count_removed` | Removed | old parts kept hidden in the `Removed in update` collection until emptied |
| `plinth_report[*].plinth_name` | Part | part name in the review list |
| `plinth_status` | Status icon | EXACT / NAME / SHAPE / PROBABLE / ADDED / REMOVED (matching pipeline stages) |
| `plinth_old_key` / `plinth_new_key` | keys | old `object["plinth_part_key"]` vs incoming key from the dry run |
| `plinth_detail` | detail text | e.g. `shape 0.84`, `new part`, `kept hidden` |
| `plinth_locked` | lock icon | manual finish lock from Stage 04 that Apply keeps |
| `plinth_active_index` | selection | click-to-highlight in viewport: select old/new part and show old-vs-new ghost overlay |
| `plinth_keep_removed` | Keep Removed | keep removed parts hidden in `Removed in update` collection |
| `plinth_preserve` | Keep Finishes | Apply keeps finishes incl. manual locks, Variant mappings re-keyed to new part keys, Shots, part visibility, `plinth_user_*` custom properties |
| `plinth_quality` | Quality | tessellation quality sent to the worker: Draft / Standard / High / Ultra / Custom (Stage 07 §1) |
| `plinth_report[*].plinth_status` icons | `_STATUS_ICONS` | built-in Blender icons: CHECKMARK / QUESTION / ADD / TRASH for deleted removed parts / HIDE_OFF for removed parts kept hidden (`kept hidden`) / DECORATE_LOCKED |

## Operators

| Operator | Prototype | Real drop-in |
| --- | --- | --- |
| `plinth.staging_update_pair` (PAIR/UNPAIR) | Changes row status locally | manual pair/unpair of probable/unmatched parts; re-map per-face finish slots via B-rep face IDs or nearest centroid+normal |
| `plinth.staging_update_highlight` | Selects the object whose `plinth_part_key` matches the old key and reports | click-to-highlight old vs new ghost overlay in viewport |
| `plinth.staging_update_apply` | Reports placeholder | apply in one undo step; keep finishes, Variants, Shots, visibility, `plinth_user_*` |
| `plinth.staging_update_retessellate` | Reports selected quality | worker re-meshes from `plinth_brep_path` and swaps mesh data in place (keeps transforms, material slots, modifiers, custom split normals, UVs; applies to shared-mesh instances) |
| `plinth.staging_update_geometry` | `invoke_props_dialog` + shared draw | dry-run review dialog after "Update from file…" |

## Limits / notes

- Matching (exact key → product-name path → geometric fingerprint with Hungarian
  assignment, score ≥ 0.9 accept, 0.7–0.9 probable) lives in `core/matching.py`; the
  prototype only displays the resulting counts and review rows.
- Added parts get Finish Rules (Stage 04); removed parts are hidden in `Removed in update`
  and show the `HIDE_OFF` icon while kept (a trash icon only when they are not kept).
- Panels set `use_property_decorate = False` so no keyframe decorator dots are drawn.
- The list fits 4 visible rows; wider dialogs (the real dialog is ~420 px) show full part
  keys and details; the prototype list already shows all detail strings without clipping
  at the default Properties width.

Run: `Blender --factory-startup --python staging/panels/update_geometry/shot.py`.
