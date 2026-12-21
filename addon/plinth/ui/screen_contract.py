# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The Studio screen contract: make the left Library area Blender's Asset Browser.

In headless Blender (``-b``) setting an area's ``ui_type`` to ``ASSETS`` crashes or leaves
``SpaceFileBrowser.params`` as ``None``. In the GUI, from a timer callback after the window
exists, ``area.ui_type = "ASSETS"`` works and one timer tick later ``area.spaces.active.params``
is a ``FileAssetSelectParams`` whose ``asset_library_reference`` and display settings can be
set. The generated ``startup.blend`` therefore saves the Library area as an ``OUTLINER``
placeholder and this module turns it into the Plinth Asset Browser in the GUI only.
"""

from __future__ import annotations

import bpy

from ..core import studio as studio_core
from . import library

# Timers: the first applies the editor type once the window exists; the second runs one tick
# later, after Blender has created the asset-browser params.
_FIRST_DELAY = 0.1
_SECOND_DELAY = 0.05

_ASSETS_STEP = "assets"
_PARAMS_STEP = "params"

_LOAD_HANDLER = None
_ACTIVE = False
_PENDING: set[tuple[str, str]] = set()


def _is_studio_screen(screen) -> bool:
    """Whether ``screen`` belongs to Plinth's Studio workspace."""
    if screen is None:
        return False
    try:
        workspace = bpy.data.workspaces.get(studio_core.STUDIO_NAME)
        if workspace is None:
            return False
        return any(item == screen for item in workspace.screens)
    except Exception:  # noqa: BLE001
        return False


def _studio_screens() -> list:
    try:
        workspace = bpy.data.workspaces.get(studio_core.STUDIO_NAME)
        if workspace is not None:
            return list(workspace.screens)
    except Exception:  # noqa: BLE001
        pass
    return []


def _library_area(screen):
    """Return the leftmost full-height area of the Studio screen."""
    if screen is None:
        return None
    try:
        areas = [
            area
            for area in screen.areas
            if getattr(area, "type", None) not in {"TOPBAR", "STATUSBAR"}
        ]
    except Exception:  # noqa: BLE001
        return None
    if not areas:
        return None
    max_height = max(area.height for area in areas)
    if max_height <= 1:
        return None
    full_height = [area for area in areas if area.height >= max_height - 1]
    if not full_height:
        return None
    return min(full_height, key=lambda area: (area.x, area.y))


def _screen_by_name(name: str):
    try:
        screen = bpy.data.screens.get(name)
    except Exception:  # noqa: BLE001
        screen = None
    if screen is not None and _is_studio_screen(screen):
        return screen
    screens = _studio_screens()
    return screens[0] if screens else None


def _asset_space_params(area):
    """Return ``(space, params)`` for an ASSETS area, preferring a real params object."""
    try:
        spaces = list(area.spaces)
    except Exception:  # noqa: BLE001
        return None, None
    active = getattr(area.spaces, "active", None)
    if active is not None and not spaces:
        spaces = [active]
    ordered = ([active] if active is not None else []) + [
        space for space in spaces if space != active
    ]
    for space in ordered:
        params = getattr(space, "params", None)
        if params is not None and space.type == "FILE_BROWSER":
            return space, params
    return active, None


def _params_need_update(space, params) -> bool:
    if params is None or space is None:
        return True
    if str(getattr(params, "asset_library_reference", "")) != library.PLINTH_LIBRARY_NAME:
        return True
    if str(getattr(params, "display_type", "")) != "THUMBNAIL":
        return True
    if str(getattr(params, "asset_catalog_visibility", "")) != "ALL":
        return True
    if str(getattr(params, "catalog_id", "")) != "":
        return True
    if bool(getattr(space, "show_region_ui", False)):
        return True
    if bool(getattr(space, "show_region_tool_props", False)):
        return True
    if not bool(getattr(space, "show_region_toolbar", True)):
        return True
    return False


def _assign(obj, attr: str, value) -> bool:
    if obj is None or not hasattr(obj, attr):
        return False
    try:
        if getattr(obj, attr) == value:
            return False
        setattr(obj, attr, value)
        return True
    except Exception:  # noqa: BLE001
        return False


def _configure_assets(area) -> bool:
    """Set the Plinth library and display/filter settings from layout-spec §1.1."""
    space, params = _asset_space_params(area)
    if space is None or params is None:
        return False
    changed = False
    if _assign(space, "browse_mode", "ASSETS"):
        changed = True
    if _assign(params, "asset_library_reference", library.PLINTH_LIBRARY_NAME):
        changed = True
    if _assign(params, "display_type", "THUMBNAIL"):
        changed = True
    if _assign(params, "asset_catalog_visibility", "ALL"):
        changed = True
    if _assign(params, "catalog_id", ""):
        changed = True
    if _assign(space, "show_region_ui", False):
        changed = True
    if _assign(space, "show_region_tool_props", False):
        changed = True
    if _assign(space, "show_region_toolbar", True):
        changed = True
    try:
        area.tag_redraw()
    except Exception:  # noqa: BLE001
        pass
    return changed


def _do_set_assets(screen_name: str) -> None:
    screen = _screen_by_name(screen_name)
    if screen is None:
        return
    area = _library_area(screen)
    if area is None:
        return
    if area.ui_type != "ASSETS":
        try:
            area.ui_type = "ASSETS"
        except Exception:  # noqa: BLE001
            return
        try:
            area.tag_redraw()
        except Exception:  # noqa: BLE001
            pass
    # Second timer: one tick later the asset-browser params object exists.
    _register_step(_PARAMS_STEP, screen.name, _SECOND_DELAY)


def _do_configure_params(screen_name: str) -> None:
    screen = _screen_by_name(screen_name)
    if screen is None:
        return
    area = _library_area(screen)
    if area is None or area.ui_type != "ASSETS":
        return
    _configure_assets(area)


def _register_step(step: str, screen_name: str, delay: float) -> None:
    if bpy.app.background or not _ACTIVE:
        return
    key = (step, screen_name)
    if key in _PENDING:
        return
    _PENDING.add(key)

    def run():
        _PENDING.discard(key)
        if not _ACTIVE:
            return None
        try:
            if step == _ASSETS_STEP:
                _do_set_assets(screen_name)
            elif step == _PARAMS_STEP:
                _do_configure_params(screen_name)
        except Exception:  # noqa: BLE001 - never break Blender's timer loop
            pass
        return None

    try:
        bpy.app.timers.register(run, first_interval=delay, persistent=True)
    except Exception:  # noqa: BLE001
        _PENDING.discard(key)


def apply(screen) -> None:
    """Apply the Library area contract to ``screen`` (idempotent, GUI only).

    Finds the leftmost full-height area of the Studio screen. If it is not the Asset Browser,
    a one-shot timer sets ``ui_type = "ASSETS"`` and a second timer then points it at the
    Plinth asset library with the layout-spec display/filter settings. A second call on an
    already-configured screen changes nothing.
    """
    if bpy.app.background:
        return
    if not _is_studio_screen(screen):
        return
    area = _library_area(screen)
    if area is None:
        return
    if area.ui_type != "ASSETS":
        _register_step(_ASSETS_STEP, screen.name, _FIRST_DELAY)
        return
    space, params = _asset_space_params(area)
    if _params_need_update(space, params):
        _register_step(_PARAMS_STEP, screen.name, _SECOND_DELAY)


def _apply_to_studio_screens() -> None:
    for screen in _studio_screens():
        apply(screen)


def _deferred_apply():
    if _ACTIVE:
        try:
            _apply_to_studio_screens()
        except Exception:  # noqa: BLE001
            pass
    return None


def _schedule_apply() -> None:
    if bpy.app.background or not _ACTIVE:
        return
    try:
        bpy.app.timers.register(_deferred_apply, first_interval=_FIRST_DELAY, persistent=True)
    except Exception:  # noqa: BLE001
        pass


@bpy.app.handlers.persistent
def _load_post_handler(_dummy) -> None:
    if bpy.app.background or not _ACTIVE:
        return
    try:
        _apply_to_studio_screens()
    except Exception:  # noqa: BLE001
        pass
    # The screen geometry may still be unlaid-out during load_post; apply again next tick.
    _schedule_apply()


def _initial_apply():
    if _ACTIVE:
        try:
            _apply_to_studio_screens()
        except Exception:  # noqa: BLE001
            pass
    return None


def register() -> None:
    """Install the load_post hook and apply on register via a timer (idempotent)."""
    global _LOAD_HANDLER, _ACTIVE
    _ACTIVE = True
    if bpy.app.background:
        return
    if _LOAD_HANDLER is None:
        try:
            if _load_post_handler not in bpy.app.handlers.load_post:
                bpy.app.handlers.load_post.append(_load_post_handler)
            _LOAD_HANDLER = _load_post_handler
        except Exception:  # noqa: BLE001
            _LOAD_HANDLER = None
    try:
        bpy.app.timers.register(_initial_apply, first_interval=_FIRST_DELAY, persistent=True)
    except Exception:  # noqa: BLE001
        pass


def unregister() -> None:
    """Remove the load_post hook and stop pending timers (idempotent)."""
    global _LOAD_HANDLER, _ACTIVE
    _ACTIVE = False
    _PENDING.clear()
    handler = _LOAD_HANDLER
    _LOAD_HANDLER = None
    if handler is not None:
        try:
            if handler in bpy.app.handlers.load_post:
                bpy.app.handlers.load_post.remove(handler)
        except Exception:  # noqa: BLE001
            pass