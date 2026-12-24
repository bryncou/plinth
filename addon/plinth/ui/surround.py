# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""KeyShot-style flat surround around the Studio camera frame (Step A, camera frame).

The surround is the part of the 3D Viewport outside the shot camera's frame. Blender draws
that area with ``theme.view_3d.camera_passepartout`` when the camera's passepartout is on at
``passepartout_alpha = 1.0``. Checked in Blender 5.2: ``view3d.render_border`` only restricts
the render region (it does not colour the viewport), and the viewport background (world or
theme gradient) sits behind the render inside the camera frame, so the area outside the frame
can only be coloured through the theme value.

PROJECT RULE (``tasks/ui3-common.md``): the theme value is set to the chosen surround colour
ONLY while the Studio workspace is active. The user's own value is snapshotted once and put
back when the user leaves the Studio workspace, when the add-on is disabled (unregister) and
on quit (``exit_pre``); Plinth never saves the override into user preferences.

The four colours are Blender's own shipped theme values (theme colours in RNA are sRGB byte
values divided by 255, the same scale ``preferences.themes[0]`` reports). Nothing is invented:

- White:      bundled ``Blender_Light.xml`` ThemeSpaceGradient ``text_hi=#ffffff`` (255/255).
- Light grey: bundled ``Blender_Light.xml`` ThemeView3D > space > ThemeSpaceGradient >
              gradients > ThemeGradientColors ``gradient``/``high_gradient=#646464``, the
              Light theme's 3D Viewport background grey (100/255).
- Dark grey:  Blender's built-in default dark theme (``Blender_Dark.xml`` is empty because the
              theme is compiled in): ThemeView3D space gradients ``gradient`` = (0.1882353,
              0.1882353, 0.1882353) = #303030, the default 3D Viewport background grey (48/255).
- Black:      bundled ``Blender_Light.xml`` ThemeView3D ``camera_passepartout=#000000`` (also
              the built-in default theme's ``camera_passepartout`` = (0, 0, 0); 0/255).
"""

from __future__ import annotations

import bpy

from ..core import studio as studio_core

# Single grey levels (sRGB byte / 255) so the module holds no RGB(A) colour literals.
_WHITE = 1.0
_LIGHT_GREY = 0.392157  # 100 / 255
_DARK_GREY = 0.188235  # 48 / 255
_BLACK = 0.0


def _grey(level: float) -> tuple[float, float, float]:
    """Theme colour tuple (RGB, as ``camera_passepartout`` stores it) for one grey level."""
    return (level, level, level)


SURROUND_COLOURS: dict[str, tuple[float, float, float]] = {
    "WHITE": _grey(_WHITE),
    "LIGHT_GREY": _grey(_LIGHT_GREY),
    "DARK_GREY": _grey(_DARK_GREY),
    "BLACK": _grey(_BLACK),
}

# The four choices, in Bryn's order: White, Light grey, Dark grey, Black.
SURROUND_ITEMS: tuple[tuple[str, str, str], ...] = (
    ("WHITE", "White", "Flat white surround around the camera frame"),
    ("LIGHT_GREY", "Light grey", "Flat light grey surround around the camera frame"),
    ("DARK_GREY", "Dark grey", "Flat dark grey surround around the camera frame"),
    ("BLACK", "Black", "Flat black surround around the camera frame"),
)

DEFAULT_SURROUND = "DARK_GREY"

# (ThemeView3D, original camera_passepartout) captured the first time Plinth overrides it.
_SNAPSHOT: list[tuple[object, tuple[float, ...]]] = []
_EXIT_HANDLER = None

# Preferences has no open/close handler, so a light timer watches for its window. With
# auto-save off, Save Preferences would store whatever camera_passepartout is in the theme,
# so the user's own colour goes back while that window is open and the Studio colour returns
# once it closes.
_PREFERENCES_GUARD_INTERVAL = 0.25
_PREFERENCES_GUARD_TIMER = None
_PREFERENCES_GUARD_ACTIVE = False


def _theme_view_3d():
    """The active theme's view_3d colour group (``preferences.themes[0].view_3d``)."""
    try:
        themes = bpy.context.preferences.themes
        if len(themes) == 0:
            return None
        return getattr(themes[0], "view_3d", None)
    except Exception:  # noqa: BLE001
        return None


def _active_workspace():
    """The active workspace (``bpy.context.workspace`` first, then the window's workspace)."""
    try:
        workspace = bpy.context.workspace
        if workspace is not None:
            return workspace
    except Exception:  # noqa: BLE001
        pass
    try:
        window = bpy.context.window
        if window is None:
            windows = list(bpy.context.window_manager.windows)
            window = windows[0] if windows else None
        return getattr(window, "workspace", None) if window is not None else None
    except Exception:  # noqa: BLE001
        return None


def studio_workspace_active() -> bool:
    """Whether the active workspace is Plinth's Studio workspace."""
    workspace = _active_workspace()
    if workspace is None:
        return False
    return str(getattr(workspace, "name", "")) == studio_core.STUDIO_NAME


def current_scene(scene=None):
    """Return the scene the Studio screen shows."""
    if scene is not None:
        return scene
    try:
        window = bpy.context.window
        if window is not None and getattr(window, "scene", None) is not None:
            return window.scene
    except Exception:  # noqa: BLE001
        pass
    try:
        return bpy.context.scene
    except Exception:  # noqa: BLE001
        return None


def selected_surround(scene) -> str:
    """The scene's chosen surround ident, falling back to the default.

    Reads ``scene.plinth`` only when the scene already stores Plinth metadata, so applying the
    Studio contract to an ordinary file never instantiates the ``plinth`` system property.
    """
    try:
        from . import plinth_props

        if plinth_props.stored_plinth_group(scene) is None:
            return DEFAULT_SURROUND
        value = str(scene.plinth.surround)
    except Exception:  # noqa: BLE001
        value = ""
    return value if value in SURROUND_COLOURS else DEFAULT_SURROUND


def surround_colour(scene) -> tuple[float, float, float]:
    """The RGBA theme colour for the scene's chosen surround."""
    return SURROUND_COLOURS[selected_surround(scene)]


def _write(view3d, colour) -> bool:
    """Set ``camera_passepartout`` when it differs; return True when written."""
    try:
        current = tuple(float(channel) for channel in view3d.camera_passepartout)
    except Exception:  # noqa: BLE001
        return False
    if len(current) == len(colour) and all(
        abs(a - b) < 1e-6 for a, b in zip(current, colour, strict=False)
    ):
        return False
    try:
        view3d.camera_passepartout = colour
    except Exception:  # noqa: BLE001
        return False
    return True


def _tag_studio_redraw() -> None:
    try:
        workspace = bpy.data.workspaces.get(studio_core.STUDIO_NAME)
        if workspace is None:
            return
        for screen in workspace.screens:
            for area in screen.areas:
                if area.type in {"VIEW_3D", "PROPERTIES"}:
                    area.tag_redraw()
    except Exception:  # noqa: BLE001
        pass


@bpy.app.handlers.persistent
def _exit_pre_handler(_dummy) -> None:
    """Put the user's theme value back when Blender quits."""
    restore()


def _ensure_exit_handler() -> None:
    global _EXIT_HANDLER
    if _EXIT_HANDLER is not None:
        return
    try:
        if _exit_pre_handler not in bpy.app.handlers.exit_pre:
            bpy.app.handlers.exit_pre.append(_exit_pre_handler)
        _EXIT_HANDLER = _exit_pre_handler
    except Exception:  # noqa: BLE001
        _EXIT_HANDLER = None


def _remove_exit_handler() -> None:
    global _EXIT_HANDLER
    if _EXIT_HANDLER is None:
        return
    try:
        if _EXIT_HANDLER in bpy.app.handlers.exit_pre:
            bpy.app.handlers.exit_pre.remove(_EXIT_HANDLER)
    except Exception:  # noqa: BLE001
        pass
    _EXIT_HANDLER = None


def _window_is_preferences(window) -> bool:
    """Whether this window is Blender's temporary Preferences window.

    The material graph is a temporary window too, so it is told apart by its editor type.
    """
    try:
        screen = window.screen
        if screen is None or not screen.is_temporary:
            return False
        return any(area.type == "PREFERENCES" for area in screen.areas)
    except Exception:  # noqa: BLE001
        return False


def preferences_window_open() -> bool:
    """Whether a Preferences window is open on the current window manager."""
    try:
        windows = bpy.context.window_manager.windows
    except Exception:  # noqa: BLE001
        return False
    return any(_window_is_preferences(window) for window in windows)


def _preferences_auto_save() -> bool:
    try:
        return bool(bpy.context.preferences.use_preferences_save)
    except Exception:  # noqa: BLE001
        return True


def _write_snapshot_values() -> bool:
    """Write the user's own colour back, keeping the snapshot for re-applying afterwards."""
    changed = False
    for view3d, colour in _SNAPSHOT:
        if _write(view3d, colour):
            changed = True
    if changed:
        _tag_studio_redraw()
    return changed


def _preferences_guard_needed() -> bool:
    return bool(_SNAPSHOT) and not _preferences_auto_save() and preferences_window_open()


def _preferences_guard_timer() -> float | None:
    """Timer: hold the user's colour back while a Preferences window could save the theme."""
    global _PREFERENCES_GUARD_TIMER
    if not _SNAPSHOT:
        _PREFERENCES_GUARD_TIMER = None
        return None
    guard_preferences_window()
    return _PREFERENCES_GUARD_INTERVAL


def _ensure_preferences_guard_timer() -> None:
    global _PREFERENCES_GUARD_TIMER
    if _PREFERENCES_GUARD_TIMER is not None or bpy.app.background:
        return
    try:
        bpy.app.timers.register(
            _preferences_guard_timer,
            first_interval=_PREFERENCES_GUARD_INTERVAL,
            persistent=True,
        )
        _PREFERENCES_GUARD_TIMER = _preferences_guard_timer
    except Exception:  # noqa: BLE001
        _PREFERENCES_GUARD_TIMER = None


def _cancel_preferences_guard_timer() -> None:
    global _PREFERENCES_GUARD_TIMER
    timer = _PREFERENCES_GUARD_TIMER
    _PREFERENCES_GUARD_TIMER = None
    if timer is None:
        return
    try:
        if bpy.app.timers.is_registered(timer):
            bpy.app.timers.unregister(timer)
    except Exception:  # noqa: BLE001
        pass


def guard_preferences_window() -> bool:
    """Keep the user's colour in the theme while a Preferences window could save it.

    Returns whether the guard is holding the user's value in place.
    """
    global _PREFERENCES_GUARD_ACTIVE
    if _preferences_guard_needed():
        _write_snapshot_values()
        _PREFERENCES_GUARD_ACTIVE = True
        return True
    if _PREFERENCES_GUARD_ACTIVE:
        _PREFERENCES_GUARD_ACTIVE = False
        apply_to_studio()
    return False


def _snapshot_original(view3d) -> None:
    """Capture the user's own camera_passepartout before Plinth writes the Studio colour."""
    if _SNAPSHOT:
        if _SNAPSHOT[0][0] is view3d:
            return
        # The active theme object changed; restore the old one before snapshotting the new.
        restore()
    try:
        original = tuple(float(channel) for channel in view3d.camera_passepartout)
    except Exception:  # noqa: BLE001
        return
    _SNAPSHOT.append((view3d, original))
    _ensure_exit_handler()


def apply_to_studio(scene=None) -> bool:
    """Write the Studio surround colour while Studio is the active workspace (idempotent)."""
    global _PREFERENCES_GUARD_ACTIVE
    if not studio_workspace_active():
        return False
    scene = current_scene(scene)
    if scene is None:
        return False
    view3d = _theme_view_3d()
    if view3d is None:
        return False
    _snapshot_original(view3d)
    _ensure_preferences_guard_timer()
    if _preferences_guard_needed():
        _write_snapshot_values()
        _PREFERENCES_GUARD_ACTIVE = True
        return False
    _PREFERENCES_GUARD_ACTIVE = False
    changed = _write(view3d, surround_colour(scene))
    if changed:
        _tag_studio_redraw()
    return changed


def restore() -> None:
    """Put the user's own camera_passepartout back (idempotent)."""
    global _PREFERENCES_GUARD_ACTIVE
    restored = False
    while _SNAPSHOT:
        view3d, colour = _SNAPSHOT.pop()
        if _write(view3d, colour):
            restored = True
    if restored:
        _tag_studio_redraw()
    _PREFERENCES_GUARD_ACTIVE = False
    _cancel_preferences_guard_timer()
    _remove_exit_handler()


def sync(scene=None) -> None:
    """Apply while the Studio workspace is active, otherwise restore the user's value."""
    if studio_workspace_active():
        apply_to_studio(scene)
    else:
        restore()


def is_overriding() -> bool:
    """Whether Plinth currently holds a snapshot of the user's theme value."""
    return bool(_SNAPSHOT)


class PLINTH_PT_surround(bpy.types.Panel):
    """Studio Camera panel: the Surround enum row (a plain native property)."""

    bl_idname = "PLINTH_PT_surround"
    bl_label = "Studio Camera"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "scene"

    @classmethod
    def poll(cls, context):
        return studio_workspace_active()

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        if scene is None:
            return
        from . import plinth_props

        if plinth_props.stored_plinth_group(scene) is None:
            # Never instantiate scene.plinth just by drawing: ordinary files stay untouched.
            return
        layout.prop(scene.plinth, "surround")


surround_classes: tuple[type, ...] = (PLINTH_PT_surround,)
