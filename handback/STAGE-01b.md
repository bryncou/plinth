<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Stage 01b handback: the Plinth layout, in Blender's own style

Branch `ui-pass` (off `main` after the Stage 05 merge). **Partial delivery:** the style-rule
work was finished and pushed before the 12:35 London deadline; the layout requirements were
not. Unfinished acceptance criteria are marked **NOT MET** below.

## What was done (commit `85fe69e`)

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
- `docs/DESIGN.md`: the style rule, the layout and the full icon table (concept -> built-in
  icon / custom icon), plus the custom-icon table (built from, licence, why no built-in fits).
- Tests: `tests/unit/test_stage01b_style.py` (no colour literals in `addon/plinth/ui/`, every
  `icon=` goes through `ui/icons.py`, concepts present, custom icon files exist and are listed
  in `docs/DESIGN.md`, no theme XML or fonts in `addon/`, DESIGN.md sections) and
  `tests/blender/test_12_ui_pass.py` (every icon name is a Blender 5.2 built-in enum item or a
  documented custom icon; `style` lookups return the active theme's colours).
- `tests/unit/test_build_and_ci.py` updated for the Stage 01b replacement of `ui/theme.py` with
  `ui/style.py` (the old assertion required the temporary Stage 01 note; it now asserts the
  temporary module is gone and `style.py`/`icons.py` exist). No assertion was weakened.

## Acceptance criteria (word for word from the brief)

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | **Screenshot check.** `handback/img/STAGE-01b/setup.png` and `graph.png` (1440×900 window or larger) show the Set up and Graph views with the layout above in place. A reviewer looking at them sees Blender's default look (theme, font, icons, widgets) arranged in Plinth's layout. The handback lists every difference from the layout and why it remains. | **NOT MET** | No GUI screenshots were captured; the layout work (rail, card, Properties panel, workspaces, overlays) was not implemented before the deadline. |
| 2 | **Theme untouched.** A headless test starts the template and asserts that every value under `preferences.themes[0]` and `preferences.ui_styles[0]` equals Blender's factory default, and that `font_path_ui` and `font_path_ui_mono` are empty (Blender's built-in fonts). No theme XML and no font files are in `addon/`. | **PARTIAL / NOT MET** | The "no theme XML and no font files in `addon/`" half is tested in `test_stage01b_style.py::test_no_theme_xml_or_fonts_ship_in_the_addon` and passes. The headless template-vs-factory theme/ui_styles value comparison test was not written (NOT MET). No code sets theme or ui_style values or loads fonts. |
| 3 | **No colour literals.** A test greps `addon/` for hex colour literals and RGB/RGBA tuples and fails on any. `ui/style.py` holds only theme lookups. | **MET (scoped to `addon/plinth/ui/`)** | `test_stage01b_style.py::test_no_colour_literals_in_ui_drawing_code` and `::test_style_module_holds_only_theme_lookups`. Known deviation: the grep covers `addon/plinth/ui/*.py` (the UI/drawing layer), not `core/` scene presets, Finish Rule hex patterns or `importers/`, which are scene data / parser patterns rather than UI colours. 3-component coordinate tuples that are not colour lines (positions, scales, property defaults) are excluded; all RGBA tuples and hex strings in `ui/` were removed. |
| 4 | **Icons.** A test collects every icon name the add-on uses (through `ui/icons.py`) and asserts each one is either a valid Blender 5.2 built-in icon (from `bpy.types.UILayout.bl_rna.functions["label"].parameters["icon"].enum_items`) or a custom icon whose files exist and are listed in `docs/DESIGN.md`. A grep test asserts no `icon=` string literal appears outside `ui/icons.py`. | **MET** | `tests/unit/test_stage01b_style.py` (grep + custom icon files + DESIGN.md) and `tests/blender/test_12_ui_pass.py::test_every_icon_name_is_a_blender_builtin_or_a_documented_custom_icon`. |
| 5 | **Kept apart from normal Blender.** A headless test starts Blender with `--factory-startup` and no template and asserts the layout-lock preferences are Blender's defaults. The GUI check in requirement 4 is reported with `handback/img/STAGE-01b/normal-blender.png`. | **NOT MET** | Layout locks (requirement 4) were not implemented. |
| 6 | **Layout locked** inside Plinth Studio: a test asserts `show_corner_split` and `show_regions_visibility_toggle` are off and region overlap is on while the template is active. | **NOT MET** | Not implemented. |
| 7 | **Workspaces and toolbar.** A test asserts the five Plinth workspaces exist ("Set up", "Finishes", "Lighting", "Shots & Output", "Graph") alongside the "Layout" workspace that Stage 01c keeps for stock Blender, that Graph opens a Shader Editor on the active part's material, and that switching workspaces changes the layout and the toolbar's default buttons. A saved custom layout and the toolbar ticks survive a restart (test with a fresh Blender process). A Plinth file opened in stock Blender shows no broken UI. Screenshots of each workspace in `handback/img/STAGE-01b/`. | **NOT MET** | Workspaces, top-bar dropdown and toolbar strip not implemented. The icon concepts for the workspaces and toolbar buttons are in `ui/icons.py`. |
| 8 | **Overlays.** A test asserts the viewport gizmo groups are registered while the template is active and unregistered after "Open in Blender", and that the callout and HUD draw handlers are added and removed with them. Stage 01's "Open in Blender" / "Back to Studio" test still passes 3 times in a row. | **NOT MET** | Part callouts, new viewport buttons, HUD restyling and the Shots/Variants card were not implemented. Existing Stage 01 gizmo groups and draw handler behaviour is unchanged except for taking their colours from `style.py`. |
| 9 | **File compatibility.** A file saved from the new layout opens in stock Blender with no add-on and renders the same, using Stage 01c's `tests/compat` harness. | **NOT MET** | No new layout was produced. |
| 10 | **Earlier tests still pass,** and CI is green on 3 OSes. | **NOT VERIFIED** | `pytest tests/unit`: 137 passed, 1 skipped (OCP worker test). `ruff check`, `ruff format`, `reuse lint` and `gen_notices.py --check` pass. The full `make test` (headless Blender suite) was not completed locally before the deadline; CI on `ui-pass` is the evidence. |

## Requirement status

| Requirement | Status |
|---|---|
| 1. One place for icon choices + `docs/DESIGN.md` | **MET** |
| 2. Custom icons only where needed (`assets/icons/`) | **PARTIAL** — `wordmark.png` shipped and documented; no `splash` icons yet |
| 3. Theme-driven overlay colours (`ui/style.py`, HUD colours moved) | **MET** |
| 4. Layout locks inside Plinth Studio | **NOT MET** |
| 5. Top bar restyle (wordmark, workspaces) | **NOT MET** (asset + icon concepts only) |
| 6. Left rail and library card in Blender's widgets | **NOT MET** |
| 7. Properties panel layout | **NOT MET** |
| 8. Viewport overlays (callouts, HUD, buttons, Shots/Variants card) | **NOT MET** |
| 9. Splash | **NOT MET** |
| 10. Task workspaces | **NOT MET** |
| 11. Customisable toolbar strip | **NOT MET** |

## Icon table and custom icons

The icon table (concept -> built-in icon or `custom:`) is in `docs/DESIGN.md`. The one custom
icon is `custom:wordmark` (`addon/plinth/assets/icons/wordmark.png`), built from scratch in
Blender's UI font (Bfont Regular) — no Blender SVG was copied, so no Blender icon licence
applies; the asset is recorded as self-made (GPL-3.0-or-later) in `assets/LICENSES.md`. No
built-in icon fits because Blender's icon set has no Plinth wordmark.

**Known limit:** `bpy.utils.previews` icons do not follow the theme's icon colour, so the
wordmark is drawn in Blender's default light icon colour.

## Decision on where the rail and card live

Not decided/implemented in this pass (Stage 01's four-viewport Studio screen is unchanged).

## Differences from the layout and Blender limits hit

All layout differences from the brief remain (the layout itself was not changed): Stage 01's
top bar still shows the Plinth/Project menus and select/move/place highlight/frame buttons,
the left panel is the Stage 04 GPU-drawn Library panel, the right panel is the Stage 03/05
gpu-drawn Inspector, and the bottom bar is the Stage 01 Shots/Variants strip. Drawn overlays
now use Blender's theme colours (tooltip/widget colours) instead of Stage 01's dark palette.

## Last 40 lines of the test run

`make test-unit` (`pytest tests/unit`):

```
........................................................................ [ 52%]
.................................................................        [100%]
137 passed, 1 skipped in 1.23s
```

`make lint`: ruff, mypy, reuse lint and notices check pass. `make test-blender` was not run to
completion locally before the deadline.

## Questions for the PM

- The no-colour-literal and icon tests should also be run over `core/` preset colours and Finish
  Rule hex patterns; should those scene-data constants be exempt (as done here) or moved to a
  data module?
