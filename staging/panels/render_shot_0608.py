# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared screenshot runner for the staging panel prototypes (not part of the add-on).

Each panel's ``shot.py`` calls :func:`run` at the bottom of the script. Run one with
Blender in GUI mode, factory startup, splash off::

    /Applications/Blender.app/Contents/MacOS/Blender --factory-startup \
        --python staging/panels/shots/shot.py

The runner registers the panel module, sets up a small example scene, switches the
Properties editor to the tab the panel belongs to, saves ``screenshot.png`` next to the
script with ``screen.screenshot_area`` from a timer and quits.
"""

from __future__ import annotations

import importlib.util
import os
import pathlib
import sys
import traceback
from typing import Any, Callable

import bpy

_LOADED_MODULES: list[Any] = []
_KEPT_PREVIEWS: list[Any] = []
_UNREGISTERED_PANELS: list[Any] = []


def load_panel_module(path: str, module_name: str) -> Any:
    """Load a standalone panel module by file path and register it."""
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load panel module from {path}")
    module = importlib.util.module_from_spec(spec)
    # Blender's RNA registration resolves type annotations through sys.modules.
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    module.register()
    _LOADED_MODULES.append(module)
    return module


def write_example_png(path: str, size: int, base: tuple[float, float, float]) -> None:
    """Write a small example PNG for staging thumbnails/swatches via Blender's image API.

    These are example asset swatch colours (finish/thumbnail data), not UI theme colours.
    """
    if os.path.exists(path):
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    image = bpy.data.images.new(pathlib.Path(path).stem, size, size, alpha=True)
    pixels = [0.0] * (size * size * 4)
    for y in range(size):
        shade = 0.7 + 0.3 * (y / max(1, size - 1))
        for x in range(size):
            index = (y * size + x) * 4
            pixels[index] = min(1.0, base[0] * shade)
            pixels[index + 1] = min(1.0, base[1] * shade)
            pixels[index + 2] = min(1.0, base[2] * shade)
            pixels[index + 3] = 1.0
    image.pixels = pixels
    image.filepath_raw = path
    image.file_format = "PNG"
    image.save()
    bpy.data.images.remove(image)


def load_preview_icons(paths_by_name: dict[str, str]) -> dict[str, int]:
    """Load generated PNGs into a preview collection and return ``{name: icon_id}``."""
    import bpy.utils.previews

    collection = bpy.utils.previews.new()
    icons: dict[str, int] = {}
    for name, path in paths_by_name.items():
        preview = collection.load(name, path, "IMAGE")
        icons[name] = preview.icon_id
    _KEPT_PREVIEWS.append(collection)
    return icons


def _apply_properties_whitelist(module_name: str) -> None:
    """Unregister other Properties panels for the screenshot.

    This emulates Plinth's Studio panel whitelist (layout spec §3 rule 4) so the staging
    panel is visible at the top of the tab without scrolling past Blender's own panels.
    The Blender session is thrown away after the screenshot, so nothing is restored.
    """
    for _ in range(8):
        removed = False
        for cls in list(bpy.types.Panel.__subclasses__()):
            if getattr(cls, "__module__", "") == module_name:
                continue
            if not getattr(cls, "is_registered", False):
                continue
            if getattr(cls, "bl_space_type", "") != "PROPERTIES":
                continue
            if cls.bl_rna.identifier == "PROPERTIES_PT_options":
                continue
            try:
                bpy.utils.unregister_class(cls)
                _UNREGISTERED_PANELS.append(cls)
                removed = True
            except Exception:  # noqa: BLE001
                pass
        if not removed:
            break


def _warp_cursor() -> None:
    """Park the OS cursor over the 3D viewport so stray hover tooltips stay out of shots."""
    if sys.platform != "darwin":
        return
    try:
        import ctypes

        class _CGPoint(ctypes.Structure):
            _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]

        cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        cg.CGWarpMouseCursorPosition.argtypes = [_CGPoint]
        cg.CGWarpMouseCursorPosition.restype = ctypes.c_int
        cg.CGWarpMouseCursorPosition(_CGPoint(400.0, 400.0))
    except Exception:  # noqa: BLE001
        pass


def _pick_active(context: Any, active: str) -> None:
    """Make the active object fit the Properties tab (camera, mesh or none)."""
    view_layer = context.view_layer
    scene = context.scene
    target = None
    if active == "camera":
        target = scene.camera
    elif active in {"mesh", "cube"}:
        target = next((ob for ob in view_layer.objects if ob.type == "MESH"), None)
    if target is None:
        return
    for ob in view_layer.objects:
        ob.select_set(False)
    target.select_set(True)
    view_layer.objects.active = target


def run(
    *,
    panel_module_path: str,
    tab_context: str,
    configure: Callable[[Any, Any], None] | None = None,
    active: str = "mesh",
    output_path: str | None = None,
    module_name: str = "plinth_staging_panel",
    extra_shots: list[tuple[str, Callable[[Any], None]]] | None = None,
    menu_shot: tuple[str, str] | None = None,
) -> None:
    """Register a staging panel, configure example values and screenshot Properties.

    ``extra_shots`` is an optional list of ``(path, configure)`` pairs; after the main
    screenshot each pair is configured, redrawn and captured too (used for Output's
    Render Queue view).

    ``menu_shot`` is an optional ``(menu_idname, path)`` pair: after the panel shots, the
    named ``bpy.types.Menu`` is opened with ``wm.call_menu`` from a timer and the full
    Blender window is captured with ``screen.screenshot`` (which includes the popup menu;
    ``screenshot_area`` does not).
    """
    bpy.context.preferences.view.show_splash = False
    module = load_panel_module(panel_module_path, module_name)
    output = output_path or str(pathlib.Path(panel_module_path).parent / "screenshot.png")
    screenshots: list[tuple[str, Callable[[Any], None] | None]] = [(output, None)]
    for path, extra_configure in extra_shots or []:
        screenshots.append((path, extra_configure))
    state: dict[str, Any] = {
        "module": module,
        "configure": configure,
        "active": active,
        "tab_context": tab_context,
        "output_path": output,
        "screenshots": screenshots,
        "menu_shot": menu_shot,
    }

    def _setup() -> None:
        try:
            window = bpy.context.window_manager.windows[0]
            screen = window.screen
            area = next((item for item in screen.areas if item.type == "PROPERTIES"), None)
            if area is None:
                raise RuntimeError("No Properties editor found in the default Layout workspace")
            scene = bpy.context.scene
            # Match the Plinth startup scene units (mm in the UI, metres internally).
            scene.unit_settings.system = "METRIC"
            scene.unit_settings.scale_length = 1.0
            scene.unit_settings.length_unit = "MILLIMETERS"
            scene.unit_settings.system_rotation = "DEGREES"
            if configure is not None:
                configure(scene, module)
            _pick_active(bpy.context, active)
            _warp_cursor()
            space = area.spaces.active
            space.context = tab_context
            _apply_properties_whitelist(module_name)
            area.tag_redraw()
            state["area"] = area
            state["window"] = window
            bpy.app.timers.register(_redraw, first_interval=0.6)
        except Exception:
            traceback.print_exc()
            _quit()

    def _redraw() -> None:
        try:
            window = state["window"]
            with bpy.context.temp_override(window=window, screen=window.screen):
                bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
            bpy.app.timers.register(_capture, first_interval=0.8)
        except Exception:
            traceback.print_exc()
            _quit()
        return None

    def _capture() -> None:
        try:
            window = bpy.context.window_manager.windows[0]
            area = next((item for item in window.screen.areas if item.type == "PROPERTIES"), None)
            if area is None:
                raise RuntimeError("Properties editor disappeared before the screenshot")
            shots = state["screenshots"]
            path, _configure = shots.pop(0)
            with bpy.context.temp_override(window=window, screen=window.screen, area=area):
                result = bpy.ops.screen.screenshot_area(filepath=path)
            print(f"render_shot: {result} -> {path}")
            if shots:
                next_path, configure_alt = shots[0]
                if configure_alt is not None:
                    configure_alt(bpy.context.scene)
                _warp_cursor()
                area.tag_redraw()
                with bpy.context.temp_override(window=window, screen=window.screen):
                    bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
                bpy.app.timers.register(_capture, first_interval=0.9)
                return None
            if state.get("menu_shot") is not None and not state.get("menu_captured"):
                state["menu_captured"] = True
                _open_menu()
                return None
        except Exception:
            traceback.print_exc()
        _quit()
        return None

    def _view3d(window: Any) -> tuple[Any, Any]:
        view_area = next(
            (item for item in window.screen.areas if item.type == "VIEW_3D"), None
        )
        if view_area is None:
            raise RuntimeError("No 3D Viewport found for the menu screenshot")
        view_region = next(
            (region for region in view_area.regions if region.type == "WINDOW"), None
        )
        if view_region is None:
            raise RuntimeError("No window region found in the 3D Viewport")
        return view_area, view_region

    def _open_menu() -> None:
        try:
            window = state["window"]
            view_area, view_region = _view3d(window)
            # Cursor was already warped in _setup; warping here queues a mouse-move event
            # that closes the popup menu as soon as it opens.
            with bpy.context.temp_override(
                window=window, screen=window.screen, area=view_area, region=view_region
            ):
                result = bpy.ops.wm.call_menu(name=state["menu_shot"][0])
            print(f"render_shot: call_menu {result}")
            bpy.app.timers.register(_capture_menu, first_interval=1.0)
        except Exception:
            traceback.print_exc()
            _quit()
        return None

    def _capture_menu() -> None:
        try:
            window = bpy.context.window_manager.windows[0]
            path = state["menu_shot"][1]
            view_area, view_region = _view3d(window)
            # An area capture first forces the popup menu to render; only the following
            # full-window ``screen.screenshot`` includes the menu (the area capture alone
            # does not, and is overwritten by the full-window image).
            with bpy.context.temp_override(
                window=window, screen=window.screen, area=view_area, region=view_region
            ):
                bpy.ops.screen.screenshot_area(filepath=path)
            with bpy.context.temp_override(window=window, screen=window.screen):
                result = bpy.ops.screen.screenshot(filepath=path)
            print(f"render_shot: {result} -> {path}")
        except Exception:
            traceback.print_exc()
        _quit()
        return None

    def _quit() -> None:
        try:
            for _ in range(8):
                pending = [cls for cls in _UNREGISTERED_PANELS if not cls.is_registered]
                if not pending:
                    break
                for cls in pending:
                    try:
                        bpy.utils.register_class(cls)
                    except Exception:  # noqa: BLE001
                        pass
            _UNREGISTERED_PANELS.clear()
            bpy.ops.wm.quit_blender()
        except Exception:
            traceback.print_exc()

    bpy.app.timers.register(_setup, first_interval=2.0)
