<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Stage 01b handback — Step C (items 3–4: six Project tabs + Scene/Material/Camera panels)

Branch: `ui-v3-c` · Commit: `9aec501` · Task: `tasks/ui3-C1.md` (Step C items 3 and 4
for the Scene, Material and Camera tabs; all six tabs exist).

## What is in this step

### 3. Six Project tabs in the Properties header (`addon/plinth/ui/project_tabs.py`)

- `wm.plinth_ui.project_tab` is a WindowManager `EnumProperty` (never a render input), default
  `SCENE`, with six items and icons from `addon/plinth/ui/icons.py`:
  **Scene · Material · Camera · Environment · Lighting · Image**. The Studio Project column's
  `PROPERTIES` header is replaced while Studio is active by `row.prop(ui, "project_tab",
  expand=True, icon_only=...)`; every other Properties editor (Layout / Open in Blender) keeps
  Blender's own header. `studio_shell` patches and restores the header draw and the
  `OBJECT_PT_transform` → **Position** label on Studio enter/exit.
- The row is **icon-only** (full names in the tooltips and the enum descriptions) because the
  Project column is 672 backing px = **336 pt** on the 1440-pt-wide Studio layout. Forcing
  labels showed Scene/Material/Camera/Environment and clipped Lighting/Image off the right
  edge, which violates the gate's "no header is clipped"; the six icons all fit (pixel scan of
  the header strip finds six glyph runs in every gate screenshot) and the active tab is
  highlighted.
- Tab mapping, exactly as layout-spec §2.4:

  | Tab | `space.context` | Pin |
  |---|---|---|
  | Scene | `OBJECT`, or `SCENE` when nothing is active | unpinned |
  | Material | `MATERIAL` | unpinned |
  | Camera | `DATA` | `scene.camera` (Object) |
  | Environment | `WORLD` | `scene.world` |
  | Lighting | `RENDER` | unpinned |
  | Image | `OUTPUT` | unpinned |

- `_TAB_FLAGS` turns on precisely the Blender 5.2 `show_properties_*` context flags the six
  tabs drive and turns the other stock context tabs off; `_apply_space` unpins, clears
  `pin_id` (it validates against the previously held ID type), re-pins, then sets
  `space.context`. Changing the active object, `scene.camera` or `scene.world` re-applies the
  tab via `bpy.msgbus`.
- Two Blender 5.2 GUI behaviours are handled in `project_tabs.py`:
  - the Properties context enum refreshes one event-loop tick after a new object becomes
    active, so a programmatic select-and-switch is retried on a short timer (`_request_retry`,
    up to 8 × 0.1 s);
  - in **5.2.2** assigning `space.context` updates the RNA value but the Properties region
    keeps drawing the previous context's panels until the area is re-initialised. A deferred
    refresh (`_refresh_project_areas`, 0.05 s later, GUI only) cycles the area type away and
    straight back and runs `screen.spacedata_cleanup`; the same `SpaceProperties` (context,
    pin, hidden navigation bar, 1 space) is restored. 5.2.6 redraws on its own; the refresh is
    harmless there.

### 4. Scene, Material and Camera tabs (native panels on real data)

- **Scene tab — `addon/plinth/ui/scene_tab.py`**
  - `PLINTH_PT_scene_part` (`object` context): active part name, live size in project units
    (mm), triangle count, finish name with Edit / Unlink / Open graph, original CAD colour.
  - `PLINTH_PT_scene_info` (`scene` context): file, units, parts, triangles, materials,
    cameras when nothing is active.
  - Blender's own `OBJECT_PT_transform` (labelled **Position**) and `OBJECT_PT_visibility`
    (collapsed) stay, per the whitelist. The legacy `PLINTH_PT_finish_rules` panel polls false
    in Studio only and stays available in Open in Blender.
- **Material tab — `addon/plinth/ui/material_tab.py`**
  - `PLINTH_PT_part` (name, Link / Unlink, shared finish), `PLINTH_PT_finish` (finish type
    and its controls), `PLINTH_PT_finish_settings`, `PLINTH_PT_finish_advanced` (collapsed),
    Open graph, Save to library…, and `PLINTH_PT_in_this_scene` (UIList of the scene's
    materials). Controls write straight into the real material socket defaults via
    `finish_inspector.set_finish_control` / `set_plain_control`; the only proxy is UI state on
    `wm.plinth_ui.finish_proxy`, re-read from the material on every draw. Blender's own
    material slot list / `CYCLES_PT_context_material` stay per the whitelist.
- **Camera tab — `addon/plinth/ui/camera_tab.py`**
  - `PLINTH_PT_cameras` (`data` context): UIList of Free camera + the scene's camera objects
    (selecting a row sets `scene.camera`), Add Camera, Add Camera from View, Lock camera
    (`obj["plinth_locked"]` + lock flags); real camera objects, created in the `Cameras`
    collection when present.
  - `PLINTH_PT_camera_position` (`data` context): the camera object's own Transform
    properties as **Position and orientation** until Stage 06 adds orbit controls.
  - Blender's own `DATA_PT_lens`, `DATA_PT_camera_dof`, `DATA_PT_camera`, safe areas and
    stereoscopy stay whitelisted on the pinned camera (gate screenshot shows Lens / Focal
    Length 55 mm, Camera, Safe Areas).
- **Pin wording difference from the spec table (Camera).** The spec table says
  `pin_id = scene.camera.data`; Blender's Properties editor pins the camera **Object** for the
  `DATA` context (the `DATA` context then edits that object's camera data). `space.pin_id` is
  typed and rejects a non-matching ID type, and pinning the `Camera` data-block does not make
  Blender resolve the DATA context. `tab_target()` therefore pins `scene.camera` and the
  criterion-7 probe asserts `space.pin_id == scene.camera` (and re-pins when `scene.camera`
  changes). The result in the editor is the spec's intent: the pinned camera's Lens / DOF /
  Camera panels plus the Cameras list.
- Environment / Lighting / Image tabs set `WORLD` + `scene.world` pin, `RENDER` and `OUTPUT`
  respectively; their dedicated Step C panels are not part of this task (Stage 05 controls
  remain where they are).

### Template / screen-contract fixes needed for the tabs to work (`tools/make_startup.py`, `addon/plinth/ui/screen_contract.py`)

- **Corrupted `SpaceProperties.context` enum fixed.** In Blender 5.2 `SpaceProperties`
  builds its tab-context table from the active object when the space is created; the layout
  was built with nothing active and from a converted viewport, so the saved Properties area
  only knew the Scene-level contexts (`space.tab_search_results` len 8) and the GUI rejected
  `OBJECT` / `MATERIAL` / `DATA` on every load. `make_startup.build_startup` now links a
  temporary anchor mesh, makes it active, builds the layout, runs
  `bpy.ops.screen.spacedata_cleanup()` on every area (also dropping stale `VIEW_3D` spaces in
  the Properties area), then removes the anchor before saving. Regenerated
  `addon/plinth/app_template/plinth_studio/startup.blend` and
  `app_template/plinth_studio/startup.blend`: `tab_search_results` len 16, one space per area,
  Properties saved in `SCENE` unpinned, the five sample objects intact.
- `screen_contract` performs layout edits (Library sidebar, navigation-bar toggle, assets
  params) inside `_temporary_active_object()` because doing them with no active object
  corrupts the `SpaceProperties.context` enum; `load_post` is deferred to a timer in the GUI;
  the Project tabs are re-applied after the contract so the saved "nothing active" state
  shows `SCENE`.
- `core/colour.py` gained `DEFAULT_SOCKET_RGBA`, used by `material_tab.py`; unit lint/type
  checks pass.

## Gate screenshots (Blender 5.2.2 GUI, not `-b`)

Taken with `tools/take_stage01b_c_shots.py` (`--factory-startup --window-geometry 20 40 1440
900`, splash off, extension installed in a throw-away `BLENDER_USER_RESOURCES`), output
`handback/img/STAGE-01b/`:

| File | Size | md5 | OCR proof (right column, 2880×1658 PNG) |
|---|---|---|---|
| `C-tab-scene.png` | 2 867 100 B | `446769eff8fd431291d9a391e3b7a5ec` | Transform / Location X / Rotation X / Scale / Part → Name Speaker Body, Size 120.0 × 80.0 × 180.0 mm, Triangles 300, Finish |
| `C-tab-material.png` | 2 867 067 B | `da91dd9f91b19ad3cb71e787fcc8b703` | Speaker Shell, Part, Finish (Colour, Gloss (%), Metallic (%), Transmission (%), Coat (%)), Open graph, Save to library…, Make unique |
| `C-tab-camera.png` | 2 860 166 B | `7a969202d91f87dab0a49dca1fff138b` | Lens → Type Perspective, Focal Length 55 mm, Lens Unit, Shift X, Clip Start/End, Camera → Safe Areas, Cameras → Free camera / Shot Camera, Add Camera |

The three files are byte-distinct and each shows its own tab's panels (the earlier 3-tab run
had Camera identical to Material because of the 5.2.2 stale-region behaviour described
above; fixed with the deferred area refresh and verified here). Window height is 829 pt
because macOS clamps the 900-pt request to the display's usable height; the PNG is
2880×1658 (= 1440×829 pt × 2 Retina), same as `A-screen.png`. Tab row: six icon runs in the
header strip in all three shots, no clipping; active tab highlighted.

Shot run log (`PLINTH_C_SHOTS_LOG`):

```
SPACE SCENE context OBJECT pin_id None use_pin_id False region_w 672
PANELS SCENE PLINTH_PT_scene_part
SPACE MATERIAL context MATERIAL pin_id None use_pin_id False region_w 672
PANELS MATERIAL PLINTH_PT_finish,PLINTH_PT_finish_advanced,PLINTH_PT_finish_settings,PLINTH_PT_in_this_scene,PLINTH_PT_part
SPACE CAMERA context DATA pin_id Shot Camera use_pin_id True region_w 672
PANELS CAMERA PLINTH_PT_camera_position,PLINTH_PT_cameras
STAGE01B_C_SHOTS_OK
```


## Tests and checks

| Check | Result |
|---|---|
| `../../.venv/bin/python -m pytest tests/unit -q` | 139 passed, 1 skipped (`OCP` not installed locally) |
| `make lint PYTHON=../../.venv/bin/python` | exit 0 (ruff, mypy, reuse, notices) |
| `PLINTH_WORKER_PYTHON=/tmp/plinth-worker-venv/bin/python make test-blender` (pinned 5.2.6) | 54 passed, 0 failed (`[plinth-suite] 54 passed, 0 failed`, exit 0) |
| `BLENDER=/Applications/Blender.app/Contents/MacOS/Blender PLINTH_WORKER_PYTHON=/tmp/plinth-worker-venv/bin/python make test-blender` (5.2.2) | 53 passed, 1 failed — only `test_01_environment::test_blender_version_matches_tools_pin` (5.2.2 vs pinned 5.2.6, expected); `test_13_project_tabs` PASSED; exit 2 from that one test. Note: this `Makefile` resolves `BLENDER`, not `PLINTH_BLENDER` (the latter env var is not read and still ran the cached 5.2.6). |
| `tests/blender/test_13_project_tabs.py` (criterion 7, headless) | PASSED in both suites; standalone probe prints `PROJECT_TABS_OK` |

Criterion 7 (`stage-01b-v3.md`): "For each tab, a test asserts `space.context` and `pin_id`
as in the spec's table, including Camera pinning `scene.camera.data` and Environment pinning
`scene.world`." `tests/blender/scripts/probe_project_tabs.py` asserts: the six enum
identifiers and their valid 5.2 built-in icons; Scene `OBJECT` unpinned with an active part
and `SCENE` unpinned with nothing active; Material `MATERIAL` unpinned; Camera `DATA` pinned
to `scene.camera` with `use_pin_id=True`, re-pinned when `scene.camera` changes; Environment
`WORLD` pinned to `scene.world`; Lighting `RENDER` unpinned; Image `OUTPUT` unpinned. The
Camera pin is the camera Object (see the wording note above); `scene.camera.data` is what the
`DATA` context then edits.

## 5.2.2 vs 5.2.6 notes

- 5.2.2 needs the deferred area refresh (`_refresh_project_areas`) for a programmatic
  `space.context` change to redraw the Properties region; 5.2.6 redraws on its own.
- 5.2.2 and 5.2.6 both need the one-tick retry when a part becomes active and the tab is set
  in the same callback (the context enum table refreshes after the tick).
- 5.2.2's saved `startup.blend` loaded with the restricted Properties enum before the
  `make_startup.py` anchor/cleanup fix; the regenerated template is identical for both.

## Files changed

- `addon/plinth/ui/project_tabs.py` (new): six-tab enum, header draw, context/pin application,
  retries and 5.2.2 refresh, msgbus re-apply.
- `addon/plinth/ui/scene_tab.py`, `material_tab.py`, `camera_tab.py` (new): native Scene /
  Material / Camera panels bound to real objects/materials/cameras.
- `addon/plinth/ui/icons.py` (new): tab and panel icons; `addon/plinth/core/colour.py`:
  `DEFAULT_SOCKET_RGBA`; `addon/plinth/ui/finish_rules.py`: legacy panel poll off in Studio;
  `addon/plinth/ui/__init__.py`: register the new modules; `addon/plinth/ui/studio_shell.py`:
  Properties header patch, `OBJECT_PT_transform` label patch, restore on exit;
  `addon/plinth/ui/screen_contract.py`: temporary active object guard, deferred `load_post`,
  re-apply Project tabs.
- `tools/make_startup.py`: anchor active object + `spacedata_cleanup`; regenerated
  `addon/plinth/app_template/plinth_studio/startup.blend` and
  `app_template/plinth_studio/startup.blend`.
- `tests/blender/test_13_project_tabs.py` + `tests/blender/scripts/probe_project_tabs.py`
  (new): criterion 7.
- `tools/take_stage01b_c_shots.py` (new) + `handback/img/STAGE-01b/C-tab-{scene,material,camera}.png`.

## Known issues / not done in this task

- Environment, Lighting and Image tab panels (Step C item 4 remainder) are later tasks; their
  tab contexts/pins exist and pass the probe.
- Criterion 4's per-tab panel whitelist test and the six gate screenshots for
  Environment/Lighting/Image belong with the remaining Step C tabs.
- Step C items 1–2 (Outliner columns, right-click menus) and the remaining criteria are not
  changed here.

