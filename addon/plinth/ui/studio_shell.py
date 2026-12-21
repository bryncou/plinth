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
from . import defaults, finish_inspector, icons, studio_draw, style, workspaces

_OVERRIDE = None
_TEMPLATE_ACTIVE = False
_STUDIO_MODE = False
_DRAW_HANDLE = None
_KEYMAP = None
_KEYMAP_ITEMS: list[Any] = []
_LOAD_HANDLER = None
_MENU_FUNC = None
_TIMER_PENDING = False
_PREF_SNAPSHOT: list[tuple[Any, str, Any]] = []
_EXIT_HANDLER = None
_LOCK_SNAPSHOT: list[tuple[Any, str, Any]] = []
_LOCK_EXIT_HANDLER = None
_SIDEBAR_TIMER = False


# Stage 01b requirement 4: layout locks kept inside Plinth Studio only.
LAYOUT_LOCKS: tuple[tuple[str, str, bool], ...] = (
    ("apps", "show_corner_split", False),
    ("apps", "show_regions_visibility_toggle", False),
    ("apps", "show_edge_resize", True),
    ("system", "use_region_overlap", True),
)


def _apply_layout_locks() -> None:
    """Lock the Studio layout preferences and remember the user's values."""
    global _LOCK_EXIT_HANDLER
    if _LOCK_SNAPSHOT:
        return
    try:
        prefs = bpy.context.preferences
    except Exception:  # noqa: BLE001
        return
    for group, attr, value in LAYOUT_LOCKS:
        owner = getattr(prefs, group, None)
        if owner is None or not hasattr(owner, attr):
            continue
        try:
            _LOCK_SNAPSHOT.append((owner, attr, getattr(owner, attr)))
            setattr(owner, attr, value)
        except Exception:  # noqa: BLE001
            pass
    if _LOCK_SNAPSHOT and _LOCK_EXIT_HANDLER is None:
        try:
            bpy.app.handlers.exit_pre.append(_exit_pre_locks)
            _LOCK_EXIT_HANDLER = _exit_pre_locks
        except Exception:  # noqa: BLE001
            _LOCK_EXIT_HANDLER = None


def _restore_layout_locks() -> None:
    """Give the user's own layout preferences back (Open in Blender / template unload)."""
    global _LOCK_EXIT_HANDLER
    while _LOCK_SNAPSHOT:
        owner, attr, value = _LOCK_SNAPSHOT.pop()
        try:
            setattr(owner, attr, value)
        except Exception:  # noqa: BLE001
            pass
    if _LOCK_EXIT_HANDLER is not None:
        try:
            if _LOCK_EXIT_HANDLER in bpy.app.handlers.exit_pre:
                bpy.app.handlers.exit_pre.remove(_LOCK_EXIT_HANDLER)
        except Exception:  # noqa: BLE001
            pass
        _LOCK_EXIT_HANDLER = None


def layout_locks_active() -> bool:
    """True while Plinth Studio holds the layout locks."""
    return bool(_LOCK_SNAPSHOT)


@bpy.app.handlers.persistent
def _exit_pre_locks(_dummy) -> None:
    _restore_layout_locks()


def _suppress_viewport_info() -> None:
    """Temporarily hide viewport name and selected-object text; the sample line stays."""
    global _EXIT_HANDLER
    if _PREF_SNAPSHOT:
        return
    try:
        view = bpy.context.preferences.view
    except Exception:  # noqa: BLE001
        return
    for attr in ("show_view_name", "show_object_info"):
        if hasattr(view, attr):
            try:
                _PREF_SNAPSHOT.append((view, attr, getattr(view, attr)))
                setattr(view, attr, False)
            except Exception:  # noqa: BLE001
                pass
    if _PREF_SNAPSHOT and _EXIT_HANDLER is None:
        try:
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
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(str(b)))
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


class PLINTH_GGT_navigation(bpy.types.GizmoGroup):
    """Bottom-right viewport zoom in/out and frame-all buttons."""

    bl_idname = "PLINTH_GGT_navigation"
    bl_label = "Plinth Navigation"
    bl_space_type = "VIEW_3D"
    bl_region_type = "WINDOW"
    bl_options = {"PERSISTENT", "SCALE"}

    @classmethod
    def poll(cls, context):
        try:
            role = studio_draw.area_role(context.screen, context.area)
        except Exception:  # noqa: BLE001
            return False
        return role == studio_core.ROLE_CENTER

    def _make_button(self, operator_id: str, icon: str):
        gizmo = self.gizmos.new("GIZMO_GT_button_2d")
        gizmo.target_set_operator(operator_id)
        gizmo.icon = icon
        gizmo.draw_options = {"BACKDROP", "OUTLINE"}
        gizmo.color = style.gizmo_color()[:3]
        gizmo.alpha = style.GIZMO_ALPHA
        gizmo.backdrop_fill_alpha = style.GIZMO_BACKDROP_FILL_ALPHA
        gizmo.color_highlight = style.gizmo_color_highlight()[:3]
        gizmo.alpha_highlight = style.GIZMO_ALPHA_HIGHLIGHT
        gizmo.use_tooltip = True
        gizmo.line_width = style.gizmo_line_width()
        gizmo.scale_basis = style.GIZMO_SCALE_BASIS
        return gizmo

    def setup(self, context):
        self.zoom_in = self._make_button("plinth.zoom_in", icons.icon("zoom_in"))
        self.zoom_out = self._make_button("plinth.zoom_out", icons.icon("zoom_out"))
        self.frame_all = self._make_button("plinth.frame_all", icons.icon("frame_all"))

    def draw_prepare(self, context):
        region = context.region
        if region is None:
            return
        x = max(28.0, region.width - 28.0)
        y = 34.0
        for gizmo in (self.zoom_out, self.zoom_in, self.frame_all):
            gizmo.matrix_basis[0][3] = x
            gizmo.matrix_basis[1][3] = y
            y += 36.0


class PLINTH_MT_app(bpy.types.Menu):
    """Plinth app menu: Studio, defaults and the Open in Blender escape hatch."""

    bl_idname = "PLINTH_MT_app"
    bl_label = "Plinth"

    def draw(self, context):
        layout = self.layout
        if is_studio_mode():
            layout.operator(
                "plinth.open_in_blender", text="Open in Blender", icon=icons.icon("open_in_blender")
            )
        else:
            layout.operator(
                "plinth.back_to_studio", text="Back to Studio", icon=icons.icon("back_to_studio")
            )
        layout.separator()
        layout.operator("plinth.studio_defaults", text="Studio Defaults")
        layout.operator(
            "plinth.open_studio", text="Open Plinth Studio", icon=icons.icon("open_studio")
        )


class PLINTH_MT_project(bpy.types.Menu):
    """Project menu for the Studio top bar."""

    bl_idname = "PLINTH_MT_project"
    bl_label = "Project"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = "INVOKE_AREA"
        layout.operator(
            "plinth.open_blend", text=compat_core.OPEN_BLEND_LABEL, icon=icons.icon("open_blend")
        )
        layout.operator("wm.append", text=compat_core.APPEND_BLEND_LABEL)
        layout.operator("wm.save_mainfile", text="Save", icon=icons.icon("save"))
        layout.operator("wm.save_as_mainfile", text="Save As...")
        layout.operator(
            "plinth.save_as_package",
            text=compat_core.SAVE_AS_PACKAGE_LABEL,
            icon=icons.icon("save_package"),
        )
        layout.separator()
        try:
            if context.scene is not None and context.scene.render.engine != "CYCLES":
                layout.operator(
                    "plinth.switch_to_cycles",
                    text=compat_core.SWITCH_TO_CYCLES_LABEL,
                    icon=icons.icon("switch_to_cycles"),
                )
                layout.separator()
        except Exception:  # noqa: BLE001
            pass
        if is_studio_mode():
            layout.operator(
                "plinth.open_in_blender", text="Open in Blender", icon=icons.icon("open_in_blender")
            )
        else:
            layout.operator(
                "plinth.back_to_studio", text="Back to Studio", icon=icons.icon("back_to_studio")
            )


class PLINTH_HT_topbar(bpy.types.Header):
    """Studio top bar drawn in place of Blender's stock TOPBAR_HT_upper_bar.

    Stage 01b layout: the Plinth wordmark (custom icon, also the app menu), the project name,
    Save and Import on the left; the workspace dropdown and Render on the right.
    """

    bl_space_type = "TOPBAR"

    def draw(self, context):
        layout = self.layout
        alignment = getattr(context.region, "alignment", "LEFT")
        if alignment == "RIGHT":
            PLINTH_HT_topbar._draw_right(layout, context)
        else:
            PLINTH_HT_topbar._draw_left(layout, context)

    @staticmethod
    def _project_name() -> str:
        try:
            path = str(bpy.data.filepath or "")
            if path:
                return os.path.splitext(os.path.basename(path))[0]
        except Exception:  # noqa: BLE001
            pass
        return "Untitled"

    @staticmethod
    def _draw_left(layout, context=None) -> None:
        row = layout.row(align=True)
        try:
            row.menu("PLINTH_MT_app", text="", icon_value=icons.preview_icon("custom:wordmark"))
        except Exception:  # noqa: BLE001 - fall back to a text wordmark
            row.menu("PLINTH_MT_app", text="Plinth")
        row.label(text=PLINTH_HT_topbar._project_name())
        row.operator("wm.save_mainfile", text="Save", icon=icons.icon("save"))
        row.menu("TOPBAR_MT_file_import", text="Import", icon=icons.icon("import"))
        try:
            if context is not None and context.scene.render.engine != "CYCLES":
                row.separator(type="LINE")
                row.operator(
                    "plinth.switch_to_cycles",
                    text=compat_core.SWITCH_TO_CYCLES_LABEL,
                    icon=icons.icon("switch_to_cycles"),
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
                        icon=icons.icon("warning"),
                    )
        except Exception:  # noqa: BLE001
            pass

    @staticmethod
    def _draw_right(layout, context=None) -> None:
        row = layout.row(align=True)
        row.alignment = "RIGHT"
        name = "Workspaces"
        try:
            workspace = getattr(context, "workspace", None)
            if workspace is not None:
                name = workspace.name
        except Exception:  # noqa: BLE001
            pass
        row.menu("PLINTH_MT_workspaces", text=name, icon=icons.icon("workspace"))
        row.operator("render.render", text="Render", icon=icons.icon("render"))


class PLINTH_HT_view3d_header(bpy.types.Header):
    """Viewport header replacement: the toolbar strip, or nothing in Studio."""

    bl_space_type = "VIEW_3D"

    def draw(self, context):
        try:
            if workspaces.draw_toolbar(context, self.layout):
                return None
        except Exception:  # noqa: BLE001 - never break viewport drawing
            pass
        return None


_UISTUDIO_CLASSES: tuple[type[Any], ...] = (
    PLINTH_MT_app,
    PLINTH_MT_project,
    PLINTH_GGT_navigation,
)

_PATCHED_HEADERS: list[tuple[type, Any]] = []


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


def _restore_stock_headers() -> None:
    for cls, original in reversed(_PATCHED_HEADERS):
        try:
            cls.draw = original  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass
    _PATCHED_HEADERS.clear()


def _apply_space_studio(
    space, *, rendered: bool, toolbar: bool = False, properties: bool = False
) -> None:
    space.shading.type = "RENDERED" if rendered else "SOLID"
    for flag in (
        "show_region_header",
        "show_region_tool_header",
        "show_region_toolbar",
        "show_region_ui",
        "show_region_asset_shelf",
        "show_region_hud",
    ):
        if hasattr(space, flag):
            try:
                setattr(space, flag, False)
            except (AttributeError, TypeError):
                pass
    if hasattr(space, "show_region_header"):
        # The toolbar strip draws in the centre viewport's header of a task workspace.
        try:
            space.show_region_header = bool(toolbar)
        except (AttributeError, TypeError):
            pass
    if hasattr(space, "show_region_ui"):
        # Task workspaces show Blender's own Properties sidebar (Stage 01b requirement 7).
        try:
            space.show_region_ui = bool(properties)
        except (AttributeError, TypeError):
            pass
    overlay = getattr(space, "overlay", None)
    if overlay is not None:
        overlay.show_overlays = bool(rendered)
        if rendered:
            # Keep only the native Cycles engine-info line ("Sample current/max"); all grid,
            # axis, cursor, outline and selection overlays are off.
            overlay.show_text = True
            for flag in (
                "show_ortho_grid",
                "show_floor",
                "show_axis_x",
                "show_axis_y",
                "show_axis_z",
                "show_outline_selected",
                "show_object_origins",
                "show_object_origins_all",
                "show_relationship_lines",
                "show_cursor",
                "show_camera_guides",
                "show_camera_passepartout",
                "show_extras",
                "show_light_colors",
                "show_bones",
                "show_face_orientation",
                "show_fade_inactive",
                "show_xray_bone",
                "show_motion_paths",
                "show_onion_skins",
                "show_look_dev",
                "show_wireframes",
                "show_statvis",
                "show_stats",
                "show_performance",
            ):
                if hasattr(overlay, flag):
                    try:
                        setattr(overlay, flag, False)
                    except (AttributeError, TypeError):
                        pass
    space.show_gizmo = bool(rendered)
    if rendered:
        for flag in (
            "show_gizmo_navigate",
            "show_gizmo_context",
            "show_gizmo_tool",
            "show_gizmo_modifier",
            "show_gizmo_empty_image",
            "show_gizmo_empty_force_field",
            "show_gizmo_light_size",
            "show_gizmo_light_look_at",
            "show_gizmo_camera_lens",
            "show_gizmo_camera_dof_distance",
        ):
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
    space.show_gizmo = True
    for flag in ("show_gizmo_navigate", "show_gizmo_context", "show_gizmo_tool"):
        if hasattr(space, flag):
            try:
                setattr(space, flag, True)
            except (AttributeError, TypeError):
                pass


def _role_for_areas(screen) -> list[str | None]:
    areas = studio_draw.viewport_areas(screen)
    rects = [(area.x, area.y, area.width, area.height) for area in areas]
    if len(areas) == 3:
        # Graph: the centre is the Shader Editor, so the three viewports are bottom/left/right.
        if any(rect[2] <= 0 or rect[3] <= 0 for rect in rects):
            return [studio_core.ROLE_BOTTOM, studio_core.ROLE_LEFT, studio_core.ROLE_RIGHT]
        roles: list[str | None] = [None, None, None]
        bottom = min(range(3), key=lambda index: rects[index][3])
        tall = sorted((index for index in range(3) if index != bottom), key=lambda i: rects[i][0])
        roles[tall[0]] = studio_core.ROLE_LEFT
        roles[tall[1]] = studio_core.ROLE_RIGHT
        roles[bottom] = studio_core.ROLE_BOTTOM
        return roles
    roles = studio_core.assign_viewport_roles(rects)
    if len(areas) == 4 and any(rect[2] <= 0 or rect[3] <= 0 for rect in rects):
        roles = [
            studio_core.ROLE_CENTER,
            studio_core.ROLE_BOTTOM,
            studio_core.ROLE_LEFT,
            studio_core.ROLE_RIGHT,
        ]
    return roles


def _set_sidebar_category(area, category: str = "Properties") -> None:
    """Make the Plinth Properties tab the visible sidebar tab (never Blender's Item tab)."""
    try:
        regions = list(area.regions)
    except Exception:  # noqa: BLE001
        return
    for region in regions:
        if getattr(region, "type", "") != "UI":
            continue
        try:
            region.active_panel_category = category
        except Exception:  # noqa: BLE001 - read-only in background/unsupported regions
            pass


def _right_area(screen):
    """The right-hand (Properties sidebar) viewport of a task workspace screen."""
    areas = studio_draw.viewport_areas(screen)
    roles = _role_for_areas(screen)
    for index, area in enumerate(areas):
        if index < len(roles) and roles[index] == studio_core.ROLE_RIGHT:
            return area
    return None


def _ensure_sidebar_category() -> bool:
    """Show the Properties sidebar tab on the right of the active task workspace."""
    try:
        windows = list(bpy.context.window_manager.windows)
    except Exception:  # noqa: BLE001
        return False
    if not windows:
        return False
    screen = getattr(windows[0], "screen", None)
    if screen is None:
        return False
    task = _task_for_screen(screen)
    if task == studio_core.STUDIO_TASK:
        return False
    area = _right_area(screen)
    if area is None:
        return False
    _set_sidebar_category(area, "Properties")
    try:
        area.tag_redraw()
    except Exception:  # noqa: BLE001
        pass
    return True


def _sidebar_category_tick():
    """Keep the Properties tab active after workspace switches (the tab list builds on draw)."""
    global _SIDEBAR_TIMER
    if not (_TEMPLATE_ACTIVE and _STUDIO_MODE) or bpy.app.background:
        _SIDEBAR_TIMER = False
        return None
    try:
        _ensure_sidebar_category()
    except Exception:  # noqa: BLE001
        pass
    return 0.25


def _ensure_sidebar_timer() -> None:
    global _SIDEBAR_TIMER
    if bpy.app.background:
        return
    try:
        if bpy.app.timers.is_registered(_sidebar_category_tick):
            _SIDEBAR_TIMER = True
            return
        bpy.app.timers.register(_sidebar_category_tick, first_interval=0.25, persistent=True)
        _SIDEBAR_TIMER = True
    except Exception:  # noqa: BLE001
        _SIDEBAR_TIMER = False


def _stop_sidebar_timer() -> None:
    global _SIDEBAR_TIMER
    _SIDEBAR_TIMER = False
    try:
        if bpy.app.timers.is_registered(_sidebar_category_tick):
            bpy.app.timers.unregister(_sidebar_category_tick)
    except Exception:  # noqa: BLE001
        pass


def _all_screens() -> list:
    return [screen for _window, screen in _window_screens()]


def _plinth_workspace_names() -> tuple[str, ...]:
    return (studio_core.STUDIO_NAME, *(name for name, _task in studio_core.TASK_WORKSPACES))


def _studio_screens() -> list:
    """Screens belonging to Plinth's workspaces (never the stock Layout fallback)."""
    screens: list = []
    try:
        for name in _plinth_workspace_names():
            workspace = bpy.data.workspaces.get(name)
            if workspace is None:
                continue
            for screen in workspace.screens:
                if screen not in screens:
                    screens.append(screen)
    except Exception:  # noqa: BLE001
        pass
    return screens


def _task_for_screen(screen) -> str:
    """The Plinth task key of the workspace that owns ``screen``."""
    screen_name = str(getattr(screen, "name", "") or "")
    task = studio_core.task_for_workspace_name(screen_name)
    if task != studio_core.STUDIO_TASK:
        return task
    try:
        window = getattr(bpy.context, "window", None)
        workspace = getattr(window, "workspace", None)
        if workspace is not None and getattr(workspace, "screen", None) == screen:
            task = studio_core.task_for_workspace_name(workspace.name)
            if task != studio_core.STUDIO_TASK:
                return task
    except Exception:  # noqa: BLE001
        pass
    try:
        for workspace in bpy.data.workspaces:
            if any(item == screen for item in workspace.screens):
                stored = workspace.get("plinth_task")
                if isinstance(stored, str) and stored:
                    return stored
                return studio_core.task_for_workspace_name(workspace.name)
    except Exception:  # noqa: BLE001
        pass
    return studio_core.STUDIO_TASK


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
            with bpy.context.temp_override(window=window, screen=screen, area=area, region=region):
                callback()
        else:
            callback()
    except Exception:  # noqa: BLE001
        pass


def _apply_screen_viewports(window, screen, task: str) -> None:
    """Apply Studio viewport settings (Rendered centre, Properties sidebar) to one screen."""
    areas = studio_draw.viewport_areas(screen)
    roles = _role_for_areas(screen)
    for index, area in enumerate(areas):
        role = roles[index] if index < len(roles) else None
        space = area.spaces.active
        if space is None or space.type != "VIEW_3D":
            continue
        # Graph: the left dock is a small live preview; other tasks render the centre view.
        rendered = role == studio_core.ROLE_CENTER or (
            task == "graph" and role == studio_core.ROLE_LEFT
        )
        toolbar = role == studio_core.ROLE_CENTER and task != studio_core.STUDIO_TASK
        properties = role == studio_core.ROLE_RIGHT and task != studio_core.STUDIO_TASK
        _apply_area_with_context(
            window,
            screen,
            area,
            lambda space=space, rendered=rendered, toolbar=toolbar, properties=properties: (
                _apply_space_studio(
                    space,
                    rendered=rendered,
                    toolbar=toolbar,
                    properties=properties,
                )
            ),
        )
        if properties:
            _set_sidebar_category(area, "Properties")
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


def apply_studio_viewports(context=None) -> None:
    """Apply Studio viewport settings to Studio screens only (idempotent)."""
    _suppress_viewport_info()
    studio_screens = _studio_screens()
    for window, screen in _window_screens():
        if studio_screens and screen not in studio_screens:
            continue
        _apply_screen_viewports(window, screen, _task_for_screen(screen))


def apply_workspace_viewports(workspace, context=None) -> None:
    """Apply Studio viewport settings to one workspace's screen (used after switching)."""
    screens = list(getattr(workspace, "screens", []) or [])
    if not screens:
        return
    window = getattr(context, "window", None) if context is not None else None
    if window is None:
        try:
            window = bpy.context.window
        except Exception:  # noqa: BLE001
            window = None
    if window is None:
        try:
            windows = list(bpy.context.window_manager.windows)
            window = windows[0] if windows else None
        except Exception:  # noqa: BLE001
            window = None
    name = str(getattr(workspace, "name", "") or "")
    task = studio_core.task_for_workspace_name(name)
    if task == studio_core.STUDIO_TASK:
        task = _task_for_screen(screens[0])
    for screen in screens:
        _apply_screen_viewports(window, screen, task)


def apply_blender_viewports(context=None) -> None:
    """Restore stock Blender viewport chrome for the Open in Blender session mode."""
    _restore_viewport_info()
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
        class_ignore = None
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


def _register_draw() -> None:
    global _DRAW_HANDLE
    if _DRAW_HANDLE is None:
        _DRAW_HANDLE = bpy.types.SpaceView3D.draw_handler_add(
            studio_draw.draw_studio_overlay, (), "WINDOW", "POST_PIXEL"
        )


def _unregister_draw() -> None:
    global _DRAW_HANDLE
    if _DRAW_HANDLE is not None:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(_DRAW_HANDLE, "WINDOW")
        except Exception:  # noqa: BLE001
            pass
        _DRAW_HANDLE = None


def _register_keymaps() -> None:
    global _KEYMAP, _KEYMAP_ITEMS
    if _KEYMAP is not None:
        return
    try:
        keyconfig = bpy.context.window_manager.keyconfigs.addon
        if keyconfig is None:
            return
        keymap = keyconfig.keymaps.new(name="3D View", space_type="VIEW_3D")
        items = [
            keymap.keymap_items.new("plinth.frame_all", "F", "PRESS"),
            keymap.keymap_items.new("plinth.frame_selected", "LEFTMOUSE", "DOUBLE_CLICK"),
            # Stage 05: Place Highlight on H; scroll over a selected Softbox changes brightness
            # and Ctrl+scroll changes its size.
            keymap.keymap_items.new("plinth.place_highlight", "H", "PRESS"),
            keymap.keymap_items.new("plinth.light_scroll_up", "WHEELUPMOUSE", "PRESS"),
            keymap.keymap_items.new("plinth.light_scroll_down", "WHEELDOWNMOUSE", "PRESS"),
            keymap.keymap_items.new(
                "plinth.light_scroll_size_up", "WHEELUPMOUSE", "PRESS", ctrl=True
            ),
            keymap.keymap_items.new(
                "plinth.light_scroll_size_down", "WHEELDOWNMOUSE", "PRESS", ctrl=True
            ),
            # Keep mode switching, the toolbar and the N-panel hidden while in Studio.
            keymap.keymap_items.new("plinth.studio_locked", "TAB", "PRESS"),
            keymap.keymap_items.new("plinth.studio_locked", "N", "PRESS"),
            keymap.keymap_items.new("plinth.studio_locked", "T", "PRESS"),
        ]
        _KEYMAP = keymap
        _KEYMAP_ITEMS = items
    except Exception:  # noqa: BLE001
        _KEYMAP = None
        _KEYMAP_ITEMS = []


def _unregister_keymaps() -> None:
    global _KEYMAP, _KEYMAP_ITEMS
    keymap = _KEYMAP
    items = list(_KEYMAP_ITEMS)
    _KEYMAP = None
    _KEYMAP_ITEMS = []
    if keymap is None:
        return
    for item in items:
        try:
            keymap.keymap_items.remove(item)
        except Exception:  # noqa: BLE001
            pass
    try:
        keyconfig = bpy.context.window_manager.keyconfigs.addon
        if keyconfig is not None:
            keyconfig.keymaps.remove(keymap)
    except Exception:  # noqa: BLE001
        pass


def _menu_back_to_studio(self, context) -> None:
    if _TEMPLATE_ACTIVE and not _STUDIO_MODE:
        layout = self.layout
        layout.separator()
        layout.operator(
            "plinth.back_to_studio", text="Back to Studio", icon=icons.icon("back_to_studio")
        )


def _append_stock_menu() -> None:
    global _MENU_FUNC
    if _MENU_FUNC is not None:
        return
    try:
        bpy.types.TOPBAR_MT_window.append(_menu_back_to_studio)
        _MENU_FUNC = _menu_back_to_studio
    except Exception:  # noqa: BLE001
        _MENU_FUNC = None


def _remove_stock_menu() -> None:
    global _MENU_FUNC
    if _MENU_FUNC is None:
        return
    try:
        bpy.types.TOPBAR_MT_window.remove(_MENU_FUNC)
    except Exception:  # noqa: BLE001
        pass
    _MENU_FUNC = None


@bpy.app.handlers.persistent
def _load_post_handler(_dummy) -> None:
    if not _TEMPLATE_ACTIVE:
        return
    try:
        if _STUDIO_MODE:
            # Viewport region flags and adoption workspace changes are deferred to the timer so
            # Blender has finished initialising the newly loaded areas. Scene defaults are only
            # applied to the generated Studio startup, never to ordinary or user project files.
            _schedule_activation()
    except Exception:  # noqa: BLE001
        pass


def apply_active_scene_defaults() -> None:
    """Apply render defaults to live window scenes (safe immediately after a file load)."""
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
                    defaults.apply_studio_defaults(scene, context=bpy.context, detect_gpu=True)
            except Exception:  # noqa: BLE001
                pass
    else:
        try:
            scene = bpy.context.scene
            defaults.apply_studio_defaults(scene, context=bpy.context, detect_gpu=True)
        except Exception:  # noqa: BLE001
            pass


def _setup_studio_ui() -> None:
    _setup_override()
    _patch_stock_headers()
    _register_studio_classes()
    _register_draw()
    _register_keymaps()


def _teardown_studio_ui() -> None:
    _unregister_draw()
    _unregister_keymaps()
    _unregister_studio_classes()
    _restore_stock_headers()
    _teardown_override()


def _ensure_load_handler() -> None:
    global _LOAD_HANDLER
    if _LOAD_HANDLER is not None:
        return
    try:
        bpy.app.handlers.load_post.append(_load_post_handler)
        _LOAD_HANDLER = _load_post_handler
    except Exception:  # noqa: BLE001
        _LOAD_HANDLER = None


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
    if _is_template_startup_file():
        # Only the generated Studio startup gets the Stage 01 live-render defaults applied at
        # load time. Opened stock and Plinth projects keep their own render/world settings.
        apply_active_scene_defaults()
    else:
        _ensure_studio_workspace()
        apply_loaded_file_device()
    # A Shader Editor dock opened by Open graph turns back into its Studio viewport.
    finish_inspector.restore_studio_areas()
    apply_studio_viewports()
    # Apply the task focus and viewport chrome (Rendered centre, Properties sidebar tab) to
    # every Plinth workspace screen so switching shows the right layout immediately.
    try:
        for name in _plinth_workspace_names():
            workspace = bpy.data.workspaces.get(name)
            if workspace is not None:
                apply_workspace_viewports(workspace)
    except Exception:  # noqa: BLE001
        pass
    try:
        workspaces.apply_task_focus(workspaces.active_task(bpy.context))
    except Exception:  # noqa: BLE001
        pass
    _ensure_sidebar_timer()
    try:
        for screen in _all_screens():
            for area in screen.areas:
                area.tag_redraw()
    except Exception:  # noqa: BLE001
        pass
    finish_inspector.register_studio_input()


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
    _apply_layout_locks()
    _ensure_sidebar_timer()
    _schedule_activation()


def unregister_template_ui() -> None:
    """Deactivate the Studio shell and restore Blender's stock UI (idempotent)."""
    global _TEMPLATE_ACTIVE, _STUDIO_MODE, _TIMER_PENDING
    _TEMPLATE_ACTIVE = False
    _STUDIO_MODE = False
    _TIMER_PENDING = False
    _stop_sidebar_timer()
    _remove_stock_menu()
    try:
        if _LOAD_HANDLER is not None and _LOAD_HANDLER in bpy.app.handlers.load_post:
            bpy.app.handlers.load_post.remove(_LOAD_HANDLER)
    except Exception:  # noqa: BLE001
        pass
    _restore_viewport_info()
    _restore_layout_locks()
    try:
        _teardown_studio_ui()
    finally:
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
        _apply_layout_locks()
        _ensure_sidebar_timer()
        _activate_active_window()
    else:
        if not _TEMPLATE_ACTIVE or not _STUDIO_MODE:
            return
        _STUDIO_MODE = False
        _stop_sidebar_timer()
        _restore_layout_locks()
        _teardown_studio_ui()
        apply_blender_viewports(context)
        try:
            for screen in _all_screens():
                for area in screen.areas:
                    area.tag_redraw()
        except Exception:  # noqa: BLE001
            pass
