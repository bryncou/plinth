<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Shots prototype (Camera tab)

Spec: **Stage 06 §2** (Shots), layout spec §2.4 / §5.3–5.4.

- `shots.py` — `PLINTH_PT_shots` (`bl_context="data"`, `bl_order=-10`), `PLINTH_UL_shots`
  (preview thumbnail, name, resolution), sub-sections Camera / Position and Orientation /
  Output / Captured State, operators add / duplicate / update from current / delete / move.
- `shot.py` — example scene: camera + two cameras in the `Plinth Shots` collection, three
  shots (`Shot 1`, `Detail`, `Hero`) with generated thumbnail PNGs.
- `screenshot.png` — Camera tab with the Shots list and the Camera/Output sections.

Drop-in: `register()` then bind the list to the real Shot collection (scene PropertyGroup +
`Plinth Shots` camera objects, never duplicated scenes).

## Property → real Blender target

| Placeholder | UI | Real drop-in target |
| --- | --- | --- |
| `plinth_name` | list name | Shot metadata name on the scene Shot collection |
| `plinth_camera` | Camera | camera Object in the `Plinth Shots` collection (transform, `camera.data.lens`, `dof`, `shift_x/shift_y`) |
| `plinth_variant` | Variant | Variant name applied with the Shot, or `Current` |
| `plinth_distance` | Distance | camera orbit distance from the Camera Target empty (`unit="LENGTH"`, m → mm) |
| `plinth_azimuth` | Azimuth | orbit azimuth around the target (`unit="ROTATION"`, stored radians, shown degrees) |
| `plinth_inclination` | Inclination | orbit inclination (`unit="ROTATION"`, 0–90°) |
| `plinth_twist` | Twist | camera roll around its local Z (`unit="ROTATION"`, ±180°) |
| `plinth_lens` | Lens | `camera.data.lens` (`unit="CAMERA"`, mm, soft max 300) |
| `plinth_shift_x` / `plinth_shift_y` | Shift X / Shift Y | `camera.data.shift_x` / `camera.data.shift_y` |
| `plinth_use_dof` | Depth of Field | `camera.data.dof.use_dof` |
| `plinth_fstop` | f-stop | `camera.data.dof.aperture_fstop` |
| `plinth_focus_distance` | Focus | `camera.data.dof.focus_distance` (`unit="LENGTH"`) |
| `plinth_aspect` | Aspect | frame aspect preset → `render.resolution_x` / `resolution_y` (16:9, 4:3, 1:1, 3:2, 9:16 …) |
| `plinth_resolution_x` / `_y` | Width / Height | `scene.render.resolution_x` / `resolution_y` (px) |
| `plinth_resolution_percentage` | Scale | `scene.render.resolution_percentage` (`subtype="PERCENTAGE"`) |
| `plinth_lighting_preset` | Lighting | lighting rig state (Stage 05): light transforms, strengths, enabled lights |
| `plinth_backdrop_rotation` | Rotation | backdrop rotation (Stage 05 environment rig / backdrop parent) |
| `plinth_exposure` | Exposure | `scene.view_settings.exposure` (EV, `subtype="FACTOR"`) |
| `plinth_white_balance_temperature` | White Bal. | `scene.view_settings.white_balance_temperature` (`unit="COLOR_TEMPERATURE"`, K) / `view_settings.use_white_balance` |
| `plinth_view_transform` | View | `scene.view_settings.view_transform` (Standard, AgX, Filmic …) |
| `plinth_image_style` | Image Style | stub until Stage 10 (`view_settings.look` / stage 10 style) |
| `plinth_open_*` | panel open state | UI-only (`SKIP_SAVE`) |

## Operators

| Operator | Prototype | Real drop-in |
| --- | --- | --- |
| `plinth.staging_shots_add` | Adds a default Shot | capture current view as a new Shot (camera, lighting, backdrop, exposure, variant, resolution); one undo step |
| `plinth.staging_shots_duplicate` | Copies placeholder fields | duplicate Shot + its camera |
| `plinth.staging_shots_update` | Reports placeholder | update selected Shot from current state |
| `plinth.staging_shots_delete` | Removes row | delete Shot and its camera |
| `plinth.staging_shots_move` | Reorders rows | drag/keyboard reorder filmstrip |

## Limits / notes

- Switching Shots in the final add-on restores the saved camera/lighting/exposure state in
  one undo step (< 300 ms on a 500-part scene). The prototype only stores values.
- Thumbnails use the preview-icon route (`bpy.utils.previews` + `template_icon`); the real
  add-on renders cached camera previews per Shot.
- Camera lens uses `unit="CAMERA"`; focus distance and orbit distance use `unit="LENGTH"`
  (metres internally, shown in mm because the runner sets `length_unit="MILLIMETERS"`).
- Signed values — Azimuth, Inclination, Twist, Shift X/Y, Backdrop Rotation and Exposure —
  are drawn with `slider=False` so they appear as plain signed number fields instead of
  sliders filling from the left. Panels set `use_property_decorate = False` (no keyframe
  decorator dots).

Run: `Blender --factory-startup --python staging/panels/shots/shot.py`.
