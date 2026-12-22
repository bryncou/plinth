# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Camera tab: Cameras list, Add Camera / From View, Lock camera and Position and orientation.

Layout-spec §2.4 (Camera tab, ``space.context = "DATA"``, ``pin_id = scene.camera.data``) and
Step C item 4. Reuses the reviewed ``staging/panels/camera/camera.py`` prototype and binds it
to real camera objects instead of the placeholder property group: the Cameras list is the
scene's cameras (``bpy.data.cameras`` filtered to cameras in the scene), selecting a row sets
``scene.camera``, Lock camera writes ``obj["plinth_locked"]`` plus the object lock flags, and
Add Camera / From View create real camera objects in the ``Cameras`` collection when the file
has one. Blender's own Lens, Depth of Field, Camera, Safe areas and Stereoscopy panels stay
whitelisted on the pinned camera; Position and orientation shows the camera object's own
Transform properties until Stage 06 adds orbit controls.
"""

from __future__ import annotations

from typing import Any

import bpy

from ..core import studio as studio_core
from . import icons, scene_collections

# Stage 05c camera names; the Free camera is a real camera object when Stage 05c builds it.
FREE_CAMERA_NAME = "Free Camera"
CAMERAS_COLLECTION_NAME = scene_collections.CAMERAS_NAME

_SYNCING = False


def _studio_poll() -> bool:
    try:
        from . import studio_shell

        return bool(studio_shell.is_studio_mode())
    except Exception:  # noqa: BLE001
        return False


def _is_free_camera(obj: Any) -> bool:
    if obj is None:
        return False
    if obj.name == FREE_CAMERA_NAME:
        return True
    data = getattr(obj, "data", None)
    return data is not None and getattr(data, "name", "") == FREE_CAMERA_NAME


def _scene_camera_objects(scene: Any) -> list[Any]:
    if scene is None:
        return []
    return [obj for obj in scene.objects if obj.type == "CAMERA"]


def _camera_object_for_data(camera_data: Any, context: Any = None) -> Any:
    """Return the camera object that uses ``camera_data`` (scene objects first)."""
    scene = getattr(context, "scene", None) if context is not None else None
    candidates: list[Any] = []
    if scene is not None:
        candidates.extend(scene.objects)
    candidates.extend(bpy.data.objects)
    fallback = None
    for obj in candidates:
        if obj.type != "CAMERA" or obj.data != camera_data:
            continue
        if obj.name == FREE_CAMERA_NAME:
            return obj
        if fallback is None:
            fallback = obj
    return fallback


def _sync_lock_from_scene(context: Any) -> None:
    try:
        ui = context.window_manager.plinth_ui
        scene = context.scene
        obj = scene.camera if scene is not None else None
        locked = bool(obj.get("plinth_locked", False)) if obj is not None else False
        if bool(ui.camera_locked) != locked:
            ui.camera_locked = locked
    except Exception:  # noqa: BLE001
        pass


def select_camera_from_index(index: int, context: Any) -> None:
    """Make the camera whose data sits at ``bpy.data.cameras[index]`` the scene camera."""
    global _SYNCING
    if _SYNCING:
        return
    scene = getattr(context, "scene", None)
    if scene is None:
        return
    cameras = list(bpy.data.cameras)
    if not 0 <= int(index) < len(cameras):
        return
    obj = _camera_object_for_data(cameras[int(index)], context)
    if obj is None:
        return
    _SYNCING = True
    try:
        if scene.camera != obj:
            scene.camera = obj
        _sync_lock_from_scene(context)
    finally:
        _SYNCING = False


def sync_camera_index(context: Any) -> None:
    """Mirror ``scene.camera`` into the Cameras list's active row."""
    global _SYNCING
    if _SYNCING:
        return
    try:
        ui = context.window_manager.plinth_ui
        scene = context.scene
        camera = scene.camera if scene is not None else None
        data = getattr(camera, "data", None) if camera is not None else None
        cameras = list(bpy.data.cameras)
        index = cameras.index(data) if data in cameras else 0
        _SYNCING = True
        try:
            if int(ui.cameras_index) != index:
                ui.cameras_index = index
            _sync_lock_from_scene(context)
        finally:
            _SYNCING = False
    except Exception:  # noqa: BLE001
        _SYNCING = False


def apply_lock(locked: bool, context: Any) -> None:
    """Write the Lock camera checkbox to the real active camera object."""
    global _SYNCING
    if _SYNCING:
        return
    scene = getattr(context, "scene", None)
    if scene is None:
        return
    obj = scene.camera
    if obj is None or obj.type != "CAMERA" or _is_free_camera(obj):
        return
    _SYNCING = True
    try:
        value = bool(locked)
        if value:
            obj["plinth_locked"] = True
        elif "plinth_locked" in obj:
            del obj["plinth_locked"]
        obj.lock_location = (value, value, value)
        obj.lock_rotation = (value, value, value)
    except Exception:  # noqa: BLE001
        pass
    finally:
        _SYNCING = False


def _new_camera_name() -> str:
    index = 1
    while True:
        name = f"Camera {index}"
        if name not in bpy.data.objects and name not in bpy.data.cameras:
            return name
        index += 1


def _link_camera_object(scene: Any, obj: Any) -> None:
    """Link a new camera into the **Cameras** collection (created on first camera add)."""
    collection = scene_collections.cameras_collection(scene)
    if obj.name not in collection.objects:
        collection.objects.link(obj)
    for other in list(obj.users_collection):
        if other != collection and other == scene.collection:
            try:
                other.objects.unlink(obj)
            except Exception:  # noqa: BLE001
                pass


def _view3d_region_3d(context: Any) -> Any:
    region_data = getattr(context, "region_data", None)
    if region_data is not None:
        return region_data
    screen = getattr(context, "screen", None)
    if screen is not None:
        for area in screen.areas:
            if area.type != "VIEW_3D":
                continue
            region_3d = getattr(area.spaces.active, "region_3d", None)
            if region_3d is not None:
                return region_3d
    return None


def _studio_centre_region_3d() -> Any:
    """RegionView3D of the Studio centre 3D view (for the Free camera toggle)."""
    screens: list[Any] = []
    try:
        workspace = bpy.data.workspaces.get(studio_core.STUDIO_NAME)
        if workspace is not None:
            screens.extend(workspace.screens)
    except Exception:  # noqa: BLE001
        pass
    for screen in screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                return area.spaces.active.region_3d
    return None


def is_free_view() -> bool:
    """Whether the Studio centre view is out of camera view (Free camera)."""
    region_3d = _studio_centre_region_3d()
    if region_3d is None:
        return False
    return region_3d.view_perspective != "CAMERA"


def _create_camera(context: Any, *, from_view: bool) -> Any:
    """Create a real camera object, make it ``scene.camera`` and select its row."""
    scene = context.scene
    active = scene.camera
    name = _new_camera_name()
    has_active = active is not None and active.type == "CAMERA"
    if not from_view and has_active:
        data = active.data.copy()
        data.name = name
        obj = bpy.data.objects.new(name, data)
    else:
        data = bpy.data.cameras.new(name)
        obj = bpy.data.objects.new(name, data)
    _link_camera_object(scene, obj)
    if from_view:
        region_3d = _view3d_region_3d(context)
        if region_3d is not None:
            obj.matrix_world = region_3d.view_matrix.inverted()
        elif has_active:
            obj.matrix_world = active.matrix_world.copy()
    elif has_active:
        obj.matrix_world = active.matrix_world.copy()
    scene.camera = obj
    sync_camera_index(context)
    return obj


class PLINTH_UL_cameras(bpy.types.UIList):
    """Cameras in this scene (``bpy.data.cameras`` filtered to scene camera objects)."""

    bl_idname = "PLINTH_UL_cameras"

    def filter_items(self, context: Any, data: Any, propname: str) -> tuple[list[int], list[int]]:
        cameras = getattr(data, propname)
        scene = getattr(context, "scene", None)
        used = {
            obj.data
            for obj in _scene_camera_objects(scene)
            if getattr(obj, "data", None) is not None
        }
        flags = [self.bitflag_filter_item if item in used else 0 for item in cameras]
        return flags, []

    def draw_item(
        self,
        context: Any,
        layout: Any,
        data: Any,
        item: Any,
        icon: int,
        active_data: Any,
        active_propname: str,
        index: int,
    ) -> None:
        row = layout.row(align=True)
        obj = _camera_object_for_data(item, context)
        name = obj.name if obj is not None else (item.name or "Camera")
        row.label(text=name, icon=icons.FREE_CAMERA)
        if obj is not None and obj.get("plinth_locked", False):
            row.label(text="", icon=icons.LOCK)


class PLINTH_OT_cam_add(bpy.types.Operator):
    """Add Camera: copy the active camera and make the copy the active camera."""

    bl_idname = "plinth.cam_add"
    bl_label = "Add Camera"
    bl_description = "Add a camera that copies the active camera and make it active"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Any):
        _create_camera(context, from_view=False)
        return {"FINISHED"}


class PLINTH_OT_cam_add_from_view(bpy.types.Operator):
    """Add a camera at the 3D View's current view and make it active."""

    bl_idname = "plinth.cam_add_from_view"
    bl_label = "Add Camera from View"
    bl_description = "Add a camera at the 3D View's current view and make it active"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Any):
        _create_camera(context, from_view=True)
        return {"FINISHED"}


class PLINTH_OT_camera_free_view(bpy.types.Operator):
    """Free camera: leave camera view in the Studio centre view."""

    bl_idname = "plinth.camera_free_view"
    bl_label = "Free Camera"
    bl_description = "Leave camera view and look around freely from the viewport"
    bl_options = {"REGISTER"}

    def execute(self, context: Any):
        region_3d = _view3d_region_3d(context) or _studio_centre_region_3d()
        if region_3d is None:
            self.report({"INFO"}, "No 3D View to look through")
            return {"CANCELLED"}
        region_3d.view_perspective = "PERSP"
        return {"FINISHED"}


class PLINTH_PT_cameras(bpy.types.Panel):
    """Cameras: the cameras list, Add Camera / From View and Lock camera.

    First panel of the Camera tab (``bl_order`` 0) and the only open section by default
    (G5); every other section is collapsed.
    """

    bl_idname = "PLINTH_PT_cameras"
    bl_label = "Cameras"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "data"
    bl_order = 0

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll()

    def draw(self, context: Any) -> None:
        layout = self.layout
        scene = context.scene
        ui = context.window_manager.plinth_ui
        sync_camera_index(context)

        row = layout.row(align=True)
        free = is_free_view()
        row.operator(
            "plinth.camera_free_view",
            text="Free camera",
            icon=icons.FREE_CAMERA,
            depress=free,
        )
        row.label(text="in view" if free else "")

        row = layout.row()
        row.template_list(
            "PLINTH_UL_cameras",
            "",
            bpy.data,
            "cameras",
            ui,
            "cameras_index",
            rows=3,
            maxrows=3,
        )

        row = layout.row(align=True)
        row.operator("plinth.cam_add", text="Add Camera", icon=icons.ADD)
        row.operator("plinth.cam_add_from_view", text="From View", icon=icons.FROM_VIEW)

        col = layout.column(align=True)
        col.use_property_split = True
        col.use_property_decorate = False
        active = scene.camera if scene is not None else None
        free_camera = _is_free_camera(active)
        lock_row = col.row()
        lock_row.use_property_decorate = False
        lock_row.active = active is not None and not free_camera
        lock_row.prop(ui, "camera_locked", text="Lock camera")
        if active is None:
            col.label(text="No active camera", icon=icons.INFO)
        elif free_camera:
            col.label(text="Free camera can't be locked", icon=icons.INFO)


class PLINTH_PT_camera_position(bpy.types.Panel):
    """Position and orientation: the camera object's own Transform (Stage 06 adds orbit).

    Second section of the Camera tab (G5), collapsed by default like every section except
    Cameras: Cameras, Position and orientation, Lens, Stereoscopy, Depth of Field, Camera,
    Safe Areas.
    """

    bl_idname = "PLINTH_PT_camera_position"
    bl_label = "Position and orientation"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "data"
    bl_options = {"DEFAULT_CLOSED"}
    bl_order = 10

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll()

    def draw(self, context: Any) -> None:
        layout = self.layout
        scene = context.scene
        camera = scene.camera if scene is not None else None
        if camera is None or camera.type != "CAMERA":
            layout.label(text="No active camera", icon=icons.INFO)
            return
        col = layout.column(align=True)
        col.use_property_split = True
        col.use_property_decorate = False
        col.prop(camera, "location")
        mode = str(getattr(camera, "rotation_mode", "XYZ"))
        if mode == "QUATERNION":
            col.prop(camera, "rotation_quaternion")
        elif mode == "AXIS_ANGLE":
            col.prop(camera, "rotation_axis_angle")
        else:
            col.prop(camera, "rotation_euler")
        col.prop(camera, "scale")


# G5 order: Cameras (0, open), Position and orientation (10), Blender's Lens (20),
# Stereoscopy (30, Blender's own poll - only when multiview stereo is on), Depth of Field
# (40/41), Blender's Camera (50) and Safe Areas (60), collapsed at the end.
STOCK_PANEL_ORDER: tuple[tuple[str, int], ...] = (
    ("DATA_PT_lens", 20),
    ("DATA_PT_camera_stereoscopy", 30),
    ("DATA_PT_camera_dof", 40),
    ("DATA_PT_camera_dof_aperture", 41),
    ("CYCLES_CAMERA_PT_dof", 40),
    ("CYCLES_CAMERA_PT_dof_aperture", 41),
    ("DATA_PT_camera", 50),
    ("DATA_PT_camera_safe_areas", 60),
)
# Stock panel state we changed while Studio is active:
# name -> (had bl_order, original bl_order, had bl_options, original bl_options)
_SAVED_STOCK: dict[str, tuple[bool, Any, bool, Any]] = {}


def _stock_panel_name(cls: Any) -> str:
    return str(getattr(cls, "__name__", ""))


def ensure_panel_order() -> None:
    """Give Blender's own Camera panels the G5 order and collapsed default in Studio."""
    if not _studio_poll():
        return
    entries: list[tuple[Any, int]] = []
    for name, order in STOCK_PANEL_ORDER:
        cls = getattr(bpy.types, name, None)
        if cls is None or not getattr(cls, "is_registered", False):
            continue
        options = set(getattr(cls, "bl_options", set()) or set())
        if getattr(cls, "bl_order", None) == order and "DEFAULT_CLOSED" in options:
            continue
        entries.append((cls, order))
    if not entries:
        return
    for cls, _order in reversed(entries):
        name = _stock_panel_name(cls)
        if name not in _SAVED_STOCK:
            _SAVED_STOCK[name] = (
                "bl_order" in cls.__dict__,
                cls.__dict__.get("bl_order"),
                "bl_options" in cls.__dict__,
                cls.__dict__.get("bl_options"),
            )
        try:
            bpy.utils.unregister_class(cls)
        except Exception:  # noqa: BLE001
            pass
    for cls, order in entries:
        original = _SAVED_STOCK.get(_stock_panel_name(cls))
        try:
            cls.bl_order = int(order)
            options = set(getattr(cls, "bl_options", set()) or set())
            options.add("DEFAULT_CLOSED")
            cls.bl_options = options
            bpy.utils.register_class(cls)
        except Exception:  # noqa: BLE001
            try:
                if original is not None:
                    if original[0]:
                        cls.bl_order = original[1]
                    elif "bl_order" in cls.__dict__:
                        delattr(cls, "bl_order")
                    if original[2]:
                        cls.bl_options = original[3]
                    elif "bl_options" in cls.__dict__:
                        delattr(cls, "bl_options")
                bpy.utils.register_class(cls)
            except Exception:  # noqa: BLE001
                pass


def restore_panel_options() -> None:
    """Put Blender's stock Camera panel options/orders back (Open in Blender / unregister)."""
    if not _SAVED_STOCK:
        return
    saved = list(_SAVED_STOCK.items())
    _SAVED_STOCK.clear()
    for name, (had_order, order, had_options, options) in saved:
        cls = getattr(bpy.types, name, None)
        if cls is None:
            continue
        was_registered = bool(getattr(cls, "is_registered", False))
        if was_registered:
            try:
                bpy.utils.unregister_class(cls)
            except Exception:  # noqa: BLE001
                pass
        try:
            if had_order:
                cls.bl_order = order
            elif "bl_order" in cls.__dict__:
                delattr(cls, "bl_order")
            if had_options:
                cls.bl_options = options
            elif "bl_options" in cls.__dict__:
                delattr(cls, "bl_options")
        except Exception:  # noqa: BLE001
            pass
        if was_registered:
            try:
                bpy.utils.register_class(cls)
            except Exception:  # noqa: BLE001
                pass


_CLASSES: tuple[type[Any], ...] = (
    PLINTH_UL_cameras,
    PLINTH_OT_cam_add,
    PLINTH_OT_cam_add_from_view,
    PLINTH_OT_camera_free_view,
    PLINTH_PT_cameras,
    PLINTH_PT_camera_position,
)


def register() -> None:
    for cls in _CLASSES:
        if not cls.is_registered:
            try:
                bpy.utils.register_class(cls)
            except Exception:  # noqa: BLE001
                pass


def unregister() -> None:
    restore_panel_options()
    for cls in reversed(_CLASSES):
        if cls.is_registered:
            try:
                bpy.utils.unregister_class(cls)
            except Exception:  # noqa: BLE001
                pass
