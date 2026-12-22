# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared GUI screenshot harness for the staging panel prototypes.

Run a panel's ``shot.py`` with::

    /Applications/Blender.app/Contents/MacOS/Blender --factory-startup \
        --python staging/panels/<name>/shot.py

The script runs inside the Blender GUI.  After the startup file is loaded a
timer sequence sets example values, opens the tab, redraws the window, takes a
screenshot of the Properties area with ``bpy.ops.screen.screenshot_area`` and
quits.  Timers are used because the window, screen and areas only exist once
the GUI event loop is running, and because a context change needs a real draw
before the screenshot is taken.

The staging prototypes are not imported by the add-on.  This helper mimics the
Studio's panel whitelist for the screenshots by unregistering Blender's own
Properties panels for the tab being shown (only panels from ``bl_ui``; Cycles'
own panels and ``RENDER_PT_context`` are left alone so add-on unregister stays
clean when Blender quits).  The real drop-in should use the Studio's
``bl_app_override`` whitelist instead.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import bpy

# SpaceProperties.context values used by the staging panels (layout spec §2.4).
TAB_SCENE = "OBJECT"
TAB_MATERIAL = "MATERIAL"
TAB_CAMERA = "DATA"
TAB_ENVIRONMENT = "WORLD"
TAB_LIGHTING = "RENDER"
TAB_IMAGE = "OUTPUT"


def _properties_area(win: Any) -> Any:
    """Return the Properties area of ``win`` (factory Layout has one)."""
    for area in win.screen.areas:
        if area.type == "PROPERTIES":
            return area
    raise RuntimeError("the current window has no PROPERTIES area")


def hide_blender_panels(context: str) -> list[type]:
    """Hide Blender's own Properties panels for one tab like Studio does.

    Only built-in ``bl_ui`` panels are unregistered, and never
    ``RENDER_PT_context`` because Cycles hooks a draw callback onto it and
    removes that callback when the add-on unregisters at quit.  Cycles panels
    poll False under the factory EEVEE engine, so they do not show either.
    """
    hidden: list[type] = []
    for cls in list(bpy.types.Panel.__subclasses__()):
        if "bl_rna" not in cls.__dict__:
            continue
        name = cls.__name__
        if name == "RENDER_PT_context":
            # Hide Blender's Render Engine selector like the Studio whitelist
            # does instead of unregistering it: Cycles hooks its device row
            # onto this class and drops the callback when the add-on's Panel
            # subclass unregisters at quit.  Overriding poll hides the panel
            # for the screenshot process without touching the Cycles hook.
            try:
                cls.poll = classmethod(lambda _cls, _context: False)
            except Exception:  # noqa: BLE001
                pass
            continue
        if name.startswith("PLINTH_"):
            continue
        if getattr(cls, "bl_space_type", "") != "PROPERTIES":
            continue
        if getattr(cls, "bl_context", None) != context.lower():
            continue
        if not str(getattr(cls, "__module__", "")).startswith("bl_ui"):
            continue
        try:
            bpy.utils.unregister_class(cls)
            hidden.append(cls)
        except Exception:  # noqa: BLE001 - one skipped panel must not stop the shot
            pass
    return hidden


def _join_outliner_into_properties(win: Any) -> None:
    """Give the Properties editor the whole right column for the shot.

    Blender's factory Layout splits the right column between the Outliner and
    the Properties editor.  A tall tab that would scroll in the real UI can be
    captured complete by joining the Outliner into the Properties editor, which
    keeps the same width and adds the Outliner's height.  This is a screenshot
    helper only; the real Studio layout is unchanged.
    """
    properties = next((area for area in win.screen.areas if area.type == "PROPERTIES"), None)
    outliner = next((area for area in win.screen.areas if area.type == "OUTLINER"), None)
    if properties is None or outliner is None:
        return
    source = (properties.x + properties.width // 2, properties.y + properties.height // 2)
    target = (outliner.x + outliner.width // 2, outliner.y + outliner.height // 2)
    try:
        with bpy.context.temp_override(window=win, screen=win.screen):
            bpy.ops.screen.area_join(source_xy=source, target_xy=target)
    except Exception:  # noqa: BLE001 - a failed join still leaves a usable area
        pass


def _apply_pin(space: Any, pin: Any) -> None:
    """Pin the Properties editor to an ID when the spec says the tab is pinned."""
    if pin is None:
        return
    if pin == "world":
        target = bpy.context.scene.world
    elif pin == "camera":
        camera = bpy.context.scene.camera
        target = camera.data if camera is not None else None
    elif callable(pin):
        target = pin()
    else:
        target = pin
    if target is None:
        return
    try:
        space.pin_id = target
        space.use_pin_id = True
    except Exception:  # noqa: BLE001
        pass


def configure() -> None:
    """Turn off the splash screen and hover tooltips for the screenshot run."""
    try:
        bpy.context.preferences.view.show_splash = False
    except Exception:  # noqa: BLE001
        pass
    try:
        bpy.context.preferences.view.show_tooltips = False
    except Exception:  # noqa: BLE001
        pass


def run(
    context: str,
    *,
    setup: Callable[[], None] | None = None,
    pin: Any = None,
    output: str | Path = "screenshot.png",
    redraws: int = 3,
    settle: float = 1.0,
    join_outliner: bool = False,
) -> None:
    """Open ``context`` in the Properties editor, screenshot it and quit.

    ``setup`` runs once the GUI context exists; it sets example values and
    creates whatever data the panel needs.  The window is redrawn a few times
    before the screenshot because a Properties context change is applied on a
    UI draw, not synchronously when ``space.context`` is written.  Pass
    ``join_outliner=True`` for a tall tab whose screenshot needs the whole
    right column; see ``_join_outliner_into_properties``.
    """
    configure()
    output_path = Path(output).expanduser()

    def step_setup() -> None:
        win = bpy.context.window_manager.windows[0]
        if setup is not None:
            setup()
        hide_blender_panels(context)
        if join_outliner:
            _join_outliner_into_properties(win)
        area = _properties_area(win)
        space = area.spaces.active
        space.context = context
        try:
            space.search_filter = ""
        except Exception:  # noqa: BLE001
            pass
        _apply_pin(space, pin)
        area.tag_redraw()
        bpy.app.timers.register(step_redraw, first_interval=0.8)

    def step_redraw() -> None:
        win = bpy.context.window_manager.windows[0]
        try:
            with bpy.context.temp_override(window=win):
                for _ in range(redraws):
                    bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
        except Exception:  # noqa: BLE001
            pass
        bpy.app.timers.register(step_shoot, first_interval=settle)

    def step_shoot() -> None:
        win = bpy.context.window_manager.windows[0]
        area = _properties_area(win)
        region = next(region for region in area.regions if region.type == "WINDOW")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with bpy.context.temp_override(
            window=win, screen=win.screen, area=area, region=region
        ):
            bpy.ops.screen.screenshot_area(filepath=str(output_path))
        bpy.app.timers.register(step_quit, first_interval=0.4)

    def step_quit() -> None:
        bpy.ops.wm.quit_blender()

    bpy.app.timers.register(step_setup, first_interval=0.8)
