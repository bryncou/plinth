<!-- SPDX-FileCopyrightText: 2026 Plinth contributors -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->

# Plinth design

Stage 01b (21 December 2026 change of direction): Plinth uses **Blender's own out-of-the-box
style**: Blender's default theme, fonts, icons and widgets. There is no custom Plinth theme,
palette or font. Only the **layout** is Plinth's own, arranged for a product-rendering workflow.

## The style rule

1. **Theme: Blender's default, untouched.** No theme XML ships, no `preferences.themes` value is
   set and `preferences.ui_styles` is not changed.
2. **Fonts: Blender's default UI font and mono font.** No font is vendored. `blf` text uses
   Blender's own UI font (font id 0) at sizes derived from `preferences.view.ui_scale` times
   `preferences.system.ui_scale` (`ui/style.py`).
3. **Widgets: Blender's own.** `UILayout` is used the way Blender's own editors use it: `prop`,
   `operator`, `template_list`, `template_icon`, `layout.panel()`, `use_property_split`,
   `use_property_decorate` and normal panel headers. No widget is faked with drawn images.
4. **Icons: Blender's built-in icons first.** Every `icon=` goes through `ui/icons.py`, which
   maps a Plinth concept to a Blender 5.2 built-in icon name or to a `custom:` icon drawn in
   Blender's icon language.
5. **Colours in drawn overlays come from the active theme.** Everything drawn with `gpu`/`blf`
   reads its colours from `bpy.context.preferences.themes[0]` at draw time through
   `ui/style.py` (`wcol_regular`, `wcol_tooltip`, `wcol_progress`, `view_3d.object_active`, ...).
   There are no colour literals in the UI code.
6. **Splash and wordmark** follow the same rule: Blender's default dark grey background,
   Blender's UI font, self-made, no third-party logos or names.

## Layout

- **Top bar:** Plinth wordmark, project name, save, Import; on the right the workspace dropdown
  and a Render button.
- **Toolbar strip** above the viewport: task buttons (Import, Add light, Place highlight, Frame
  product, Apply preset, Open graph), right-click to tick which show; per-workspace defaults.
- **Left, floating over the viewport:** a narrow rail of icon buttons (Finishes, Lighting,
  Backdrops, Textures, Scene) and a library card.
- **Centre:** the live Cycles view with part callouts and the HUD (top right).
- **Right, docked:** Properties for the selection (header row, main fields, Settings,
  collapsed Advanced, Open graph).
- **Viewport buttons:** undo/redo bottom left, zoom in/zoom out/frame all bottom right as
  `GIZMO_GT_button_2d` gizmo groups.
- **Shots and Variants card** at the bottom centre.
- **Graph** workspace: Blender's own Shader Editor on the active part's finish, with the same
  Properties panel and a small live preview.

## Splash

Plinth Studio's splash is self-made by `tools/make_splash.py` and lives in the app template as
`splash.png` (501x250, 1x) and `splash_2x.png` (1002x500, 2x), mirrored in `app_template/`:

- background: Blender's default dark splash grey, read from Blender's own bundled splash image
  (falling back to the active theme's widget background), never a colour literal;
- wordmark: `assets/icons/wordmark.png` — the word "Plinth" in Blender's built-in UI font;
- product: one Cycles render of the template's sample product, pushed to the right.

Blender's own splash is not overridden with any API: an app template's `splash.png` replaces
Blender's splash for that template only, so stock Blender keeps its own splash.

## Icon table

Every icon choice is made in `addon/plinth/ui/icons.py`. Built-in names come from Blender 5.2's
icon set (`bpy.types.UILayout.bl_rna.functions["label"].parameters["icon"].enum_items`).

| Plinth concept | Icon (Blender built-in or `custom:`) |
|---|---|
| app | `FILE_NEW` |
| wordmark | `custom:wordmark` |
| open_in_blender | `BLENDER` |
| back_to_studio | `HOME` |
| open_studio | `FILE_NEW` |
| open_blend | `FILE_FOLDER` |
| open_blend_label | `FILE` |
| save | `FILE_TICK` |
| save_as | `FILE_TICK` |
| save_package | `FILE_TICK` |
| import | `IMPORT` |
| render | `RENDER_STILL` |
| search | `VIEWZOOM` |
| warning | `ERROR` |
| switch_to_cycles | `ERROR` |
| info | `INFO` |
| none | `NONE` |
| select | `RESTRICT_SELECT_OFF` |
| move | `OBJECT_ORIGIN` |
| place_highlight | `LIGHT_SUN` |
| frame_all | `ZOOM_ALL` |
| frame | `HOME` |
| zoom_in | `ZOOM_IN` |
| zoom_out | `ZOOM_OUT` |
| undo | `LOOP_BACK` |
| redo | `LOOP_FORWARDS` |
| toggle_callouts | `HIDE_ON` |
| open_graph | `NODETREE` |
| add_light | `LIGHT` |
| apply_preset | `PRESET` |
| workspace | `WORKSPACE` |
| workspace_setup | `IMPORT` |
| workspace_finishes | `MATERIAL` |
| workspace_lighting | `LIGHT_SUN` |
| workspace_output | `RENDER_STILL` |
| workspace_graph | `NODETREE` |
| workspace_save_layout | `DUPLICATE` |
| workspace_update_layout | `FILE_REFRESH` |
| rail_finishes | `MATERIAL` |
| rail_lighting | `LIGHT_SUN` |
| rail_backdrops | `WORLD` |
| rail_textures | `TEXTURE` |
| rail_scene | `OUTLINER` |
| library | `ASSET_MANAGER` |
| family_plastic | `COLORSET_03_VEC` |
| family_metal | `COLORSET_02_VEC` |
| family_paint | `COLORSET_01_VEC` |
| family_glass | `COLORSET_05_VEC` |
| family_wood | `COLORSET_08_VEC` |
| family_fabric | `COLORSET_06_VEC` |
| family_rubber | `COLORSET_04_VEC` |
| family_emissive | `COLORSET_07_VEC` |
| family_other | `COLORSET_09_VEC` |
| part | `MESH_CUBE` |
| light | `LIGHT` |
| scene | `SCENE` |
| advanced | `PREFERENCES` |
| finished | `CHECKMARK` |
| rule_set_active | `CHECKMARK` |
| rule_set_inactive | `NONE` |
| preset | `PRESET` |
| preset_new | `PRESET_NEW` |
| export | `EXPORT` |
| rule_enabled | `CHECKBOX_HLT` |
| rule_disabled | `CHECKBOX_DEHLT` |
| remove | `X` |
| add | `ADD` |
| apply_rules | `FILE_REFRESH` |
| locked | `LOCKED` |
| unlocked | `UNLOCKED` |
| worker | `IMPORT` |
| worker_ready | `CHECKMARK` |
| worker_missing | `ERROR` |
| install_worker | `FILE_REFRESH` |
| gizmo_undo | `LOOP_BACK` |
| gizmo_redo | `LOOP_FORWARDS` |
| gizmo_zoom_in | `ZOOM_IN` |
| gizmo_zoom_out | `ZOOM_OUT` |
| gizmo_frame_all | `HOME` |

### Custom icons

| Icon | Files | Built from | Licence | Why no built-in icon fits |
|---|---|---|---|---|
| `custom:wordmark` | `assets/icons/wordmark.png` | Self-made: the word "Plinth" set in Blender's own UI font (Bfont Regular), drawn in Blender's default light icon colour | GPL-3.0-or-later (self-made) | Blender's icon set has no Plinth wordmark; the top bar needs the product name as an icon. |

`bpy.utils.previews` icons do not follow the theme's icon colour, so custom icons are drawn in
Blender's default light icon colour so they match the default theme (recorded as a limit in the
Stage 01b handback).
