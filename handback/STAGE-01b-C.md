<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Stage 01b handback — Step C (items 3–4: six Project tabs + Scene/Material/Camera panels)

Branch: `ui-v3-c` · Review fix-up commits: `bface5f`, `c3672d8`, `e5171e1`, `5c094f0`,
`8e51414` (+ `Makefile`) · Task: `tasks/ui3-C1.md` and fix-up `tasks/ui3-C1-fix.md`
(Step C items 3 and 4 for the Scene, Material and Camera tabs; all six tabs exist).

## Step C item 4 remainder — Environment, Lighting and Image tabs (branch `ui-v3`)

Continues the Step C handback on branch `ui-v3`: the Environment, Lighting and Image tabs
now have their own native Plinth panels bound to the real Stage 05 / 05b data (no
placeholder properties). Commits (one per tab, after the shared fix-up):
`871b764` (wm.plinth_ui owner + Studio panel order), `2a89601` (Environment),
`a7fed1e` (Lighting), `da636b0` (Image); this handback/test/screenshot commit follows.

### Pre-existing breakage fixed (`871b764`)

`plinth_props.PLINTH_PG_ui` and `project_tabs.PLINTH_PG_window` both defined and claimed
`WindowManager.plinth_ui`; `plinth_props` won, so `wm.plinth_ui.project_tab` and
`finish_proxy` did not exist and the criterion-7 probe failed. `PLINTH_PG_ui` was removed
from `plinth_props.py`; `library_category` (with its `asset_browser.apply_category`
update) and `drop_mode` moved into `PLINTH_PG_window` in `project_tabs.py`.
`wm.plinth_ui` now has one owner.

### New tab modules

- **`addon/plinth/ui/environment_tab.py`** (`WORLD`, pinned `scene.world`):
  - `PLINTH_PT_environments` (0): `PLINTH_UL_environments` over `bpy.data.worlds`
    (built-in World icon, no empty thumbnail); New / Duplicate / Remove operators write real
    worlds and `scene.world`; active row mirrors `scene.world`.
  - `PLINTH_PT_environment_settings` (10): **Brightness (EV)** bound to the real Stage 05
    `Backdrop Background` node Strength (`log2(strength)`; `plinth_backdrop_ev` /
    `plinth_backdrop_on` also updated). Plain signed number field (no slider). Non-backdrop
    worlds show the "No Stage 05 backdrop in this world" note.
- **`addon/plinth/ui/lighting_tab.py`** (`RENDER`, unpinned):
  - `PLINTH_PT_studio` (0): six Stage 05 presets; **Apply** calls
    `plinth.apply_studio_preset`; **Place Highlight** calls `plinth.place_highlight`; the
    dropdown mirrors the active rig's `plinth_preset_id`.
  - `PLINTH_PT_lights` (10): `PLINTH_UL_lights` over `scene.objects` filtered to lights
    (checkbox, name, **Power (EV)**) plus a per-light expandable sub-panel.
    `Object.plinth_light` (`PLINTH_PG_light`) proxies real data: energy ↔ EV, size/size_y
    ↔ mm × aspect, Kelvin ↔ `use_temperature` + `temperature`, spread ↔ radians,
    Reflections only ↔ `visible_camera`, on/off ↔ `plinth_light_on` +
    `hide_render`/`hide_viewport`.
  - `PLINTH_PT_lightmix` (20): one **Mix (EV, after render)** signed number field per
    `builder.light_group_names(scene)` group; reads/writes the real `PLINTH LightMix`
    compositor gains via `builder.set_lightmix_gains` (`gain = 2 ** EV`). The
    PANELS-review label is drawn in the panel header (`draw_header_preset`), so rows stay
    compact.
- **`addon/plinth/ui/image_tab.py`** (`OUTPUT`, unpinned):
  - `PLINTH_PT_image_tone` (20): Blender's `template_colormanaged_view_settings(scene,
    "view_settings")` (view transform, look, exposure, gamma, curves, white balance).
  - `PLINTH_PT_region_render` (30): header `render.use_border` toggle, **Draw Region**
    (`plinth.region_draw` → `view3d.render_border`), **Clear** (`plinth.region_clear`),
    Crop to region (`use_crop_to_border`) and Left/Top/Width/Height px readout computed from
    the real border + `resolution_percentage`.
- Blender's own panels stay via the existing whitelist (`CYCLES_WORLD_PT_surface/_settings`,
  `CYCLES_RENDER_PT_light_paths*` + `CYCLES_RENDER_PT_sampling`, `RENDER_PT_format`,
  `RENDER_PT_output`); `studio_shell._STOCK_PANEL_TUNING` orders them.

### Panel order (probe + shot log)

| Tab | Panel | `bl_order` |
|---|---|---|
| Environment (`WORLD`, pin `scene.world`) | `PLINTH_PT_environments` / `PLINTH_PT_environment_settings` / `CYCLES_WORLD_PT_surface` / `CYCLES_WORLD_PT_settings` | 0 / 10 / 20 / 30 |
| Lighting (`RENDER`, unpinned) | `PLINTH_PT_studio` / `PLINTH_PT_lights` / `PLINTH_PT_lightmix` / `CYCLES_RENDER_PT_light_paths` (+ sub-panels) / `CYCLES_RENDER_PT_sampling` | 0 / 10 / 20 / 30 (31–34) / 40 |
| Image (`OUTPUT`, unpinned) | `RENDER_PT_format` / `PLINTH_PT_image_tone` / `PLINTH_PT_region_render` / `RENDER_PT_output` | 10 / 20 / 30 / 40 |

### Screenshots (5.2.2 GUI, re-taken with the final code)

The template's startup scene has no lights and its world has no `Backdrop Background`
node, so the shot script first applies the real Stage 05 **Clean white** preset
(`plinth.apply_studio_preset`): world `Backdrop – Clean white`, lights Softbox Key / Fill /
Top. The Lighting shot sets Fill LightMix to -0.30 EV; the Image shot sets a centred
25–75 % render border (1920×1080 at 100 % → Left 480 / Top 270 / Width 960 / Height 540).
Run:

```
BLENDER_USER_RESOURCES=/tmp/ui3-user PLINTH_C_ONLY=ENVIRONMENT,LIGHTING,IMAGE \
PLINTH_C_COLLAPSE='LIGHTING:CYCLES_RENDER_PT_light_paths,LIGHTING:CYCLES_RENDER_PT_sampling,IMAGE:RENDER_PT_format,IMAGE:RENDER_PT_output' \
PLINTH_C_LIGHT_SUBPANELS=closed \
  /Applications/Blender.app/Contents/MacOS/Blender --factory-startup \
  --window-geometry 20 40 1440 900 --python tools/take_stage01b_c_shots.py
```

`PLINTH_C_LIGHT_SUBPANELS=closed` is screenshot-only (keeps the per-light sub-panels
closed; the Lights list, LightMix rows, Light Paths and Sampling headers all fit). Output
`handback/img/STAGE-01b/` (2880×1658 = 1440×829 pt Retina, same as the earlier C shots):

| File | Size | md5 | OCR proof (right column) |
|---|---|---|---|
| `C-tab-environment.png` | 2 562 351 B | `ec201d0e5e842e5580638f6aab5b2818` | **v Environments** → • Backdrop – Clean white; **v Settings** → Brightness (EV) -1.64; **v Surface** → Camera rays …ed backdrop, Factor Light Path \| Is Camera Ray, Shader Backdrop, Shader Designed backdrop; **> Settings** |
| `C-tab-lighting.png` | 2 583 416 B | `d760162c184ff4816dd2e63e5c495eaa` | **v Studio** → Clean white, Apply, Place Highlight; **v Lights** → Softbox Key 4.05, Softbox Fill 3.55, Softbox Top 3.95 + sub-panel headers; **v LightMix** `Mix (EV, after render)` → Key 0.00, Fill -0.30, Top 0.00, Backdrop 0.00; **> Light Paths**; **> Sampling** |
| `C-tab-image.png` | 2 132 826 B | `87d9da069b0ec3635e40e5e164379b95` | **> Format**; **v Tone mapping** → View Khronos PBR Neutral, Look None, Exposure -0.250, Gamma 1.000, Use Curves, Use White Balance, Temperature 6500 K, Tint 10.0; **v Region render** → Draw Region, Clear, Crop to region, Left 480 px, Top 270 px, Width 960 px, Height 540 px; **> Output** |

Whole tab visible in each (last header at y≈0.845 / 0.977 / 0.980 of the image, nothing
clipped); Environment has only the stock `CYCLES_WORLD_PT_settings` collapsed, Image the
stock Format/Output panels, Lighting the stock Light Paths/Sampling panels and the
per-light sub-panels. The earlier `C-tab-scene/material/camera.png` are unchanged.

Shot log (final run):

```
PRESET clean_white {'FINISHED'} world Backdrop – Clean white lights ['Softbox Fill', 'Softbox Key', 'Softbox Top']
ENVIRONMENT world Backdrop – Clean white backdrop_ev -1.643856222021472 brightness -1.644 index 0
TAB ENVIRONMENT
SPACE ENVIRONMENT context WORLD pin_id Backdrop – Clean white use_pin_id True region_w 672
SHOT C-tab-environment.png {'FINISHED'} 2562351
COLLAPSE CYCLES_RENDER_PT_sampling ['DEFAULT_CLOSED']
COLLAPSE PLINTH_PT_lights subpanels
LIGHTS [('Softbox Key', 4.05, 3000.0, 5700.0, 140.0, True), ('Softbox Fill', 3.55, 3000.0, 6000.0, 150.0, True), ('Softbox Top', 3.95, 3000.0, 5900.0, 140.0, True)] lightmix [('Key', 0.0), ('Fill', -0.3), ('Top', 0.0), ('Backdrop', 0.0)] preset clean_white
TAB LIGHTING
SPACE LIGHTING context RENDER pin_id None use_pin_id False region_w 672
SHOT C-tab-lighting.png {'FINISHED'} 2583416
COLLAPSE RENDER_PT_format ['DEFAULT_CLOSED']
COLLAPSE RENDER_PT_output ['DEFAULT_CLOSED']
IMAGE resolution 1920 1080 100 view_transform Khronos PBR Neutral look None exposure -0.25 white_balance True region (480, 270, 960, 540)
TAB IMAGE
SPACE IMAGE context OUTPUT pin_id None use_pin_id False region_w 672
SHOT C-tab-image.png {'FINISHED'} 2132826
STAGE01B_C_SHOTS_OK
```

### Criterion-7 probe

`tests/blender/scripts/probe_project_tabs.py` now also asserts, for the new tabs:
panel presence + `bl_order` (Plinth vs stock); Environment brightness read/write against a
real `Backdrop Background` node Strength + `plinth_backdrop_ev`/`_on`, list index ↔
`scene.world`, New / Duplicate / Remove; per-light proxy EV/size/size_y/Kelvin/spread/
reflections only/on against real light data; Studio preset sync; LightMix group rows and
EV ↔ `PLINTH LightMix` gain node + `plinth_lightmix_gains`; `region_pixels` (incl. reversed
border and 50 % resolution), `region_clear`; non-Studio poll false for the new panels;
and no `plinth_staging_*` custom property on scene/world/light data. Passed on 5.2.2
(`PROJECT_TABS_OK`).

### Tests and checks

| Check | Result |
|---|---|
| `make test-unit UNIT_PYTHON=/tmp/plinth-camera-venv/bin/python` | 140 passed, 1 skipped (`OCP` not installed) |
| `ruff check addon importer_service tools tests` | All checks passed |
| `mypy addon importer_service` | Success: no issues found in 81 source files |
| `python -m reuse lint` / `tools/gen_notices.py --check` | compliant (389/389) / up to date |
| `PLINTH_BLENDER=/Applications/Blender.app/Contents/MacOS/Blender PLINTH_WORKER_PYTHON=/tmp/plinth-worker-venv/bin/python make test-blender` (5.2.2) | 54 passed, 1 failed — only `test_01_environment::test_blender_version_matches_tools_pin` (5.2.2 vs pinned 5.2.6, expected); `test_13_project_tabs` and all new assertions PASSED |

### 5.2.2 vs 5.2.6 notes

- All new probe/screenshot checks pass on 5.2.2; no version-specific new behaviour was hit
  (Cycles panels are registered because the template engine is Cycles; the probe guards the
  stock panel order checks on registration).
- The only 5.2.2 suite failure is the version-pin test against `tools/BLENDER_VERSION`
  (5.2.6), same as before.
- Per the earlier notes, 5.2.2 needs the deferred Properties area refresh for programmatic
  context changes; 5.2.6 redraws on its own.

### Files changed (this ui-v3 continuation)

- **New:** `addon/plinth/ui/environment_tab.py`, `lighting_tab.py`, `image_tab.py`.
- `addon/plinth/ui/plinth_props.py` — removed duplicate `PLINTH_PG_ui` / `wm.plinth_ui`.
- `addon/plinth/ui/project_tabs.py` — moved `library_category` + `drop_mode`; added env and
  lighting `wm.plinth_ui` properties.
- `addon/plinth/ui/icons.py` — World, Duplicate, Remove, Apply, Light Area, Place Highlight,
  Region Draw, Clear icons.
- `addon/plinth/ui/studio_shell.py` — `bl_order` tuning for the new tabs' stock panels.
- `addon/plinth/ui/__init__.py` — register/unregister the three tab modules.
- `tests/blender/scripts/probe_project_tabs.py` — extended criterion-7 probe.
- `tools/take_stage01b_c_shots.py` — Environment/Lighting/Image shots, Clean white preset,
  `PLINTH_C_LIGHT_SUBPANELS=closed`.
- `handback/img/STAGE-01b/C-tab-{environment,lighting,image}.png` + this handback.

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

## Step C items 1–2 (branch `ui-v3`)

Commits: `9dcd87a` (item 2, finish right-click menu) and `9696841` (item 1: Model / Studio /
Cameras collections + Outliner). Order per task: item 2 first, then item 1.

### Item 2 — finish right-click menu (`addon/plinth/ui/finish_menus.py`)

- Appended to `OUTLINER_MT_object` and `VIEW3D_MT_object_context_menu` through the shared
  `ui/draw_hooks.py` helper (once each), **only while Studio is active**: `studio_shell`
  calls `finish_menus.attach()` in `_setup_studio_ui()` and `finish_menus.detach()` in
  `_teardown_studio_ui()` (Open in Blender / unregister); `ui.unregister()` detaches again
  defensively. The draw callback also returns early when Studio is not active.
- Entries, in spec order, reusing existing Stage 03/01b operators (no duplicated behaviour):
  1. **Link finish** → `plinth.part_finish_link` (existing)
  2. **Unlink finish** → `plinth.part_finish_unlink` (existing single-user copy)
  3. **Select parts with this finish** → `plinth.select_parts_with_finish` (new; selects
     every scene mesh part whose material shares the active finish's
     `library.material_identity`, keeping the active part active)
  4. **Apply finish to all with the same finish** → `plinth.apply_finish_to_same` (new
     thin wrapper that reuses the Stage 04 linked drop: `drops.perform_drop` with
     `drops_core.MODE_LINKED` → `plan_drop`, so every part sharing the finish gets the
     active part's material, with the finish lock and one undo step)
  5. **Save finish to library…** → `plinth.library_save_finish` (existing)
- Test: `tests/blender/test_14_finish_context_menu.py` +
  `tests/blender/scripts/probe_finish_menus.py` — entries present and drawn in order in
  Studio (one draw function per menu), each maps to a registered operator, the two new
  operators work on real parts (select 2 of 3 parts, apply re-points the same-finish copy
  and leaves a different-finish part alone), re-attach idempotent, entries gone after Open
  in Blender (`_draw_funcs` count 0 and nothing drawn) and restored by Back to Studio, and
  gone after `addon_disable` (operators unregistered too). Passed on 5.2.2
  (`FINISH_MENUS_OK`).

### Item 1 — Outliner and Model / Studio / Cameras collections (`addon/plinth/ui/scene_collections.py`)

- **Outliner**: View Layer mode with only the eye (`show_restrict_column_hide`) and
  selectable (`show_restrict_column_select`) columns is set in `tools/make_startup.py` and
  `ui/screen_contract.py` (already in place from Step A/C; verified in the startup file).
- **`scene_collections.py`**: `Model`, `Studio`, `Cameras` constants plus
  `ensure_collection` / `move_objects` / `place_imported` / `place_rig_in_studio`. Nothing
  runs on `load_post` or `activate_active_window`: opening an ordinary `.blend` never
  creates a collection.
- **Import (Stage 02)** — `import_ops._import_glb_and_finalize` calls
  `scene_collections.place_imported(scene, imported)` right after the glTF import: the
  first import creates the top-level **Model** collection and moves the imported parts
  into it (linked nowhere else; hierarchy below the roots unchanged).
- **Preset apply (Stage 05)** — `lighting_builder.apply_studio_preset` calls
  `scene_collections.place_rig_in_studio(scene, collection)`: the first preset apply
  creates the top-level **Studio** collection and puts the rig collection (Clean white /
  Soft grey …, with the Softboxes and Ground) under it. `remove_existing_rig` still
  replaces the rig collection on each apply; Studio stays.
- **Cameras** — `camera_tab._link_camera_object` uses
  `scene_collections.cameras_collection(scene)`: Add Camera / Add Camera from View create
  **Cameras** on first use and put the new camera there.
- **Files Plinth creates**: `tools/make_startup.py` now builds the same three top-level
  collections in the Studio template (`Model`: Speaker Body / Driver / Tweeter; `Studio`:
  Backdrop Floor; `Cameras`: Shot Camera). `startup.blend` regenerated in both template
  copies (`make startup`, 5.2.2).
- **Stage 05 test updated, not weakened**: `tests/blender/scripts/probe_library.py` now
  asserts the rig collection is a child of `Studio` and `Studio` is a child of
  `scene.collection` (it previously asserted the rig collection was a direct scene child).
  `probe_lighting.py` still passes unchanged (Ground linked only in the rig collection).
- Test: `tests/blender/test_15_scene_collections.py` +
  `tests/blender/scripts/probe_scene_collections.py` — template has the three collections
  with the right objects; opening `tests/compat/fixtures/stock_scene.blend` in Studio and
  running `activate_active_window()` leaves only its own `Collection` (never on open); the
  first preset apply creates only `Studio` and puts the rig collection, 3 Softboxes and 1
  Ground under it; `plinth.cam_add` creates `Cameras` with the new camera; the import
  placement call creates `Model` once and moves parts into it. Passed on 5.2.2
  (`SCENE_COLLECTIONS_OK`).

### Step C items 1–2 tests and checks (branch `ui-v3`)

| Check | Result |
|---|---|
| `make test-unit UNIT_PYTHON=/tmp/plinth-camera-venv/bin/python` | 140 passed, 1 skipped (`OCP` not installed) |
| `ruff check addon importer_service tools tests` | All checks passed |
| `mypy addon importer_service` | Success: no issues found in 83 source files |
| `reuse lint` | compliant (REUSE 3.3) |
| `PLINTH_BLENDER=/Applications/Blender.app/Contents/MacOS/Blender make test-blender` (5.2.2) | 56 passed, 1 failed — only `test_01_environment::test_blender_version_matches_tools_pin` (5.2.2 vs pinned 5.2.6, expected); `test_14_finish_context_menu`, `test_15_scene_collections` and the updated Stage 05 probes PASSED |

### 5.2.2 notes (Step C items 1–2)

- Both new probes pass on 5.2.2. `wm.read_homefile(app_template=...)` inside a
  factory-startup child process with the extension enabled crashed Cycles'
  disable/enable cycle (Blender 5.2.2), so `probe_scene_collections.py` inspects the
  installed template `startup.blend` with `wm.open_mainfile(filepath=...)` and uses
  `plinth.open_blend` / `plinth.open_studio` for the Studio paths.

## KeyShot gap pass — G5, G6, G7 (branch `ui-v3-tabs`)

Branch `ui-v3-tabs`; commits (one per tab):
`3e10062` (G5 Camera), `1fae955` (G6 Environment), `e61eb25` (G7 Image), plus the
probe/tool/screenshot handback commit. Files: `camera_tab.py`, `environment_tab.py`,
`image_tab.py`, `project_tabs.py` (panel-order hook only), `panel_whitelist.py` (world
panels removed in Studio), `studio_ops.py` (restores stock panel options on Open in
Blender), `tools/take_stage01b_c_shots.py`, `tests/blender/scripts/probe_project_tabs.py`.

### G5 Camera (`camera_tab.py`)

Order: **Cameras** (0, open) → **Position and orientation** (10, collapsed) → Blender's
**Lens** (20, collapsed) → Blender's **Stereoscopy** (30, only when its own poll says the
camera/render has multiview stereo; Cycles polls it false) → **Depth of Field** (40/41,
collapsed) → Blender's **Camera** (50, collapsed) → Blender's **Safe Areas** (60,
collapsed). `project_tabs.apply_screen()` calls `camera_tab.ensure_panel_order()` after
the shell retune; `restore_panel_options()` puts stock `bl_order` / `bl_options` back on
Open in Blender and addon unregister.

### G6 Environment (`environment_tab.py`, `panel_whitelist.py`)

- **Environments**: worlds list + preview thumbnail of the active environment image (the
  world's `TEX_ENVIRONMENT` node image, `image.preview_ensure()` + `layout.template_icon`,
  shown as `studio.exr` in the gate shot).
- **Adjustments**: Brightness (EV) on the real `Backdrop Background` Strength.
- **Transform**: Rotation on the real Stage 05 `Backdrop Rotation` Mapping node Z rotation.
- **Background**: Lighting environment checkbox on the real Stage 05 backdrop on/off
  switch (`set_backdrop_control("on")` / `backdrop_on`).
- **Ground**: real Stage 05 Ground object controls (Show ground, Ground shadows, Shadow
  strength, Reflections, Roughness, Transparent).
- Blender's raw `CYCLES_WORLD_PT_surface` and `CYCLES_WORLD_PT_settings` are removed from
  the Studio world whitelist; they return on Open in Blender.
- **Needs Stage 05b** (no real data, left out, no placeholders): Adjustments Contrast;
  Transform Size/Height; Background Colour and Backplate image modes; Ground Occlusion,
  Flatten and Ground size.

### G7 Image (`image_tab.py`, `studio_ops.py`)

Order: **Resolution** (0, open; real `render.resolution_x/_y` + Blender's
`RENDER_PT_format_presets` menu in the header) → **Tone mapping** (10; real
`view_settings` View, Look, Exposure, Gamma, Use White Balance, Temperature, Tint) →
**Curves** (20, collapsed; Blender's `use_curve_mapping` header checkbox +
`template_curve_mapping(view_settings, "curve_mapping")`) → **Denoise** (30, collapsed;
Cycles `use_denoising` header checkbox + real denoiser/prefilter/quality) → **Region
render** (40, existing) → Blender's **Format** (50, collapsed) → **Output** (60,
collapsed). **Needs Stage 05b**: Colour, Bloom and the Curve shortcut presets (not in G7
yet; no Stage 05b data).

### Gate screenshots (5.2.2 GUI, 1440×900 request → 2880×1658 PNG)

Re-taken with `tools/take_stage01b_c_shots.py`; camera with product defaults, environment
and image with screenshot-only collapse to fit the 829 pt window:

```
BLENDER_USER_RESOURCES=/tmp/ui3tabs-user PLINTH_C_ONLY=ENVIRONMENT,IMAGE \
PLINTH_C_COLLAPSE='ENVIRONMENT:PLINTH_PT_environment_ground,IMAGE:PLINTH_PT_image_tone' \
  /Applications/Blender.app/Contents/MacOS/Blender --factory-startup \
  --window-geometry 20 40 1440 900 --python tools/take_stage01b_c_shots.py
```

- `C-tab-camera.png`: `v Cameras` → Free camera, Shot Camera, Add Camera, From View, Lock
  camera; `> Position and orientation`, `> Lens`, `Depth of Field`, `> Camera`, `> Safe
  Areas`; order logged 0 / 10 / 20 / 40 / 50 / 60.
- `C-tab-environment.png`: `v Environments` → worlds list, preview `studio.exr`;
  `v Adjustments` → Brightness -1.64; `v Transform` → Rotation; `v Background` →
  Lighting environment; `> Ground`. No Surface or Settings panel.
- `C-tab-image.png`: `v Resolution` → 1920 × 1080; `> Tone mapping` (collapsed for the
  shot), `Curves`, `Denoise`, `v Region render` → Draw Region / Clear, Crop to region,
  Left 480 / Top 270 / Width 960 / Height 540 px, `> Format`, `> Output`; orders logged
  0 / 10 / 20 / 30 / 40 / 50 / 60.

### Tests and probe

- Criterion-7 probe extended (not weakened): new Camera order + collapsed defaults;
  Environment panel labels/order/real context, world panels absent inside Studio and
  restored outside, environment image/preview helper, Mapping rotation read/write,
  backdrop switch read/write, Ground proxy read/write on a real `GroundSpec`; Image panel
  labels/order/defaults, Resolution presets menu, real curves/denoise props, Format/Output
  collapsed at end; Open in Blender → Back to Studio restores/reapplies every order and
  option. `PROJECT_TABS_OK` on 5.2.2.
- `make test-unit` (`.venv` Python): 140 passed, 1 skipped (`OCP` not installed).
- `ruff check addon importer_service tools tests`: All checks passed.
- `PLINTH_BLENDER=/Applications/Blender.app/Contents/MacOS/Blender PLINTH_WORKER_PYTHON=/tmp/plinth-worker-venv/bin/python make test-blender` (5.2.2): **56 passed, 1 failed** — only `test_01_environment::test_blender_version_matches_tools_pin` (5.2.2 vs pinned 5.2.6, expected); `test_13_project_tabs` PASSED with the extended G5-G7 probe. (Without `PLINTH_WORKER_PYTHON`, the CAD/lighting worker tests fail as before; the targeted criterion-7 probe still passes: `PROJECT_TABS_OK`.)

## Known issues / not done in this task

- Environment, Lighting and Image tab panels (Step C item 4 remainder) were completed in
  the `ui-v3` continuation above; their contexts/pins and real-data panels pass the probe.
- The Environment/Lighting/Image gate screenshots and the extended criterion-7 probe are in
  the `ui-v3` continuation above (the earlier whitelist test stays in `test_stage01b_style`).
- Step C items 1–2 (Outliner columns, right-click menus) and the remaining criteria are not
  changed here.
- Gate screenshots are 829 pt tall (display limit), so some panels are collapsed for the
  shots via `PLINTH_C_COLLAPSE`; every panel header is still drawn and the panel order is
  asserted in the probe and logged in the shot run.
- Under Cycles, Blender's own `OBJECT_PT_visibility` is hidden by the Cycles add-on in the
  Scene tab (Blender behaviour, not a Plinth panel); Position shows and is ordered.

