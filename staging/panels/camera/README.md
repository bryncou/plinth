<!--
SPDX-FileCopyrightText: 2026 Plinth contributors
SPDX-License-Identifier: GPL-3.0-or-later
-->

# Camera tab panel prototype

Drop-in native Blender panels for the Plinth additions to the Camera (Data)
tab. No add-on code imports this folder.

- **Spec:** layout spec §2.4 (Camera tab: `space.context = "DATA"`,
  `pin_id = scene.camera.data`, keeps `DATA_PT_lens`, `DATA_PT_camera_dof`,
  `DATA_PT_camera`, `DATA_PT_camera_safe_areas` and
  `DATA_PT_camera_stereoscopy`) and §5.3 (Camera tab controls); Stage 05c
  Part B (the camera data model and operators) and the Stage 06 layout note.
- **Panel code:** `camera.py` (`PLINTH_PG_staging_camera`,
  `PLINTH_UL_cameras`, `PLINTH_STAGING_OT_camera_add`,
  `PLINTH_STAGING_OT_camera_add_from_view`, `PLINTH_PT_cameras`,
  `PLINTH_PT_camera_orbit`).
- **Shot:** `shot.py`, using the shared `../render_shot.py`.
- **Screenshot:** `screenshot.png`, 532×1267.

## Updated camera model (Stage 05c findings)

Two layout-spec §5.3 details were superseded by Stage 05c's findings:

- The target is **derived**, not a parent empty: for the active camera,
  `target = cam.matrix_world @ Vector((0, 0, -d))` where `d` is the camera
  object's `plinth_target_distance` custom property (metres). No parent, no
  constraints, no drivers; Blender's own navigation cannot break it.
- **Free camera is a real camera object** `Free Camera` in the `Cameras`
  collection (F12 needs `scene.camera`). It always exists and can't be locked
  or deleted. Layout-spec §5.3's "Free = leave camera view" is replaced by
  this. Named cameras are ordinary camera objects (`Camera 1…`); Stage 05c
  also gives them Save/Reset snapshots (`plinth_saved`) and Shift+N cycling.

## What is in the prototype

`PLINTH_PT_cameras` (**Cameras**, Data tab)

- `UIList` (`PLINTH_UL_cameras`) over `bpy.data.cameras`, **Free camera first**
  (`filter_items` moves the `Free Camera` row to the top), then the other
  cameras. Selecting a row sets `scene.camera` to the camera object using that
  camera data; the active row is highlighted by Blender's own UIList.
- Each locked named camera shows the built-in `LOCKED` icon; the Free camera
  never does.
- **Add Camera** (`plinth_staging.camera_add`) copies the active camera's
  object and data, names it `Camera N`, links it into the `Cameras` collection
  (or the scene collection) and makes it `scene.camera`.
- **From View** (`plinth_staging.camera_add_from_view`) creates a camera at the
  3D View's current view (`region_3d.view_matrix.inverted()`) and makes it
  active; falls back to the active camera's transform if no 3D View is found.
- **Lock camera** checkbox (`plinth_camera_locked`), disabled for the Free
  camera; when locked, the active camera gets `plinth_locked = True` and all
  `lock_location` / `lock_rotation` flags.

`PLINTH_PT_camera_orbit` (**Position and orientation**, Data tab)

- Distance (mm), Azimuth (°), Inclination (°), Twist (°) sliders and Stay above
  ground. Drawn without the property split so the unit labels stay complete in
  the narrow Studio column.

Blender's own Lens, Depth of Field, Sensor, Safe Areas and Stereoscopy panels
are not re-implemented here; the Studio whitelist keeps them and the
screenshot harness hides them for the capture. Stage 06/05c extras not in this
prototype: Save/Reset snapshot and "(unsaved)", Mode Spherical / Absolute with
Position/Target XYZ and Keep view direction, Standard views, Focus pick, lens
presets, Shift X/Y, Frame product, rule-of-thirds overlays, and the Shots list.
The modal navigation operators (`cam_tumble`, `cam_pan`, `cam_dolly`, `cam_fov`,
`cam_twist`, `cam_set_target`, `cam_frame`, `cam_view`) live in the Stage 05c
camera module, not in this panel prototype.

## Properties and Blender data targets

The placeholder group is `scene.plinth_staging_camera`
(`PLINTH_PG_staging_camera`), registered on `bpy.types.Scene`.

| Property | UI / unit / range / default | Real Blender data target |
|---|---|---|
| `plinth_active_index` | Active Cameras row (Int, default 0; not shown) | `scene.camera` = camera object using `bpy.data.cameras[index]`. Real drop-in: UIList of "Free camera" + scene cameras; active = `scene.camera`; the Properties editor is pinned to `pin_id = scene.camera.data`. |
| `plinth_camera_locked` | Lock camera checkbox (Bool, default off; disabled for Free camera) | Camera object custom property `plinth_locked = True` (removed when off), `lock_location = (True, True, True)`, `lock_rotation = (True, True, True)`. Stage 05c: Plinth navigation operators' poll returns False while locked; the Free camera can't be locked. The prototype callback writes exactly these flags and the UIList reads `plinth_locked`. |
| `plinth_distance_mm` | Distance (mm), 10…50 000 mm, soft 50…5 000, default 600, precision 0 | The active camera object's `plinth_target_distance` custom property (metres) = `units.mm_to_m(value)`; camera local Z distance to the derived target. Prototype placeholder: the real drop-in computes Spherical from the camera matrix and writes the matrix back. |
| `plinth_azimuth_deg` | Azimuth (°), −180…180, default −35, precision 1 | Orbit around world Z, written into `cam.matrix_world` from the Spherical values around the derived target; `plinth_target_distance` stays the distance. No parent, no drivers. |
| `plinth_inclination_deg` | Inclination (°), −90…90, soft 0…90, default 20, precision 1 | Elevation above the target; Stage 05c's spherical ↔ matrix conversion writes `cam.matrix_world`. With Stay above ground on, clamped to ≥ 0°. |
| `plinth_twist_deg` | Twist (°), −180…180, default 0, precision 1 | Roll of the camera about its view axis; part of the same `cam.matrix_world` spherical write. |
| `plinth_stay_above_ground` | Stay above ground checkbox (Bool, default on) | Real drop-in: clamps inclination to ≥ 0° in the orbit/tumble setters (Stage 05c B2/B4; `cam_tumble` obeys it). Blender's navigation gizmo is not clamped — Blender limit. |

### Operators

| Prototype operator | Button | Real target / Stage 05c-06 operator |
|---|---|---|
| `plinth_staging.camera_add` | Add Camera (`ADD`) | `plinth.cam_add` (P in Studio): copies the active camera object and data, names it `Camera 1…`, makes it `scene.camera`. The prototype does the same copy on the real objects and links into the `Cameras` collection. |
| `plinth_staging.camera_add_from_view` | From View (`VIEW_CAMERA`) | Layout spec §2.4 "Add camera from view": creates a camera at the 3D View's `region_3d.view_matrix.inverted()` (falls back to the active camera's matrix) and makes it active. Stage 06's camera tools can extend it with framing. |

## Blender limits and flags

- **Free camera can't be locked or deleted**; the Lock checkbox is disabled
  while it is active, and its list row never shows a lock icon.
- **Blender's navigation gizmo** does not honour `plinth_locked` or Stay above
  ground (Stage 05c B5); the Plinth navigation operators do. A GUI check of the
  gizmo while locked is still open in Stage 05c.
- **Trackpad twist is not possible:** Blender has no trackpad rotate event, only
  `TRACKPADPAN` / `TRACKPADZOOM` (Stage 05c B5); Twist is a slider / Ctrl+Alt+wheel
  in the navigation module.
- **No parents, constraints or drivers on cameras** (Stage 05c B1): the target
  and spherical controls are derived values / matrix writes, so stock Blender
  opens and renders the same `scene.camera`.
- **Camera pinning:** the Camera tab is pinned to `scene.camera.data`
  (`space.use_pin_id = True`), so clicking a part does not change the panel
  while the Camera tab is open.
- **UIList order:** `bpy.data.cameras` is alphabetical, so `filter_items` maps
  the Free Camera row to display position 0; a real drop-in that builds the
  list from the Cameras collection can order it explicitly.
- **Not prototyped:** Save/Reset snapshots + "(unsaved)" suffix, Mode
  Spherical / Absolute, Position/Target XYZ, Keep view direction, Standard
  views, Focus pick, lens/sensor presets, Shift X/Y, Frame product, overlays
  and the Shots list (Stage 06).

## How to drop it in

1. Replace `PLINTH_PG_staging_camera` / `scene.plinth_staging_camera` with
   Plinth's camera settings group (or bind the orbit properties to get/set
   callbacks on the active camera); keep the units (mm in the UI, metres in
   `plinth_target_distance`) and ranges above.
2. Keep `_sync_active_camera` and `_update_camera_locked` (camera selection,
   `plinth_locked`, lock flags); rename the operators to `plinth.cam_add` /
   the Stage 06 from-view operator, and keep the Free-camera guard.
3. Wire the orbit controls to Stage 05c's spherical ↔ matrix maths
   (`plinth_target_distance` in metres, target derived from
   `cam.matrix_world @ Vector((0, 0, -d))`, no parent empty, no drivers);
   enforce Stay above ground in the setters and in `cam_tumble`.
4. Register the panels with `bl_space_type = "PROPERTIES"`,
   `bl_region_type = "WINDOW"`, `bl_context = "data"`; the Studio whitelist
   keeps Blender's `DATA_PT_lens`, `DATA_PT_camera_dof`, `DATA_PT_camera`,
   `DATA_PT_camera_safe_areas` and `DATA_PT_camera_stereoscopy`; pin the
   Properties editor to `scene.camera.data`.
5. Add the Stage 05c extras as separate panels or rows: Save/Reset, Mode and
   Absolute XYZ, Standard views, Shots list (Stage 06).

## Run the screenshot

```sh
/Applications/Blender.app/Contents/MacOS/Blender --factory-startup \
  --python staging/panels/camera/shot.py
```

`shot.py` registers `camera.py`, creates the `Cameras` collection with `Free
Camera`, `Camera 1` (active and locked) and `Camera 2`, sets Distance 420 mm,
Azimuth −30°, Inclination 22°, Twist 4° and Stay above ground on, and saves
`screenshot.png` of the pinned Camera tab. The shared harness hides Blender's
own `bl_ui` panels for the `data` context (the Studio whitelist stand-in).
