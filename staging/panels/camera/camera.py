# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Camera tab panels (layout spec §2.4, §5.3; Stage 05c camera model).

Prototype drop-in panels for the Plinth additions to Blender's Camera (Data)
tab:

* ``PLINTH_PT_cameras`` — the Cameras UIList ("Free camera" first, then the
  scene's cameras; selecting a row makes it ``scene.camera``), Add Camera /
  From View buttons, and the Lock camera checkbox.
* ``PLINTH_PT_camera_orbit`` — Position and orientation: Distance, Azimuth,
  Inclination, Twist and Stay above ground.

The placeholder values live on ``scene.plinth_staging_camera``
(``PLINTH_PG_staging_camera``).  Camera selection, the lock flags and the
camera-copy operators work on real camera objects (Stage 05c's model: the Free
Camera is a real ``Free Camera`` object in the Cameras collection, a camera's
target is derived from ``plinth_target_distance``, not a parent empty, and a
locked camera carries ``plinth_locked`` plus its object lock flags).  The
README lists the real Blender data target for every property.  No drivers, no
colour literals used as styling, built-in icons only, native Blender widgets.
"""

from __future__ import annotations

from typing import Any

import bpy

# Stage 05c: the Free camera is a real camera object with this name.
FREE_CAMERA_NAME = "Free Camera"


def _is_free_camera(obj: Any) -> bool:
    if obj is None:
        return False
    data = getattr(obj, "data", None)
    return obj.name == FREE_CAMERA_NAME or (
        data is not None and getattr(data, "name", "") == FREE_CAMERA_NAME
    )


def _camera_object_for_data(camera_data: Any, context: Any = None) -> Any:
    """Return the camera object that uses ``camera_data`` (prefer scene ones)."""
    scene = getattr(context, "scene", None)
    if scene is None:
        try:
            scene = bpy.context.scene
        except Exception:  # noqa: BLE001
            scene = None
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


def _sync_active_camera(self: Any, context: Any) -> None:
    """Keep ``scene.camera`` and the lock placeholder in step with the list row."""
    scene = getattr(context, "scene", None)
    if scene is None:
        return
    cameras = bpy.data.cameras
    index = int(self.plinth_active_index)
    if not 0 <= index < len(cameras):
        return
    obj = _camera_object_for_data(cameras[index], context)
    if obj is None:
        return
    if scene.camera != obj:
        scene.camera = obj
    locked = bool(obj.get("plinth_locked", False)) if not _is_free_camera(obj) else False
    if bool(self.plinth_camera_locked) != locked:
        self.plinth_camera_locked = locked


def _update_camera_locked(self: Any, context: Any) -> None:
    """Lock or unlock the active camera (Free camera can't be locked)."""
    scene = getattr(context, "scene", None)
    if scene is None:
        return
    obj = scene.camera
    if obj is None or obj.type != "CAMERA":
        return
    if _is_free_camera(obj):
        if self.plinth_camera_locked:
            self.plinth_camera_locked = False
        return
    locked = bool(self.plinth_camera_locked)
    if locked:
        obj["plinth_locked"] = True
    elif "plinth_locked" in obj:
        del obj["plinth_locked"]
    obj.lock_location = (locked, locked, locked)
    obj.lock_rotation = (locked, locked, locked)


def _new_camera_name() -> str:
    """Return the first unused ``Camera N`` name (Stage 05c names cameras so)."""
    index = 1
    while True:
        name = f"Camera {index}"
        if name not in bpy.data.objects and name not in bpy.data.cameras:
            return name
        index += 1


def _link_camera_object(scene: Any, obj: Any) -> None:
    """Link a new camera object to the Cameras collection when the file has one."""
    collection = bpy.data.collections.get("Cameras")
    if collection is None:
        collection = scene.collection
    elif collection != scene.collection and collection.name not in scene.collection.children:
        try:
            scene.collection.children.link(collection)
        except Exception:  # noqa: BLE001 - already linked deeper in the scene
            pass
    if obj.name not in collection.objects:
        collection.objects.link(obj)


def _view3d_region_3d(context: Any) -> Any:
    """Return the active 3D View's RegionView3D, also when called from Properties."""
    region_data = getattr(context, "region_data", None)
    if region_data is not None:
        return region_data
    screen = getattr(context, "screen", None)
    if screen is not None:
        for area in screen.areas:
            if area.type != "VIEW_3D":
                continue
            space = area.spaces.active
            region_3d = getattr(space, "region_3d", None)
            if region_3d is not None:
                return region_3d
    return None


def _create_camera(context: Any, *, from_view: bool) -> Any:
    """Create a camera object, make it ``scene.camera`` and select its list row."""
    scene = context.scene
    active = scene.camera
    name = _new_camera_name()
    has_active = active is not None and active.type == "CAMERA"
    if not from_view and has_active:
        # Stage 05c: Add camera (P) copies the active camera's object and data.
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
    props = scene.plinth_staging_camera
    props.plinth_active_index = list(bpy.data.cameras).index(data)
    props.plinth_camera_locked = False
    return obj


class PLINTH_PG_staging_camera(bpy.types.PropertyGroup):
    """Placeholder values for the Camera tab (real wiring in the README)."""

    plinth_active_index: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Active Camera",
        description="Active row in the Cameras list (mirrors scene.camera)",
        default=0,
        min=0,
        update=_sync_active_camera,
    )
    plinth_camera_locked: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Lock camera",
        description="Lock the active camera object against transforms and navigation (Free camera can't be locked)",
        default=False,
        update=_update_camera_locked,
    )
    plinth_distance_mm: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Distance (mm)",
        description="Distance from the camera to its target along the view axis",
        default=600.0,
        min=10.0,
        max=50000.0,
        soft_min=50.0,
        soft_max=5000.0,
        precision=0,
    )
    plinth_azimuth_deg: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Azimuth (°)",
        description="Orbit angle of the camera around world Z",
        default=-35.0,
        min=-180.0,
        max=180.0,
        soft_min=-180.0,
        soft_max=180.0,
        precision=1,
    )
    plinth_inclination_deg: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Inclination (°)",
        description="Elevation of the camera above the target (Stay above ground keeps it at or above 0°)",
        default=20.0,
        min=-90.0,
        max=90.0,
        soft_min=0.0,
        soft_max=90.0,
        precision=1,
    )
    plinth_twist_deg: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Twist (°)",
        description="Roll of the camera about its view axis",
        default=0.0,
        min=-180.0,
        max=180.0,
        soft_min=-180.0,
        soft_max=180.0,
        precision=1,
    )
    plinth_stay_above_ground: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Stay above ground",
        description="Keep the camera at or above the horizon while orbiting (clamps Inclination to 0° and up)",
        default=True,
    )


class PLINTH_UL_cameras(bpy.types.UIList):
    """UIList over ``bpy.data.cameras``: Free camera first, then the other cameras."""

    bl_idname = "PLINTH_UL_cameras"

    def filter_items(self, context: Any, data: Any, propname: str) -> tuple[list[int], list[int]]:
        cameras = getattr(data, propname)
        flags = [self.bitflag_filter_item] * len(cameras)
        # ``order`` maps each original index to its displayed position: the
        # Free Camera takes position 0 and the other cameras keep their order.
        order = list(range(len(cameras)))
        for index, camera in enumerate(cameras):
            if camera.name == FREE_CAMERA_NAME:
                position = 1
                for other in range(len(cameras)):
                    if other == index:
                        order[other] = 0
                    else:
                        order[other] = position
                        position += 1
                break
        return flags, order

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
        is_free = item.name == FREE_CAMERA_NAME
        row.label(text="Free camera" if is_free else item.name, icon="CAMERA_DATA")
        if not is_free:
            obj = _camera_object_for_data(item, context)
            if obj is not None and obj.get("plinth_locked", False):
                row.label(text="", icon="LOCKED")


class PLINTH_STAGING_OT_camera_add(bpy.types.Operator):
    """Add a camera that copies the active camera and make it active."""

    bl_idname = "plinth_staging.camera_add"
    bl_label = "Add Camera"
    bl_description = "Add a camera that copies the active camera and make it active (P in Studio)"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Any):
        _create_camera(context, from_view=False)
        return {"FINISHED"}


class PLINTH_STAGING_OT_camera_add_from_view(bpy.types.Operator):
    """Add a camera at the 3D View's current view and make it active."""

    bl_idname = "plinth_staging.camera_add_from_view"
    bl_label = "Add Camera from View"
    bl_description = "Add a camera at the 3D View's current view and make it active"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Any):
        _create_camera(context, from_view=True)
        return {"FINISHED"}


class PLINTH_PT_cameras(bpy.types.Panel):
    """Cameras: UIList ("Free camera" first), Add Camera / From View and Lock."""

    bl_idname = "PLINTH_PT_cameras"
    bl_label = "Cameras"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "data"

    def draw(self, context: Any) -> None:
        layout = self.layout
        scene = context.scene
        props = scene.plinth_staging_camera

        row = layout.row()
        row.template_list(
            "PLINTH_UL_cameras",
            "",
            bpy.data,
            "cameras",
            props,
            "plinth_active_index",
            rows=3,
            maxrows=3,
        )

        row = layout.row(align=True)
        row.operator("plinth_staging.camera_add", text="Add Camera", icon="ADD")
        row.operator("plinth_staging.camera_add_from_view", text="From View", icon="VIEW_CAMERA")

        col = layout.column(align=True)
        col.use_property_split = True
        col.use_property_decorate = True
        free = _is_free_camera(scene.camera)
        lock_row = col.row()
        lock_row.active = not free
        lock_row.prop(props, "plinth_camera_locked")
        if free:
            col.label(text="Free camera can't be locked", icon="INFO")


class PLINTH_PT_camera_orbit(bpy.types.Panel):
    """Position and orientation: Distance, Azimuth, Inclination, Twist."""

    bl_idname = "PLINTH_PT_camera_orbit"
    bl_label = "Position and orientation"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "data"

    def draw(self, context: Any) -> None:
        layout = self.layout
        props = context.scene.plinth_staging_camera
        # No property split here: the labels with units (Distance (mm),
        # Inclination (°), Stay above ground) need the full row width to stay
        # untruncated in the narrow Studio column.
        col = layout.column(align=True)
        col.use_property_split = False
        col.use_property_decorate = True
        col.active = context.scene.camera is not None
        col.prop(props, "plinth_distance_mm", text="Distance (mm)", slider=True)
        col.prop(props, "plinth_azimuth_deg", text="Azimuth (°)", slider=True)
        col.prop(props, "plinth_inclination_deg", text="Inclination (°)", slider=True)
        col.prop(props, "plinth_twist_deg", text="Twist (°)", slider=True)
        col.prop(props, "plinth_stay_above_ground", text="Stay above ground")


_CLASSES: tuple[type[Any], ...] = (
    PLINTH_PG_staging_camera,
    PLINTH_UL_cameras,
    PLINTH_STAGING_OT_camera_add,
    PLINTH_STAGING_OT_camera_add_from_view,
    PLINTH_PT_cameras,
    PLINTH_PT_camera_orbit,
)


def register() -> None:
    for cls in _CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.plinth_staging_camera = bpy.props.PointerProperty(  # type: ignore[attr-defined]
        type=PLINTH_PG_staging_camera
    )


def unregister() -> None:
    if hasattr(bpy.types.Scene, "plinth_staging_camera"):
        del bpy.types.Scene.plinth_staging_camera  # type: ignore[attr-defined]
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
