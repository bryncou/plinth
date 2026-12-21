<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Stage 01b handback — Step C (items 3–4: six Project tabs + Scene/Material/Camera panels)

Branch: `ui-v3-c` · Review fix-up commits: `bface5f`, `c3672d8`, `e5171e1`, `5c094f0`,
`8e51414` (+ `Makefile`) · Task: `tasks/ui3-C1.md` and fix-up `tasks/ui3-C1-fix.md`
(Step C items 3 and 4 for the Scene, Material and Camera tabs; all six tabs exist).

## Fix-up after PM review (`STAGE-01b-v3-C1-review.md`, task `ui3-C1-fix.md`)

1. **Material tab, Finish panel — real controls, no dead rows (fixed, `bface5f`).**
   Root cause: `material_tab._control_attr` tested `hasattr(PLINTH_PG_finish_proxy, attr)`,
   which is always `False` for RNA-defined PropertyGroup properties (they live in
   `bl_rna.properties`, not in the class `__dict__`), so every control fell back to the
   bare `row.operator("plinth.finish_control_choice", text=label)` button. It now checks
   `attr in PLINTH_PG_finish_proxy.bl_rna.properties`. For a Plinth finish the Finish panel
   draws `layout.prop(wm.plinth_ui.finish_proxy, "c_<finish>_<key>")` with the real value
   (re-taken shot log: Anodised Black → Colour `(0.02, 0.02, 0.022, 1.0)` swatch,
   Gloss 70.0 % slider, Bead-blast False checkbox); each proxy update still writes the
   finish group socket default (`finish_inspector.set_finish_control`). For a custom finish
   with no Plinth group (`model.has_finish is False`) `PLINTH_PT_finish` draws no control
   rows at all — only the **"Custom finish → Open graph"** note line and the Open graph /
   Make unique / Save to library… buttons. `probe_project_tabs.py` asserts every finish
   control resolves to an existing proxy property holding the model's value, and that a
   custom finish has `has_finish == False` with the custom-finish note.
2. **Camera tab order (fixed, `c3672d8` + `5c094f0`).** `PLINTH_PT_cameras` is the first
   panel (`bl_order` 0) above Blender's Lens. `studio_shell._retune_stock_panels()`
   re-registers Blender's own whitelisted panels with Studio `bl_order`s: Lens 10, Depth
   of Field + Aperture 20/21, Camera 30, Safe Areas 40, Stereoscopy 50;
   `PLINTH_PT_camera_position` is 100. Order: **Cameras, Lens, DOF, Camera, Safe areas,
   Position and orientation**. Under Cycles Blender's own DOF panel is
   `CYCLES_CAMERA_PT_dof` (+ `_aperture`) because `DATA_PT_camera_dof` polls false for the
   CYCLES engine, so those two names were added to the `data` whitelist and ordered 20/21
   (the legacy `DATA_PT_*` names stay whitelisted for other engines). The Cameras list
   (Free camera, Shot Camera, Add Camera, From View, Lock camera) is fully visible in the
   re-taken shot.
3. **Scene tab order, "Position" label, decorator dots (fixed, `e5171e1` + `5c094f0`).**
   - `PLINTH_PT_scene_part` is `bl_order` 0, Blender's `OBJECT_PT_transform` 10 and
     `OBJECT_PT_visibility` 20, so **Part is first**.
   - Blender copies `bl_label`/`bl_order` into the C panel type at registration, so the
     old `cls.bl_label = "Position"` patch never changed the drawn title (the old shot still
     said "Transform"). `_retune_stock_panels()` now unregisters each whitelisted stock
     panel, sets `bl_label`/`bl_order` and registers it again; `_restore_stock_panels()`
     puts the originals back in their original registration order on Open in Blender /
     teardown (the probe runs a Studio → Open in Blender → Back to Studio round trip and
     asserts `Transform` + untouched `__dict__` orders outside Studio and `Position` again
     inside). The Scene tab now shows **Position**.
   - The Material tab's Plinth panels have explicit `bl_order`s (Part 0, Finish 10,
     Settings 20, Advanced 30, In this scene 40) so their order is stable too.
   - No keyframe decorator dots: every Plinth control row sets
     `use_property_decorate = False` (now explicitly on the `Lock camera` child row as
     well); checked on the re-taken Part (Name) and Cameras (Lock camera) rows.
   - Bonus fix found by the shot run: the Scene Part panel's Edit / Unlink buttons pointed
     at non-existent operators (`plinth.part_edit_finish` / `plinth.part_unlink_finish`;
     Blender logged `UILayout.operator(): unknown operator` and drew nothing).
     `PLINTH_OT_part_edit_finish` now exists (opens the Material tab) and Unlink uses the
     existing `plinth.part_finish_unlink`; both buttons are visible in the re-taken shot.
4. **Commits** — each item was committed separately before the re-taken screenshots, as the
   task asked. `Makefile` now honours `PLINTH_BLENDER` (`BLENDER ?= $(PLINTH_BLENDER)`
   when set), so `PLINTH_BLENDER=/Applications/Blender.app/Contents/MacOS/Blender make
   test-blender` really runs 5.2.2.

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
900`, splash off, extension installed in a throw-away `BLENDER_USER_RESOURCES`, Blender
5.2.2 GUI), output `handback/img/STAGE-01b/`. Re-taken after the C1 review fix-up:

```
PLINTH_C_COLLAPSE='SCENE:OBJECT_PT_transform,MATERIAL:PLINTH_PT_material_part,MATERIAL:PLINTH_PT_finish_settings,MATERIAL:PLINTH_PT_in_this_scene,CAMERA:DATA_PT_lens,CAMERA:CYCLES_CAMERA_PT_dof,CAMERA:CYCLES_CAMERA_PT_dof_aperture,CAMERA:PLINTH_PT_camera_position'
BLENDER_USER_RESOURCES=/tmp/plinth-c-user-522b \
  /Applications/Blender.app/Contents/MacOS/Blender --factory-startup \
  --window-geometry 20 40 1440 900 --python tools/take_stage01b_c_shots.py
```

`PLINTH_C_COLLAPSE` is screenshot-only: it re-registers the listed panel classes with
`DEFAULT_CLOSED` for the shot so the whole tab content fits the 829 pt window the display
allows (nothing is cut off at the bottom; every panel header is still drawn). The Material
shot applies the **Anodised Black** library finish (a real Plinth finish) to Speaker Body so
the Finish panel shows its real controls; the Scene shot keeps the template's custom
finish.

| File | Size | md5 | OCR proof (right column, 2880×1658 PNG) |
|---|---|---|---|
| `C-tab-scene.png` | 2 830 772 B | `67fbf0ba7893b87693ed502af8611714` | **v Part** → Name Speaker Body, Size 120.0 × 80.0 × 180.0 mm, Triangles 300, Finish Custom finish → Open graph, Unique finish, Edit / Unlink, Original CAD colour; **> Position** (Blender's Transform, collapsed) |
| `C-tab-material.png` | 2 861 225 B | `62ede4d5fdc93022a507ca9059209e5c` | Anodised Black; > Part; **v Finish** → Type Anodised, Colour (dark swatch), Gloss (%) slider 70.00, Bead-blast checkbox, Open graph, Make unique, Save to library…; > Settings, > Advanced, > In this scene |
| `C-tab-camera.png` | 2 836 341 B | `b8732fedfd405008b5ea093bdd578492` | **v Cameras** → Free camera, Shot Camera, Add Camera, From View, Lock camera (checkbox); > Lens; Depth of Field; > Camera; Safe Areas; > Position and orientation |

The three files are byte-distinct and each shows its own tab's panels. Window height is
829 pt because macOS clamps the 900-pt request to the display's usable height; the PNG is
2880×1658 (= 1440×829 pt × 2 Retina), same as `A-screen.png`. Tab row: six icon runs in the
header strip in all three shots, no clipping; active tab highlighted. Each shot was checked
with OCR and a pixel scan: no row or header is cut at the bottom edge, no decorator dot on
the Part or Cameras rows.

Shot run log (`PLINTH_C_SHOTS_LOG`):

```
COLLAPSE OBJECT_PT_transform ['DEFAULT_CLOSED']
TAB SCENE
SPACE SCENE context OBJECT pin_id None use_pin_id False region_w 672
PANELS SCENE PLINTH_PT_scene_part
SHOT C-tab-scene.png {'FINISHED'} 2830772
FINISH Anodised Black anodised_black finish_type anodised
COLLAPSE PLINTH_PT_material_part ['DEFAULT_CLOSED']
COLLAPSE PLINTH_PT_finish_settings ['DEFAULT_CLOSED']
COLLAPSE PLINTH_PT_in_this_scene ['DEFAULT_CLOSED']
TAB MATERIAL
CONTROLS Anodised Black has_finish True note  [('Colour', 'colour', 'c_anodised_colour', (0.02, 0.02, 0.022, 1.0)), ('Gloss', 'slider', 'c_anodised_gloss', 70.0), ('Bead-blast', 'toggle', 'c_anodised_bead_blast', False), ('Coat', 'slider', 'c_anodised_coat_weight', 25.0), ('Coat roughness', 'slider', 'c_anodised_coat_roughness', 35.0), ('IOR', 'slider', 'c_anodised_ior', 1.5)]
SPACE MATERIAL context MATERIAL pin_id None use_pin_id False region_w 672
PANELS MATERIAL PLINTH_PT_finish,PLINTH_PT_finish_advanced,PLINTH_PT_finish_settings,PLINTH_PT_in_this_scene,PLINTH_PT_part
SHOT C-tab-material.png {'FINISHED'} 2861225
COLLAPSE DATA_PT_lens ['DEFAULT_CLOSED']
COLLAPSE CYCLES_CAMERA_PT_dof ['DEFAULT_CLOSED']
COLLAPSE CYCLES_CAMERA_PT_dof_aperture ['DEFAULT_CLOSED']
COLLAPSE PLINTH_PT_camera_position ['DEFAULT_CLOSED']
TAB CAMERA
SPACE CAMERA context DATA pin_id Shot Camera use_pin_id True region_w 672
PANELS CAMERA PLINTH_PT_camera_position,PLINTH_PT_cameras
SHOT C-tab-camera.png {'FINISHED'} 2836341
STAGE01B_C_SHOTS_OK
```

Panel labels/orders logged in the same run (Scene/Position and Camera tab classes), all
matching the probe: `OBJECT_PT_transform label Position order 10`,
`OBJECT_PT_visibility label Visibility order 20`, `PLINTH_PT_scene_part order 0`,
`PLINTH_PT_cameras order 0`, `DATA_PT_lens label Lens order 10`,
`DATA_PT_camera_dof label Depth of Field order 20`, `DATA_PT_camera label Camera order 30`,
`DATA_PT_camera_safe_areas label Safe Areas order 40`,
`PLINTH_PT_camera_position label Position and orientation order 100`.


## Tests and checks

| Check | Result |
|---|---|
| `PYTHON=../../.venv/bin/python make test-unit` | 139 passed, 1 skipped (`OCP` not installed locally) |
| `PYTHON=../../.venv/bin/python make lint` | exit 0 (ruff, mypy — 0 issues in 74 files, reuse 367/367, notices) |
| `PLINTH_WORKER_PYTHON=/tmp/plinth-worker-venv/bin/python make test-blender` (pinned 5.2.6) | 54 passed, 0 failed (`[plinth-suite] 54 passed, 0 failed`, exit 0) |
| `PLINTH_BLENDER=/Applications/Blender.app/Contents/MacOS/Blender PLINTH_WORKER_PYTHON=/tmp/plinth-worker-venv/bin/python make test-blender` (5.2.2) | 53 passed, 1 failed — only `test_01_environment::test_blender_version_matches_tools_pin` (5.2.2 vs pinned 5.2.6, expected); `test_13_project_tabs` PASSED with all new fix-up assertions; `Makefile` now reads `PLINTH_BLENDER` so this really ran 5.2.2 |
| `tests/blender/test_13_project_tabs.py` (criterion 7, headless) | PASSED in both suites; the probe now also asserts panel labels/orders, real Finish controls, the custom-finish note, Scene Edit/Unlink operators and the Studio ↔ Open in Blender restore |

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

- No 5.2.2/5.2.6 difference was found in the review fix-up: panel retuning (unregister /
  relabel / re-register), the Finish proxy controls, the Scene operators and the probe all
  pass identically on both.
- Cycles (the template's engine, same on both versions) hides Blender's
  `OBJECT_PT_visibility` from the Scene tab — the Cycles add-on excludes it via its
  `bl_ui` compatibility list — and supplies its own `CYCLES_CAMERA_PT_dof` /
  `CYCLES_CAMERA_PT_dof_aperture` instead of `DATA_PT_camera_dof` (which polls false for
  `CYCLES`). The `object` whitelist keeps `OBJECT_PT_visibility` for EEVEE/Workbench; the
  `data` whitelist has both the `DATA_PT_camera_dof` and `CYCLES_CAMERA_PT_dof*` names so
  DOF is whitelisted and ordered (20/21) under every engine.
- 5.2.2 needs the deferred area refresh (`_refresh_project_areas`) for a programmatic
  `space.context` change to redraw the Properties region; 5.2.6 redraws on its own.
- 5.2.2 and 5.2.6 both need the one-tick retry when a part becomes active and the tab is set
  in the same callback (the context enum table refreshes after the tick).
- 5.2.2's saved `startup.blend` loaded with the restricted Properties enum before the
  `make_startup.py` anchor/cleanup fix; the regenerated template is identical for both.
- Version pin: `tools/BLENDER_VERSION` is 5.2.6, so the headless suite run on Bryn's local
  5.2.2 build always fails only `test_01_environment::test_blender_version_matches_tools_pin`
  (expected; the rest of the suite passes there and the suite is fully green on the pinned
  5.2.6 cache).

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

### Review fix-up (on top of the above)

- `addon/plinth/ui/material_tab.py`: `_control_attr` reads
  `PLINTH_PG_finish_proxy.bl_rna.properties`; custom finishes draw the note only; explicit
  `bl_order` on all Material panels; `use_property_decorate = False` on every control row.
- `addon/plinth/ui/panel_whitelist.py`: `CYCLES_CAMERA_PT_dof` and
  `CYCLES_CAMERA_PT_dof_aperture` in the Camera (`data`) whitelist.
- `addon/plinth/ui/camera_tab.py`: `PLINTH_PT_cameras` `bl_order` 0,
  `PLINTH_PT_camera_position` `bl_order` 100, `Lock camera` row without decorator.
- `addon/plinth/ui/scene_tab.py`: `PLINTH_PT_scene_part` / `PLINTH_PT_scene_info`
  `bl_order` 0; `PLINTH_OT_part_edit_finish` added; Unlink uses
  `plinth.part_finish_unlink`.
- `addon/plinth/ui/studio_shell.py`: `_retune_stock_panels()` / `_restore_stock_panels()`
  (unregister → relabel/order → re-register the whitelisted Blender panels on Studio
  enter/exit and extension unregister).
- `tests/blender/scripts/probe_project_tabs.py`: panel order + "Position" label assertions,
  real Finish proxy property/value assertions, custom-finish note, Scene Operator
  assertions, Studio ↔ Open in Blender restore over 3 cycles.
- `tools/take_stage01b_c_shots.py`: `PLINTH_C_COLLAPSE` (screenshot-only collapse), the
  Material shot applies the `anodised_black` library finish so the Finish panel shows its
  real controls, `PANELCLS` label/order log lines.
- `Makefile`: `PLINTH_BLENDER` override for `BLENDER`.
- `handback/img/STAGE-01b/C-tab-{scene,material,camera}.png`: re-taken.

## Known issues / not done in this task

- Environment, Lighting and Image tab panels (Step C item 4 remainder) are later tasks; their
  tab contexts/pins exist and pass the probe.
- Criterion 4's per-tab panel whitelist test and the six gate screenshots for
  Environment/Lighting/Image belong with the remaining Step C tabs.
- Step C items 1–2 (Outliner columns, right-click menus) and the remaining criteria are not
  changed here.
- Gate screenshots are 829 pt tall (display limit), so some panels are collapsed for the
  shots via `PLINTH_C_COLLAPSE`; every panel header is still drawn and the panel order is
  asserted in the probe and logged in the shot run.
- Under Cycles, Blender's own `OBJECT_PT_visibility` is hidden by the Cycles add-on in the
  Scene tab (Blender behaviour, not a Plinth panel); Position shows and is ordered.

