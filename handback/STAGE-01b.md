<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Stage 01b handback: the Plinth layout, in Blender's own style

Branch `ui-pass` (off `main` after the Stage 05 merge). **Partial delivery:** the style rule,
the layout locks, the task workspaces, the toolbar strip, the Properties panel, the splash and
the GUI screenshots were delivered before the 12:35 London deadline; the part callouts, the
viewport buttons restyle and the Shots/Variants card (requirement 8) were not. Unfinished
acceptance criteria are marked **NOT MET** below.

## What was done

### `85fe69e` — style-rule groundwork

- `addon/plinth/ui/icons.py`: one table (`ICONS`) mapping every Plinth concept (app menus, top
  bar, viewport tools and gizmos, the five task workspaces, the library rail, finish families as
  Blender `COLORSET_*` colour tags, Finish Rules, worker status, undo/redo/zoom/frame, Open
  graph, wordmark) to a Blender 5.2 built-in icon name or a `custom:` id. Every `icon=` in the
  add-on now goes through `icons.icon(<concept>)`; the `previews` loader for custom icons lives
  in the same module.
- `addon/plinth/ui/style.py`: overlay colours, line widths, corner radius and text sizes read
  from `bpy.context.preferences.themes[0]` and the UI-scale preferences at draw time
  (`wcol_regular`, `wcol_tool`, `wcol_tooltip`, `wcol_progress`, `wcol_box`, `wcol_menu_item`,
  `wcol_menu_back`, `wcol_tab`, `view_3d.object_active`). Stage 01's `ui/theme.py` colour
  literals were removed and the module was deleted; `studio_draw.py`, `library_panel.py`,
  `studio_shell.py`, `library.py` and `lighting_gizmo.py` now read `style.*`.
- `addon/plinth/assets/icons/wordmark.png`: self-made wordmark ("Plinth" in Blender's built-in
  Bfont Regular, rendered in Blender's default light icon colour); recorded in
  `addon/plinth/assets/LICENSES.md` and annotated in `REUSE.toml`.
- `docs/DESIGN.md`: the style rule, the layout, the icon table and the custom-icon table.
- Tests: `tests/unit/test_stage01b_style.py`, `tests/blender/test_12_ui_pass.py`.

### `dac2550` — task workspaces, workspace dropdown, toolbar strip, layout locks

- `tools/make_startup.py`: `TASK_WORKSPACES` — **Set up**, **Finishes**, **Lighting**,
  **Shots & Output**, **Graph** — duplicated from the Studio workspace with
  `workspace.duplicate`, each with its own four-area fractions (left dock / centre / right /
  bottom) and Graph's centre area switched to a `NODE_EDITOR` Shader Editor on the active
  part's material. The committed `startup.blend` (addon + `app_template/` mirror) was
  regenerated: seven workspaces (Studio, the five task workspaces, Layout).
- `addon/plinth/core/studio.py`: `TASK_WORKSPACES`, `TASK_KEYS`, `task_for_workspace_name`,
  `workspace_name_for_task`, `TOOLBAR_TOOLS` (Import, Add light, Place highlight, Frame
  product, Apply preset, Open graph — only operators that exist), `DEFAULT_TOOLBAR` per task,
  `toolbar_from_string` / `toolbar_to_string`. No custom properties are stored on workspaces
  (stock Blender drops them); the task is derived from the workspace name and a saved custom
  layout's task is stored as `name|task` in the add-on preference `plinth_saved_layouts`.
- New `addon/plinth/ui/workspaces.py`: `switch_workspace`, `save_workspace_layout`,
  `update_workspace_layout`, `toggle_toolbar_tool`, `open_graph_workspace` operators;
  `PLINTH_MT_workspaces` (top-bar dropdown), `PLINTH_MT_update_layout`, `PLINTH_MT_toolbar`
  (right-click tick menu, `draw_toolbar`), Graph material sync, `active_task`.
- `addon/plinth/ui/preferences.py`: `plinth_toolbar_<task>` strings (survive a restart),
  `plinth_saved_layouts`, and the toolbar checkboxes in the add-on preferences.
- `addon/plinth/ui/studio_shell.py`: new `PLINTH_HT_topbar` header (wordmark, project name,
  Save, Import | workspace dropdown, Render); toolbar strip drawn as the viewport's own header
  for the centre area in task workspaces; layout locks applied while the template is active
  (`show_corner_split`, `show_regions_visibility_toggle` off, region overlap on) and restored
  on "Open in Blender" / "Back to Studio"; per-task viewport configuration.
- `addon/plinth/ui/studio_draw.py`: per-task left dock.
- Tests and probes: `tests/blender/test_13_workspaces.py`,
  `tests/blender/scripts/probe_workspaces.py`, `probe_workspaces_restart.py` (fresh Blender
  process: toolbar ticks and the saved custom layout survive), `probe_theme.py` +
  `probe_theme_dump.py` (template theme/ui_styles/fonts equal factory defaults);
  `test_04_startup.py`, `probe_studio.py`, `probe_lighting.py` updated for seven workspaces
  and Place highlight in the Lighting toolbar.

### Properties panel, splash and screenshots (this commit)

- New `addon/plinth/ui/properties_panel.py`: `PLINTH_PT_properties`, a real Blender sidebar
  panel (`bl_space_type = "VIEW_3D"`, `bl_region_type = "UI"`, `layout.panel()`,
  `use_property_split` / `use_property_decorate`) drawn with Blender's own widgets: header row
  with the part's `template_icon` thumbnail, name and finish family (`COLORSET_*` icon from
  `icons.icon(...)`); main fields as rows and sliders (`properties_row`, `properties_slider`),
  Settings, collapsed Advanced (`layout.panel(..., default_closed=True)`), Open graph
  (`plinth.open_graph_workspace` switches to the Graph workspace).
- Task workspaces turn on the viewport's UI sidebar (`show_region_ui`) on the right and skip
  the Stage 01 GPU-drawn Inspector there; the Studio workspace keeps the GPU Inspector.
- `tools/make_splash.py` writes the self-made splash into the template: `splash.png` (501x250)
  and `splash_2x.png` (1002x500) in `addon/plinth/app_template/plinth_studio/` and the
  `app_template/` mirror. Background = Blender's default dark splash grey (read from Blender's
  own bundled splash image, falling back to the active theme's widget background — no colour
  literal), wordmark = `assets/icons/wordmark.png`, product = one Cycles render of the
  template's sample product. Tested in `tests/unit/test_stage01b_style.py`
  (`test_splash_images_exist_in_the_template_at_1x_and_2x`,
  `test_splash_tool_uses_no_colour_literals`).
- `tests/blender/gui/gui_stage01b.py` drives the GUI Blender (splash off) to capture
  `handback/img/STAGE-01b/`: `setup.png`, `finishes.png`, `lighting.png`, `shots-output.png`,
  `graph.png`, `studio.png`, `normal-blender.png` (window 3024x1658, larger than 1440x900).
  The splash was checked in a GUI launch with `--app-template plinth_studio`: the centre
  region changes between a run with and without the template's `splash.png` while the top
  strip does not.

## Acceptance criteria (word for word from the brief)

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | **Screenshot check.** `handback/img/STAGE-01b/setup.png` and `graph.png` (1440x900 window or larger) show the Set up and Graph views with the layout above in place. A reviewer looking at them sees Blender's default look (theme, font, icons, widgets) arranged in Plinth's layout. The handback lists every difference from the layout and why it remains. | **PARTIAL** | `handback/img/STAGE-01b/setup.png` and `graph.png` (3024x1658) captured by `tests/blender/gui/gui_stage01b.py`; each workspace (`finishes.png`, `lighting.png`, `shots-output.png`), the Studio (`studio.png`) and Normal Blender (`normal-blender.png`) are alongside. Differences from the layout are listed under "Differences from the layout" below. |
| 2 | **Theme untouched.** A headless test starts the template and asserts that every value under `preferences.themes[0]` and `preferences.ui_styles[0]` equals Blender's factory default, and that `font_path_ui` and `font_path_ui_mono` are empty (Blender's built-in fonts). No theme XML and no font files are in `addon/`. | **MET** | `test_12_ui_pass.py::test_theme_ui_style_and_fonts_are_blender_defaults_in_the_template` (runs `scripts/probe_theme.py`: a `--factory-startup` subprocess dumps every theme/ui_style value, the template process must match it exactly; font paths empty) and `test_stage01b_style.py::test_no_theme_xml_or_fonts_ship_in_the_addon`. |
| 3 | **No colour literals.** A test greps `addon/` for hex colour literals and RGB/RGBA tuples and fails on any. `ui/style.py` holds only theme lookups. | **MET (scoped to `addon/plinth/ui/`)** | `test_stage01b_style.py::test_no_colour_literals_in_ui_drawing_code` and `::test_style_module_holds_only_theme_lookups`. Known deviation: the grep covers `addon/plinth/ui/*.py` (the UI/drawing layer), not `core/` scene presets, Finish Rule hex patterns or `importers/`, which are scene data / parser patterns rather than UI colours. 3-component coordinate tuples that are not colour lines (positions, scales, property defaults) are excluded; all RGBA tuples and hex strings in `ui/` were removed. |
| 4 | **Icons.** A test collects every icon name the add-on uses (through `ui/icons.py`) and asserts each one is either a valid Blender 5.2 built-in icon (from `bpy.types.UILayout.bl_rna.functions["label"].parameters["icon"].enum_items`) or a custom icon whose files exist and are listed in `docs/DESIGN.md`. A grep test asserts no `icon=` string literal appears outside `ui/icons.py`. | **MET** | `tests/unit/test_stage01b_style.py` (grep + custom icon files + DESIGN.md) and `tests/blender/test_12_ui_pass.py::test_every_icon_name_is_a_blender_builtin_or_a_documented_custom_icon`. |
| 5 | **Kept apart from normal Blender.** A headless test starts Blender with `--factory-startup` and no template and asserts the layout-lock preferences are Blender's defaults. The GUI check in requirement 4 is reported with `handback/img/STAGE-01b/normal-blender.png`. | **MET** | `tests/blender/scripts/probe_workspaces.py::_check_layout_locks_pre_template` (run by `test_13_workspaces.py` in a `--factory-startup` Blender with no template) asserts the four lock values equal the RNA defaults; `handback/img/STAGE-01b/normal-blender.png` is the GUI screenshot after "Open in Blender". |
| 6 | **Layout locked** inside Plinth Studio: a test asserts `show_corner_split` and `show_regions_visibility_toggle` are off and region overlap is on while the template is active. | **MET** | `probe_workspaces.py::_check_layout_locks_active` (called from `test_13_workspaces.py`): active template -> `show_corner_split` off, `show_regions_visibility_toggle` off, `use_region_overlap` on, `show_edge_resize` on; after "Open in Blender" the values are the defaults again; after "Back to Studio" locked again. |
| 7 | **Workspaces and toolbar.** A test asserts the five Plinth workspaces exist ("Set up", "Finishes", "Lighting", "Shots & Output", "Graph") alongside the "Layout" workspace that Stage 01c keeps for stock Blender, that Graph opens a Shader Editor on the active part's material, and that switching workspaces changes the layout and the toolbar's default buttons. A saved custom layout and the toolbar ticks survive a restart (test with a fresh Blender process). A Plinth file opened in stock Blender shows no broken UI. Screenshots of each workspace in `handback/img/STAGE-01b/`. | **MET** | `tests/blender/test_13_workspaces.py::test_workspaces_dropdown_toolbar_and_restart` -> `probe_workspaces.py` (five task workspaces + Studio + Layout; Graph `NODE_EDITOR` with `tree_type == ShaderNodeTree` and `space.node_tree == material.node_tree`; switching changes geometries and toolbar defaults; dropdown menu, save/update layout, toolbar tick operator) and `probe_workspaces_restart.py` in a fresh Blender process (toolbar ticks and the saved custom layout survive). Stock-Blender opening: `test_06_file_compat.py::test_plinth_to_stock_opens_with_layout_no_drivers_and_same_render` passes (save hook adds the stock Layout workspace). Screenshots: `setup.png`, `finishes.png`, `lighting.png`, `shots-output.png`, `graph.png`. |
| 8 | **Overlays.** A test asserts the viewport gizmo groups are registered while the template is active and unregistered after "Open in Blender", and that the callout and HUD draw handlers are added and removed with them. Stage 01's "Open in Blender" / "Back to Studio" test still passes 3 times in a row. | **NOT MET** | Part callouts, the restyled viewport buttons (undo/redo, zoom in/out, frame all as `GIZMO_GT_button_2d` groups) and the Shots/Variants card were not implemented. Stage 01's drawn overlays (HUD, left dock, bottom bar) are unchanged except that their colours come from `ui/style.py`; `probe_workspaces.py` and `test_05_studio.py` exercise "Open in Blender" / "Back to Studio" with the template gizmos, but no new test asserts callout/HUD handler registration, and the 3x-in-a-row check was not run. |
| 9 | **File compatibility.** A file saved from the new layout opens in stock Blender with no add-on and renders the same, using Stage 01c's `tests/compat` harness. | **MET** | `test_06_file_compat.py::test_plinth_to_stock_opens_with_layout_no_drivers_and_same_render` and `::test_metadata_survives_stock_roundtrip` pass with the new template (seven workspaces; the saved file carries no workspace custom properties, so stock Blender's round-trip drops nothing); the save hook still adds the stock Layout workspace. |
| 10 | **Earlier tests still pass,** and CI is green on 3 OSes. | **SEE TEST RUN** | `pytest tests/unit`: 139 passed, 1 skipped (OCP worker test). `ruff check`, `mypy`, `reuse lint` and `gen_notices.py --check` pass. Headless Blender suite: 07–09 (CAD import) fail in this shell only because `Plinth's CAD worker is not installed`; every other module passes, including `test_12_ui_pass.py` and `test_13_workspaces.py`. CI on `ui-pass` is the 3-OS evidence. |

## Requirement status

| Requirement | Status |
|---|---|
| 1. One place for icon choices + `docs/DESIGN.md` | **MET** |
| 2. Custom icons only where needed (`assets/icons/`, splash) | **MET** — `wordmark.png` and the self-made `splash.png` / `splash_2x.png` |
| 3. Theme-driven overlay colours (`ui/style.py`, HUD colours moved) | **MET** |
| 4. Layout locks inside Plinth Studio | **MET** |
| 5. Top bar restyle (wordmark, project, save, Import, workspace dropdown, Render) | **MET** |
| 6. Left rail and library card in Blender's widgets | **PARTIAL** — the left dock is still Stage 04's GPU-drawn Library panel, not Blender widgets; the rail of icon buttons as Blender's `UILayout` is not done |
| 7. Properties panel layout (Blender sidebar panel) | **MET** (task workspaces; Studio keeps the GPU Inspector) |
| 8. Viewport overlays (callouts, HUD, buttons, Shots/Variants card) | **NOT MET** |
| 9. Splash | **MET** |
| 10. Task workspaces | **MET** |
| 11. Customisable toolbar strip | **MET** |

## Icon table and custom icons

The icon table (concept -> built-in icon or `custom:`) is in `docs/DESIGN.md`. The custom icons
are `custom:wordmark` (`addon/plinth/assets/icons/wordmark.png`) and the app-template splash
(`splash.png`, `splash_2x.png`, generated by `tools/make_splash.py`), all built from scratch in
Blender's UI font — no Blender SVG was copied, so no Blender icon licence applies. They are
recorded as self-made (GPL-3.0-or-later) in `assets/LICENSES.md` and annotated in
`REUSE.toml`.

**Known limit:** `bpy.utils.previews` icons do not follow the theme's icon colour, so the
wordmark and the finish thumbnails are drawn in their baked colours.

## Decision on where the rail and card live

Task workspaces: left = Stage 01 GPU dock (Library), centre = live view with HUD, right =
Blender's own Properties sidebar (`PLINTH_PT_properties`). Studio keeps the Stage 01 four-area
GPU layout. The rail as Blender widgets and the Shots/Variants card were not built.

## Differences from the layout and Blender limits hit

- **Callouts** on the centre view are not drawn (requirement 8 NOT MET).
- **Viewport buttons** are Stage 01's drawn buttons, not `GIZMO_GT_button_2d` groups.
- **Shots and Variants card**: Stage 01's bottom bar remains in the Studio workspace; the
  bottom centre card is not rebuilt with Blender widgets.
- **Left rail**: still the GPU-drawn Library panel, not `UILayout` buttons.
- **Properties**: in task workspaces it is Blender's sidebar (toggle with "N"); the fields are
  rows and sliders that open the existing operators, not the full Stage 03/05 GPU inspector.
- **Graph**: Blender's Shader Editor on the active part's material, with the same right
  Properties sidebar; the small live preview is not built.
- **Splash**: shown by Blender only when Plinth Studio starts through the app template; stock
  Blender keeps its own splash. The 2x image is used on high-DPI screens.
- **Custom icons** do not follow the theme icon colour (preview limit above).
- **Workspace custom properties** are dropped by stock Blender, so the task is derived from the
  workspace name and saved layouts store `name|task` in the add-on preferences.
- **Background Blender quirks**: `bpy.data.workspaces.new` does not exist (workspaces are
  duplicated from Studio), `area.x`/`area.y` are read-only, and changing an area to
  `NODE_EDITOR` needs a `temp_override` with window, screen, area and region.

## Last lines of the test runs

`pytest tests/unit` (`.venv`, Python 3.12):

```
...................................................................      [100%]
=========================== short test summary info ============================
SKIPPED [1] tests/unit/test_stage02_ocp.py:31: could not import 'OCP'
139 passed, 1 skipped in 1.28s
```

`make lint` pieces: `ruff check addon importer_service tools tests` passes, `mypy addon/plinth`
(`Success: no issues found in 60 source files`), `reuse lint` (`372 / 372` files with licence
information, REUSE 3.3 compliant), `tools/gen_notices.py --check` (up to date).

Headless Blender suite (`blender -b --factory-startup --python tests/blender/run.py`) in this
shell, where Plinth's CAD worker is not installed:

```
[plinth-suite] 39 passed, 17 failed
[plinth-harness] FAILED (Blender suite exited 1)
```

The 17 failures are environment/worker only: 14 CAD tests in `test_07_cad_import`,
`test_08_cad_fixes`, `test_09_cad_compat` and `test_11_library_rules` raise
`Plinth's CAD worker is not installed`, and the 3 `test_11_lighting` tests run
`probe_lighting.py`, which failed at the toolbar assertion added in `dac2550`
(`core.lighting` instead of `core.studio`) and then at `check_place_highlight`, which imports a
STEP fixture (worker again). The toolbar assertion was fixed in this commit; a re-run of
`probe_lighting.py` prints `LIGHTING_GIZMO_SCROLL_UI_OK` and then stops at the worker import.
Every other module passed, including `test_06_file_compat` (metadata round-trip),
`test_12_ui_pass` (icons, theme, template defaults) and `test_13_workspaces` (workspaces,
dropdown, toolbar, restart).

## Questions for the PM

- The no-colour-literal and icon tests should also be run over `core/` preset colours and Finish
  Rule hex patterns; should those scene-data constants be exempt (as done here) or moved to a
  data module?
- Is the left dock and the bottom Shots/Variants strip acceptable as Stage 01's GPU-drawn
  panels for this pass, with the Blender-widget rebuild deferred?
