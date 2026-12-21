<!--
SPDX-FileCopyrightText: 2026 Plinth contributors
SPDX-License-Identifier: GPL-3.0-or-later
-->

# Rounded edges panel prototype (Scene tab)

Drop-in native Blender panel for the Plinth addition to the Scene tab's
Object context. No add-on code imports this folder.

- **Spec:** layout spec §2.4 (Scene tab: `space.context = "OBJECT"` when a part
  is active, unpinned to the active part; keeps `OBJECT_PT_transform` and
  `OBJECT_PT_visibility`) and §5.5 (Scene tab: Rounded edges); Stage 05b
  requirement 6 (Rounded edges, moved from Stage 07 §3) and Stage 07 §3
  (shader fillets, no mesh change).
- **Panel code:** `rounded_edges.py` (`PLINTH_PG_staging_rounded_edges`,
  `PLINTH_PT_rounded_edges`).
- **Shot:** `shot.py`, using the shared `../render_shot.py`.
- **Screenshot:** `screenshot.png`, 532×1267.

## What is in the prototype

`PLINTH_PT_rounded_edges` (**Rounded edges**, `bl_context = "object"`)

- Header toggle: `draw_header` checkbox `plinth_use_rounded_edges` (KeyShot
  style on/off header checkbox). The panel title is "Rounded edges".
- **Radius (mm)** slider, enabled only while the header toggle is on.
- **Quality**: Blender's expanded enum row — Draft | Standard | High.
- A disabled row **"Minimum edge angle: not available"** with the `INFO` icon
  (layout spec §5.5 / Stage 07 §3: the Bevel shader has no angle threshold).
- **"Applies to the N selected parts"** info row (or "Select one or more
  parts" when nothing mesh-like is selected), because the values act on every
  selected part (Stage 05b requirement 6).

Blender's own `OBJECT_PT_transform` and `OBJECT_PT_visibility` are kept by the
Studio in the Scene tab's Object context; the screenshot harness hides them for
the capture. The Scene tab's "when nothing is selected" SCENE context (Scene
info: file, units, parts, triangles, materials, cameras) and the Part panel are
separate panels and not part of this prototype.

## Properties and Blender data targets

The placeholder group is `scene.plinth_staging_rounded_edges`
(`PLINTH_PG_staging_rounded_edges`), registered on `bpy.types.Scene`.

| Property | UI / unit / range / default | Real Blender data target |
|---|---|---|
| `plinth_use_rounded_edges` | Header toggle "Rounded edges" (Bool, default off) | Per-part rounding on/off for every selected part. With rounding on, Stage 05b's builder keeps one named, idempotent **`Plinth Rounded Edges`** node in every material on the part: **Attribute node (type Object)** → **Bevel** node → BSDF Normal (an existing bump/normal map chains into the Bevel's own Normal input). When no part using a material has rounding on, the node is removed. Works on any material with a BSDF, including the user's own. (The builder owns the exact on/off storage next to `plinth_round_mm`.) |
| `plinth_radius_mm` | Radius (mm), min 0, max 100, soft range 0.1…5 mm, default 1.0, precision 2 | Object custom property `plinth_round_mm` (millimetres, UI value) **plus the metres value Cycles needs** (`core.mm_to_m`) on each selected part. The metres value is read per object by the **Attribute node (type Object)** and feeds the **Bevel** node's Radius input, so one shared material renders different radii on different parts/instances. The mesh is never changed. Stored on the object + material nodes, so stock Blender renders the same result with no Python. |
| `plinth_quality` | Quality: `DRAFT` Draft, `STANDARD` Standard, `HIGH` High; default Standard | The **Bevel** node's samples: **Draft 4 / Standard 8 / High 16** (the `QUALITY_SAMPLES` map in `rounded_edges.py`). Stage 05b sets this on the `Plinth Rounded Edges` nodes for the selected parts; the value is stored with the node so the render does not depend on Python. |

Selection count: not stored; computed from `context.selected_objects` where
`obj.type == "MESH"`.

## Blender limits and flags

- **Minimum edge angle is not available.** The Bevel shader has no angle
  threshold; it rounds every edge closer than the radius, so the panel shows a
  disabled "Minimum edge angle: not available" row (layout spec §5.5,
  Stage 07 §3). Show the radius next to the part's bounding box in the Part
  panel so users don't over-round small parts.
- **Cycles only.** EEVEE previews ignore the Bevel node; Plinth renders with
  Cycles. Bevel costs render time, more with High quality.
- **Bevels stay within one object.** Edges between two separate parts are not
  rounded (which matches how CAD parts look).
- **The mesh is never changed.** Vertex and triangle counts are unchanged;
  turning the toggle off on every user of a material removes the
  `Plinth Rounded Edges` node.
- **Stage 07 keeps one check:** the radius survives Update Geometry and
  re-tessellation, keyed by part key.
- **No drivers, no Python at render time:** object custom properties plus
  native material nodes only (Stage 01c rule).

## How to drop it in

1. Replace `PLINTH_PG_staging_rounded_edges` / `scene.plinth_staging_rounded_edges`
   with reads and writes on the selected parts: per-object `plinth_round_mm`
   and its metres value for the Radius slider, the rounding toggle, and the
   Quality setting. Update every selected mesh part (not just the active one).
2. Call Stage 05b's rounding builder from the property update callbacks (no
   drivers): insert the named `Plinth Rounded Edges` node idempotently per
   material, set the Bevel samples from `QUALITY_SAMPLES`, and remove the node
   when no part using that material has rounding on.
3. Register `PLINTH_PT_rounded_edges` with `bl_space_type = "PROPERTIES"`,
   `bl_region_type = "WINDOW"`, `bl_context = "object"`, and keep the panel
   order from layout spec §2.4: Part panel, then Rounded edges, then Scene
   info when nothing is selected (`SCENE` context).
4. Keep the header toggle (`draw_header`), the disabled "Minimum edge angle:
   not available" row, and the selected-part count row; the Studio's
   `bl_app_override` whitelist keeps `OBJECT_PT_transform` ("Position") and
   `OBJECT_PT_visibility` above/below the Plinth panels.
5. Remove the placeholder `plinth_staging_` names and add the panel to the
   Stage 05b handback/tests (20 mm cube at 1 mm, two parts sharing a material
   with different radii, toggle off removes the node).

## Run the screenshot

```sh
/Applications/Blender.app/Contents/MacOS/Blender --factory-startup \
  --python staging/panels/rounded_edges/shot.py
```

`shot.py` creates three example parts (Housing, Lid, Button), selects all three
with Housing active, sets Rounded edges on, Radius 1.00 mm and Quality High,
and saves `screenshot.png` of the Properties editor in the Scene tab's Object
context (`space.context = "OBJECT"`). The shared harness hides Blender's own
`bl_ui` object panels for the capture (the Studio whitelist stand-in).
