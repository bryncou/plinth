# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Studio shell lifecycle: bl_app_override setup, top bar, gizmos, keymaps and draw handler."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import bpy

from ..core import compat as compat_core
from ..core import studio as studio_core
from . import (
    defaults,
    draw_hooks,
    ground_lock,
    icons,
    panel_whitelist,
    screen_choices,
    screen_contract,
    studio_draw,
    surround,
)

# Colours for the Stage 01 navigation Gizmo (kept until Step D replaces it with Blender's).

_OVERRIDE = None
_TEMPLATE_ACTIVE = False
_STUDIO_MODE = False
_DRAW_HANDLE = None
_KEYMAPS: list[Any] = []
_KEYMAP_ITEMS: list[Any] = []
_MENU_FUNC = None
_TIMER_PENDING = False
_PREF_SNAPSHOT: list[tuple[Any, str, Any]] = []
_EXIT_HANDLER = None


def _layout_pref_overrides() -> list[tuple[str, str, Any]]:
    """Preferences kept inside Studio only: (group, attribute, Studio value)."""
    return [
        ("view", "show_view_name", False),
        ("view", "show_object_info", False),
        ("apps", "show_regions_visibility_toggle", False),
        ("apps", "show_corner_split", False),
        ("system", "use_region_overlap", True),
    ]


def _suppress_viewport_info() -> None:
    """Apply Studio-only viewport and layout preferences; snapshot originals once."""
    global _EXIT_HANDLER
    if _PREF_SNAPSHOT:
        return
    prefs = bpy.context.preferences
    for group, attr, value in _layout_pref_overrides():
        owner = getattr(prefs, group, None)
        if owner is None or not hasattr(owner, attr):
            continue
        try:
            _PREF_SNAPSHOT.append((owner, attr, getattr(owner, attr)))
            setattr(owner, attr, value)
        except Exception:  # noqa: BLE001
            pass
    if _PREF_SNAPSHOT and _EXIT_HANDLER is None:
        try:
            if _exit_pre_handler not in bpy.app.handlers.exit_pre:
                bpy.app.handlers.exit_pre.append(_exit_pre_handler)
            _EXIT_HANDLER = _exit_pre_handler
        except Exception:  # noqa: BLE001
            _EXIT_HANDLER = None


def _restore_viewport_info() -> None:
    global _EXIT_HANDLER
    while _PREF_SNAPSHOT:
        view, attr, value = _PREF_SNAPSHOT.pop()
        try:
            setattr(view, attr, value)
        except Exception:  # noqa: BLE001
            pass
    if _EXIT_HANDLER is not None:
        try:
            if _EXIT_HANDLER in bpy.app.handlers.exit_pre:
                bpy.app.handlers.exit_pre.remove(_EXIT_HANDLER)
        except Exception:  # noqa: BLE001
            pass
        _EXIT_HANDLER = None


@bpy.app.handlers.persistent
def _exit_pre_handler(_dummy) -> None:
    _restore_viewport_info()
    surround.restore()


@bpy.app.handlers.persistent
def _exit_teardown_handler(_dummy) -> None:
    """Restore Blender's stock panels/headers on exit before bundled add-ons unregister.

    While Studio is active ``bl_app_override`` unregisters the stock Properties panels (the
    whitelist filter) and the studio classes are unregistered. Blender does not call an app
    template's unregister() on quit in headless runs, so the bundled Cycles add-on's
    ``unregister`` would fail on its own missing ``RENDER_PT_context`` class. Tearing the
    Studio override down at ``exit_pre`` puts every class back first.
    """
    try:
        _teardown_studio_ui()
    except Exception:  # noqa: BLE001 - never block Blender exit
        pass



def is_studio_mode() -> bool:
    return _STUDIO_MODE and _TEMPLATE_ACTIVE


def is_template_active() -> bool:
    return _TEMPLATE_ACTIVE


def is_override_active() -> bool:
    return _OVERRIDE is not None


_TEMPLATE_STARTUP = (
    Path(__file__).resolve().parents[1] / "app_template" / "plinth_studio" / "startup.blend"
)


def _same_file(a: str, b: Path) -> bool:
    try:
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(
            os.path.abspath(str(b))
        )
    except Exception:  # noqa: BLE001
        return False


def _is_template_startup_file() -> bool:
    """Whether the loaded file is the generated Studio template startup file.

    A normal launch loads the template startup as a new untitled file: ``bpy.data.filepath``
    is empty while the Studio workspace exists, which counts as the template startup.
    """
    try:
        current = str(bpy.data.filepath or "")
    except Exception:  # noqa: BLE001
        return False
    if not current:
        try:
            return bpy.data.workspaces.get(studio_core.STUDIO_NAME) is not None
        except Exception:  # noqa: BLE001
            return False
    if _same_file(current, _TEMPLATE_STARTUP):
        return True
    try:
        from .. import template_installer

        return _same_file(current, template_installer.installed_template_dir() / "startup.blend")
    except Exception:  # noqa: BLE001
        return False


def _ensure_studio_workspace() -> bool:
    """Append the Studio workspace from the bundled template when an adopted file lacks it.

    This is the documented UI exception for ordinary .blends opened in Studio: only the Studio
    workspace/screen is added, and only when the user saves while Studio is shown.
    """
    if bpy.data.workspaces.get(studio_core.STUDIO_NAME) is not None:
        return False
    if not _TEMPLATE_STARTUP.is_file():
        return False
    try:
        with bpy.data.libraries.load(str(_TEMPLATE_STARTUP), link=False) as (
            data_from,
            data_to,
        ):
            if studio_core.STUDIO_NAME not in list(data_from.workspaces):
                return False
            data_to.workspaces = [studio_core.STUDIO_NAME]
    except Exception:  # noqa: BLE001
        return False
    try:
        workspace = bpy.data.workspaces.get(studio_core.STUDIO_NAME)
        for window in bpy.context.window_manager.windows:
            if workspace is not None:
                window.workspace = workspace
    except Exception:  # noqa: BLE001
        pass
    return bpy.data.workspaces.get(studio_core.STUDIO_NAME) is not None


class PLINTH_MT_app(bpy.types.Menu):
    """Plinth app menu: Studio, defaults and the Open in Blender escape hatch."""

    bl_idname = "PLINTH_MT_app"
    bl_label = "Plinth"

    def draw(self, context):
        layout = self.layout
        if is_studio_mode():
            layout.operator("plinth.open_in_blender", text="Open in Blender", icon="BLENDER")
            layout.operator(
                "plinth.screen_choices_show",
                text="Choose What Shows...",
                icon="HIDE_OFF",
            )
        else:
            layout.operator("plinth.back_to_studio", text="Back to Studio", icon="HOME")
        # Studio hides Blender's Edit menu, so this is the visible way to Preferences.
        layout.operator("screen.userpref_show", text="Blender Settings...", icon="PREFERENCES")
        layout.separator()
        layout.operator("plinth.studio_defaults", text="Studio Defaults")
        layout.operator("plinth.open_studio", text="Open Plinth Studio", icon="FILE_NEW")


class PLINTH_MT_project(bpy.types.Menu):
    """Project menu for the Studio top bar."""

    bl_idname = "PLINTH_MT_project"
    bl_label = "Project"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = "INVOKE_AREA"
        layout.operator("plinth.open_blend", text=compat_core.OPEN_BLEND_LABEL, icon="FILE_FOLDER")
        layout.operator("wm.append", text=compat_core.APPEND_BLEND_LABEL)
        layout.operator("wm.save_mainfile", text="Save", icon="FILE_TICK")
        layout.operator("wm.save_as_mainfile", text="Save As...")
        layout.operator(
            "plinth.save_as_package",
            text=compat_core.SAVE_AS_PACKAGE_LABEL,
            icon="FILE_TICK",
        )
        layout.separator()
        try:
            if context.scene is not None and context.scene.render.engine != "CYCLES":
                layout.operator(
                    "plinth.switch_to_cycles",
                    text=compat_core.SWITCH_TO_CYCLES_LABEL,
                    icon="ERROR",
                )
                layout.separator()
        except Exception:  # noqa: BLE001
            pass
        if is_studio_mode():
            layout.operator("plinth.open_in_blender", text="Open in Blender", icon="BLENDER")
        else:
            layout.operator("plinth.back_to_studio", text="Back to Studio", icon="HOME")


# The top row buttons in their v11 order: (choice key, widget, idname, text, icon).
_TOP_ROW_BUTTONS: tuple[tuple[str, str, str, str, str], ...] = (
    ("top_select", "operator", "plinth.select", "Select", "RESTRICT_SELECT_OFF"),
    ("top_move", "operator", "plinth.move", "Move", "OBJECT_ORIGIN"),
    ("top_place_highlight", "operator", "plinth.place_highlight", "Place Highlight", "LIGHT_SUN"),
    ("top_camera", "operator", "plinth.cam_select", "Camera", "CAMERA_DATA"),
    ("top_set_target", "menu", "PLINTH_MT_camera_target", "Set target", "CURSOR"),
    ("top_frame", "operator", "plinth.cam_frame", "Frame", "ZOOM_ALL"),
    ("top_walkthrough", "operator", "plinth.cam_walk", "Walkthrough", "FORWARD"),
)

_TOP_ROW_MENU_UNITS = 5.0


class PLINTH_HT_topbar(bpy.types.Header):
    """Studio top bar drawn in place of Blender's stock TOPBAR_HT_upper_bar."""

    bl_space_type = "TOPBAR"

    def draw(self, context):
        layout = self.layout
        alignment = getattr(context.region, "alignment", "LEFT")
        if alignment == "RIGHT":
            PLINTH_HT_topbar._draw_right(layout)
        else:
            PLINTH_HT_topbar._draw_left(layout, context)

    @staticmethod
    def _draw_left(layout, context=None) -> None:
        row = layout.row()
        row.menu("PLINTH_MT_app", text="Plinth")
        row.menu("PLINTH_MT_project", text="Project")
        row.menu("TOPBAR_MT_file_import", text="Import")
        enabled = [
            item for item in _TOP_ROW_BUTTONS if screen_choices.choice(item[0])
        ]
        if enabled:
            row.separator(type="LINE")
            for _key, kind, idname, text, icon in enabled:
                if kind == "menu":
                    # A header menu sizes itself too small for an icon and a name ("Set tar...").
                    item = row.row()
                    item.ui_units_x = _TOP_ROW_MENU_UNITS
                    item.menu(idname, text=text, icon=icon)
                else:
                    row.operator(idname, text=text, icon=icon)
        try:
            if context is not None and context.scene.render.engine != "CYCLES":
                row.separator(type="LINE")
                row.operator(
                    "plinth.switch_to_cycles",
                    text=compat_core.SWITCH_TO_CYCLES_LABEL,
                    icon="ERROR",
                )
        except Exception:  # noqa: BLE001
            pass
        try:
            shell_module = sys.modules.get(f"{__package__}.file_compat")
            if shell_module is not None:
                warning_count = len(shell_module.active_warnings())
                if warning_count:
                    row.separator(type="LINE")
                    row.operator(
                        "plinth.show_warnings",
                        text=compat_core.warning_button_label(warning_count),
                        icon="ERROR",
                    )
        except Exception:  # noqa: BLE001
            pass

    @staticmethod
    def _draw_right(layout) -> None:
        row = layout.row()
        row.alignment = "RIGHT"
        if screen_choices.choice("top_search"):
            row.operator("wm.search_menu", text="Search", icon="VIEWZOOM")
        row.operator("plinth.add_render", text="Add to Queue", icon=icons.ADD)
        row.operator("render.render", text="Render", icon="RENDER_STILL")


class PLINTH_HT_view3d_header(bpy.types.Header):
    """Studio 3D Viewport header replacement: draws nothing while Studio is active."""

    bl_space_type = "VIEW_3D"

    def draw(self, context):
        return None


_UISTUDIO_CLASSES: tuple[type[Any], ...] = (
    PLINTH_MT_app,
    PLINTH_MT_project,
    *screen_choices.studio_classes,
)

_PATCHED_HEADERS: list[tuple[type, Any]] = []


# Blender's own whitelisted Properties panels, relabelled / ordered while Studio is active.
# Blender copies ``bl_label`` and ``bl_order`` into the C panel type when a class is
# registered, so an already-registered stock panel is unregistered and registered again with
# the Studio values (and restored the same way on teardown). ``bl_order``: Plinth's own
# panels are 0, the Scene tab's Blender panels are 10 (Position) and 20 (Visibility), the
# Camera tab's are 20..40 (DOF + Aperture, Camera, Safe areas).
_STOCK_PANEL_TUNING: tuple[tuple[str, str | None, int], ...] = (
    ("OBJECT_PT_transform", "Position", 10),
    ("OBJECT_PT_visibility", None, 20),
    ("DATA_PT_camera_dof", None, 20),
    ("DATA_PT_camera_dof_aperture", None, 21),
    ("CYCLES_CAMERA_PT_dof", None, 20),
    ("CYCLES_CAMERA_PT_dof_aperture", None, 21),
    ("DATA_PT_camera", None, 30),
    ("DATA_PT_camera_safe_areas", None, 40),
    # Environment tab: Plinth Environments (0) and Settings (10), then Blender's World
    # Surface (20) and Settings (30).
    ("CYCLES_WORLD_PT_surface", None, 20),
    ("CYCLES_WORLD_PT_settings", None, 30),
    # Lighting tab: Plinth Studio (0), Lights (10) and LightMix (20), then Blender's Light
    # Paths (30) and sub-panels (31-34), then Sampling (40) and its sub-panels (41-44).
    ("CYCLES_RENDER_PT_light_paths", None, 30),
    ("CYCLES_RENDER_PT_light_paths_max_bounces", None, 31),
    ("CYCLES_RENDER_PT_light_paths_clamping", None, 32),
    ("CYCLES_RENDER_PT_light_paths_caustics", None, 33),
    ("CYCLES_RENDER_PT_light_paths_fast_gi", None, 34),
    ("CYCLES_RENDER_PT_sampling", None, 40),
    # A re-registered parent loses its sub-panels, so they are registered again after it.
    ("CYCLES_RENDER_PT_sampling_viewport", None, 41),
    ("CYCLES_RENDER_PT_sampling_viewport_denoise", None, 42),
    ("CYCLES_RENDER_PT_sampling_render", None, 43),
    ("CYCLES_RENDER_PT_sampling_render_denoise", None, 44),
    # Image tab: Plinth Resolution (0), Image styles (5) and the settings below it, then
    # Blender's Output (40).
    ("RENDER_PT_output", None, 40),
)

# (original registration index, class, original bl_label, had bl_order, original bl_order)
_RETUNED_PANELS: list[tuple[int, Any, str, bool, Any]] = []


def _registered_panel_order() -> dict[Any, int]:
    """Registration order of the registered Panel classes (the Properties draw order tie)."""
    try:
        import bl_app_override
    except Exception:  # noqa: BLE001
        return {}
    order: dict[Any, int] = {}
    try:
        for index, cls in enumerate(bl_app_override.class_filter(bpy.types.Panel)):
            order.setdefault(cls, index)
    except Exception:  # noqa: BLE001
        return {}
    return order


def _retune_stock_panels() -> None:
    """Show ``OBJECT_PT_transform`` as "Position" and order Blender's panels in Studio."""
    if _RETUNED_PANELS:
        return
    order = _registered_panel_order()
    entries: list[tuple[int, Any, str | None, int, str, bool, Any, bool]] = []
    for name, label, panel_order in _STOCK_PANEL_TUNING:
        cls = getattr(bpy.types, name, None)
        if cls is None or not getattr(cls, "is_registered", False):
            continue
        entries.append(
            (
                order.get(cls, 1 << 30),
                cls,
                label,
                panel_order,
                str(getattr(cls, "bl_label", "") or ""),
                "bl_order" in cls.__dict__,
                cls.__dict__.get("bl_order"),
                True,
            )
        )
    if not entries:
        return
    entries.sort(key=lambda item: item[0])
    # Unregister children before parents, then register parents before children.
    for entry in reversed(entries):
        try:
            bpy.utils.unregister_class(entry[1])
        except Exception:  # noqa: BLE001
            pass
    for index, cls, label, panel_order, original_label, had_order, original_order, _was in entries:
        try:
            if label is not None:
                cls.bl_label = label
            cls.bl_order = int(panel_order)
            bpy.utils.register_class(cls)
            _RETUNED_PANELS.append((index, cls, original_label, had_order, original_order))
        except Exception:  # noqa: BLE001
            # Never leave a stock panel unregistered: put the original back.
            try:
                cls.bl_label = original_label
                if had_order:
                    cls.bl_order = original_order
                else:
                    try:
                        delattr(cls, "bl_order")
                    except AttributeError:
                        pass
                bpy.utils.register_class(cls)
            except Exception:  # noqa: BLE001
                pass


def _restore_stock_panels() -> None:
    """Put Blender's stock panel labels and orders back, in their original order."""
    if not _RETUNED_PANELS:
        return
    entries = sorted(_RETUNED_PANELS, key=lambda item: item[0])
    _RETUNED_PANELS.clear()
    for _index, cls, _label, _had, _order in reversed(entries):
        try:
            if getattr(cls, "is_registered", False):
                bpy.utils.unregister_class(cls)
        except Exception:  # noqa: BLE001
            pass
    for _index, cls, original_label, had_order, original_order in entries:
        try:
            cls.bl_label = original_label
            if had_order:
                cls.bl_order = original_order
            else:
                try:
                    delattr(cls, "bl_order")
                except AttributeError:
                    pass
            bpy.utils.register_class(cls)
        except Exception:  # noqa: BLE001
            try:
                bpy.utils.register_class(cls)
            except Exception:  # noqa: BLE001
                pass


def _patch_stock_headers() -> None:
    """Replace stock header draw methods while keeping the classes registered.

    Unregistering ``VIEW3D_HT_header`` breaks the bundled Cycles add-on (it appends its pause
    overlay to that class when enabled). Patching the draw method replaces the visible UI while
    keeping ``append``/``remove`` usable for Cycles and other add-ons.
    """
    import bl_app_override

    if _PATCHED_HEADERS:
        return
    for cls in bl_app_override.class_filter(bpy.types.Header, bl_space_type="TOPBAR"):
        if cls.__name__.startswith("PLINTH_"):
            continue
        _PATCHED_HEADERS.append((cls, cls.draw))
        cls.draw = PLINTH_HT_topbar.draw
    for cls in bl_app_override.class_filter(bpy.types.Header, bl_space_type="VIEW_3D"):
        if cls.__name__.startswith("PLINTH_"):
            continue
        _PATCHED_HEADERS.append((cls, cls.draw))
        cls.draw = PLINTH_HT_view3d_header.draw
    for cls in bl_app_override.class_filter(bpy.types.Header, bl_space_type="STATUSBAR"):
        if cls.__name__.startswith("PLINTH_"):
            continue
        _PATCHED_HEADERS.append((cls, cls.draw))
        cls.draw = PLINTH_HT_view3d_header.draw
    # The Library (Asset Browser) header: the one-row Plinth Library header while Studio is
    # active and the space browses assets, the stock header everywhere else (spec §2.1).
    from . import asset_browser

    for cls in bl_app_override.class_filter(bpy.types.Header, bl_space_type="FILE_BROWSER"):
        if cls.__name__.startswith("PLINTH_"):
            continue
        _PATCHED_HEADERS.append((cls, cls.draw))
        cls.draw = asset_browser.make_filebrowser_header_draw(cls.draw)
    # The Asset Browser's Display popover holds the "Drop applies to" setting in Studio
    # (the stock panel draws everywhere else, and in plain Blender).
    display_panel = getattr(bpy.types, "FILEBROWSER_PT_display", None)
    if display_panel is not None:
        _PATCHED_HEADERS.append((display_panel, display_panel.draw))
        display_panel.draw = asset_browser.make_filebrowser_display_draw(display_panel.draw)


def _restore_stock_headers() -> None:
    for cls, original in reversed(_PATCHED_HEADERS):
        try:
            cls.draw = original  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass
    _PATCHED_HEADERS.clear()


def pivot_on_parts(region_3d, scene, view_layer=None) -> bool:
    """Make Blender's camera-view orbit turn around the product centre.

    With ``lock_camera`` on, Blender orbits the camera around the point ``view_distance``
    along the camera's view axis. Setting that distance to the product centre's depth puts
    the pivot on the centre (the closest point on the view axis when the camera looks away).
    """
    from mathutils import Vector

    from .studio_ops import _parts_centre

    camera = getattr(scene, "camera", None)
    if camera is None or region_3d is None:
        return False
    try:
        layer = view_layer or bpy.context.view_layer
        centre = _parts_centre(scene, layer)
    except Exception:  # noqa: BLE001
        return False
    if centre is None:
        return False
    world = camera.matrix_world
    forward = (world.to_3x3() @ Vector((0.0, 0.0, -1.0))).normalized()
    depth = (centre - world.translation).dot(forward)
    if depth <= 1.0e-4:
        return False
    region_3d.view_distance = depth
    return True


def pivot_studio_views(context=None) -> None:
    """Re-centre the orbit pivot of every Studio camera view on the product."""
    scene = bpy.context.scene
    for _window, screen in _window_screens():
        if screen not in _studio_screens():
            continue
        for area in studio_draw.viewport_areas(screen):
            space = area.spaces.active
            region_3d = getattr(space, "region_3d", None)
            if region_3d is not None and region_3d.view_perspective == "CAMERA":
                pivot_on_parts(region_3d, scene)


# Viewport overlays Studio switches off, with Blender's own default for each. Leaving Studio
# puts these defaults back, so lights, cameras and the grid show again. The selection outline
# stays on: it shows which part is picked, and overlays never reach a render.
_STUDIO_OVERLAYS_OFF: dict[str, bool] = {
    "show_ortho_grid": True,
    "show_floor": True,
    "show_axis_x": True,
    "show_axis_y": True,
    "show_axis_z": False,
    "show_object_origins": True,
    "show_object_origins_all": False,
    "show_relationship_lines": True,
    "show_cursor": True,
    "show_camera_guides": True,
    "show_extras": True,
    "show_light_colors": False,
    "show_bones": True,
    "show_face_orientation": False,
    "show_fade_inactive": False,
    "show_xray_bone": False,
    "show_motion_paths": True,
    "show_onion_skins": False,
    "show_look_dev": False,
    "show_wireframes": False,
    "show_statvis": False,
    "show_stats": False,
    "show_performance": False,
}

# Viewport gizmos Studio switches off; every one is on in Blender by default.
_STUDIO_GIZMOS_OFF: tuple[str, ...] = (
    "show_gizmo_context",
    "show_gizmo_tool",
    "show_gizmo_modifier",
    "show_gizmo_empty_image",
    "show_gizmo_empty_force_field",
    "show_gizmo_light_size",
    "show_gizmo_light_look_at",
    "show_gizmo_camera_lens",
    "show_gizmo_camera_dof_distance",
)


def _apply_space_studio(space, *, rendered: bool) -> None:
    space.shading.type = "RENDERED" if rendered else "SOLID"
    # Stage 05c: the Studio always looks through a camera; Blender's own navigation
    # gizmo and Walkthrough move the camera because lock_camera is on.
    try:
        space.lock_camera = True
    except (AttributeError, TypeError):
        pass
    if rendered:
        try:
            region_3d = space.region_3d
            scene = bpy.context.scene
            if region_3d is not None and getattr(scene, "camera", None) is not None:
                region_3d.view_perspective = "CAMERA"
                pivot_on_parts(region_3d, scene)
        except (AttributeError, TypeError):
            pass
    # Region visibility flags (header, HUD, tool shelf, sidebar, asset shelf) are owned by
    # screen_contract.apply: show_region_hud crashes without a window context in headless
    # runs and show_region_asset_shelf is only safely toggled by Blender's region operator.
    overlay = getattr(space, "overlay", None)
    if overlay is not None:
        overlay.show_overlays = bool(rendered)
        if rendered:
            # Keep only the native Cycles engine-info line ("Sample current/max") and the
            # outline round the picked parts; grid, axes, cursor and helpers are off.
            overlay.show_text = True
            overlay.show_outline_selected = True
            for flag in _STUDIO_OVERLAYS_OFF:
                if hasattr(overlay, flag):
                    try:
                        setattr(overlay, flag, False)
                    except (AttributeError, TypeError):
                        pass
    space.show_gizmo = bool(rendered)
    if rendered:
        for flag in _STUDIO_GIZMOS_OFF:
            if hasattr(space, flag):
                try:
                    setattr(space, flag, False)
                except (AttributeError, TypeError):
                    pass


def _apply_space_blender(space) -> None:
    for flag in ("show_region_header", "show_region_tool_header", "show_region_toolbar"):
        if hasattr(space, flag):
            try:
                setattr(space, flag, True)
            except (AttributeError, TypeError):
                pass
    if hasattr(space, "show_region_ui"):
        try:
            space.show_region_ui = False
        except (AttributeError, TypeError):
            pass
    overlay = getattr(space, "overlay", None)
    if overlay is not None:
        overlay.show_overlays = True
        for flag, default in _STUDIO_OVERLAYS_OFF.items():
            if hasattr(overlay, flag):
                setattr(overlay, flag, default)
    try:
        space.lock_camera = False
    except (AttributeError, TypeError):
        pass
    space.show_gizmo = True
    for flag in ("show_gizmo_navigate", *_STUDIO_GIZMOS_OFF):
        if hasattr(space, flag):
            try:
                setattr(space, flag, True)
            except (AttributeError, TypeError):
                pass


def _role_for_areas(screen) -> list[str | None]:
    areas = studio_draw.viewport_areas(screen)
    if len(areas) == 1:
        return [studio_core.ROLE_CENTER]
    rects = [(area.x, area.y, area.width, area.height) for area in areas]
    roles = studio_core.assign_viewport_roles(rects)
    if len(areas) == 4 and any(rect[2] <= 0 or rect[3] <= 0 for rect in rects):
        roles = [
            studio_core.ROLE_CENTER,
            studio_core.ROLE_BOTTOM,
            studio_core.ROLE_LEFT,
            studio_core.ROLE_RIGHT,
        ]
    return roles


def _all_screens() -> list:
    return [screen for _window, screen in _window_screens()]


def _studio_screens() -> list:
    """Screens belonging to the Studio workspace (never the stock Layout fallback)."""
    return screen_contract.studio_screens()


# Layout-spec §2.4 / §3 rule 5: other add-ons stay out of Plinth workspaces.
PLINTH_WORKSPACE_NAMES: tuple[str, ...] = (studio_core.STUDIO_NAME,)
# Real owner ids in Blender 5.2.2: the extension module id (bl_ext.user_default.plinth)
# and the bundled Cycles add-on ('cycles').
CYCLES_OWNER_ID = "cycles"


def plinth_owner_id() -> str:
    """Plinth's own add-on module id as used by workspace owner filtering in Blender 5.2."""
    try:
        for name in bpy.context.preferences.addons.keys():
            if name == "plinth" or name.endswith(".plinth"):
                return str(name)
    except Exception:  # noqa: BLE001
        pass
    package = str(__package__ or "plinth.ui")
    return package.rsplit(".", 1)[0] if "." in package else "plinth"


def workspace_owner_ids() -> tuple[str, ...]:
    """Owner ids a Plinth workspace allows: Plinth itself and Cycles."""
    return (plinth_owner_id(), CYCLES_OWNER_ID)


def _plinth_workspaces() -> list:
    """Existing Plinth workspaces; empty during template activation's restricted context."""
    try:
        data = bpy.data.workspaces
    except Exception:  # noqa: BLE001
        return []
    workspaces: list = []
    for name in PLINTH_WORKSPACE_NAMES:
        try:
            item = data.get(name)
        except Exception:  # noqa: BLE001
            item = None
        if item is not None:
            workspaces.append(item)
    return workspaces


def apply_workspace_owner_filter(workspace=None) -> None:
    """Set ``use_filter_by_owner`` and the Plinth/Cycles owner ids (idempotent)."""
    workspaces = [workspace] if workspace is not None else _plinth_workspaces()
    for item in workspaces:
        try:
            existing = {str(owner.name) for owner in item.owner_ids}
            for owner_id in workspace_owner_ids():
                if owner_id not in existing:
                    item.owner_ids.new(owner_id)
            item.use_filter_by_owner = True
        except Exception:  # noqa: BLE001
            pass


def _window_screens() -> list[tuple[Any, Any]]:
    pairs: list[tuple[Any, Any]] = []
    try:
        for window in bpy.context.window_manager.windows:
            if window.screen is not None:
                pairs.append((window, window.screen))
    except Exception:  # noqa: BLE001
        pass
    if not pairs:
        try:
            pairs = [(None, screen) for screen in bpy.data.screens]
        except Exception:  # noqa: BLE001
            pairs = []
    return pairs


def _apply_area_with_context(window, screen, area, callback) -> None:
    """Run a space-property update with a proper window/area context (GUI-safe)."""
    region = next((item for item in area.regions if item.type == "WINDOW"), None)
    try:
        if window is not None and not bpy.app.background:
            with bpy.context.temp_override(
                window=window, screen=screen, area=area, region=region
            ):
                callback()
        else:
            callback()
    except Exception:  # noqa: BLE001
        pass


def apply_studio_viewports(context=None) -> None:
    """Apply Studio viewport settings to Studio screens only (idempotent)."""
    _suppress_viewport_info()
    studio_screens = _studio_screens()
    for window, screen in _window_screens():
        if studio_screens and screen not in studio_screens:
            continue
        areas = studio_draw.viewport_areas(screen)
        roles = _role_for_areas(screen)
        for index, area in enumerate(areas):
            role = roles[index] if index < len(roles) else None
            space = area.spaces.active
            if space is None or space.type != "VIEW_3D":
                continue
            _apply_area_with_context(
                window,
                screen,
                area,
                lambda space=space, role=role: _apply_space_studio(
                    space, rendered=role == studio_core.ROLE_CENTER
                ),
            )
            try:
                area.tag_redraw()
            except Exception:  # noqa: BLE001
                pass
        try:
            if window is not None:
                with bpy.context.temp_override(window=window, screen=screen):
                    screen.show_statusbar = False
            else:
                screen.show_statusbar = False
        except Exception:  # noqa: BLE001
            pass
    # Stage 05c: Blender's own navigation moves the camera; locked cameras hide the gizmo.
    try:
        from . import camera_builder

        camera_builder.sync_lock_gizmo(context)
    except Exception:  # noqa: BLE001
        pass


def apply_blender_viewports(context=None) -> None:
    """Restore stock Blender viewport chrome for the Open in Blender session mode."""
    _restore_viewport_info()
    surround.restore()
    studio_screens = _studio_screens()
    for window, screen in _window_screens():
        if studio_screens and screen not in studio_screens:
            continue
        for area in studio_draw.viewport_areas(screen):
            space = area.spaces.active
            if space is None or space.type != "VIEW_3D":
                continue
            _apply_area_with_context(
                window, screen, area, lambda space=space: _apply_space_blender(space)
            )
            try:
                area.tag_redraw()
            except Exception:  # noqa: BLE001
                pass
        try:
            if window is not None:
                with bpy.context.temp_override(window=window, screen=screen):
                    screen.show_statusbar = True
            else:
                screen.show_statusbar = True
        except Exception:  # noqa: BLE001
            pass


def _ui_classes_to_filter() -> list[type]:
    """Stock 3D Viewport panels whose content is filtered out in Studio mode."""
    import bl_app_override

    classes: list[type] = []
    for cls in bl_app_override.class_filter(
        bpy.types.Panel, bl_space_type="VIEW_3D", bl_region_type="UI"
    ):
        if not cls.__name__.startswith("PLINTH_"):
            classes.append(cls)
    return classes


def _ignore_any(*_args, **_kwargs) -> bool:
    return True


def _setup_override() -> None:
    global _OVERRIDE
    if _OVERRIDE is not None:
        return
    from bl_app_override.helpers import AppOverrideState

    class _StudioOverrideState(AppOverrideState):
        class_ignore = staticmethod(panel_whitelist.ignored_panel_classes)
        ui_ignore_classes = staticmethod(_ui_classes_to_filter)
        ui_ignore_operator = staticmethod(_ignore_any)
        ui_ignore_menu = staticmethod(_ignore_any)
        ui_ignore_property = staticmethod(_ignore_any)
        ui_ignore_label = staticmethod(_ignore_any)

    override = _StudioOverrideState()
    override.setup()
    _OVERRIDE = override


def _teardown_override() -> None:
    global _OVERRIDE
    if _OVERRIDE is None:
        return
    override = _OVERRIDE
    _OVERRIDE = None
    override.teardown()


_REGISTERED_STUDIO_CLASSES: set[type] = set()


def _studio_class_registered(cls) -> bool:
    flag = getattr(cls, "is_registered", None)
    if flag is not None:
        return bool(flag)
    return cls in _REGISTERED_STUDIO_CLASSES


def _register_studio_classes() -> None:
    for cls in _UISTUDIO_CLASSES:
        if _studio_class_registered(cls):
            continue
        try:
            bpy.utils.register_class(cls)
            _REGISTERED_STUDIO_CLASSES.add(cls)
        except Exception:  # noqa: BLE001 - keep the shell usable if one UI class fails
            pass


def _unregister_studio_classes() -> None:
    for cls in reversed(_UISTUDIO_CLASSES):
        if not _studio_class_registered(cls):
            continue
        try:
            bpy.utils.unregister_class(cls)
        except Exception:  # noqa: BLE001
            pass
        _REGISTERED_STUDIO_CLASSES.discard(cls)


# Shortcuts Studio adds, per Blender keymap. A viewport click or key press goes through the
# object keymaps before "3D View", so a key that Blender already uses there has to be added
# there too: in "3D View" H would hide the picked part and Tab would open Edit Mode first.
_SHORTCUTS: tuple[tuple[str, str, tuple[tuple[str, str, str, dict[str, bool]], ...]], ...] = (
    (
        "Object Mode",
        "EMPTY",
        (
            ("plinth.place_highlight", "H", "PRESS", {}),
            ("plinth.material_edit_at", "LEFTMOUSE", "DOUBLE_CLICK", {}),
        ),
    ),
    (
        "Object Non-modal",
        "EMPTY",
        (("plinth.studio_locked", "TAB", "PRESS", {}),),
    ),
    (
        "3D View",
        "VIEW_3D",
        (
            ("plinth.frame_all", "F", "PRESS", {}),
            ("plinth.frame_selected", "F", "PRESS", {"shift": True}),
            # Stage 05: scroll over a selected Softbox changes brightness, Ctrl+scroll its size.
            ("plinth.light_scroll_up", "WHEELUPMOUSE", "PRESS", {}),
            ("plinth.light_scroll_down", "WHEELDOWNMOUSE", "PRESS", {}),
            ("plinth.light_scroll_size_up", "WHEELUPMOUSE", "PRESS", {"ctrl": True}),
            ("plinth.light_scroll_size_down", "WHEELDOWNMOUSE", "PRESS", {"ctrl": True}),
            # Keep the toolbar, the N-panel and the region toggles hidden while in Studio.
            # Ctrl-Space (maximise area) stays available.
            ("plinth.studio_locked", "N", "PRESS", {}),
            ("plinth.studio_locked", "T", "PRESS", {}),
            ("plinth.studio_locked", "RIGHT_BRACKET", "PRESS", {"ctrl": True}),
            ("plinth.studio_locked", "SPACE", "PRESS", {"ctrl": True, "alt": True}),
        ),
    ),
)


def _register_keymaps() -> None:
    if _KEYMAP_ITEMS:
        return
    try:
        keyconfig = bpy.context.window_manager.keyconfigs.addon
        if keyconfig is None:
            return
        for name, space_type, shortcuts in _SHORTCUTS:
            keymap = keyconfig.keymaps.new(name=name, space_type=space_type)
            for idname, key, value, modifiers in shortcuts:
                _KEYMAPS.append(keymap)
                _KEYMAP_ITEMS.append(keymap.keymap_items.new(idname, key, value, **modifiers))
    except Exception:  # noqa: BLE001
        _unregister_keymaps()


def _unregister_keymaps() -> None:
    # Only the items: the add-on's "3D View" keymap also holds the eyedropper and the cameras.
    for keymap, item in zip(_KEYMAPS, _KEYMAP_ITEMS, strict=False):
        try:
            keymap.keymap_items.remove(item)
        except Exception:  # noqa: BLE001
            pass
    _KEYMAPS.clear()
    _KEYMAP_ITEMS.clear()


def _menu_back_to_studio(self, context) -> None:
    if _TEMPLATE_ACTIVE and not _STUDIO_MODE:
        layout = self.layout
        layout.separator()
        layout.operator("plinth.back_to_studio", text="Back to Studio", icon="HOME")


def _append_stock_menu() -> None:
    global _MENU_FUNC
    if _MENU_FUNC is not None and draw_hooks.is_attached(
        bpy.types.TOPBAR_MT_window, _MENU_FUNC
    ):
        return
    if draw_hooks.append_draw(bpy.types.TOPBAR_MT_window, _menu_back_to_studio):
        _MENU_FUNC = _menu_back_to_studio


def _remove_stock_menu() -> None:
    global _MENU_FUNC
    func = _MENU_FUNC
    _MENU_FUNC = None
    if func is not None:
        draw_hooks.remove_draw(bpy.types.TOPBAR_MT_window, func)


@bpy.app.handlers.persistent
def _load_post_handler(_dummy) -> None:
    if not _TEMPLATE_ACTIVE:
        return
    try:
        if _STUDIO_MODE:
            if _OVERRIDE is None:
                _setup_studio_ui()
            # Viewport region flags and adoption workspace changes are deferred to the timer so
            # Blender has finished initialising the newly loaded areas.
            _schedule_activation()
    except Exception:  # noqa: BLE001
        pass


def apply_active_scene_device() -> None:
    """Pick the render device for live window scenes (safe immediately after a file load)."""
    if not _STUDIO_MODE:
        return
    try:
        manager = bpy.context.window_manager
        windows = list(manager.windows)
    except Exception:  # noqa: BLE001
        windows = []
    if windows:
        for window in windows:
            try:
                scene = window.scene
                if scene is not None:
                    defaults.apply_device_defaults(scene, context=bpy.context)
            except Exception:  # noqa: BLE001
                pass
    else:
        try:
            scene = bpy.context.scene
            defaults.apply_device_defaults(scene, context=bpy.context)
        except Exception:  # noqa: BLE001
            pass


def _ensure_exit_teardown_handler() -> None:
    try:
        if _exit_teardown_handler not in bpy.app.handlers.exit_pre:
            bpy.app.handlers.exit_pre.append(_exit_teardown_handler)
    except Exception:  # noqa: BLE001
        pass


def _setup_studio_ui() -> None:
    _setup_override()
    _patch_stock_headers()
    _retune_stock_panels()
    _register_studio_classes()
    _register_keymaps()
    _ensure_exit_teardown_handler()
    # Step C item 2: the finish right-click entries live only while Studio is active.
    from . import finish_menus

    finish_menus.attach()


def _teardown_studio_ui() -> None:
    from . import finish_menus

    finish_menus.detach()
    ground_lock.leave()
    _restore_stock_panels()
    _unregister_keymaps()
    _unregister_studio_classes()
    _restore_stock_headers()
    _teardown_override()


def release_stock_ui() -> None:
    """Hand Blender its own panels back before a new (home) file loads.

    Loading a home file turns every add-on off and on again. Cycles cannot do that while the
    Studio has Blender's Render panels unregistered: it stays half registered.
    """
    if not _STUDIO_MODE or _OVERRIDE is None:
        return
    try:
        _teardown_studio_ui()
    except Exception:  # noqa: BLE001
        pass


@bpy.app.handlers.persistent
def _load_pre_handler(filepath) -> None:
    if not filepath:  # File > New; opening a project leaves the add-ons alone
        release_stock_ui()


def _ensure_load_handler() -> None:
    for handlers, handler in (
        (bpy.app.handlers.load_pre, _load_pre_handler),
        (bpy.app.handlers.load_post, _load_post_handler),
    ):
        if handler not in handlers:
            handlers.append(handler)


def _remove_load_handler() -> None:
    for handlers, handler in (
        (bpy.app.handlers.load_pre, _load_pre_handler),
        (bpy.app.handlers.load_post, _load_post_handler),
    ):
        if handler in handlers:
            handlers.remove(handler)


def _template_is_loaded() -> bool:
    """Whether Blender currently runs the Plinth Studio application template."""
    try:
        import bl_app_template_utils

        return bl_app_template_utils._app_template["id"] == studio_core.TEMPLATE_ID
    except Exception:  # noqa: BLE001
        return False


def _resume_studio():
    """Timer: bring the Studio back when the add-on was re-enabled under its template."""
    if not _TEMPLATE_ACTIVE and _template_is_loaded():
        register_template_ui()
    return None


def resume_studio_later() -> None:
    """Called when the add-on registers.

    A new file (File > New) disables and enables every add-on but does not run the template's
    own ``register`` again, so without this the Studio falls apart into stock Blender.
    """
    if bpy.app.background:
        return
    bpy.app.timers.register(_resume_studio, first_interval=0.1, persistent=True)


def apply_loaded_file_device() -> None:
    """Apply the one allowed load-time render change: CPU → GPU when a GPU exists."""
    if not _STUDIO_MODE:
        return
    scenes: list[Any] = []
    try:
        windows = list(bpy.context.window_manager.windows)
    except Exception:  # noqa: BLE001
        windows = []
    for window in windows:
        try:
            scene = window.scene
        except Exception:  # noqa: BLE001
            scene = None
        if scene is not None and scene not in scenes:
            scenes.append(scene)
    if not scenes:
        try:
            scene = bpy.context.scene
        except Exception:  # noqa: BLE001
            scene = None
        if scene is not None:
            scenes.append(scene)
    for scene in scenes:
        try:
            defaults.apply_loaded_file_device(scene, context=bpy.context)
        except Exception:  # noqa: BLE001
            pass


def _activate_active_window() -> None:
    """Apply template defaults or adopt a file and apply Studio viewport chrome."""
    if not _STUDIO_MODE:
        return
    _ensure_load_handler()
    _register_keymaps()
    apply_workspace_owner_filter()
    if _is_template_startup_file():
        # The startup file already holds the Studio's live-render defaults and Clean white
        # preset. Only the device and the folder for unsaved LightMix passes depend on the
        # computer. Unsaved work also lands here each time the Studio is entered again, so
        # nothing the user can set may be written.
        apply_active_scene_device()
        from . import lighting_builder

        lighting_builder.use_unsaved_lightmix_dir()
    else:
        _ensure_studio_workspace()
        apply_loaded_file_device()
    ground_lock.enter()
    apply_studio_viewports()
    for studio_screen in _studio_screens():
        screen_contract.apply(studio_screen)
    try:
        for screen in _all_screens():
            for area in screen.areas:
                area.tag_redraw()
    except Exception:  # noqa: BLE001
        pass


def activate_active_window() -> None:
    """Public hook used by the Open Studio operator and the template deferred timer."""
    _activate_active_window()


def _deferred_activate():
    global _TIMER_PENDING
    _TIMER_PENDING = False
    if _TEMPLATE_ACTIVE and _STUDIO_MODE:
        try:
            _activate_active_window()
        except Exception:  # noqa: BLE001
            pass
        # Again now that every window of the new file has been drawn once.
        screen_contract._schedule_apply()
    return None


def _schedule_activation() -> None:
    global _TIMER_PENDING
    if _TIMER_PENDING:
        return
    try:
        bpy.app.timers.register(_deferred_activate, first_interval=0.2, persistent=True)
        _TIMER_PENDING = True
    except Exception:  # noqa: BLE001
        _TIMER_PENDING = False


def register_template_ui() -> None:
    """Activate the Studio shell when the Plinth Studio app template loads (idempotent)."""
    global _TEMPLATE_ACTIVE, _STUDIO_MODE
    if _TEMPLATE_ACTIVE and _STUDIO_MODE and _OVERRIDE is not None:
        return
    _TEMPLATE_ACTIVE = True
    _STUDIO_MODE = True
    _setup_studio_ui()
    _append_stock_menu()
    _ensure_load_handler()
    apply_workspace_owner_filter()
    _schedule_activation()


def unregister_template_ui() -> None:
    """Deactivate the Studio shell and restore Blender's stock UI (idempotent)."""
    global _TEMPLATE_ACTIVE, _STUDIO_MODE, _TIMER_PENDING
    was_studio = _STUDIO_MODE
    _TEMPLATE_ACTIVE = False
    _STUDIO_MODE = False
    _TIMER_PENDING = False
    surround.restore()
    _remove_stock_menu()
    _remove_load_handler()
    _restore_viewport_info()
    try:
        screen_contract.restore_stock_region_flags()
    except Exception:  # noqa: BLE001
        pass
    try:
        _teardown_studio_ui()
    finally:
        # Outside the Studio the viewport settings are the user's own.
        if was_studio:
            try:
                apply_blender_viewports()
            except Exception:  # noqa: BLE001
                pass


def set_studio_mode(active: bool, context=None) -> None:
    """Switch between the Studio shell and Blender's stock UI for this session."""
    global _TEMPLATE_ACTIVE, _STUDIO_MODE
    if active:
        if not _TEMPLATE_ACTIVE:
            register_template_ui()
            return
        if _STUDIO_MODE and _OVERRIDE is not None:
            _activate_active_window()
            return
        _STUDIO_MODE = True
        _setup_studio_ui()
        _append_stock_menu()
        apply_workspace_owner_filter()
        _activate_active_window()
    else:
        if not _TEMPLATE_ACTIVE or not _STUDIO_MODE:
            return
        _STUDIO_MODE = False
        try:
            screen_contract.restore_stock_region_flags()
        except Exception:  # noqa: BLE001
            pass
        _teardown_studio_ui()
        apply_blender_viewports(context)
        try:
            for screen in _all_screens():
                for area in screen.areas:
                    area.tag_redraw()
        except Exception:  # noqa: BLE001
            pass
