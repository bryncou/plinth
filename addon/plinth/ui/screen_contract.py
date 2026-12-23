# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The Studio screen contract: the real Blender editors and their regions (spec §1.1).

The contract is data (:data:`AREA_TABLE`) plus :func:`apply`, which sets every area's editor
type and every region visibility flag from that table. It runs on template activation,
``load_post``, workspace changes (msgbus on ``Window.workspace``), Back to Studio, and on
msgbus changes to the centre view's region flags, so a stray shortcut is undone at once.

In headless Blender (``-b``) setting an area's ``ui_type`` to ``ASSETS`` creates the
File Browser space but leaves ``SpaceFileBrowser.params`` as ``None``; in the GUI, from a
timer callback after the window exists, ``area.ui_type = "ASSETS"`` works and one timer tick
later ``area.spaces.active.params`` is a ``FileAssetSelectParams`` whose library and display
settings can be set. The generated ``startup.blend`` therefore saves the Library area as an
``OUTLINER`` placeholder, and :func:`apply` turns it into the Plinth Asset Browser (without
touching the asset params when ``bpy.app.background`` is set).
"""

from __future__ import annotations

import math
from contextlib import contextmanager

import bpy

from ..core import studio as studio_core
from . import library, surround

# Timers: the first applies the editor type once the window exists; the second runs one tick
# later, after Blender has created the asset-browser params.
_FIRST_DELAY = 0.1
_SECOND_DELAY = 0.05
# The camera-frame watch timer re-fits the camera frame when the centre area is resized.
_FRAME_WATCH_INTERVAL = 0.5


@contextmanager
def _temporary_active_object():
    """Give the view layer a temporary active object for layout edits, then restore it.

    Blender 5.2: changing the Library sidebar and toggling the Properties navigation bar
    while there is no active object corrupts the ``SpaceProperties.context`` enum (Object,
    Material and Data are rejected afterwards). Doing those edits with an active object
    present keeps the enum intact; the caller's real active object (usually none) is put
    back on exit. Yields whether a temporary object was set.
    """
    view_layer = None
    changed = False
    try:
        view_layer = getattr(bpy.context, "view_layer", None)
        scene = getattr(bpy.context, "scene", None)
        window = getattr(bpy.context, "window", None)
        if window is None:
            try:
                windows = bpy.context.window_manager.windows
                window = windows[0] if len(windows) else None
            except Exception:  # noqa: BLE001
                window = None
        if view_layer is None and window is not None:
            view_layer = getattr(window, "view_layer", None)
        if scene is None and window is not None:
            scene = getattr(window, "scene", None)
        if (
            scene is not None
            and view_layer is not None
            and view_layer.objects.active is None
        ):
            candidate = next(
                (obj for obj in scene.objects if not getattr(obj, "hide_select", False)),
                None,
            )
            if candidate is not None:
                view_layer.objects.active = candidate
                changed = True
    except Exception:  # noqa: BLE001
        view_layer = None
        changed = False
    try:
        yield changed
    finally:
        if changed and view_layer is not None:
            try:
                view_layer.objects.active = None
            except Exception:  # noqa: BLE001
                pass

_ASSETS_STEP = "assets"
_PARAMS_STEP = "params"

_LOAD_HANDLER = None
_ACTIVE = False
_PENDING: set[tuple[str, str]] = set()
_MSGBUS_OWNER = object()
_MSGBUS_SUBSCRIBED = False
_NAV_BAR_HIDDEN: set[str] = set()
# Camera-frame fits already done, keyed by screen/area/size/resolution/camera (GUI only).
_CAMERA_FIT: dict[tuple, bool] = {}
_FRAME_WATCH = False
# Camera-frame margin: after fitting with view_center_camera the camera view is zoomed back
# so the frame leaves about 5 % of the viewport on each side (KeyShot-style surround)
# instead of touching the viewport edges. Blender's own mapping from view_camera_zoom
# (RegionView3D.camzoom) to frame scale is BKE_screen_view3d_zoom_to_fac:
# zoom_to_fac(z) = (sqrt(2) + z / 50)^2 / 4, inverted by zoom_from_fac.
CAMERA_FRAME_MARGIN = 0.05


def _camera_zoom_scale(zoom: float) -> float:
    """Blender's camera-frame zoom factor for a ``view_camera_zoom`` value."""
    return ((math.sqrt(2.0) + float(zoom) / 50.0) ** 2) / 4.0


def _camera_zoom_from_scale(scale: float) -> float:
    """Inverse of :func:`_camera_zoom_scale` (``BKE_screen_view3d_zoom_from_fac``)."""
    return (math.sqrt(4.0 * max(1.0e-6, float(scale))) - math.sqrt(2.0)) * 50.0


def camera_frame_zoom(fitted_zoom: float = 0.0) -> float:
    """``view_camera_zoom`` leaving :data:`CAMERA_FRAME_MARGIN` each side of a fitted frame."""
    fitted = _camera_zoom_scale(fitted_zoom)
    target = fitted * (1.0 - 2.0 * CAMERA_FRAME_MARGIN)
    return _camera_zoom_from_scale(target)


def camera_frame_margin(zoom: float, fitted_zoom: float = 0.0) -> float:
    """Viewport margin (fraction of each side) left by ``zoom`` relative to the fitted view."""
    fitted = _camera_zoom_scale(fitted_zoom)
    scale = _camera_zoom_scale(zoom)
    return max(0.0, (1.0 - scale / fitted) / 2.0)

ROLE_TOPBAR = "topbar"
ROLE_LIBRARY = "library"
ROLE_CENTRE = "centre"
ROLE_SCENE = "scene"
ROLE_PROJECT = "project"

# Layout-spec §1.1 as data. ``ui_type`` is the expected ``area.ui_type``; ``regions`` is the
# visibility of every region type the editor has; ``space_flags`` are the Blender
# ``show_region_*`` properties that produce that visibility; ``settings`` are editor settings.
AREA_TABLE: dict[str, dict] = {
    ROLE_TOPBAR: {
        "ui_type": "TOPBAR",
        "regions": {"HEADER": True},
        "space_flags": {},
        "settings": {},
    },
    ROLE_LIBRARY: {
        "ui_type": "ASSETS",
        "space_type": "FILE_BROWSER",
        # KeyShot gap G4: the catalog tree (TOOLS) is shown so asset families are browsable
        # (Materials > Architectural, Glass, Metal, Plastic ...); the 432 px (30% of 1440)
        # Library column keeps the tree plus two thumbnail columns at 1440x900 with a
        # smaller thumbnail display_size.
        "regions": {
            "HEADER": True,
            "TOOLS": True,
            "WINDOW": True,
            "UI": False,
            "TOOL_PROPS": False,
        },
        "space_flags": {
            "show_region_header": True,
            "show_region_toolbar": True,
            "show_region_ui": False,
            "show_region_tool_props": False,
        },
        "settings": {
            "browse_mode": "ASSETS",
            "asset_library_reference": library.PLINTH_LIBRARY_NAME,
            "display_type": "THUMBNAIL",
            # Smaller thumbnails so the grid beside the 240 pt catalog tree still shows two
            # columns at the 30% Library width (Blender's default 96 is too wide).
            "display_size": 64,
            "asset_catalog_visibility": "ALL",
        },
    },
    ROLE_CENTRE: {
        "ui_type": "VIEW_3D",
        "regions": {
            "HEADER": True,
            "WINDOW": True,
            "HUD": True,
            "TOOL_HEADER": False,
            "TOOLS": False,
            "UI": False,
            "ASSET_SHELF": False,
            "ASSET_SHELF_HEADER": False,
        },
        "space_flags": {
            "show_region_header": True,
            "show_region_tool_header": False,
            "show_region_toolbar": False,
            "show_region_ui": False,
            "show_region_asset_shelf": False,
            "show_region_hud": True,
        },
        "settings": {
            "shading.type": "RENDERED",
            # Show the compositor in the Studio view, limited to the camera frame so the
            # vignette corners land on the image corners.
            "shading.use_compositor": "CAMERA",
            "region_3d.view_perspective": "CAMERA",
        },
    },
    ROLE_SCENE: {
        "ui_type": "OUTLINER",
        "regions": {"HEADER": True, "WINDOW": True},
        "space_flags": {"show_region_header": True},
        "settings": {
            "display_mode": "VIEW_LAYER",
            "show_restrict_column_enable": False,
            "show_restrict_column_select": True,
            "show_restrict_column_hide": True,
            "show_restrict_column_viewport": False,
            "show_restrict_column_render": False,
            "show_restrict_column_holdout": False,
            "show_restrict_column_indirect_only": False,
            "use_filter_object": True,
            "use_filter_object_content": False,
            "use_filter_children": False,
            "use_filter_collection": True,
        },
    },
    ROLE_PROJECT: {
        "ui_type": "PROPERTIES",
        # Studio only: the stock Properties navigation/search row (header) and vertical tab
        # bar are hidden so the six Project tabs can be drawn as the first thing in the
        # region, directly under the fixed-height Outliner. Stock Blender keeps both.
        "regions": {"HEADER": False, "WINDOW": True, "NAVIGATION_BAR": False},
        "space_flags": {"show_region_header": False},
        "settings": {},
    },
}

# Which SpaceView3D flag shows each region type (the tool header has its own flag).
_VIEW3D_REGION_FLAGS: dict[str, str] = {
    "HEADER": "show_region_header",
    "TOOL_HEADER": "show_region_tool_header",
    "ASSET_SHELF": "show_region_asset_shelf",
    "ASSET_SHELF_HEADER": "show_region_asset_shelf",
    "TOOLS": "show_region_toolbar",
    "UI": "show_region_ui",
    "HUD": "show_region_hud",
}

_FILEBROWSER_REGION_FLAGS: dict[str, str] = {
    "HEADER": "show_region_header",
    "TOOLS": "show_region_toolbar",
    "UI": "show_region_ui",
    "TOOL_PROPS": "show_region_tool_props",
}

_OUTLINER_REGION_FLAGS: dict[str, str] = {"HEADER": "show_region_header"}
_PROPERTIES_REGION_FLAGS: dict[str, str] = {"HEADER": "show_region_header"}

_REGION_FLAGS_BY_SPACE: dict[str, dict[str, str]] = {
    "VIEW_3D": _VIEW3D_REGION_FLAGS,
    "FILE_BROWSER": _FILEBROWSER_REGION_FLAGS,
    "OUTLINER": _OUTLINER_REGION_FLAGS,
    "PROPERTIES": _PROPERTIES_REGION_FLAGS,
}

# Region types that are always present and visible, whatever the editor flags say.
_ALWAYS_VISIBLE_REGIONS = {"WINDOW", "EXECUTE"}


def library_space_flags() -> dict[str, bool]:
    """The Library area's space flags, with the catalog column following the lib_folders choice.

    Blender's catalog tree cannot be hidden on its own; the Folder list choice closes the whole
    left column (``show_region_toolbar``). The table stays constant and this helper gives the
    value every contract check and apply should expect.
    """
    flags = dict(AREA_TABLE[ROLE_LIBRARY]["space_flags"])
    try:
        from . import screen_choices

        flags["show_region_toolbar"] = bool(screen_choices.choice("lib_folders"))
    except Exception:  # noqa: BLE001 - fall back to the table default
        pass
    return flags

def studio_screens() -> list:
    """Screens laid out as the Studio.

    Blender also lists its pop-out windows (Preferences, the render, the Material Graph) under
    the workspace they were opened from; those are temporary screens and keep their own editor.
    """
    try:
        workspace = bpy.data.workspaces.get(studio_core.STUDIO_NAME)
        if workspace is not None:
            return [screen for screen in workspace.screens if not screen.is_temporary]
    except Exception:  # noqa: BLE001
        pass
    return []


def _is_studio_screen(screen) -> bool:
    """Whether ``screen`` is laid out as the Studio."""
    return screen is not None and screen in studio_screens()


def _non_bar_areas(screen) -> list:
    try:
        return [
            area
            for area in screen.areas
            if getattr(area, "type", None) not in {"TOPBAR", "STATUSBAR"}
        ]
    except Exception:  # noqa: BLE001
        return []


def _library_area(screen):
    """Return the leftmost full-height area of the Studio screen."""
    if screen is None:
        return None
    areas = _non_bar_areas(screen)
    if not areas:
        return None
    max_height = max(area.height for area in areas)
    if max_height <= 1:
        return None
    full_height = [area for area in areas if area.height >= max_height - 1]
    if not full_height:
        return None
    return min(full_height, key=lambda area: (area.x, area.y))


def library_area(screen):
    """Public accessor for the Studio screen's leftmost full-height (Library) area."""
    return _library_area(screen)


def _screen_by_name(name: str):
    try:
        screen = bpy.data.screens.get(name)
    except Exception:  # noqa: BLE001
        screen = None
    if screen is not None and _is_studio_screen(screen):
        return screen
    screens = studio_screens()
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


def _nested_set(obj, path: str, value) -> bool:
    parts = path.split(".")
    target = obj
    for part in parts[:-1]:
        if target is None or not hasattr(target, part):
            return False
        target = getattr(target, part)
    return _assign(target, parts[-1], value)


def area_role(screen, area) -> str | None:
    """Classify one Studio area into its contract role."""
    if screen is None or area is None:
        return None
    if getattr(area, "type", None) == "TOPBAR":
        return ROLE_TOPBAR
    if getattr(area, "type", None) == "STATUSBAR":
        return None
    library_area = _library_area(screen)
    if library_area is not None and area == library_area:
        return ROLE_LIBRARY
    if area.type == "VIEW_3D" or area.ui_type == "VIEW_3D":
        return ROLE_CENTRE
    if area.type == "PROPERTIES" or area.ui_type == "PROPERTIES":
        return ROLE_PROJECT
    if area.type == "OUTLINER" or area.ui_type == "OUTLINER":
        return ROLE_SCENE
    return None


def expected_area_type(role: str) -> str:
    return str(AREA_TABLE[role]["ui_type"])


def _navigation_bar_hidden(area, region) -> bool:
    """Best-effort NAVIGATION_BAR visibility check.

    Blender 5.2 exposes no RNA flag for the Properties vertical tab bar; the GUI lays a
    hidden region out at zero width (headless regions are all 1 px until a window is drawn).
    In the GUI we can therefore read it from the laid-out width; headlessly we fall back to
    the contract's session record of the region toggle.
    """
    try:
        width = int(region.width)
        height = int(region.height)
        if width > 1 or height > 1:
            return width <= 1 or height <= 1
    except Exception:  # noqa: BLE001
        pass
    try:
        screen = area.id_data if hasattr(area, "id_data") else None
    except Exception:  # noqa: BLE001
        screen = None
    return screen is not None and getattr(screen, "name", "") in _NAV_BAR_HIDDEN


def region_visibility(area) -> dict[str, bool]:
    """Return the visibility of every region of ``area`` as the contract describes it."""
    space = getattr(area.spaces, "active", None)
    if space is None:
        return {}
    flags = _REGION_FLAGS_BY_SPACE.get(space.type, {})
    visibility: dict[str, bool] = {}
    try:
        regions = list(area.regions)
    except Exception:  # noqa: BLE001
        regions = []
    for region in regions:
        region_type = str(region.type)
        if region_type == "NAVIGATION_BAR":
            visibility[region_type] = not _navigation_bar_hidden(area, region)
        elif region_type in flags:
            visibility[region_type] = bool(getattr(space, flags[region_type], False))
        else:
            visibility[region_type] = True
    return visibility


def _region_matches(area, role: str) -> bool:
    """Whether every observable region visibility matches the table for ``role``."""
    expected = AREA_TABLE[role].get("regions", {})
    if role == ROLE_LIBRARY:
        expected = dict(expected)
        expected["TOOLS"] = bool(library_space_flags().get("show_region_toolbar", True))
    if not expected:
        return True
    space = getattr(area.spaces, "active", None)
    flags = _REGION_FLAGS_BY_SPACE.get(getattr(space, "type", ""), {})
    for region in area.regions:
        region_type = str(region.type)
        if region_type == "NAVIGATION_BAR":
            if expected.get(region_type, True) and _navigation_bar_hidden(area, region):
                return False
            continue
        if region_type in expected and region_type in flags:
            actual = bool(getattr(space, flags[region_type], False))
            if actual != bool(expected[region_type]):
                return False
    return True


def _window_for_screen(screen):
    try:
        for candidate in bpy.context.window_manager.windows:
            if candidate.screen == screen:
                return candidate
    except Exception:  # noqa: BLE001
        pass
    return None


def _region_of_type(area, region_type: str = "WINDOW"):
    try:
        for region in area.regions:
            if region.type == region_type:
                return region
    except Exception:  # noqa: BLE001
        pass
    return None


def _scene_for_screen(screen):
    """The scene shown by the window that owns ``screen`` (or the active scene)."""
    try:
        for window in bpy.context.window_manager.windows:
            if window.screen == screen and getattr(window, "scene", None) is not None:
                return window.scene
    except Exception:  # noqa: BLE001
        pass
    try:
        return bpy.context.scene
    except Exception:  # noqa: BLE001
        return None


def _camera_frame_key(screen, area, scene) -> tuple:
    camera = getattr(scene, "camera", None) if scene is not None else None
    render = getattr(scene, "render", None) if scene is not None else None
    return (
        str(getattr(screen, "name", "")),
        str(getattr(area, "name", "")),
        int(getattr(area, "width", 0)),
        int(getattr(area, "height", 0)),
        int(getattr(render, "resolution_x", 0)),
        int(getattr(render, "resolution_y", 0)),
        str(getattr(camera, "name", "")),
    )


def camera_frame_key(screen, area, scene=None) -> tuple:
    """Public accessor: the key that changes when the camera frame needs a re-fit."""
    target = scene if scene is not None else _scene_for_screen(screen)
    return _camera_frame_key(screen, area, target)


def _fit_camera_frame(screen, area) -> bool:
    """Fit the camera frame to the area with Blender's own ``view3d.view_center_camera`` (GUI)."""
    window = _window_for_screen(screen)
    region = _region_of_type(area, "WINDOW")
    override = {"screen": screen, "area": area}
    if window is not None:
        override["window"] = window
    if region is not None:
        override["region"] = region
    try:
        with bpy.context.temp_override(**override):
            result = bpy.ops.view3d.view_center_camera()
    except Exception:  # noqa: BLE001
        return False
    if result != {"FINISHED"}:
        return False
    # Leave a small margin all round so the frame does not touch the viewport edges:
    # view_center_camera fits the frame and returns its own fitted zoom; shrink from that.
    space = getattr(area.spaces, "active", None)
    region_3d = getattr(space, "region_3d", None) if space is not None else None
    if region_3d is not None:
        try:
            fitted_zoom = float(region_3d.view_camera_zoom)
            region_3d.view_camera_zoom = camera_frame_zoom(fitted_zoom)
        except Exception:  # noqa: BLE001
            pass
    return True


def _apply_camera_frame(screen, area, scene=None) -> bool:
    """Look through the shot camera with a fully opaque passepartout; fit the frame (GUI).

    ``region_3d.view_perspective = 'CAMERA'`` and the camera's ``show_passepartout = True`` /
    ``passepartout_alpha = 1.0`` are set in every mode (idempotent). In the GUI the frame is
    also fitted to the region with ``bpy.ops.view3d.view_center_camera`` in a context override;
    the fit is cached per area size, render resolution and camera, so it only runs again when
    the area resizes or ``render.resolution_x``/``resolution_y`` changes.
    """
    space = getattr(area.spaces, "active", None)
    if space is None or getattr(space, "type", None) != "VIEW_3D":
        return False
    changed = _nested_set(space, "region_3d.view_perspective", "CAMERA")
    # Blender's Viewport Overlays "Passepartout" toggle must be on for the area outside the
    # camera frame to be drawn (the camera's own show_passepartout is the second half).
    overlay = getattr(space, "overlay", None)
    if overlay is not None and _assign(overlay, "show_camera_passepartout", True):
        changed = True
    scene = scene if scene is not None else _scene_for_screen(screen)
    camera = getattr(scene, "camera", None) if scene is not None else None
    data = getattr(camera, "data", None) if camera is not None else None
    if data is not None:
        if _assign(data, "show_passepartout", True):
            changed = True
        if _assign(data, "passepartout_alpha", 1.0):
            changed = True
    if bpy.app.background or scene is None or camera is None:
        return changed
    key = _camera_frame_key(screen, area, scene)
    if _CAMERA_FIT.get(key):
        return changed
    for stale in [item for item in _CAMERA_FIT if item[:2] == key[:2]]:
        del _CAMERA_FIT[stale]
    if _fit_camera_frame(screen, area):
        _CAMERA_FIT[key] = True
    return True


def _frame_watch_tick():
    """Re-fit the camera frame when the centre area resized (GUI timer, cheap when unchanged)."""
    global _FRAME_WATCH
    if not _ACTIVE:
        _FRAME_WATCH = False
        return None
    try:
        for screen in studio_screens():
            for area in _non_bar_areas(screen):
                if area_role(screen, area) == ROLE_CENTRE:
                    _apply_camera_frame(screen, area)
    except Exception:  # noqa: BLE001 - never break Blender's timer loop
        pass
    return _FRAME_WATCH_INTERVAL


def _start_frame_watch() -> None:
    global _FRAME_WATCH
    if bpy.app.background or _FRAME_WATCH:
        return
    try:
        bpy.app.timers.register(
            _frame_watch_tick, first_interval=_FRAME_WATCH_INTERVAL, persistent=True
        )
        _FRAME_WATCH = True
    except Exception:  # noqa: BLE001
        _FRAME_WATCH = False


def _apply_region_flag(screen, area, space, flag: str, value: bool) -> bool:
    """Set one ``show_region_*`` flag safely in headless and GUI sessions.

    ``show_region_asset_shelf`` is read-only from RNA in the GUI: Blender's own
    ``screen.region_toggle(region_type='ASSET_SHELF')`` is the supported toggle and, with the
    area's WINDOW region in the override context, it updates the flag when read back.
    ``show_region_hud`` has an update callback that crashes in headless mode unless it runs
    with the area's window context.
    """
    if not hasattr(space, flag):
        return False
    current = bool(getattr(space, flag, False))
    if current == bool(value):
        return False
    window = _window_for_screen(screen)
    if flag == "show_region_asset_shelf":
        override = {"screen": screen, "area": area}
        region = _region_of_type(area)
        if region is not None:
            override["region"] = region
        if window is not None:
            override["window"] = window
        try:
            with bpy.context.temp_override(**override):
                result = bpy.ops.screen.region_toggle(region_type="ASSET_SHELF")
            if result == {"FINISHED"} and bool(getattr(space, flag, False)) == bool(value):
                return True
        except Exception:  # noqa: BLE001
            pass
        try:
            setattr(space, flag, bool(value))
            return bool(getattr(space, flag, False)) == bool(value)
        except Exception:  # noqa: BLE001
            return False
    if flag == "show_region_hud":
        try:
            override = {"screen": screen, "area": area}
            if window is not None:
                override["window"] = window
            with bpy.context.temp_override(**override):
                setattr(space, flag, bool(value))
            return bool(getattr(space, flag, False)) == bool(value)
        except Exception:  # noqa: BLE001
            return False
    return _assign(space, flag, bool(value))


def _apply_space(screen, area, role: str) -> bool:
    contract = AREA_TABLE.get(role)
    if contract is None:
        return False
    space = getattr(area.spaces, "active", None)
    if space is None:
        return False
    changed = False
    flags = library_space_flags() if role == ROLE_LIBRARY else contract.get("space_flags", {})
    for flag, value in flags.items():
        if _apply_region_flag(screen, area, space, flag, bool(value)):
            changed = True
    for path, value in contract.get("settings", {}).items():
        if path in {
            "browse_mode",
            "asset_library_reference",
            "display_type",
            "display_size",
            "asset_catalog_visibility",
        }:
            continue  # asset-browser settings live on the params object, see _configure_assets
        if _nested_set(space, path, value):
            changed = True
    return changed


def _hide_navigation_bar(screen, area) -> None:
    """Hide the Properties editor's vertical tab bar (Blender's region_toggle operator)."""
    if screen is None or area is None:
        return
    name = getattr(screen, "name", "")
    if name in _NAV_BAR_HIDDEN:
        return
    try:
        region = next((item for item in area.regions if item.type == "NAVIGATION_BAR"), None)
        if region is None:
            return
        if not bpy.app.background and region.width <= 1:
            return  # hidden already, for example in a project saved from the Studio
        window = None
        try:
            for candidate in bpy.context.window_manager.windows:
                if candidate.screen == screen:
                    window = candidate
                    break
        except Exception:  # noqa: BLE001
            window = None
        override = {"screen": screen, "area": area, "region": region}
        if window is not None:
            override["window"] = window
        with bpy.context.temp_override(**override):
            result = bpy.ops.screen.region_toggle(region_type="NAVIGATION_BAR")
        if result == {"FINISHED"}:
            _NAV_BAR_HIDDEN.add(name)
    except Exception:  # noqa: BLE001
        pass


def restore_stock_region_flags(screens=None) -> None:
    """Put Blender's stock Properties header/nav bar back when leaving Studio.

    Studio hides the Properties header and NAVIGATION_BAR so the six Project tabs can draw as
    the first thing in the region; leaving Studio (Open in Blender, disabling the add-on)
    restores both, so stock Blender is untouched outside Plinth/Studio.
    """
    targets = list(screens) if screens is not None else studio_screens()
    for target in targets:
        for area in _non_bar_areas(target):
            if area_role(target, area) != ROLE_PROJECT:
                continue
            space = getattr(area.spaces, "active", None)
            if space is None or getattr(space, "type", "") != "PROPERTIES":
                continue
            try:
                _apply_region_flag(target, area, space, "show_region_header", True)
            except Exception:  # noqa: BLE001
                pass
            name = getattr(target, "name", "")
            region = next((item for item in area.regions if item.type == "NAVIGATION_BAR"), None)
            hidden = region is not None and not bpy.app.background and region.width <= 1
            if name in _NAV_BAR_HIDDEN or hidden:
                try:
                    if region is not None:
                        window = _window_for_screen(target)
                        override = {"screen": target, "area": area, "region": region}
                        if window is not None:
                            override["window"] = window
                        with bpy.context.temp_override(**override):
                            result = bpy.ops.screen.region_toggle(region_type="NAVIGATION_BAR")
                        if result == {"FINISHED"}:
                            _NAV_BAR_HIDDEN.discard(name)
                except Exception:  # noqa: BLE001
                    pass
            try:
                area.tag_redraw()
            except Exception:  # noqa: BLE001
                pass


def _library_reference(settings) -> str:
    """The asset library the Library shows: the user's Favourites while that button is on."""
    from . import asset_browser

    ui = getattr(bpy.context.window_manager, "plinth_ui", None)
    category = str(ui.library_category) if ui is not None else "ALL"
    return asset_browser.library_for_category(category, settings["asset_library_reference"])


def _params_need_update(space, params) -> bool:
    if params is None or space is None:
        return True
    contract = AREA_TABLE[ROLE_LIBRARY]
    settings = contract["settings"]
    if str(getattr(params, "asset_library_reference", "")) != _library_reference(settings):
        return True
    if str(getattr(params, "display_type", "")) != settings["display_type"]:
        return True
    if int(getattr(params, "display_size", 0) or 0) != int(settings.get("display_size", 0)):
        return True
    # The catalog filter belongs to the Library category buttons / catalog tree (Step B);
    # only bring back "All" when no catalog is selected.
    if not str(getattr(params, "catalog_id", "") or "") and (
        str(getattr(params, "asset_catalog_visibility", "")) != settings["asset_catalog_visibility"]
    ):
        return True
    flags = library_space_flags()
    for flag in (
        "show_region_ui",
        "show_region_tool_props",
        "show_region_toolbar",
        "show_region_header",
    ):
        expected = bool(flags[flag])
        if bool(getattr(space, flag, False)) != expected:
            return True
    return False


def _configure_assets(screen, area) -> bool:
    """Set the Plinth library and display/filter settings from layout-spec §1.1."""
    contract = AREA_TABLE[ROLE_LIBRARY]
    changed = _apply_space(screen, area, ROLE_LIBRARY)
    space, params = _asset_space_params(area)
    if space is None:
        return changed
    settings = contract["settings"]
    if _assign(space, "browse_mode", settings["browse_mode"]):
        changed = True
    if params is not None:
        if _assign(params, "asset_library_reference", _library_reference(settings)):
            changed = True
        for attr in ("display_type", "display_size"):
            if attr in settings and _assign(params, attr, settings[attr]):
                changed = True
        # Only reset the catalog filter while no catalog is selected: a category button or
        # the catalog tree owns it once the user picks one (spec §2.1).
        if not str(getattr(params, "catalog_id", "") or ""):
            if _assign(params, "asset_catalog_visibility", settings["asset_catalog_visibility"]):
                changed = True
        try:
            from . import asset_browser

            wm = bpy.context.window_manager
            category = str(wm.plinth_ui.library_category) if wm is not None else "ALL"
            if category and category != "ALL":
                asset_browser.apply_category(None, category)
        except Exception:  # noqa: BLE001 - the header category is optional UI state
            pass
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
            with _temporary_active_object():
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
    with _temporary_active_object():
        _configure_assets(screen, area)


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


def _apply_library(screen, area) -> None:
    """Apply the Library area contract (GUI asset conversion is timer-based)."""
    if bpy.app.background:
        with _temporary_active_object():
            if area.ui_type != AREA_TABLE[ROLE_LIBRARY]["ui_type"]:
                try:
                    area.ui_type = AREA_TABLE[ROLE_LIBRARY]["ui_type"]
                except Exception:  # noqa: BLE001
                    pass
            if area.ui_type == "ASSETS":
                _configure_assets(screen, area)
        return
    if area.ui_type != "ASSETS":
        _register_step(_ASSETS_STEP, screen.name, _FIRST_DELAY)
        return
    space, params = _asset_space_params(area)
    if _params_need_update(space, params):
        _register_step(_PARAMS_STEP, screen.name, _SECOND_DELAY)


def apply(screen) -> None:
    """Apply the area contract to ``screen`` (idempotent).

    Sets every region visibility flag and editor setting from :data:`AREA_TABLE`. In the GUI
    the Library area's ``ui_type = "ASSETS"`` and asset-browser params are applied by two
    one-shot timers (see the module docstring); in headless mode the editor type is set
    directly and the asset params are skipped because Blender leaves ``params`` as ``None``.
    """
    if screen is None:
        return
    if not _is_studio_screen(screen):
        return
    # Blender 5.2: the layout edits below corrupt the Properties context enum when made
    # with no active object (see _temporary_active_object); re-apply the Project tabs
    # afterwards so the Scene tab matches the restored "nothing active" state.
    with _temporary_active_object() as restore_active:
        for area in _non_bar_areas(screen):
            role = area_role(screen, area)
            if role is None:
                continue
            if role == ROLE_LIBRARY:
                _apply_library(screen, area)
                continue
            _apply_space(screen, area, role)
            if role == ROLE_PROJECT:
                _hide_navigation_bar(screen, area)
                try:
                    from . import project_tabs

                    project_tabs.apply_screen(screen, bpy.context)
                except Exception:  # noqa: BLE001
                    pass
            if role == ROLE_CENTRE:
                _apply_camera_frame(screen, area)
            if role == ROLE_CENTRE and not bpy.app.background:
                try:
                    area.tag_redraw()
                except Exception:  # noqa: BLE001
                    pass
    if restore_active:
        try:
            from . import project_tabs

            project_tabs.apply_screen(screen, bpy.context)
        except Exception:  # noqa: BLE001
            pass
    # Studio workspace only: colour the camera-frame surround, restore the user's value
    # whenever another workspace is active.
    surround.sync(_scene_for_screen(screen))


def _apply_to_studio_screens() -> None:
    for screen in studio_screens():
        apply(screen)


def _studio_is_shown() -> bool:
    from . import studio_shell

    return bool(studio_shell.is_studio_mode())


def _deferred_apply():
    # Restoring Blender's regions on Open in Blender triggers the msgbus watchers too; without
    # this check they would hide the Properties editor's own tabs again.
    if _ACTIVE and _studio_is_shown():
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


def _workspace_changed(*_args) -> None:
    if not _ACTIVE:
        return
    if bpy.app.background:
        try:
            _apply_to_studio_screens()
        except Exception:  # noqa: BLE001
            pass
    else:
        _schedule_apply()


def _region_flag_changed(*_args) -> None:
    """Undo a stray region toggle on the centre view (N, T, asset shelf, tool header)."""
    _workspace_changed()


def _camera_frame_changed(*_args) -> None:
    """Re-fit the camera frame when the render resolution changes (msgbus on resolution_x/y)."""
    _workspace_changed()


def _subscribe_msgbus() -> None:
    global _MSGBUS_SUBSCRIBED
    if _MSGBUS_SUBSCRIBED:
        return
    try:
        owner = _MSGBUS_OWNER
        bpy.msgbus.subscribe_rna(
            key=(bpy.types.Window, "workspace"),
            owner=owner,
            args=(),
            notify=_workspace_changed,
            options={"PERSISTENT"},
        )
        for attr in (
            "show_region_ui",
            "show_region_toolbar",
            "show_region_tool_header",
            "show_region_asset_shelf",
        ):
            bpy.msgbus.subscribe_rna(
                key=(bpy.types.SpaceView3D, attr),
                owner=owner,
                args=(),
                notify=_region_flag_changed,
                options={"PERSISTENT"},
            )
        # The camera frame's aspect ratio is the scene's render resolution.
        for attr in ("resolution_x", "resolution_y"):
            bpy.msgbus.subscribe_rna(
                key=(bpy.types.RenderSettings, attr),
                owner=owner,
                args=(),
                notify=_camera_frame_changed,
                options={"PERSISTENT"},
            )
        _MSGBUS_SUBSCRIBED = True
    except Exception:  # noqa: BLE001
        _MSGBUS_SUBSCRIBED = False


def _unsubscribe_msgbus() -> None:
    global _MSGBUS_SUBSCRIBED
    if not _MSGBUS_SUBSCRIBED:
        return
    try:
        bpy.msgbus.clear_by_owner(_MSGBUS_OWNER)
    except Exception:  # noqa: BLE001
        pass
    _MSGBUS_SUBSCRIBED = False


def resubscribe_msgbus() -> None:
    """Subscribe again after a file load: Blender drops every msgbus subscription then."""
    from . import project_tabs

    _unsubscribe_msgbus()
    _subscribe_msgbus()
    project_tabs.resubscribe_msgbus()


@bpy.app.handlers.persistent
def _load_post_handler(_dummy) -> None:
    if not _ACTIVE:
        return
    resubscribe_msgbus()
    # The loaded file has its own screens, even when their names are the same.
    _NAV_BAR_HIDDEN.clear()
    # Blender 5.2: changing editor/region state inside load_post (toggling the Properties
    # navigation bar and hiding the Library sidebar while the screen is still loading)
    # corrupts the SpaceProperties ``context`` enum, after which Object / Material / Data
    # are rejected. Defer the contract to a timer in the GUI and to the explicit
    # ``activate_active_window()`` call that open_studio / open_blend make in headless runs.
    if bpy.app.background:
        return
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
    _subscribe_msgbus()
    if _LOAD_HANDLER is None:
        try:
            if _load_post_handler not in bpy.app.handlers.load_post:
                bpy.app.handlers.load_post.append(_load_post_handler)
            _LOAD_HANDLER = _load_post_handler
        except Exception:  # noqa: BLE001
            _LOAD_HANDLER = None
    if bpy.app.background:
        try:
            _apply_to_studio_screens()
        except Exception:  # noqa: BLE001
            pass
        return
    try:
        bpy.app.timers.register(_initial_apply, first_interval=_FIRST_DELAY, persistent=True)
    except Exception:  # noqa: BLE001
        pass
    _start_frame_watch()


def unregister() -> None:
    """Remove the load_post hook and stop pending timers (idempotent)."""
    global _LOAD_HANDLER, _ACTIVE
    _ACTIVE = False
    _PENDING.clear()
    _NAV_BAR_HIDDEN.clear()
    _CAMERA_FIT.clear()
    _unsubscribe_msgbus()
    surround.restore()
    handler = _LOAD_HANDLER
    _LOAD_HANDLER = None
    if handler is not None:
        try:
            if handler in bpy.app.handlers.load_post:
                bpy.app.handlers.load_post.remove(handler)
        except Exception:  # noqa: BLE001
            pass

