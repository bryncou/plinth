# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Operators for the Plinth Studio shell, template switching and navigation."""

from __future__ import annotations

from typing import Any

import bpy

from ..core import compat as compat_core
from ..core import studio as studio_core


def _view3d_override() -> dict[str, Any] | None:
    """Return a temp_override dict for a Studio 3D Viewport, or ``None`` headlessly."""
    try:
        manager = bpy.context.window_manager
        for window in manager.windows:
            screen = window.screen
            if screen is None:
                continue
            areas = [area for area in screen.areas if area.type == "VIEW_3D"]
            if not areas:
                continue
            area = max(areas, key=lambda item: item.width * item.height)
            region = next((item for item in area.regions if item.type == "WINDOW"), None)
            if region is None:
                continue
            return {"window": window, "screen": screen, "area": area, "region": region}
    except Exception:  # noqa: BLE001
        return None
    return None


def _active_space():
    override = _view3d_override()
    if override is None:
        return None
    try:
        return override["area"].spaces.active
    except Exception:  # noqa: BLE001
        return None


def _shot_camera(override: dict[str, Any] | None):
    """The scene camera when the Studio viewport looks through it, else ``None``."""
    if override is None:
        return None
    try:
        rv3d = override["area"].spaces.active.region_3d
        camera = override["window"].scene.camera
    except Exception:  # noqa: BLE001
        return None
    if rv3d is None or rv3d.view_perspective != "CAMERA" or camera is None:
        return None
    return camera


def _camera_locked(camera) -> bool:
    return bool(camera.get("plinth_locked", False))


def dolly_distance(distance_to_target: float, zoom_delta: float) -> float:
    """How far to move the camera forward (+) or back (-): 15% of the way, never through."""
    step = 0.15 * max(distance_to_target, 0.01)
    return step if zoom_delta > 0 else -step / (1.0 - 0.15)


def _parts_centre(scene, view_layer):
    from mathutils import Vector

    corners = []
    in_layer = set(view_layer.objects)
    for obj in scene.objects:
        if (
            obj.type == "MESH"
            and obj in in_layer
            and not obj.hide_get()
            and not obj.hide_select
        ):
            corners.extend(obj.matrix_world @ Vector(corner) for corner in obj.bound_box)
    if not corners:
        return None
    return sum(corners, Vector()) / len(corners)


def _apply_defaults_to_all_scenes(context) -> None:
    from . import defaults

    scenes = list(getattr(bpy.data, "scenes", ()) or ())
    if not scenes:
        try:
            scenes = [context.scene]
        except Exception:  # noqa: BLE001
            scenes = []
    for scene in scenes:
        defaults.apply_studio_defaults(scene, context=context, detect_gpu=True)


class PLINTH_OT_studio_defaults(bpy.types.Operator):
    """Apply the Plinth Studio live-render defaults to the scene."""

    bl_idname = "plinth.studio_defaults"
    bl_label = "Studio Defaults"
    bl_description = (
        "Apply Cycles rendered view, Khronos PBR Neutral, millimetres and Studio Backdrop"
    )
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        from . import plinth_props

        scene = getattr(context, "scene", None)
        if scene is not None and plinth_props.scene_is_read_only(scene):
            try:
                cls.poll_message_set(
                    "Plinth data is read-only because this file uses a newer Plinth schema"
                )
            except Exception:  # noqa: BLE001
                pass
            return False
        return True

    def execute(self, context):
        _apply_defaults_to_all_scenes(context)
        from . import studio_shell

        studio_shell.apply_studio_viewports(context)
        return {"FINISHED"}


def _draw_file_warnings(menu, _context) -> None:
    """Draw the active file warnings in the popup opened by the top-bar button."""
    from . import file_compat

    layout = menu.layout
    warnings = file_compat.active_warnings()
    if not warnings:
        layout.label(text="No active file warnings")
        return
    column = layout.column(align=True)
    for message in warnings:
        column.label(text=message)


class PLINTH_OT_show_warnings(bpy.types.Operator):
    """Show the active file warnings in the Studio warning popup."""

    bl_idname = "plinth.show_warnings"
    bl_label = "File Warnings"
    bl_description = "Show active Plinth file warnings"
    bl_options = {"REGISTER", "UNDO"}

    def _show(self, context):
        from . import file_compat

        warnings = file_compat.active_warnings()
        if not warnings:
            self.report({"INFO"}, "No active file warnings")
            return {"CANCELLED"}
        if not bpy.app.background:
            try:
                window_manager = context.window_manager
                if window_manager is not None:
                    window_manager.popup_menu(
                        _draw_file_warnings, title="Plinth file warnings", icon="ERROR"
                    )
            except Exception:  # noqa: BLE001
                pass
        return {"FINISHED"}

    def invoke(self, context, event):
        return self._show(context)

    def execute(self, context):
        return self._show(context)


class PLINTH_OT_switch_to_cycles(bpy.types.Operator):
    """Switch the current scene to Cycles without changing any other scene data."""

    bl_idname = "plinth.switch_to_cycles"
    bl_label = compat_core.SWITCH_TO_CYCLES_LABEL
    bl_description = "Switch this scene to Cycles; an EEVEE or Workbench file is not changed"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        try:
            import addon_utils

            if not addon_utils.check("cycles")[1]:
                addon_utils.enable("cycles", default_set=False)
        except Exception:  # noqa: BLE001 - Cycles may already be enabled
            pass
        scene = getattr(context, "scene", None)
        if scene is None:
            scenes = list(getattr(bpy.data, "scenes", []) or [])
            scene = scenes[0] if scenes else None
        if scene is None:
            self.report({"ERROR"}, "No scene to switch to Cycles")
            return {"CANCELLED"}
        try:
            scene.render.engine = "CYCLES"
        except Exception as exc:  # noqa: BLE001
            self.report({"ERROR"}, f"Could not switch to Cycles: {exc}")
            return {"CANCELLED"}
        self.report({"INFO"}, "Switched to Cycles")
        return {"FINISHED"}


def _load_studio_startup(startup_path: str) -> bool:
    """Load the installed template startup as an untitled file and activate the Studio.

    This is the ``filepath=`` form of ``wm.read_homefile``: ``bpy.data.filepath`` stays empty,
    so Ctrl+S can never overwrite the installed ``startup.blend``.
    """
    import bl_app_template_utils

    from . import studio_shell

    studio_shell.release_stock_ui()
    try:
        # No context override here: the load frees the window it would put back.
        result = bpy.ops.wm.read_homefile(filepath=startup_path, load_ui=True)
        if result != {"FINISHED"}:
            raise RuntimeError(f"Blender returned {result}")
        bpy.context.preferences.app_template = studio_core.TEMPLATE_ID
        bl_app_template_utils.activate(template_id=studio_core.TEMPLATE_ID, reload_scripts=False)
        # Already running this template: Blender does not register it a second time.
        studio_shell.register_template_ui()
    except Exception as exc:  # noqa: BLE001 - keep Blender usable and say what happened
        print(f"Could not open Plinth Studio: {exc}", flush=True)
        return False
    if bpy.app.background:
        # In a GUI the deferred template timer applies viewport state after load; headless
        # runs have no timer loop, so apply it now.
        try:
            studio_shell.activate_active_window()
        except Exception:  # noqa: BLE001
            pass
    return True


class PLINTH_OT_open_studio(bpy.types.Operator):
    """Install (if needed) and open the Plinth Studio application template."""

    bl_idname = "plinth.open_studio"
    bl_label = "Open Plinth Studio"
    bl_description = "Switch to the Plinth Studio application template"
    bl_options = {"REGISTER", "UNDO"}

    def invoke(self, context, event):
        """This opens a new file, and Blender's own save prompt does not run for scripts."""
        if not bpy.data.is_dirty:
            return self.execute(context)
        return context.window_manager.invoke_confirm(
            self,
            event,
            title="Open a new Plinth Studio file?",
            message="Changes you have not saved will be lost.",
            confirm_text="Open New File",
            icon="WARNING",
        )

    def execute(self, context):
        from .. import template_installer

        status = template_installer.ensure_template_installed()
        if status == "failed":
            self.report({"ERROR"}, "Could not install the Plinth Studio template")
            return {"CANCELLED"}
        startup_path = template_installer.installed_template_dir() / "startup.blend"
        if not startup_path.is_file():
            self.report({"ERROR"}, "Plinth Studio template is missing startup.blend")
            return {"CANCELLED"}
        if bpy.app.background:
            return {"FINISHED"} if _load_studio_startup(str(startup_path)) else {"CANCELLED"}
        # Loading a home file turns every add-on off and on, which frees this operator while
        # it runs and crashes Blender. Load it once the operator has finished.
        path = str(startup_path)
        bpy.app.timers.register(lambda: _load_studio_startup(path) and None, first_interval=0.01)
        return {"FINISHED"}


class PLINTH_OT_open_in_blender(bpy.types.Operator):
    """Temporarily restore Blender's stock UI for this session."""

    bl_idname = "plinth.open_in_blender"
    bl_label = "Open in Blender"
    bl_description = "Show the full Blender interface for this session"
    # UI-session state only; there is no scene data to undo, but UNDO keeps the operator
    # consistent with the project-wide operator contract.
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        from . import camera_tab, image_tab, studio_shell

        # Put the stock panel options/orders of the Camera and Image tabs back before the
        # Studio shell restores Blender's own UI, so nothing Studio-only leaks out.
        try:
            camera_tab.restore_panel_options()
            image_tab.restore_panel_options()
        except Exception:  # noqa: BLE001
            pass
        studio_shell.set_studio_mode(False, context)
        return {"FINISHED"}


class PLINTH_OT_back_to_studio(bpy.types.Operator):
    """Return from the stock Blender UI to the Plinth Studio shell."""

    bl_idname = "plinth.back_to_studio"
    bl_label = "Back to Studio"
    bl_description = "Hide Blender's interface again and return to Plinth Studio"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        from . import studio_shell

        studio_shell.set_studio_mode(True, context)
        return {"FINISHED"}


class _ToolSetBase(bpy.types.Operator):
    bl_options = {"REGISTER", "UNDO"}
    tool_idname = ""

    def execute(self, context):
        override = _view3d_override()
        if override is not None:
            try:
                with bpy.context.temp_override(**override):
                    bpy.ops.wm.tool_set_by_id(name=self.tool_idname)
            except Exception:  # noqa: BLE001 - the tool is a convenience shortcut
                pass
        return {"FINISHED"}


class PLINTH_OT_select(_ToolSetBase):
    """Activate the box-select tool in the Studio viewport."""

    bl_idname = "plinth.select"
    bl_label = "Select"
    bl_description = "Select parts in the viewport"
    tool_idname = "builtin.select_box"


class PLINTH_OT_move(_ToolSetBase):
    """Activate the move tool in the Studio viewport."""

    bl_idname = "plinth.move"
    bl_label = "Move"
    bl_description = "Move the selected part"
    tool_idname = "builtin.move"


class PLINTH_OT_studio_locked(bpy.types.Operator):
    """Swallow editing shortcuts that would open hidden Blender chrome in Studio."""

    bl_idname = "plinth.studio_locked"
    bl_label = "Studio Mode"
    bl_description = "This Blender shortcut is not available in Plinth Studio"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        return {"FINISHED"}


from .lighting_ops import PLINTH_OT_place_highlight  # noqa: E402  (Stage 05 modal tool: plinth.place_highlight)


class PLINTH_OT_frame_all(bpy.types.Operator):
    """Frame all objects in the Studio viewport (F key and navigation button)."""

    bl_idname = "plinth.frame_all"
    bl_label = "Frame All"
    bl_description = "Frame every visible part in the viewport"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        override = _view3d_override()
        if override is not None:
            window = override.get("window") or getattr(bpy.context, "window", None)
            view_layer = getattr(window, "view_layer", None) if window is not None else None
            scene = getattr(window, "scene", None) if window is not None else None
            targets: list[Any] = []
            if view_layer is not None and scene is not None:
                try:
                    layer_objects = set(view_layer.objects)
                    targets = [
                        obj
                        for obj in scene.objects
                        if obj.type == "MESH"
                        and obj in layer_objects
                        and not obj.hide_viewport
                        and not obj.hide_select
                        and not obj.hide_get()
                    ]
                except Exception:  # noqa: BLE001 - fall back to framing everything
                    targets = []
            if targets:
                # Frame the visible parts only: cameras, empties, helper objects and the
                # non-selectable studio floor must not shrink the product to a speck.
                previous = []
                previous_active = None
                try:
                    for obj in view_layer.objects:
                        previous.append((obj, bool(obj.select_get())))
                    previous_active = view_layer.objects.active
                    for obj in view_layer.objects:
                        obj.select_set(False)
                    for obj in targets:
                        obj.select_set(True)
                    view_layer.objects.active = targets[0]
                    camera = _shot_camera(override)
                    with bpy.context.temp_override(**override):
                        if camera is not None:
                            # Stay in the camera frame: move the shot camera to fit the parts.
                            if _camera_locked(camera):
                                self.report({"INFO"}, "Camera is locked")
                                return {"CANCELLED"}
                            result = bpy.ops.view3d.camera_to_view_selected()
                        else:
                            result = bpy.ops.view3d.view_selected(use_all_regions=False)
                    if result == {"FINISHED"}:
                        return {"FINISHED"}
                except Exception:  # noqa: BLE001 - fall through to view_all
                    pass
                finally:
                    try:
                        for obj, was_selected in previous:
                            obj.select_set(was_selected)
                        view_layer.objects.active = previous_active
                    except Exception:  # noqa: BLE001
                        pass
            try:
                with bpy.context.temp_override(**override):
                    result = bpy.ops.view3d.view_all(center=False)
                if result == {"FINISHED"}:
                    return {"FINISHED"}
            except Exception:  # noqa: BLE001 - fall through to a safe no-op
                pass
        return {"FINISHED"}


class PLINTH_OT_frame_selected(bpy.types.Operator):
    """Frame the selected part (double-click in the viewport)."""

    bl_idname = "plinth.frame_selected"
    bl_label = "Frame Part"
    bl_description = "Frame the selected part in the viewport"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        try:
            selected = [obj for obj in context.selected_objects if obj.type != "CAMERA"]
        except Exception:  # noqa: BLE001
            selected = []
        if not selected:
            return {"CANCELLED"}
        override = _view3d_override()
        if override is not None:
            try:
                with bpy.context.temp_override(**override):
                    result = bpy.ops.view3d.view_selected(use_all_regions=False)
                if result == {"FINISHED"}:
                    return {"FINISHED"}
            except Exception:  # noqa: BLE001
                pass
        return {"FINISHED"}


class _ZoomBase(bpy.types.Operator):
    bl_options = {"REGISTER", "UNDO"}
    zoom_delta = 0.0

    def execute(self, context):
        override = _view3d_override()
        camera = _shot_camera(override)
        if camera is not None:
            # KeyShot-style: move the shot camera along its view, so the picture changes.
            from mathutils import Vector

            if _camera_locked(camera):
                self.report({"INFO"}, "Camera is locked")
                return {"CANCELLED"}
            window = override["window"]
            centre = _parts_centre(window.scene, window.view_layer)
            origin = camera.matrix_world.translation
            forward = (camera.matrix_world.to_3x3() @ Vector((0.0, 0.0, -1.0))).normalized()
            distance = (centre - origin).length if centre is not None else 1.0
            camera.location = camera.location + forward * dolly_distance(distance, self.zoom_delta)
            return {"FINISHED"}
        if override is not None:
            try:
                with bpy.context.temp_override(**override):
                    result = bpy.ops.view3d.zoom(delta=self.zoom_delta)
                if result == {"FINISHED"}:
                    return {"FINISHED"}
            except Exception:  # noqa: BLE001
                pass
        space = _active_space()
        try:
            rv3d = space.region_3d if space is not None else None
            if rv3d is not None:
                factor = 0.85 if self.zoom_delta > 0 else 1.18
                rv3d.view_distance = max(0.05, rv3d.view_distance * factor)
        except Exception:  # noqa: BLE001
            pass
        return {"FINISHED"}


class PLINTH_OT_zoom_in(_ZoomBase):
    """Zoom the viewport in."""

    bl_idname = "plinth.zoom_in"
    bl_label = "Zoom In"
    bl_description = "Zoom the viewport in"
    zoom_delta = 1.0


class PLINTH_OT_zoom_out(_ZoomBase):
    """Zoom the viewport out."""

    bl_idname = "plinth.zoom_out"
    bl_label = "Zoom Out"
    bl_description = "Zoom the viewport out"
    zoom_delta = -1.0


studio_operator_classes: tuple[type[Any], ...] = (
    PLINTH_OT_studio_defaults,
    PLINTH_OT_show_warnings,
    PLINTH_OT_switch_to_cycles,
    PLINTH_OT_open_studio,
    PLINTH_OT_open_in_blender,
    PLINTH_OT_back_to_studio,
    PLINTH_OT_select,
    PLINTH_OT_move,
    PLINTH_OT_studio_locked,
    PLINTH_OT_place_highlight,
    PLINTH_OT_frame_all,
    PLINTH_OT_frame_selected,
    PLINTH_OT_zoom_in,
    PLINTH_OT_zoom_out,
)
