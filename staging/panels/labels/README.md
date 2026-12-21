<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Labels prototype (Material tab)

Spec: **Stage 08 §1 / §3** (Label model and UX), layout spec §2.4.

- `labels.py` — `PLINTH_PT_labels` (`bl_context="material"`, `bl_order=-10`), ordered label
  stack `PLINTH_UL_labels` (thumbnail, name, width in mm), operators add / copy / paste /
  delete / reorder / pick faces.
- `shot.py` — three example labels (`Brand Mark`, `Serial Plate`, `Certification`), example
  artwork PNGs loaded as shared `bpy.data.images` datablocks and as preview thumbnails.
- `screenshot.png` — Material tab: label stack with thumbnails and widths, and the active
  label's properties.

Drop-in: `register()` then bind to the active finish's label stack (a finish carries an
ordered stack; keys are `plinth_part_key` + B-rep face IDs so labels survive Update
Geometry).

## Property → real Blender target

| Placeholder | UI | Real drop-in target |
| --- | --- | --- |
| `plinth_name` | Label name | label entry name in the finish's label stack |
| `plinth_image` | Image | shared `bpy.data.images[name]`, loaded with `bpy_extras.image_utils.load_image` (never duplicated; packed or relative path for the two-way rule) |
| `plinth_projector` | Projector | projector Empty object parented to the part (transform = placement, hidden from the scene tree); its `matrix_world` feeds Texture Coordinate → Object |
| `plinth_placement` | Placement | projection mode: Planar (default), Box, Cylindrical, Spherical, UV (from Stage 02) → Mapping node type / Texture Coordinate output |
| `plinth_size_mm` | Size | label width in mm stored in metres (`unit="LENGTH"`, 0.038 = 38 mm) → Mapping node scale derived from image pixel size |
| `plinth_aspect_lock` | Lock Aspect | keeps image pixel aspect when resizing in mm |
| `plinth_opacity` | Opacity | alpha multiplier mixed into base colour / roughness / normal by label alpha × masks (`subtype="PERCENTAGE"`, `precision=0` → whole percent) |
| `plinth_gloss` | Gloss | remaps finish roughness under the label alpha (`precision=0` → whole percent) |
| `plinth_metallic` | Metallic | metallic foil amount blended into Principled metallic under the label (`precision=0` → whole percent) |
| `plinth_tint` | Tint | colour multiplied into the label image colour (`FloatVectorProperty`, `subtype="COLOR"`) |
| `plinth_emboss` | Emboss (mm) | bump/emboss height in mm (prototype 0–1 mm) fed into the finish normal chain (Bump node distance / strength) |
| `plinth_face_mask` | Face Mask count + `Pick Faces` button | comma-separated B-rep face IDs → Attribute node on `plinth_face_id` (≤ 8 IDs compared in-node; above that bake `plinth_label_<n>_mask` per-face boolean); the panel never shows the raw ID list — `Pick Faces` edits it and the row reads e.g. `3 faces` |
| thumbnail icon | list thumbnail | shared image preview cache (`bpy.utils.previews` + `template_icon`) |
| `plinth_active_index` | selection | UI selection only |

## Operators

| Operator | Prototype | Real drop-in |
| --- | --- | --- |
| `plinth.staging_labels_add` | Adds a label entry | drop a label image (OS/Library drag or Add Label): create projector Empty centred at the hit point, oriented to the surface normal, size 30% of the part's smaller visible dimension |
| `plinth.staging_labels_delete` | Removes active entry | remove label and its projector Empty |
| `plinth.staging_labels_copy` | Copies active label to module clipboard | right-click label/part → "Copy labels" (image, size mm, rotation, finish, order) |
| `plinth.staging_labels_paste` | Appends copied entry | select target parts → "Paste labels": same stack at the same position relative to the bounding box, raycast-snapped to nearest face, face masks re-picked by nearest centroid/normal, images shared not duplicated |
| `plinth.staging_labels_move` | Reorders stack | stack order (top = last applied) |
| `plinth.staging_labels_restrict_faces` | Reports placeholder | click faces to toggle face-mask IDs |

## Limits / notes

- Shader generation (`PL_LabelStack_<material>` node group, built-in nodes only, masks for
  facing, depth clamp default 0.5 × part size, face mask) is not in the prototype; the
  panel only exposes the parameters. Built-in nodes: Mapping + Image Texture (extension
  Clip), Geometry dot product for facing, Separate XYZ for depth clamp, Attribute for
  `plinth_face_id`.
- SVG import is optional in Stage 08 (rasterise at chosen DPI or document as not done);
  the prototype uses PNG artwork only.
- Changing transform or sliders must not recompile shaders: drive socket values and the
  projector Empty transform only.
- When a face ID disappears after Update Geometry, flag the label in the review dialog
  (Stage 07 §2) — hook to be added with the real label store.
- `FloatVectorProperty` tint has no colour literal in panel code; example tint in `shot.py`.
- Panels set `use_property_decorate = False` so no keyframe decorator dots are drawn.
- Percentage rows use `precision=0` (whole percent, no `100.00%`); Emboss is labelled
  `Emboss (mm)`; Face Mask is edited only through the `Pick Faces` operator with a face
  count readout (no raw text field).

Run: `Blender --factory-startup --python staging/panels/labels/shot.py`.
