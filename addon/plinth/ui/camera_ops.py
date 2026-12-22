# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Studio camera operators: tumble, pan, dolly, FOV, twist, target, frame and cameras.

Plinth's navigation operators move the active camera object directly instead of calling
Blender's ``view3d.rotate`` / ``view3d.zoom`` (which follow the user's global navigation
preferences and behave differently in camera view). Every navigation operator:

* polls only inside the Plinth Studio workspace and while the viewport is in camera view;
* refuses to run while the active camera is locked (status bar: "Camera is locked");
* is ``UNDO_GROUPED`` with ``bl_undo_group = "Plinth camera"`` so a drag is one undo step;
* only updates camera data and tags viewports for redraw, so it works while Cycles is
  drawing the rendered viewport.
"""

from __future__ import annotations

from typing import Any

import bpy
from bpy_extras import view3d_utils
from mathutils import Matrix

from ..core import camera as core
from ..core import studio as studio_core
from . import camera_builder as builder
from . import lighting_builder as lighting_builder

UNDO_GROUP = "Plinth camera"
NAV_OPTIONS = {"REGISTER", "UNDO", "UNDO_GROUPED"}
NAV_TOOL_ID = "plinth.navigate"


def redraw_areas(context=None) -> None:
    """Tag viewports for redraw; safe headlessly (background Blender has no screen)."""
    try:
        for window in bpy.context.window_manager.windows:
            screen = window.screen
            if screen is None:
                continue
            for area in screen.areas:
                if area.type in {"VIEW_3D", "TOPBAR"}:
                    area.tag_redraw()
    except Exception:  # noqa: BLE001
        pass


def _scene_read_only(context) -> bool:
    from . import plinth_props

    scene = getattr(context, "scene", None)
    if scene is None:
        try:
            scene = bpy.context.scene
        except Exception:  # noqa: BLE001
            scene = None
    return bool(scene is not None and plinth_props.scene_is_read_only(scene))


def _workspace_name(context) -> str:
    workspace = getattr(context, "workspace", None)
    if workspace is None:
        window = getattr(context, "window", None)
        workspace = getattr(window, "workspace", None) if window is not None else None
    if workspace is None:
        try:
            workspace = bpy.context.workspace
        except Exception:  # noqa: BLE001
            workspace = None
    return str(getattr(workspace, "name", "") or "")


def in_studio_workspace(context) -> bool:
    return _workspace_name(context) == studio_core.STUDIO_NAME


def _context_space(context):
    space = getattr(context, "space_data", None)
    if space is not None:
        return space
    area = getattr(context, "area", None)
    if area is not None and getattr(area, "type", "") == "VIEW_3D":
        spaces = getattr(area, "spaces", None)
        return getattr(spaces, "active", None) if spaces is not None else None
    return None


def _studio_view_space(context):
    """The 3D View space these operators act on.

    From the 3D View itself that is its own space. From the Studio top bar (Camera, Frame,
    Walkthrough buttons) the context space is the top bar, so use the Studio's largest
    3D Viewport (the camera view) instead.
    """
    space = _context_space(context)
    if getattr(space, "region_3d", None) is not None:
        return space
    screen = getattr(context, "screen", None)
    if screen is None:
        window = getattr(context, "window", None)
        screen = getattr(window, "screen", None) if window is not None else None
    areas = [a for a in getattr(screen, "areas", ()) if getattr(a, "type", "") == "VIEW_3D"]
    if not areas:
        return space
    area = max(areas, key=lambda a: a.width * a.height)
    return area.spaces.active


def in_camera_view(context) -> bool:
    space = _studio_view_space(context)
    region_3d = getattr(space, "region_3d", None) if space is not None else None
    return bool(
        region_3d is not None
        and getattr(region_3d, "view_perspective", "") == "CAMERA"
    )


def _context_scene(context):
    scene = getattr(context, "scene", None)
    if scene is not None:
        return scene
    return bpy.context.scene


def _context_camera(context):
    """Active camera object: ``scene.camera`` if it is a camera, else the active camera object."""
    scene = _context_scene(context)
    camera = getattr(scene, "camera", None)
    if builder.is_camera(camera):
        return camera
    layer = getattr(context, "view_layer", None)
    if layer is None:
        try:
            layer = bpy.context.view_layer
        except Exception:  # noqa: BLE001
            layer = None
    active = getattr(getattr(layer, "objects", None), "active", None)
    if builder.is_camera(active):
        return active
    return None


def _poll_base(cls, context) -> bool:
    if _scene_read_only(context):
        return False
    if not in_studio_workspace(context):
        return False
    if not in_camera_view(context):
        return False
    return _context_camera(context) is not None


def _poll_with_camera(cls, context) -> bool:
    return _poll_base(cls, context)


def _poll_navigation(cls, context) -> bool:
    if not _poll_base(cls, context):
        return False
    camera = _context_camera(context)
    if builder.is_locked(camera):
        try:
            cls.poll_message_set("Camera is locked")
        except Exception:  # noqa: BLE001
            pass
        return False
    return True


def _poll_named_camera(cls, context, message: str) -> bool:
    if not _poll_base(cls, context):
        return False
    camera = _context_camera(context)
    if not builder.is_named_camera(camera):
        try:
            cls.poll_message_set(message)
        except Exception:  # noqa: BLE001
            pass
        return False
    return True


def _event_mouse(event) -> tuple[float, float]:
    return (
        float(getattr(event, "mouse_x", 0.0) or 0.0),
        float(getattr(event, "mouse_y", 0.0) or 0.0),
    )


def _ray_from_mouse(context, event):
    """Cast a viewport ray under the pointer using ``view3d_utils``."""
    try:
        window = getattr(context, "window", None) or bpy.context.window
        screen = getattr(window, "screen", None) if window is not None else None
        if screen is None:
            screen = getattr(context, "screen", None)
        mouse_x = float(getattr(event, "mouse_x", 0.0) or 0.0)
        mouse_y = float(getattr(event, "mouse_y", 0.0) or 0.0)
        candidates = [area for area in screen.areas if area.type == "VIEW_3D"] if screen else []
        area = next(
            (
                item
                for item in candidates
                if item.x <= mouse_x < item.x + item.width
                and item.y <= mouse_y < item.y + item.height
            ),
            None,
        )
        if area is None and candidates:
            area = max(candidates, key=lambda item: item.width * item.height)
        if area is None:
            return None
        region = next((item for item in area.regions if item.type == "WINDOW"), None)
        if region is None or region.width <= 1 or region.height <= 1:
            return None
        space = area.spaces.active
        region_3d = getattr(space, "region_3d", None) if space is not None else None
        if region_3d is None:
            return None
        coord = (
            float(getattr(event, "mouse_region_x", mouse_x - region.x)),
            float(getattr(event, "mouse_region_y", mouse_y - region.y)),
        )
        origin = view3d_utils.region_2d_to_origin_3d(region, region_3d, coord)
        direction = view3d_utils.region_2d_to_vector_3d(region, region_3d, coord)
        return (
            (float(origin.x), float(origin.y), float(origin.z)),
            (float(direction.x), float(direction.y), float(direction.z)),
        )
    except Exception:  # noqa: BLE001
        return None


def _apply_drag_op(context, kind: str, dx: float, dy: float) -> bool:
    scene = _context_scene(context)
    camera = _context_camera(context) or builder.scene_camera(scene, context=context)
    if camera is None:
        return False
    if kind == "tumble":
        moved = builder.tumble_camera(
            camera,
            scene,
            dx * core.TUMBLE_DEG_PER_PIXEL,
            dy * core.TUMBLE_DEG_PER_PIXEL,
            context=context,
        )
    elif kind == "pan":
        moved = builder.pan_camera_pixels(camera, scene, dx, dy, context=context)
    elif kind == "dolly":
        factor = core.DOLLY_FACTOR_PER_STEP ** (dy * 0.05)
        moved = builder.dolly_camera(camera, scene, factor, context=context)
    elif kind == "fov":
        steps = (dx + dy) * 0.02
        if abs(steps) < 1.0e-6:
            steps = 0.25
        moved = builder.fov_camera(camera, scene, steps, context=context)
    else:
        moved = builder.twist_camera(camera, scene, dx * 0.5, context=context)
    if moved:
        redraw_areas(context)
    return bool(moved)


class _DragModal:
    """Shared modal drag loop for tumble / pan / dolly / fov / twist."""

    _drag_kind = "tumble"
    _release_types: tuple[str, ...] = ("LEFTMOUSE",)
    _uses_mousemove = True

    def _start_modal(self, context, event):
        self._last_x, self._last_y = _event_mouse(event)
        try:
            context.window_manager.modal_handler_add(self)
        except Exception:  # noqa: BLE001
            return {"CANCELLED"}
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        event_type = getattr(event, "type", "")
        if event_type in {"ESC", "RIGHTMOUSE"} and getattr(event, "value", "") == "PRESS":
            return {"CANCELLED"}
        if event_type in self._release_types and getattr(event, "value", "") == "RELEASE":
            return {"FINISHED"}
        if event_type == "MOUSEMOVE" and self._uses_mousemove:
            x, y = _event_mouse(event)
            dx = x - self._last_x
            dy = y - self._last_y
            self._last_x, self._last_y = x, y
            if dx or dy:
                _apply_drag_op(context, self._drag_kind, dx, dy)
            return {"RUNNING_MODAL"}
        if event_type in {"TRACKPADPAN", "TRACKPADZOOM"}:
            x, y = _event_mouse(event)
            dx = x - self._last_x
            dy = y - self._last_y
            self._last_x, self._last_y = x, y
            if event_type == "TRACKPADZOOM":
                # Pinch events may carry no pointer delta; treat each as a small step.
                if abs(dx) + abs(dy) < 1.0e-6:
                    _apply_drag_op(context, "fov", 0.0, 12.0)
                else:
                    _apply_drag_op(context, "fov", dx, dy)
            elif self._drag_kind == "dolly":
                _apply_drag_op(context, "dolly", dx, dy)
            elif self._drag_kind == "tumble":
                _apply_drag_op(context, "tumble", dx, dy)
            return {"RUNNING_MODAL"}
        return {"RUNNING_MODAL"}


class PLINTH_OT_cam_tumble(_DragModal, bpy.types.Operator):
    """Orbit the camera around its target by dragging."""

    bl_idname = "plinth.cam_tumble"
    bl_label = "Tumble Camera"
    bl_description = (
        "Drag to orbit the camera around its target (horizontal: azimuth, vertical: inclination)"
    )
    bl_options = NAV_OPTIONS
    bl_undo_group = UNDO_GROUP
    _drag_kind = "tumble"

    delta_az: bpy.props.FloatProperty(name="Azimuth", default=0.0)  # type: ignore[valid-type]
    delta_inc: bpy.props.FloatProperty(name="Inclination", default=0.0)  # type: ignore[valid-type]

    @classmethod
    def poll(cls, context):
        return _poll_navigation(cls, context)

    def execute(self, context):
        scene = _context_scene(context)
        camera = _context_camera(context) or builder.scene_camera(scene, context=context)
        if camera is None:
            return {"CANCELLED"}
        if not builder.tumble_camera(
            camera, scene, float(self.delta_az), float(self.delta_inc), context=context
        ):
            return {"CANCELLED"}
        redraw_areas(context)
        return {"FINISHED"}

    def invoke(self, context, event):
        if event is None:
            return self.execute(context)
        return self._start_modal(context, event)


class PLINTH_OT_cam_pan(_DragModal, bpy.types.Operator):
    """Pan the camera and its target in the view plane by dragging."""

    bl_idname = "plinth.cam_pan"
    bl_label = "Pan Camera"
    bl_description = "Drag to move the camera and target together in the view plane"
    bl_options = NAV_OPTIONS
    bl_undo_group = UNDO_GROUP
    _drag_kind = "pan"
    _release_types = ("LEFTMOUSE", "MIDDLEMOUSE")

    delta_x: bpy.props.FloatProperty(name="X", default=0.0)  # type: ignore[valid-type]
    delta_y: bpy.props.FloatProperty(name="Y", default=0.0)  # type: ignore[valid-type]

    @classmethod
    def poll(cls, context):
        return _poll_navigation(cls, context)

    def execute(self, context):
        scene = _context_scene(context)
        camera = _context_camera(context) or builder.scene_camera(scene, context=context)
        if camera is None:
            return {"CANCELLED"}
        if not builder.pan_camera_pixels(
            camera, scene, float(self.delta_x), float(self.delta_y), context=context
        ):
            return {"CANCELLED"}
        redraw_areas(context)
        return {"FINISHED"}

    def invoke(self, context, event):
        if event is None:
            return self.execute(context)
        if getattr(event, "type", "") in {"MIDDLEMOUSE", "LEFTMOUSE"}:
            return self._start_modal(context, event)
        return self.execute(context)


class PLINTH_OT_cam_dolly(_DragModal, bpy.types.Operator):
    """Dolly the camera along its view axis (orthographic: scale ``ortho_scale``)."""

    bl_idname = "plinth.cam_dolly"
    bl_label = "Dolly Camera"
    bl_description = "Wheel to dolly the camera along its view axis"
    bl_options = NAV_OPTIONS
    bl_undo_group = UNDO_GROUP
    _drag_kind = "dolly"
    _release_types = ("LEFTMOUSE", "RIGHTMOUSE")

    steps: bpy.props.FloatProperty(name="Steps", default=1.0)  # type: ignore[valid-type]

    @classmethod
    def poll(cls, context):
        if not _poll_navigation(cls, context):
            return False
        # Keep Stage 05's scroll-over-a-Softbox brightness control working when a Softbox is active.
        layer = getattr(context, "view_layer", None)
        if layer is None:
            try:
                layer = bpy.context.view_layer
            except Exception:  # noqa: BLE001
                layer = None
        active = getattr(getattr(layer, "objects", None), "active", None)
        try:
            if active is not None and active.get(lighting_builder.core.KEY_SOFTBOX):
                return False
        except Exception:  # noqa: BLE001
            pass
        return True

    def _dolly_by_factor(self, context, factor: float):
        scene = _context_scene(context)
        camera = _context_camera(context) or builder.scene_camera(scene, context=context)
        if camera is None:
            return {"CANCELLED"}
        if not builder.dolly_camera(camera, scene, factor, context=context):
            return {"CANCELLED"}
        redraw_areas(context)
        return {"FINISHED"}

    def execute(self, context):
        return self._dolly_by_factor(
            context, core.DOLLY_FACTOR_PER_STEP ** float(self.steps)
        )

    def invoke(self, context, event):
        if event is None:
            return self.execute(context)
        event_type = getattr(event, "type", "")
        if event_type == "WHEELUPMOUSE":
            return self._dolly_by_factor(context, core.DOLLY_FACTOR_PER_STEP)
        if event_type == "WHEELDOWNMOUSE":
            return self._dolly_by_factor(context, 1.0 / core.DOLLY_FACTOR_PER_STEP)
        if event_type in {"LEFTMOUSE", "RIGHTMOUSE", "TRACKPADPAN"}:
            return self._start_modal(context, event)
        return self.execute(context)


class PLINTH_OT_cam_fov(_DragModal, bpy.types.Operator):
    """Change the camera focal length (clamped 8-300 mm)."""

    bl_idname = "plinth.cam_fov"
    bl_label = "Camera Field of View"
    bl_description = "Alt+wheel to change the focal length (8-300 mm)"
    bl_options = NAV_OPTIONS
    bl_undo_group = UNDO_GROUP
    _drag_kind = "fov"
    _release_types = ("LEFTMOUSE",)

    steps: bpy.props.FloatProperty(name="Steps", default=1.0)  # type: ignore[valid-type]

    @classmethod
    def poll(cls, context):
        return _poll_navigation(cls, context)

    def execute(self, context):
        scene = _context_scene(context)
        camera = _context_camera(context) or builder.scene_camera(scene, context=context)
        if camera is None:
            return {"CANCELLED"}
        builder.fov_camera(camera, scene, float(self.steps), context=context)
        redraw_areas(context)
        return {"FINISHED"}

    def invoke(self, context, event):
        if event is None:
            return self.execute(context)
        event_type = getattr(event, "type", "")
        if event_type == "WHEELUPMOUSE":
            self.steps = 1.0
            return self.execute(context)
        if event_type == "WHEELDOWNMOUSE":
            self.steps = -1.0
            return self.execute(context)
        if event_type == "TRACKPADZOOM":
            return self._start_modal(context, event)
        return self.execute(context)


class PLINTH_OT_cam_twist(_DragModal, bpy.types.Operator):
    """Roll the camera about its view axis."""

    bl_idname = "plinth.cam_twist"
    bl_label = "Twist Camera"
    bl_description = "Ctrl+Alt+wheel (Cmd+Alt on Mac) to roll the camera about its view axis"
    bl_options = NAV_OPTIONS
    bl_undo_group = UNDO_GROUP
    _drag_kind = "twist"
    _release_types = ("LEFTMOUSE",)

    delta_deg: bpy.props.FloatProperty(name="Degrees", default=0.0)  # type: ignore[valid-type]

    @classmethod
    def poll(cls, context):
        return _poll_navigation(cls, context)

    def execute(self, context):
        scene = _context_scene(context)
        camera = _context_camera(context) or builder.scene_camera(scene, context=context)
        if camera is None:
            return {"CANCELLED"}
        if not builder.twist_camera(camera, scene, float(self.delta_deg), context=context):
            return {"CANCELLED"}
        redraw_areas(context)
        return {"FINISHED"}

    def invoke(self, context, event):
        if event is None:
            return self.execute(context)
        event_type = getattr(event, "type", "")
        if event_type == "WHEELUPMOUSE":
            self.delta_deg = core.TWIST_DEG_PER_STEP
            return self.execute(context)
        if event_type == "WHEELDOWNMOUSE":
            self.delta_deg = -core.TWIST_DEG_PER_STEP
            return self.execute(context)
        return self.execute(context)


class PLINTH_OT_cam_view(bpy.types.Operator):
    """Set the camera to a standard view around its current target (lens unchanged)."""

    bl_idname = "plinth.cam_view"
    bl_label = "Standard Camera View"
    bl_description = "Set front, back, left, right, top, bottom or iso around the target"
    bl_options = NAV_OPTIONS
    bl_undo_group = UNDO_GROUP

    view: bpy.props.StringProperty(name="View", default=core.VIEW_FRONT)  # type: ignore[valid-type]

    @classmethod
    def poll(cls, context):
        return _poll_navigation(cls, context)

    def execute(self, context):
        scene = _context_scene(context)
        camera = _context_camera(context) or builder.scene_camera(scene, context=context)
        if camera is None:
            return {"CANCELLED"}
        try:
            moved = builder.set_view(camera, scene, str(self.view), context=context)
        except KeyError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        if not moved:
            return {"CANCELLED"}
        redraw_areas(context)
        return {"FINISHED"}

    def invoke(self, context, event):
        if event is not None:
            event_type = str(getattr(event, "type", "") or "")
            if event_type in core.VIEW_NUMBER_KEYS:
                self.view = core.VIEW_NUMBER_KEYS[event_type]
        return self.execute(context)


class PLINTH_OT_cam_frame(bpy.types.Operator):
    """Fit the model (or selected parts) in the camera frame using the current FOV."""

    bl_idname = "plinth.cam_frame"
    bl_label = "Frame Camera"
    bl_description = "Fit the model (or the selected parts) in the camera frame"
    bl_options = NAV_OPTIONS
    bl_undo_group = UNDO_GROUP

    selected: bpy.props.BoolProperty(name="Selected", default=False)  # type: ignore[valid-type]

    @classmethod
    def poll(cls, context):
        return _poll_navigation(cls, context)

    def execute(self, context):
        scene = _context_scene(context)
        camera = _context_camera(context) or builder.scene_camera(scene, context=context)
        if camera is None:
            return {"CANCELLED"}
        result = builder.frame_camera(
            camera, scene, selected=bool(self.selected), context=context
        )
        if result is None:
            self.report({"ERROR"}, "Nothing to frame")
            return {"CANCELLED"}
        from . import studio_shell

        studio_shell.pivot_studio_views(context)
        redraw_areas(context)
        return {"FINISHED"}

    def invoke(self, context, event):
        if event is not None and str(getattr(event, "type", "")) == "NUMPAD_PERIOD":
            self.selected = True
        return self.execute(context)


class PLINTH_OT_cam_set_target(bpy.types.Operator):
    """Aim the camera at a Point, a Part or the Model, keeping its position."""

    bl_idname = "plinth.cam_set_target"
    bl_label = "Set Camera Target"
    bl_description = "Point / Part / Model: look at the clicked point, part or model centre"
    bl_options = NAV_OPTIONS
    bl_undo_group = UNDO_GROUP

    mode: bpy.props.StringProperty(name="Mode", default="POINT")  # type: ignore[valid-type]
    object_name: bpy.props.StringProperty(name="Object", default="")  # type: ignore[valid-type]
    ray_origin: bpy.props.FloatVectorProperty(  # type: ignore[valid-type]
        name="Ray origin", size=3, default=(0.0, 0.0, 0.0)
    )
    ray_direction: bpy.props.FloatVectorProperty(  # type: ignore[valid-type]
        name="Ray direction", size=3, default=(0.0, 0.0, 0.0)
    )
    point: bpy.props.FloatVectorProperty(  # type: ignore[valid-type]
        name="Point", size=3, default=(0.0, 0.0, 0.0)
    )
    use_point: bpy.props.BoolProperty(name="Use point", default=False)  # type: ignore[valid-type]
    animate: bpy.props.BoolProperty(name="Animate", default=True)  # type: ignore[valid-type]

    @classmethod
    def poll(cls, context):
        return _poll_navigation(cls, context)

    def _apply(self, context, scene, camera, resolved, *, animate: bool):
        if resolved is None:
            return {"CANCELLED"}
        target, _obj = resolved
        old_matrix = builder.matrix_of(camera)
        result = builder.set_camera_target(camera, scene, target, context=context)
        if result is None:
            return {"CANCELLED"}
        if animate and not bpy.app.background:
            final_matrix = builder.matrix_of(camera)
            camera.matrix_world = Matrix(old_matrix)
            builder.animate_camera_to(camera, final_matrix, duration=0.2)
        redraw_areas(context)
        self.report({"INFO"}, f"Camera target set ({str(self.mode).capitalize()})")
        return {"FINISHED"}

    def execute(self, context):
        scene = _context_scene(context)
        camera = _context_camera(context) or builder.scene_camera(scene, context=context)
        if camera is None:
            return {"CANCELLED"}
        try:
            resolved = builder.resolve_target(
                scene,
                str(self.mode),
                object_name=str(self.object_name),
                point=tuple(self.point) if self.use_point else None,
                ray_origin=tuple(self.ray_origin),
                ray_direction=tuple(self.ray_direction),
            )
        except ValueError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        if resolved is None:
            self.report({"ERROR"}, "No model surface under the pointer")
            return {"CANCELLED"}
        return self._apply(context, scene, camera, resolved, animate=bool(self.animate))

    def _start_click_modal(self, context):
        self._last_mouse = None
        try:
            context.window_manager.modal_handler_add(self)
        except Exception:  # noqa: BLE001
            return {"CANCELLED"}
        self.report({"INFO"}, "Click on the model to set the camera target")
        return {"RUNNING_MODAL"}

    def invoke(self, context, event):
        if event is None:
            return self.execute(context)
        mode = str(self.mode).upper()
        event_type = str(getattr(event, "type", "") or "")
        if event_type == "RIGHTMOUSE":
            ray = _ray_from_mouse(context, event)
            if ray is None:
                return {"CANCELLED"}
            self.mode = "POINT"
            self.ray_origin = ray[0]
            self.ray_direction = ray[1]
            return self.execute(context)
        if mode == "MODEL":
            return self.execute(context)
        return self._start_click_modal(context)

    def modal(self, context, event):
        event_type = str(getattr(event, "type", "") or "")
        value = str(getattr(event, "value", "") or "")
        if event_type in {"ESC", "RIGHTMOUSE"}:
            return {"CANCELLED"}
        if event_type == "LEFTMOUSE" and value == "PRESS":
            scene = _context_scene(context)
            camera = _context_camera(context) or builder.scene_camera(scene, context=context)
            if camera is None:
                return {"CANCELLED"}
            ray = _ray_from_mouse(context, event)
            if ray is None:
                return {"CANCELLED"}
            try:
                resolved = builder.resolve_target(
                    scene, str(self.mode), ray_origin=ray[0], ray_direction=ray[1]
                )
            except ValueError:
                return {"CANCELLED"}
            if resolved is None:
                self.report({"WARNING"}, "No model surface under the pointer")
                return {"RUNNING_MODAL"}
            result = self._apply(
                context, scene, camera, resolved, animate=bool(self.animate)
            )
            return {"FINISHED"} if result == {"FINISHED"} else {"CANCELLED"}
        return {"RUNNING_MODAL"}


class _CameraOpBase:
    """Shared error handling for the camera list operators."""

    @classmethod
    def poll(cls, context):
        return _poll_with_camera(cls, context)

    def _camera(self, context):
        scene = _context_scene(context)
        return scene, _context_camera(context) or builder.scene_camera(scene, context=context)


class PLINTH_OT_cam_add(_CameraOpBase, bpy.types.Operator):
    """Add a camera by duplicating the active camera's object and data."""

    bl_idname = "plinth.cam_add"
    bl_label = "Add Camera"
    bl_description = "Duplicate the active camera as Camera 1, Camera 2... and make it active"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        # Unlike the navigation operators this also works in the free view and with no camera.
        return not _scene_read_only(context)

    def execute(self, context):
        scene = _context_scene(context)
        camera = builder.add_camera(scene, context=context)
        if camera is None:
            self.report({"ERROR"}, "No camera to duplicate")
            return {"CANCELLED"}
        redraw_areas(context)
        self.report({"INFO"}, f"Added {camera.name}")
        return {"FINISHED"}


class PLINTH_OT_cam_save(_CameraOpBase, bpy.types.Operator):
    """Save the active camera's current values as its snapshot."""

    bl_idname = "plinth.cam_save"
    bl_label = "Save Camera"
    bl_description = "Save this camera's position, lens and DOF as its snapshot"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene, camera = self._camera(context)
        if camera is None:
            return {"CANCELLED"}
        builder.save_camera(camera, scene)
        redraw_areas(context)
        self.report({"INFO"}, f"Saved {camera.name}")
        return {"FINISHED"}


class PLINTH_OT_cam_reset(_CameraOpBase, bpy.types.Operator):
    """Restore the active camera's saved snapshot."""

    bl_idname = "plinth.cam_reset"
    bl_label = "Reset Camera"
    bl_description = "Restore the camera to its saved snapshot"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene, camera = self._camera(context)
        if camera is None:
            return {"CANCELLED"}
        if not builder.reset_camera(camera, scene, context=context):
            self.report({"ERROR"}, f"{camera.name} has no saved snapshot")
            return {"CANCELLED"}
        redraw_areas(context)
        self.report({"INFO"}, f"Reset {camera.name}")
        return {"FINISHED"}


class PLINTH_OT_cam_cycle(_CameraOpBase, bpy.types.Operator):
    """Make the next camera in the Camera list the active camera."""

    bl_idname = "plinth.cam_cycle"
    bl_label = "Cycle Camera"
    bl_description = "Switch to the next camera in the Camera list"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = _context_scene(context)
        camera = builder.cycle_camera(scene, context=context)
        if camera is None:
            return {"CANCELLED"}
        redraw_areas(context)
        self.report({"INFO"}, f"Camera: {camera.name}")
        return {"FINISHED"}


class PLINTH_OT_cam_lock(bpy.types.Operator):
    """Lock or unlock the active named camera."""

    bl_idname = "plinth.cam_lock"
    bl_label = "Lock Camera"
    bl_description = "Lock the active camera so navigation does nothing"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return _poll_named_camera(cls, context, "Free camera can't be locked")

    def execute(self, context):
        scene = _context_scene(context)
        camera = _context_camera(context)
        if camera is None or not builder.is_named_camera(camera):
            self.report({"ERROR"}, "Free camera can't be locked")
            return {"CANCELLED"}
        locked = builder.is_locked(camera)
        builder.toggle_lock(camera, scene, context=context)
        redraw_areas(context)
        self.report({"INFO"}, f"{camera.name} {'locked' if not locked else 'unlocked'}")
        return {"FINISHED"}


class PLINTH_OT_cam_delete(_CameraOpBase, bpy.types.Operator):
    """Delete the active named camera (the Free camera can't be deleted)."""

    bl_idname = "plinth.cam_delete"
    bl_label = "Delete Camera"
    bl_description = "Delete this named camera; the Free camera stays"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return _poll_named_camera(cls, context, "Free camera can't be deleted")

    def execute(self, context):
        scene, camera = self._camera(context)
        if camera is None or not builder.is_named_camera(camera):
            self.report({"ERROR"}, "Free camera can't be deleted")
            return {"CANCELLED"}
        name = camera.name
        if not builder.delete_camera(camera, scene, context=context):
            return {"CANCELLED"}
        redraw_areas(context)
        self.report({"INFO"}, f"Deleted {name}")
        return {"FINISHED"}


class PLINTH_OT_cam_select(_CameraOpBase, bpy.types.Operator):
    """Make a named camera the active camera and Inspector selection."""

    bl_idname = "plinth.cam_select"
    bl_label = "Select Camera"
    bl_description = "Make this camera the active camera"
    bl_options = {"REGISTER", "UNDO"}

    name: bpy.props.StringProperty(name="Camera", default="")  # type: ignore[valid-type]

    @classmethod
    def poll(cls, context):
        return _poll_with_camera(cls, context)

    def execute(self, context):
        scene = _context_scene(context)
        name = str(self.name)
        if not name:
            current = getattr(scene, "camera", None)
            name = current.name if builder.is_camera(current) else core.FREE_CAMERA_NAME
        camera = builder.select_camera(scene, name, context=context)
        if camera is None:
            self.report({"ERROR"}, f"No camera named {name!r}")
            return {"CANCELLED"}
        redraw_areas(context)
        return {"FINISHED"}


class PLINTH_OT_camera_set_control(bpy.types.Operator):
    """Change one Camera Inspector control."""

    bl_idname = "plinth.camera_set_control"
    bl_label = "Set Camera Control"
    bl_description = "Change a camera control (position, lens, shift or snapshot)"
    bl_options = {"REGISTER", "UNDO"}

    key: bpy.props.StringProperty(name="Control", default="camera:azimuth")  # type: ignore[valid-type]
    value: bpy.props.FloatProperty(name="Value", default=0.0)  # type: ignore[valid-type]
    choice: bpy.props.StringProperty(name="Choice", default="")  # type: ignore[valid-type]

    @classmethod
    def poll(cls, context):
        return _poll_with_camera(cls, context)

    def execute(self, context):
        try:
            handled = builder.apply_inspector_key(
                context, str(self.key), value=float(self.value), choice=str(self.choice)
            )
        except (KeyError, ValueError, TypeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        if not handled:
            self.report({"ERROR"}, "Camera control did not change")
            return {"CANCELLED"}
        redraw_areas(context)
        return {"FINISHED"}


class PLINTH_OT_cam_walk(bpy.types.Operator):
    """Start Blender's Walkthrough navigation (``view3d.walk``) from the Studio viewport."""

    bl_idname = "plinth.cam_walk"
    bl_label = "Walkthrough"
    bl_description = "Walk through the scene with Blender's walk navigation (moves the camera)"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return _poll_navigation(cls, context)

    def execute(self, context):
        window = getattr(context, "window", None) or bpy.context.window
        screen = getattr(window, "screen", None) if window is not None else None
        areas = [area for area in screen.areas if area.type == "VIEW_3D"] if screen else []
        if not areas:
            self.report({"ERROR"}, "Walkthrough needs the Studio viewport")
            return {"CANCELLED"}
        area = max(areas, key=lambda item: item.width * item.height)
        region = next((item for item in area.regions if item.type == "WINDOW"), None)
        if region is None:
            return {"CANCELLED"}
        try:
            with bpy.context.temp_override(
                window=window, screen=screen, area=area, region=region
            ):
                return bpy.ops.view3d.walk("INVOKE_DEFAULT")
        except Exception as exc:  # noqa: BLE001
            self.report({"ERROR"}, f"Walkthrough could not start: {exc}")
            return {"CANCELLED"}


class PLINTH_MT_camera_target(bpy.types.Menu):
    """Set camera target submenu: Point / Part / Model."""

    bl_idname = "PLINTH_MT_camera_target"
    bl_label = "Set Camera Target"

    def draw(self, _context):
        layout = self.layout
        layout.operator_context = "INVOKE_DEFAULT"
        for mode, label in (("POINT", "Point"), ("PART", "Part"), ("MODEL", "Model")):
            operator = layout.operator("plinth.cam_set_target", text=label)
            operator.mode = mode


def _draw_camera_context_menu(self, _context) -> None:
    layout = self.layout
    layout.separator()
    layout.operator_context = "INVOKE_DEFAULT"
    layout.menu(PLINTH_MT_camera_target.bl_idname, text="Set camera target")


class PLINTH_TOOL_navigate(bpy.types.WorkSpaceTool):
    """Studio default tool: LMB drag tumbles the camera, LMB click selects."""

    bl_space_type = "VIEW_3D"
    bl_context_mode = "OBJECT"
    bl_idname = NAV_TOOL_ID
    bl_label = "Navigate"
    bl_description = "Drag to orbit the camera around its target; click to select"
    bl_icon = "ops.generic.cursor"
    bl_widget = None
    bl_keymap = (
        ("plinth.cam_tumble", {"type": "LEFTMOUSE", "value": "CLICK_DRAG"}, None),
        ("view3d.select", {"type": "LEFTMOUSE", "value": "CLICK"}, None),
    )


_TOOL_REGISTERED = [False]
_CONTEXT_MENU_APPENDED = [False]


def navigate_tool_present() -> bool:
    try:
        from bl_ui.space_toolsystem_common import ToolSelectPanelHelper

        tool_class = ToolSelectPanelHelper._tool_class_from_space_type("VIEW_3D")
        if tool_class is None:
            return False
        tools = ToolSelectPanelHelper._tools_flatten(tool_class._tools.get("OBJECT", ()))
        return any(getattr(item, "idname", None) == NAV_TOOL_ID for item in tools)
    except Exception:  # noqa: BLE001
        return False


def activate_navigate_tool(context=None) -> bool:
    """Make Navigate the active VIEW_3D tool in the Studio workspace (idempotent)."""
    workspace = bpy.data.workspaces.get(studio_core.STUDIO_NAME)
    if workspace is None or not navigate_tool_present():
        return False
    try:
        with bpy.context.temp_override(workspace=workspace):
            bpy.ops.wm.tool_set_by_id(name=NAV_TOOL_ID, space_type="VIEW_3D")
    except Exception:  # noqa: BLE001
        return False
    try:
        active = workspace.tools.from_space_view3d_mode("OBJECT", create=False)
        return active is not None and active.idname == NAV_TOOL_ID
    except Exception:  # noqa: BLE001
        return False


def _nav_operator_classes() -> tuple[type[Any], ...]:
    return (
        PLINTH_OT_cam_tumble,
        PLINTH_OT_cam_pan,
        PLINTH_OT_cam_dolly,
        PLINTH_OT_cam_fov,
        PLINTH_OT_cam_twist,
        PLINTH_OT_cam_view,
        PLINTH_OT_cam_frame,
        PLINTH_OT_cam_set_target,
    )


camera_operator_classes: tuple[type[Any], ...] = (
    *_nav_operator_classes(),
    PLINTH_OT_cam_add,
    PLINTH_OT_cam_save,
    PLINTH_OT_cam_reset,
    PLINTH_OT_cam_cycle,
    PLINTH_OT_cam_lock,
    PLINTH_OT_cam_delete,
    PLINTH_OT_cam_select,
    PLINTH_OT_cam_walk,
    PLINTH_OT_camera_set_control,
    PLINTH_MT_camera_target,
)


def register() -> None:
    """Register the Navigate workspace tool and the right-click Set camera target menu."""
    if not _TOOL_REGISTERED[0]:
        try:
            if not navigate_tool_present():
                bpy.utils.register_tool(
                    PLINTH_TOOL_navigate, after={"builtin.select_box"}, separator=True
                )
            _TOOL_REGISTERED[0] = True
        except Exception:  # noqa: BLE001
            _TOOL_REGISTERED[0] = False
    if not _CONTEXT_MENU_APPENDED[0]:
        try:
            menu_class = getattr(bpy.types, "VIEW3D_MT_object_context_menu", None)
            if menu_class is not None:
                menu_class.append(_draw_camera_context_menu)
                _CONTEXT_MENU_APPENDED[0] = True
        except Exception:  # noqa: BLE001
            _CONTEXT_MENU_APPENDED[0] = False


def unregister() -> None:
    """Remove the Navigate tool and context menu entry (idempotent)."""
    if _CONTEXT_MENU_APPENDED[0]:
        try:
            menu_class = getattr(bpy.types, "VIEW3D_MT_object_context_menu", None)
            if menu_class is not None:
                menu_class.remove(_draw_camera_context_menu)
        except Exception:  # noqa: BLE001
            pass
        _CONTEXT_MENU_APPENDED[0] = False
    if _TOOL_REGISTERED[0]:
        try:
            bpy.utils.unregister_tool(PLINTH_TOOL_navigate)
        except Exception:  # noqa: BLE001
            pass
        _TOOL_REGISTERED[0] = False
