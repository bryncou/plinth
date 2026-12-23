# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Choose What Shows: the panel, its properties and the saved choice file.

The choices live in a JSON file in Plinth's config folder rather than add-on preferences:
Studio changes some Blender preferences temporarily for its layout, and saving preferences
would make those changes permanent. The values are cached in this module and read through
``wm.plinth_ui.show``, so they also survive opening another project.
"""

from __future__ import annotations

from typing import Any

import bpy

from ..core import screen_choices as core

_CACHE: dict[str, bool] | None = None


def _path():
    from . import library

    return library.config_dir() / core.FILENAME


def choices(*, reload: bool = False) -> dict[str, bool]:
    """The current choices, loaded once from the file and kept for the session."""
    global _CACHE
    if _CACHE is None or reload:
        text = ""
        try:
            path = _path()
            if path.is_file():
                text = path.read_text(encoding="utf-8")
        except Exception:  # noqa: BLE001 - a damaged or unreadable file falls back to defaults
            text = ""
        _CACHE = core.load(text)
    return _CACHE


def choice(key: str) -> bool:
    """One choice's current value, defaulting safely for an unknown key."""
    values = choices()
    value = values.get(key, core.DEFAULTS.get(key, False))
    return value if isinstance(value, bool) else bool(core.DEFAULTS.get(key, False))


def _write() -> None:
    """Save the choices; a failed write keeps the session choice and never raises."""
    try:
        path = _path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(core.dump(choices()), encoding="utf-8")
    except Exception:  # noqa: BLE001 - keep the choice for this session
        pass


def _studio_library_spaces() -> list[Any]:
    spaces: list[Any] = []
    try:
        for window in bpy.context.window_manager.windows:
            screen = getattr(window, "screen", None)
            if screen is None:
                continue
            for area in screen.areas:
                if getattr(area, "type", "") != "FILE_BROWSER":
                    continue
                space = getattr(area.spaces, "active", None)
                # Not an open or save dialog: only the Asset Browser is the Library.
                if space is not None and getattr(space, "browse_mode", "") == "ASSETS":
                    spaces.append(space)
    except Exception:  # noqa: BLE001
        pass
    return spaces


def _set_folders_visible(visible: bool) -> None:
    """Show or hide the Library's left column (Blender's catalog tree lives in it)."""
    for space in _studio_library_spaces():
        try:
            space.show_region_toolbar = bool(visible)
        except Exception:  # noqa: BLE001
            pass


def redraw() -> None:
    """Repaint every area and the top bar (which is not in screen.areas)."""
    try:
        for window in bpy.context.window_manager.windows:
            screen = getattr(window, "screen", None)
            if screen is None:
                continue
            for area in screen.areas:
                try:
                    area.tag_redraw()
                except Exception:  # noqa: BLE001
                    pass
        view = bpy.context.preferences.view
        # Same value: only sends the repaint to the top bar. Assigning window.workspace
        # would also repaint but closes the popup panel on the first click.
        view.show_statusbar_memory = view.show_statusbar_memory
    except Exception:  # noqa: BLE001
        pass


def _apply_side_effects(key: str, value: bool) -> None:
    if key == "lib_folders":
        _set_folders_visible(value)
    if key in core.LIBRARY_CATEGORY_KEYS and not value:
        category = key.removeprefix("lib_").upper()
        try:
            ui = bpy.context.window_manager.plinth_ui
            if str(ui.library_category).upper() == category:
                ui.library_category = "ALL"
        except Exception:  # noqa: BLE001
            pass


def set_choice(key: str, value: bool) -> None:
    """Change one choice, save it and apply anything that depends on it."""
    if key not in core.DEFAULTS:
        return
    flag = bool(value)
    choices()[key] = flag
    _write()
    _apply_side_effects(key, flag)
    redraw()


def reset_choices() -> None:
    """Put every choice back to its default and save that."""
    state = choices()
    for key, default in core.DEFAULTS.items():
        state[key] = default
    _write()
    _set_folders_visible(core.DEFAULTS["lib_folders"])
    redraw()


def _getter(key: str):
    def get(_self: Any) -> bool:
        return choice(key)

    return get


def _setter(key: str):
    def set_value(_self: Any, value: bool) -> None:
        set_choice(key, value)

    return set_value


def _bool_property(key: str):
    definition = core.BY_KEY[key]
    return bpy.props.BoolProperty(  # type: ignore[valid-type]
        name=definition.label,
        description=definition.description,
        get=_getter(key),
        set=_setter(key),
    )


class PLINTH_PG_screen_choices(bpy.types.PropertyGroup):
    """Checkbox values for Choose What Shows, backed by the module cache and JSON file."""

    top_select: _bool_property("top_select")  # type: ignore[valid-type]
    top_move: _bool_property("top_move")  # type: ignore[valid-type]
    top_place_highlight: _bool_property("top_place_highlight")  # type: ignore[valid-type]
    top_camera: _bool_property("top_camera")  # type: ignore[valid-type]
    top_set_target: _bool_property("top_set_target")  # type: ignore[valid-type]
    top_frame: _bool_property("top_frame")  # type: ignore[valid-type]
    top_walkthrough: _bool_property("top_walkthrough")  # type: ignore[valid-type]
    top_search: _bool_property("top_search")  # type: ignore[valid-type]
    lib_folders: _bool_property("lib_folders")  # type: ignore[valid-type]
    lib_materials: _bool_property("lib_materials")  # type: ignore[valid-type]
    lib_colours: _bool_property("lib_colours")  # type: ignore[valid-type]
    lib_environments: _bool_property("lib_environments")  # type: ignore[valid-type]
    lib_lighting: _bool_property("lib_lighting")  # type: ignore[valid-type]
    lib_backplates: _bool_property("lib_backplates")  # type: ignore[valid-type]
    lib_models: _bool_property("lib_models")  # type: ignore[valid-type]
    lib_favourites: _bool_property("lib_favourites")  # type: ignore[valid-type]
    lib_add_favourite: _bool_property("lib_add_favourite")  # type: ignore[valid-type]


class PLINTH_PT_screen_choices(bpy.types.Panel):
    """Two-column popup: top row buttons on the left, Library parts on the right."""

    bl_idname = "PLINTH_PT_screen_choices"
    bl_label = "Choose What Shows"
    bl_space_type = "TOPBAR"
    bl_region_type = "HEADER"
    bl_ui_units_x = 18

    def draw(self, context: Any) -> None:
        layout = self.layout
        show = context.window_manager.plinth_ui.show
        split = layout.split()
        top_column = split.column(align=True)
        top_column.label(text="Top row")
        for item in core.choices_in(core.GROUP_TOP):
            top_column.prop(show, item.key)
        library_column = split.column(align=True)
        library_column.label(text="Library")
        for item in core.choices_in(core.GROUP_LIBRARY):
            library_column.prop(show, item.key)
        layout.separator()
        layout.operator("plinth.screen_choices_reset", text="Reset to Defaults", icon="LOOP_BACK")


class PLINTH_OT_screen_choices_show(bpy.types.Operator):
    """Open the Choose What Shows panel beside the top bar."""

    bl_idname = "plinth.screen_choices_show"
    bl_label = "Choose What Shows"
    bl_description = "Choose which top row buttons and Library parts are on screen"
    bl_options = {"REGISTER"}

    def execute(self, context: Any):
        try:
            bpy.ops.wm.call_panel(name=PLINTH_PT_screen_choices.bl_idname, keep_open=True)
        except Exception:  # noqa: BLE001
            try:
                window = getattr(context, "window", None)
                screen = getattr(window, "screen", None) if window is not None else None
                candidate = screen.areas[0] if screen is not None and len(screen.areas) else None
                override: dict[str, Any] = {}
                if window is not None:
                    override["window"] = window
                if screen is not None:
                    override["screen"] = screen
                if candidate is not None:
                    override["area"] = candidate
                    regions = getattr(candidate, "regions", [])
                    if len(regions):
                        override["region"] = regions[0]
                with bpy.context.temp_override(**override):
                    bpy.ops.wm.call_panel(
                        name=PLINTH_PT_screen_choices.bl_idname, keep_open=True
                    )
            except Exception:  # noqa: BLE001
                return {"CANCELLED"}
        return {"FINISHED"}


class PLINTH_OT_screen_choices_reset(bpy.types.Operator):
    """Put every choice in Choose What Shows back to its default."""

    bl_idname = "plinth.screen_choices_reset"
    bl_label = "Reset to Defaults"
    bl_description = "Put every choice back to its default"
    bl_options = {"REGISTER"}

    def execute(self, context: Any):
        reset_choices()
        return {"FINISHED"}


studio_classes: tuple[type[Any], ...] = (
    PLINTH_PT_screen_choices,
    PLINTH_OT_screen_choices_show,
    PLINTH_OT_screen_choices_reset,
)


def register() -> None:
    if not PLINTH_PG_screen_choices.is_registered:
        bpy.utils.register_class(PLINTH_PG_screen_choices)


def unregister() -> None:
    if PLINTH_PG_screen_choices.is_registered:
        bpy.utils.unregister_class(PLINTH_PG_screen_choices)
