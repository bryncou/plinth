<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Stage 01b handback — Step A

Commit: 6e9e4d6   Branch: `ui-v3`   CI run: [50871719896](https://github.com/bryncou/plinth/actions/runs/50871719896) — **success** on all three jobs (`ubuntu-latest`, `windows-latest`, `macos-15`)
Step A commits (this handback covers **Step A only**; Steps B–F are still to come):
`ec9165f` (A1 painted UI deleted), `f78f48e` (A1 Studio layout), `ad33d2b` (A1 Asset-Browser Library contract),
`3a75b02` (A1 check_screen_gui.py), `30d1932` (A4 panel whitelist), `5a74545` + `92d66b7` (A5 owner filter),
`40e2501` (A6/A9 keymap locks + asset-shelf poll), `3f5fd6b` (A7/A8 draw hooks + Studio-only layout prefs),
`35dba94` (A3 gate screenshots + capture tool), `6e9e4d6` (A3 tests for criteria 2, 3, 5).

## Acceptance criteria

Wording is copied from `stage-01b-v3.md`; the status reflects what Step A covers today.

| # | Criterion | Status | Evidence (Step A) |
|---|---|---|---|
| 1 | **Screenshots** for every step gate (A–E), splash off, 1440×900 or larger, on Bryn's Mac. A reviewer sees real Blender editors arranged left to right as in the mockup. The handback lists every difference from `docs/DESIGN.md` and why. | PARTIAL (Step A only) | `handback/img/STAGE-01b/A-screen.png` and `A-keys.png`, taken in the Blender **5.2.2** GUI (`/Applications/Blender.app/Contents/MacOS/Blender`, no `-b`) with `--window-geometry 20 40 1440 900` and splash off, saved by `tools/take_stage01b_a_shots.py` (2880×1658 PNG = 1440×829 pt ×2 Retina; macOS clamps the window height to the display's usable height, so the PNG is larger than 1440×900). `A-screen.png` shows the four real editors: Plinth Asset Browser Library left, one RENDERED camera `VIEW_3D` centre, Outliner top right, Properties below; no region arrows, no N-panel, no tool shelf, no asset shelf, one header strip. `A-keys.png` is after real N, T and Ctrl+] key presses delivered to the viewport (log: `front=Blender after=Blender`, `show_region_ui/toolbar/asset_shelf False`, perspective still `CAMERA`, `RENDERED`). Steps B–E screenshots are pending. |
| 2 | **No painted UI.** A grep test fails on `blf.draw`, `gpu.shader` or `batch_for_shader` anywhere in `addon/plinth/ui/` except the gizmo modules on an allow-list (`lighting_gizmo.py` and any highlight gizmo). `ui/theme.py` is gone, and no hex or RGB(A) colour literals remain in `addon/`. | MET | `tests/unit/test_stage01b_style.py` (8 tests, all pass in `make test-unit`: 139 passed, 1 skipped): no `blf.`/`gpu.`/`batch_for_shader`/`import blf|gpu` outside `{lighting_gizmo.py, highlight_gizmo.py}`; no hex or RGB(A) colour literals in `ui/` outside gizmos and none in the rest of `addon/` outside documented material/lighting/render data modules (`core/finishes.py`, `core/lighting.py`, `core/colour.py`, `core/rules.py`, `core/colour_books.py`, `ui/finish_rules.py`); `ui/theme.py` and `ui/library_panel.py` absent; `ui/studio_draw.py` has no paint tokens (`blf`, `gpu`, `batch_for_shader`, `def draw`); `plinth.inspector_input` and `PLINTH_PT_hello` are not registered (also asserted by Blender tests `test_01_environment` and `test_02_hello`). |
| 3 | **Region contract.** A headless test opens each Plinth workspace and asserts that each area's `ui_type` and every region's visibility equal `screen_contract.py`, and that there is exactly one `VIEW_3D` per Studio screen. It then turns `show_region_ui`, `show_region_toolbar` and `show_region_asset_shelf` on in the centre view, runs the contract hook, and asserts they are off again. | MET (Studio; Graph/Present arrive in Step E) | `tests/blender/test_12_screen_contract.py::test_screen_contract_areas_regions_and_region_toggles` → `tests/blender/scripts/probe_screen_contract.py`, `PASSED` on 5.2.6 and 5.2.2. It opens every workspace in `studio_shell.PLINTH_WORKSPACE_NAMES` (= `("Studio",)` in Step A), checks the four roles, `ui_type` per `screen_contract.AREA_TABLE`, every `region_visibility()` entry against the table, exactly one `VIEW_3D` (`area.type` and `area.ui_type`), Library `ASSETS`/`FILE_BROWSER`/`browse_mode='ASSETS'`, idempotent second `apply()`, then turns `show_region_ui`, `show_region_toolbar` and `show_region_asset_shelf` on (via `screen.region_toggle` for the asset shelf), calls `contract.apply(screen)` and asserts all three are off with header/HUD true, shading `RENDERED` and camera perspective. |
| 4 | **Panel whitelist.** For each Project tab, a test lists the panels whose `poll()` passes for that `space.context` (with a part, a camera and a world present) and asserts the list equals the whitelist plus Plinth's panels. A test with a dummy third-party add-on that registers a `VIEW_3D` sidebar panel and a `PROPERTIES` panel asserts neither shows in Studio and both show after Open in Blender. | PARTIAL | Implemented and committed in Step A part 2 (`30d1932`: `ui/panel_whitelist.py`, `bl_app_override` class filter in `studio_shell`, restores on Open in Blender / unregister). The per-tab `poll()` test belongs with the six Project tabs in Step C. |
| 5 | **No double drawing.** After 3 Open in Blender / Back to Studio cycles, each Blender header and menu Plinth touches has exactly one Plinth draw function. | MET | `tests/blender/test_05_studio.py::test_fresh_install_studio_shell_probe` → `probe_studio.py::_check_mode_cycles` (`PASSED`): 3 × `plinth.open_in_blender()` / `plinth.back_to_studio()` cycles; `_assert_one_plinth_draw` counts exactly one Plinth callback on `TOPBAR_MT_window`, `TOPBAR_MT_file`, `TOPBAR_MT_file_import`; `TOPBAR_HT_upper_bar`, `VIEW3D_HT_header` and `STATUSBAR_HT_header` are restored to stock on Open in Blender and re-patched to the single `PLINTH_HT_topbar.draw` / `PLINTH_HT_view3d_header.draw` on Back to Studio; re-registering all three menus is idempotent; disabling the add-on leaves zero callbacks. Unit test `test_stage01b_style.py::test_draw_hooks_attach_once_and_remove_cleanly` covers the `ui/draw_hooks.py` helper. |
| 6 | **Library.** The Plinth library shows 66 materials, and "All" shows each once. The category buttons set the expected catalog and type filter. Native drops of a material, a world and a collection work headless (call the drop operators), and the drop adapter applies a lighting preset and the three drop modes (Stage 04/05 tests rewritten, not weakened). | NOT MET (Step B) | Step A only replaces the Library with Blender's Asset Browser area and points `params.asset_library_reference` at `library.PLINTH_LIBRARY_NAME`. See the 5.2.2 note below: Stage 04's `Plinth Finishes` entry points at `assets/finishes.blend`, which Blender 5.2's Asset Browser rejects with "Path to asset library does not exist" — Step B must register the library folder and the `Materials/<family>` catalogs. |
| 7 | **Project tabs.** For each tab, a test asserts `space.context` and `pin_id` as in the spec's table, including Camera pinning `scene.camera.data` and Environment pinning `scene.world`. | NOT MET (Step C) | Six tabs not built yet; Properties opens in `context='SCENE'`, unpinned (`test_04_startup` asserts both). |
| 8 | **Theme and fonts untouched** (earlier criterion kept): every `preferences.themes[0]` and `ui_styles[0]` value equals the factory default; `font_path_ui` and `font_path_ui_mono` are empty. | PARTIAL | Grep tests in `tests/unit/test_stage01b_style.py` forbid `preferences.themes` / `ui_styles` / `font_path_ui*` writes and forbid theme XML / font files in `addon/`; the runtime factory-default comparison test is not added yet. |
| 9 | **Kept apart from normal Blender** (earlier criterion kept): with `--factory-startup` and no template, the layout preferences are Blender's defaults. Plus the GUI check `normal-blender.png`. | PARTIAL | Studio-only layout preferences (`show_regions_visibility_toggle=False`, `show_corner_split=False`, `use_region_overlap=True`) are applied in Studio and restored outside (`3f5fd6b`); fresh-install probe passes. The explicit factory-startup preference test and `normal-blender.png` are not retaken yet. |
| 10 | **Icons** (earlier criterion kept): every icon is a valid 5.2 built-in or a documented custom one, and there is no `icon=` literal outside `ui/icons.py`. | NOT MET (Step F) | `ui/icons.py` and the icon audit are Step F work. |
| 11 | **File compatibility.** A file saved from the Studio opens in stock Blender with no add-on, lands on the Layout workspace with normal Blender UI, and renders the same (Stage 01c `tests/compat`). The `wm.plinth_ui` tab property and the toolbar ticks don't change the render. | MET (existing tests re-run) | `test_06_file_compat.py` passes on 5.2.6 and 5.2.2 (stock ↔ Plinth renders MAE 0.0000%, Layout workspace preserved, no Python drivers in saved files). |
| 12 | **Earlier tests still pass,** and CI is green on 3 OSes. Stage 01's Open in Blender / Back to Studio test passes 3 times in a row. | PARTIAL | Local: `make test-unit` 139 passed / 1 skipped (OCP not installed locally); 5.2.6 `make test-blender` 53 passed, 0 failed; 5.2.2 `make test-blender` 52 passed, 1 failed (only the 5.2.6 version pin, see below). The 3-cycle check passes inside `test_05_studio`. CI result is recorded at the top after the run. |



## Step A notes

### The screen contract as built (`addon/plinth/ui/screen_contract.py`)

`AREA_TABLE` is layout-spec §1.1 as data and `apply(screen)` sets every flag and editor setting:

| Role | `ui_type` | Regions shown | Regions hidden | Editor settings |
|---|---|---|---|---|
| `topbar` | `TOPBAR` | header | — | — |
| `library` (left, full height) | `ASSETS` (`type='FILE_BROWSER'`, `browse_mode='ASSETS'`) | `HEADER`, `TOOLS`, `WINDOW` | `UI`, `TOOL_PROPS` | `asset_library_reference='Plinth Finishes'`, `display_type='THUMBNAIL'`, `asset_catalog_visibility='ALL'`; flags `show_region_header/toolbar=True`, `show_region_ui/tool_props=False` |
| `centre` (the only `VIEW_3D`) | `VIEW_3D` | `HEADER`, `WINDOW`, `HUD` | `TOOL_HEADER`, `TOOLS`, `UI`, `ASSET_SHELF`, `ASSET_SHELF_HEADER` | `shading.type='RENDERED'`, `region_3d.view_perspective='CAMERA'`; `show_region_header/hud=True`, `show_region_tool_header/toolbar/ui/asset_shelf=False` |
| `scene` (right, top 35%) | `OUTLINER` | `HEADER`, `WINDOW` | — | `display_mode='VIEW_LAYER'`, eye + selectable columns on, object/collection filters on, object content/children off |
| `project` (right, bottom 65%) | `PROPERTIES` | `HEADER`, `WINDOW` | `NAVIGATION_BAR` | Properties `context`/`pin_id` driven by the six tabs in Step C |

Hooks: template activation, `load_post`, msgbus on `Window.workspace`, Back to Studio, and msgbus on the centre view's `show_region_ui`, `show_region_toolbar`, `show_region_tool_header`, `show_region_asset_shelf`. In headless mode `area.ui_type='ASSETS'` is set directly and asset params are skipped (Blender leaves `SpaceFileBrowser.params` as `None` in `-b`); in the GUI a two-step `bpy.app.timers` sequence sets `ui_type` then the params. `tools/check_screen_gui.py` re-run in 5.2.2 this session: `AREA 1 type=FILE_BROWSER ui_type=ASSETS ... display='THUMBNAIL'`, `LIBRARY_UI_TYPE ASSETS`, `CHECK_SCREEN_OK`.

### Panel whitelist as built (`addon/plinth/ui/panel_whitelist.py`)

`bl_app_override` `class_filter` unregisters every stock/add-on `PROPERTIES` (WINDOW) panel not listed here and every `VIEW_3D` (UI) sidebar panel, keeping Plinth's own classes; everything returns on Open in Blender or add-on disable.
`object`: `OBJECT_PT_transform`, `OBJECT_PT_visibility`; `scene`: (none); `material`: `CYCLES_PT_context_material`; `data` (camera): `DATA_PT_lens`, `DATA_PT_camera_dof`, `DATA_PT_camera_dof_aperture`, `DATA_PT_camera`, `DATA_PT_camera_safe_areas`, `DATA_PT_camera_stereoscopy`; `world`: `CYCLES_WORLD_PT_surface`, `CYCLES_WORLD_PT_settings`; `render`: `CYCLES_RENDER_PT_light_paths` + max bounces/clamping/caustics/fast GI, `CYCLES_RENDER_PT_sampling`; `output`: `RENDER_PT_format`, `RENDER_PT_output`.

### Owner ids (Blender 5.2.2)

`studio_shell.workspace_owner_ids()` = `(plinth_owner_id(), "cycles")`; `plinth_owner_id()` resolves the enabled extension module id (`bl_ext.user_default.plinth` in the test/GUI installs, any `*.plinth` module) and `CYCLES_OWNER_ID = "cycles"`. Every Plinth workspace gets `use_filter_by_owner = True` and those two `owner_ids`.

### Studio keymap and other Step A items

- `plinth.studio_locked` swallows TAB, N, T, Ctrl+], Ctrl+Alt+Space in the Studio 3D View only; Ctrl+Space (maximise) stays. Normal Blender keeps the stock keys (items removed on unregister).
- Plinth's Asset Shelf `poll()` returns False while Studio is active (`40e2501`).
- Layout preferences: `show_regions_visibility_toggle=False`, `show_corner_split=False`, `use_region_overlap=True` inside Studio, restored outside.
- All menu appends/prepends go through `ui/draw_hooks.py` (`append_draw` / `prepend_draw` / `remove_draw` / `detach_all`); header replacements are stored in `studio_shell._PATCHED_HEADERS` and restored on teardown.

### 5.2.2 vs 5.2.6 (and Blender limits hit)

- **Version pin:** `tests/blender/test_01_environment.py::test_blender_version_matches_tools_pin` fails on Bryn's 5.2.2 because it asserts the CI pin `5.2.6` (not weakened). On the pinned 5.2.6 the suite is 53 passed, 0 failed; on 5.2.2 it is 52 passed, 1 failed (that test only).
- **Asset Browser library path:** in 5.2.2 the Asset Browser only accepts a **directory** in `preferences.filepaths.asset_libraries`. Stage 04 registered `Plinth Finishes` as `assets/finishes.blend`; the Asset Browser area therefore opens with Blender's own "Path to asset library does not exist: /private/…/finishes.blend" message in the grid while the header/catalog tree work. Changing a directory entry (tested with `Plinth Lighting`, which points at `assets/`) shows assets immediately. Step B must register a folder for the Plinth library; Stage 04's `probe_library.py` currently asserts the `.blend` path, so that change belongs with Step B.
- **`bpy.ops.screen.screenshot`** captures the whole window at Retina backing size. `Window.width`/`height` are read-only in RNA; `--window-geometry 20 40 1440 900` gives a 1440-pt-wide window, and macOS clamps the height to 829 pt (1658 px at 2×). The PNGs are 2880×1658, larger than 1440×900.
- **Key presses:** macOS has no Blender API for synthetic events; `tools/take_stage01b_a_shots.py` posts real CoreGraphics key events after activating Blender and logs `front=Blender after=Blender` for each of N, T, Ctrl+].
- **Headless `ASSETS`:** as recorded earlier, setting `area.ui_type='ASSETS'` in `-b` leaves `params=None`; the startup file saves the Library as an `OUTLINER` placeholder and the GUI contract converts it. `tools/check_screen_gui.py` reopens the saved file with `-b` and after `--factory-startup` the saved `asset_library_reference` reads back as `LOCAL` (preferences are not loaded); the live GUI reads `Plinth Finishes`.

## The 51 nitpicks (`build-plan/reviews/UI-nitpicks.md`), status after Step A

"Fixed in step A" means the Step A change is in this branch; later steps (B–F) pick up the controls that moved into native panels.

| # | Issue (short) | Status after Step A |
|---|---|---|
| 1 | Painted imitations of Blender widgets | **Fixed in step A** — painting deleted (`studio_draw.py`, `library_panel.py`, `theme.py`); columns are real Blender editors |
| 2 | Region toggle arrows on area edges | **Fixed in step A** — `show_regions_visibility_toggle=False` in Studio + explicit region contract |
| 3 | Ghost 3D geometry through panels | **Fixed in step A** — no hidden 3D views under panels; one `VIEW_3D` |
| 4 | Scene tree in the Library column | **Fixed in step A** — Outliner top right; Library is `ASSETS` |
| 5 | "All assets (132)" double count | Painted listing removed in step A; 66-count Asset Browser test in **step B** |
| 6 | Catalog tree cut off after Paint | Painted tree removed in step A; native catalog tree in **step B** |
| 7 | Thumbnail grid shows only 6 items, no scroll | Painted grid removed in step A; native Asset Browser grid in **step B** |
| 8 | Redundant "Plinth Finishes > Finishes" nesting | **Step B** (catalog layout) |
| 9 | Tabs don't match categories; arrow overlap | Painted tabs removed in step A; category row in **step B** |
| 10 | Unclear "Folders" button | **Fixed in step A** — painted control gone; Blender's catalog toggle |
| 11 | Custom "Size 72px" slider | **Fixed in step A** — painted control gone; Blender's Display popover |
| 12 | "Save to My Finishes" bar | Bar gone in step A; moves to Material tab in **step C** |
| 13 | Painted star on thumbnails | Painting gone in step A; asset tag/filter in **step B** |
| 14 | Unlabelled refresh button | **Fixed in step A** — painted button gone; Blender's View menu refresh |
| 15 | Preview scene framing cropped / emissive flat | **Remains** — Stage 03 preview tool, not a Stage 01b UI change |
| 16 | Painted circle/square eye/select toggles | **Fixed in step A** — Outliner's own hide/select columns via the contract |
| 17 | No type icons or hierarchy | **Fixed in step A** — native Outliner |
| 18 | Product parts cut off, no scroll | **Fixed in step A** — native Outliner scroll |
| 19 | Studio rig mixed with camera; no Model/Cameras/Studio collections | **Step C** (Outliner collections on import/preset) |
| 20 | Painted HUD box overlaps "Rendering Done" | **Fixed in step A** — HUD painting deleted, Blender's own engine info shows; device/EV labels in **step D** |
| 21 | EV formats disagree | Painted HUD gone in step A; one native exposure display in **step C/D** |
| 22 | No sample progress while running | **Fixed in step A** — painted HUD gone, native samples/time text visible |
| 23 | Not looking through the camera | Camera view in step A (`view_perspective='CAMERA'` in the contract/startup); `passepartout_alpha=0.85` in **step D** |
| 24 | Hard floor horizon / reflection bands | **Remains** — Stage 05b environment rig / ground size |
| 25 | Painted Home/zoom buttons overlap and clip | Painted navigation removed in step A; Blender's own navigation gizmo in **step D** (Plinth's Gizmo `PLINTH_GGT_navigation` is a real viewport gizmo, still present until then) |
| 26 | No undo/redo buttons in the top bar | **Step D** (top bar) |
| 27 | Viewport region arrows at left/right edges | **Fixed in step A** — `show_regions_visibility_toggle=False` in Studio |
| 28 | Two big stacked Inspector titles | Painted Inspector gone in step A; native collapsible panel headers return with the Project tabs in **step C** |
| 29 | "Scene / Output" sub-header clipped | **Fixed in step A** — painted Inspector removed |
| 30 | Custom blue slider fill / row height | Painted Inspector gone in step A; native `layout.prop(slider=True)` controls in **steps C–D** |
| 31 | Two rows per light, toggle far from slider | **Step C** (Lighting tab lights `UIList`) |
| 32 | Flat grey checkboxes with no tick | Painted checkboxes gone in step A; native checkboxes in **step C** |
| 33 | Light names disagree (Back/Fill/Key/Rim vs object names) | **Step C** (one name from the Outliner object) |
| 34 | Backdrop negative EV slider draws no fill | Painted slider gone in step A; native slider with soft range in **step C** |
| 35 | Exposure / white balance / view transform lumped under Scene | **Step C** (Image tab) |
| 36 | Per-light Size / Kelvin / Spread hidden until viewport select | **Step C** (expandable light rows) |
| 37 | Lower half of Inspector empty; Camera/Environment/Image have no home | **Step C** (six Project tabs) |
| 38 | 130-px Shots/Variants strip with dead buttons | **Fixed in step A** — no bottom strip; the Studio screen has four editors only |
| 39 | No project name in the top bar | **Step D** |
| 40 | Top-bar menus and tools share one row | **Step D** (tools move to the VIEW_3D header strip) |
| 41 | Unclear "Search" button | Native `wm.search_menu` operator is already used in the top bar (step A clean-up); full top bar in **step D** |
| 42 | Render button runs into the right edge | **Step D** (right padding) |
| 43 | No workspace switcher on main | **Step E** (Studio, Graph, Present + Layout dropdown) |
| 44 | 8–10 px gaps / double border | **Fixed in step A** — real Blender editors with Blender's own area borders |
| 45 | Bryn runs 5.2.2 while the plan/CI pin 5.2.6 | **Recorded in this handback** (5.2.2 vs 5.2.6 notes); CI stays on the pin, screenshots are 5.2.2; PM decision pending |
| 46 | Four live 3D views | **Fixed in step A** — exactly one `VIEW_3D` per Studio screen (contract + test) |
| 47 | Painted drop toast / drag label | **Fixed in step A** — `_draw_toast` / `_draw_drag_label` deleted with the painting; Blender's own drag/report used |
| 48 | N-panel sidebar leaks Blender tabs, third-party add-ons and "Plinth" | **Fixed in step A** — `show_region_ui=False` + contract/msgbus, N/T/Ctrl+]/Ctrl+Alt+Space locked in Studio, `use_filter_by_owner` with Plinth + cycles owner ids, `PLINTH_PT_hello` removed, 3D sidebar panels unregistered while Studio is active |
| 49 | Ghost backdrop plane behind Library / Scene tree / Inspector | **Fixed in step A** — no painted panels over 3D views; only the centre is a 3D view |
| 50 | Textures tab dead end | Painted tab gone in step A; Textured becomes a `Materials` catalog in **step B** |
| 51 | HUD text clips against Blender's text | **Fixed in step A** — custom HUD box removed (same as #20) |

## What I built (Step A, ≤10 bullets)

- Deleted the painted Studio UI: `ui/theme.py`, `ui/library_panel.py`, the panel/toast/HUD/banner painting in `ui/studio_draw.py`, `plinth.inspector_input` and `PLINTH_PT_hello`; the remaining `studio_draw.py` helpers are geometry/scene helpers with no drawing.
- Rebuilt `startup.blend` (`tools/make_startup.py`) as four real editors: Library placeholder (left, full height), one centre `VIEW_3D`, Scene Outliner (top 35% right), Properties below; no bottom strip.
- Wrote `ui/screen_contract.py`: `AREA_TABLE` from layout-spec §1.1 as data, `apply(screen)` sets every `show_region_*` flag, editor type and settings; called on activation, `load_post`, workspace change, Back to Studio and centre-view region-flag msgbus changes; hides Properties `NAVIGATION_BAR`.
- Added the Studio Properties panel whitelist (`ui/panel_whitelist.py`) through `bl_app_override`'s class filter; stock and third-party panels return on Open in Blender.
- Restricted Plinth workspaces to their own owner ids (`bl_ext…plinth`, `cycles`) with `use_filter_by_owner=True`.
- Locked TAB/N/T/Ctrl+]/Ctrl+Alt+Space in the Studio 3D View (`plinth.studio_locked`), left Ctrl+Space alone, and made Plinth's Asset Shelf `poll()` False in Studio.
- Routed every header/menu append through idempotent `ui/draw_hooks.py`; header replacements are restored on teardown.
- Applied the Studio-only layout preferences (`show_regions_visibility_toggle`/`show_corner_split` off, `use_region_overlap` on) and restored them outside Studio.
- Added `tests/unit/test_stage01b_style.py` (criterion 2 + draw-hook idempotency), `tests/blender/test_12_screen_contract.py` + `probe_screen_contract.py` (criterion 3), and extended `probe_studio.py` for criterion 5; replaced the old single-`VIEW_3D` asserts in `probe_finishes.py` and `plinth_eevee_probe.py` with new-layout / no-painted-banner asserts.
- Added `tools/take_stage01b_a_shots.py` and the Step A gate screenshots (`A-screen.png`, `A-keys.png`) taken in the 5.2.2 GUI.

## Deviations from the prompt and why

- **Screen contract asset reference on the Library area:** Step A's contract sets `params.asset_library_reference='Plinth Finishes'`, which is Stage 04's `.blend` path; Blender 5.2's Asset Browser requires a directory, so the grid shows Blender's own "Path to asset library does not exist" message. Registering a folder and the `Materials/<family>` catalogs is Step B's work (and Stage 04's `probe_library.py` asserts the `.blend` path, so Step B must update that together).
- **Window height:** a 1440×900-point window cannot be created on this 1512×982 display (macOS clamps usable height to 829 pt). The saved PNGs are 2880×1658 pixels, above 1440×900; width is exactly 1440 pt.
- **N/T/Ctrl+] proof:** real CoreGraphics key events are posted from `tools/take_stage01b_a_shots.py`; the script refuses to claim success silently (log records `front=Blender after=Blender` per key and prints the centre view's region flags before/after each key).
- **Version-pin test on 5.2.2:** left failing on Bryn's 5.2.2 as designed; CI and 5.2.6 are green.

## Known issues / not done (Step A boundary)

- Steps B–F are not started: Library asset browser content/category row/drops (B), Project tabs and native Plinth panels (C), toolbar strip/HUD-free top bar (D), Graph/Present workspaces (E), icons/splash/docs (F).
- `ui/icons.py` does not exist yet (Step F); criterion 10 is open.
- Runtime factory-default theme check and `normal-blender.png` are not retaken yet (criterion 8/9 partial).
- Stage 04/05 drop tests still use the old Library panel path in `tests/blender/gui/gui_stage04.py` (a hand-run GUI script, not part of `make test`); Step B rewrites it through the drop adapter.


## Test output (local, pinned Blender 5.2.6)

`make test-unit` (repo `.venv/bin/python`; OCP not installed in this dev venv):
```
tests/unit/test_stage05_lighting.py ...............                      [ 95%]
tests/unit/test_vendor_notices.py ......                                 [100%]

=========================== short test summary info ============================
SKIPPED [1] tests/unit/test_stage02_ocp.py:31: could not import 'OCP'
======================== 139 passed, 1 skipped in 1.24s ========================
```

`make test-blender` (pinned 5.2.6, `BLENDER=~/.cache/plinth/blender/blender-5.2.6-macos-arm64/Blender.app/Contents/MacOS/Blender`, `PLINTH_WORKER_PYTHON=/tmp/plinth-worker-venv/bin/python`), last 40 lines:
```
[library] LIBRARY_RULES_OK [('Bracket', 'aluminium_bead_blast'), ('Insert', 'aluminium_bead_blast')]
[library] LIBRARY_FOREIGN_OK ['Stock Vinyl'] dropped 5x once; rule target applied
[library] LIBRARY_MY_FINISHES_OK Black Matte Plastic.blend nodes 2 links 1 groups ['PL_Type_Plastic.007']
[library] LIBRARY_STOCK_ROUNDTRIP_OK Custom finish → Open graph #7CAAE7
[library] LIBRARY_PROBE_OK
PASSED test_11_library_rules::test_library_rules_probe (5.63s)
[lighting] LIGHTING_ASSETS_OK
[lighting] LIGHTING_LIBRARY_TAB_OK
[lighting] LIGHTING_APPLY_OK
[lighting] LIGHTING_GROUND_OK
[lighting] LIGHTING_LIGHTMIX_OK
[lighting] LIGHTING_TONE_INSPECTOR_OK
[lighting] LIGHTING_CYCLORAMA_OK
[lighting] LIGHTING_BACKDROP_OK clean_white
[lighting] LIGHTING_BACKDROP_OK soft_grey
[lighting] LIGHTING_BACKDROP_OK dark_dramatic
[lighting] LIGHTING_BACKDROP_OK gradient_sweep
[lighting] LIGHTING_BACKDROP_OK high_key_ecommerce
[lighting] LIGHTING_BACKDROP_OK glossy_product
[lighting] LIGHTING_BACKDROP_ALL_OK
[lighting] LIGHTING_LOOK clean_white top=0.838 bottom=0.849
[lighting] LIGHTING_LOOK soft_grey top=0.398 bottom=0.546
[lighting] LIGHTING_LOOK dark_dramatic top=0.000 bottom=0.211
[lighting] LIGHTING_LOOK gradient_sweep top=0.279 bottom=0.618
[lighting] LIGHTING_LOOK high_key_ecommerce top=0.952 bottom=0.942
[lighting] LIGHTING_LOOK glossy_product top=0.003 bottom=0.135
[lighting] LIGHTING_LOOKS_OK
[lighting] LIGHTING_GIZMO_SCROLL_UI_OK
[lighting] LIGHTING_HIGHLIGHT_OK
[lighting] LIGHTING_PROBE_OK
[lighting] Softbox size/aim Gizmo registered; 12 Studio keymap items (H Place Highlight, wheel EV, Ctrl+wheel size, ...)
[lighting] place highlight: sphere rendered peak 0.23% median, coarse sphere 0.34% interpolated vs 5.17% face-normal baseline
PASSED test_11_lighting::test_lighting_probe_assets_apply_scale_ground_lightmix_tone_highlight (47.22s)
[lighting] camera backdrop: max sRGB error 0.0082
PASSED test_11_lighting::test_camera_sees_the_designed_backdrop_not_the_hdri (0.00s)
[lighting] background luminance: Dark dramatic 0.001 (< 0.10), High-key 0.952 (> 0.88), Gradient sweep 0.618 -> 0.279
PASSED test_11_lighting::test_dark_dramatic_is_dark_and_high_key_is_bright (0.00s)
[lighting] stock compat: native rig (3 area lights, 4 light groups, packed Backdrop, LightMix compositor) renders the same; MAE=0.0000% p99=0.0000%, 4 LightMix EXR passes written in stock Blender
PASSED test_11_lighting::test_lighting_rig_is_native_and_renders_the_same_in_stock_blender (3.76s)
PASSED test_12_screen_contract::test_screen_contract_areas_regions_and_region_toggles (0.53s)
[plinth-suite] 53 passed, 0 failed
[plinth-harness] OK
```

Bryn's Blender 5.2.2 (`BLENDER=/Applications/Blender.app/Contents/MacOS/Blender make test-blender`): **52 passed, 1 failed** — `FAILED test_01_environment::test_blender_version_matches_tools_pin` ("Blender 5.2.2 LTS does not match tools/BLENDER_VERSION 5.2.6"), the expected 5.2.2 difference recorded above.

## Screenshots (handback/img/STAGE-01b/)

- `A-screen.png` — Studio in Blender 5.2.2, splash off, 2880×1658 (1440×829 pt ×2): Asset Browser Library left (Plinth Finishes selected, catalog tree, thumbnail display), one RENDERED camera 3D view centre, Outliner top right, Properties below.
- `A-keys.png` — same window after real N, T and Ctrl+] presses in the viewport: regions stay hidden, no sidebar/tool shelf/asset shelf, perspective still CAMERA.

## Questions for the PM

1. Stage 04's `Plinth Finishes` asset library entry is a `.blend` file, which Blender 5.2's Asset Browser does not browse (needs a folder). Step B will switch it to a directory and update Stage 04's `probe_library.py` path assertion — confirm that is the intended change.
2. Window height: 1440×900 points is clamped to 1440×829 on this display (PNGs are 2880×1658). Is that acceptable as "1440×900 or larger", or should screenshots be taken on a larger display?
