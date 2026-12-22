# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Camera tab: Position and orientation, Lens settings and Stereo.

The controls are views on the camera object and its lens (``Object.plinth_camera``): the
position is the object's matrix, the lens is Blender's own camera data and stereo is Blender's
own multi-view rendering, so stock Blender shows and renders the same camera. All the maths is
in :mod:`plinth.ui.camera_builder`.
"""

from __future__ import annotations

import math
from typing import Any

import bpy

from ..core import camera as core
from . import camera_builder as builder
from . import icons

LENS_SHIFT = "SHIFT"
LENS_MODES: tuple[tuple[str, str, str], ...] = (
    (core.LENS_PERSPECTIVE, "Perspective", "Things further away look smaller, like a photo"),
    (core.LENS_ORTHO, "Orthographic", "No perspective, like a technical drawing"),
    (LENS_SHIFT, "Shift", "Perspective that keeps upright edges upright"),
    (core.LENS_PANO, "Panoramic", "A full 360 degree image. Cycles only"),
)
_LENS_KEYS = tuple(item[0] for item in LENS_MODES)
_MODE_KEYS = tuple(key for key, _label in core.MODE_CHOICES)
KEY_LENS_SHIFT = "plinth_lens_shift"


def _scene() -> Any:
    return bpy.context.scene


def _studio_poll() -> bool:
    from . import studio_shell

    return bool(studio_shell.is_studio_mode())


def tab_camera(context: Any) -> Any:
    """The camera the tab edits: the scene's active camera."""
    camera = context.scene.camera
    return camera if builder.is_camera(camera) else None


# ---------------------------------------------------------------------------
# Position


def _when_unlocked(setter: Any) -> Any:
    """A setter that leaves a locked camera alone."""

    def guarded(self: Any, value: Any) -> None:
        if not builder.is_locked(self.id_data):
            setter(self, value)

    return guarded


def _spherical(name: str) -> tuple[Any, Any]:
    """Getter and setter of one orbit value; angles are radians for Blender's fields."""
    angle = name != "distance"

    def getter(self: Any) -> float:
        value = builder.spherical_values(self.id_data, _scene())[name]
        return math.radians(value) if angle else value

    def setter(self: Any, value: float) -> None:
        builder.set_camera_spherical(
            self.id_data, _scene(), **{name: math.degrees(value) if angle else value}
        )

    return getter, _when_unlocked(setter)


_distance_get, _distance_set = _spherical("distance")
_azimuth_get, _azimuth_set = _spherical("azimuth")
_inclination_get, _inclination_set = _spherical("inclination")
_twist_get, _twist_set = _spherical("twist")


def _mode_get(self: Any) -> int:
    return _MODE_KEYS.index(builder.current_mode(self.id_data))


def _mode_set(self: Any, value: int) -> None:
    self.id_data[core.KEY_MODE] = _MODE_KEYS[value]


def _position_get(self: Any) -> Any:
    return self.id_data.matrix_world.translation


@_when_unlocked
def _position_set(self: Any, value: Any) -> None:
    builder.set_camera_position(self.id_data, _scene(), tuple(value))


def _target_get(self: Any) -> Any:
    return builder.target_world(self.id_data, _scene())


@_when_unlocked
def _target_set(self: Any, value: Any) -> None:
    builder.set_camera_target(self.id_data, _scene(), tuple(value))


def _above_ground_get(self: Any) -> bool:
    return builder.stay_above_ground(self.id_data)


def _above_ground_set(self: Any, value: bool) -> None:
    self.id_data[core.KEY_STAY_ABOVE_GROUND] = value
    if value and builder.spherical_values(self.id_data, _scene())["inclination"] < 0.0:
        builder.set_camera_spherical(self.id_data, _scene(), inclination=0.0)


def _keep_direction_get(self: Any) -> bool:
    return builder.keep_view_direction(self.id_data)


def _keep_direction_set(self: Any, value: bool) -> None:
    self.id_data[core.KEY_KEEP_VIEW_DIRECTION] = value


def _locked_get(self: Any) -> bool:
    return builder.is_locked(self.id_data)


def _locked_set(self: Any, value: bool) -> None:
    if value:
        builder.lock_camera(self.id_data, _scene())
    else:
        builder.unlock_camera(self.id_data, _scene())


# ---------------------------------------------------------------------------
# Lens


def lens_mode(camera: Any) -> str:
    """Shift is ordinary perspective with a shifted lens, so it is found by its values."""
    data = camera.data
    if data.type != core.LENS_PERSPECTIVE:
        return str(data.type) if data.type in _LENS_KEYS else core.LENS_PERSPECTIVE
    if camera.get(KEY_LENS_SHIFT) or abs(data.shift_x) > 1e-6 or abs(data.shift_y) > 1e-6:
        return LENS_SHIFT
    return core.LENS_PERSPECTIVE


def set_lens_mode(camera: Any, mode: str) -> None:
    if mode == lens_mode(camera):
        return
    data = camera.data
    scene = _scene()
    if mode == LENS_SHIFT:
        camera[KEY_LENS_SHIFT] = True
        builder.set_camera_type(camera, core.LENS_PERSPECTIVE)
        return
    camera[KEY_LENS_SHIFT] = False
    data.shift_x = data.shift_y = 0.0
    if mode == core.LENS_ORTHO:
        # Keep the product the same size in the image: what the lens sees at the target.
        distance = builder.get_distance(camera, scene)
        data.ortho_scale = 2.0 * distance * math.tan(data.angle / 2.0)
    builder.set_camera_type(camera, mode)


def _lens_get(self: Any) -> int:
    return _LENS_KEYS.index(lens_mode(self.id_data))


@_when_unlocked
def _lens_set(self: Any, value: int) -> None:
    set_lens_mode(self.id_data, _LENS_KEYS[value])


def _focal_get(self: Any) -> float:
    return float(self.id_data.data.lens)


@_when_unlocked
def _focal_set(self: Any, value: float) -> None:
    builder.set_lens(self.id_data, value)


def _fov_get(self: Any) -> float:
    return float(self.id_data.data.angle)


@_when_unlocked
def _fov_set(self: Any, value: float) -> None:
    builder.set_fov(self.id_data, math.degrees(value))


def _studio_overlay() -> Any:
    from . import camera_tab

    space = camera_tab.studio_centre_space()
    return space.overlay if space is not None else None


def _grid_get(_self: Any) -> bool:
    overlay = _studio_overlay()
    return overlay is not None and bool(overlay.show_floor)


def _grid_set(_self: Any, value: bool) -> None:
    overlay = _studio_overlay()
    if overlay is not None:
        overlay.show_floor = value


class PLINTH_PG_camera(bpy.types.PropertyGroup):
    """Views on one camera object; the values live in its matrix and lens."""

    mode: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Mode",
        description="Set the position around the target, or as coordinates",
        items=tuple((key, label, "") for key, label in core.MODE_CHOICES),
        get=_mode_get,
        set=_mode_set,
    )
    distance: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Distance",
        description="Distance from the camera to its target",
        subtype="DISTANCE",
        min=1.0e-4,
        max=1000.0,
        soft_max=10.0,
        step=1,
        get=_distance_get,
        set=_distance_set,
    )
    azimuth: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Azimuth",
        description="Angle around the target",
        subtype="ANGLE",
        min=-math.pi,
        max=math.pi,
        get=_azimuth_get,
        set=_azimuth_set,
    )
    inclination: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Inclination",
        description="Angle above the target",
        subtype="ANGLE",
        min=-math.pi / 2.0,
        max=math.pi / 2.0,
        get=_inclination_get,
        set=_inclination_set,
    )
    twist: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Twist",
        description="Tilt of the camera around its line of sight",
        subtype="ANGLE",
        min=-math.pi,
        max=math.pi,
        get=_twist_get,
        set=_twist_set,
    )
    position: bpy.props.FloatVectorProperty(  # type: ignore[valid-type]
        name="Position",
        description="Where the camera is",
        subtype="TRANSLATION",
        get=_position_get,
        set=_position_set,
    )
    target: bpy.props.FloatVectorProperty(  # type: ignore[valid-type]
        name="Target",
        description="The point the camera looks at and turns around",
        subtype="TRANSLATION",
        get=_target_get,
        set=_target_set,
    )
    stay_above_ground: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Stay above ground",
        description="Keep the camera from going below its target",
        get=_above_ground_get,
        set=_above_ground_set,
    )
    keep_direction: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Keep view direction",
        description="Move the target along when the position changes",
        get=_keep_direction_get,
        set=_keep_direction_set,
    )
    locked: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Lock camera",
        description="Keep this camera from being moved. The Free Camera can't be locked",
        get=_locked_get,
        set=_locked_set,
    )
    lens: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Lens",
        items=LENS_MODES,
        get=_lens_get,
        set=_lens_set,
    )
    focal_length: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Focal length",
        description="Lower is wider, higher is flatter",
        subtype="DISTANCE_CAMERA",
        min=core.LENS_MM_MIN,
        max=core.LENS_MM_MAX,
        precision=1,
        get=_focal_get,
        set=_focal_set,
    )
    field_of_view: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Field of view",
        description="The focal length as an angle",
        subtype="ANGLE",
        min=math.radians(core.fov_from_lens(core.LENS_MM_MAX)),
        max=math.radians(core.fov_from_lens(core.LENS_MM_MIN)),
        get=_fov_get,
        set=_fov_set,
    )
    ground_grid: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Ground grid",
        description="Show a grid on the ground in the view. It is never rendered",
        get=_grid_get,
        set=_grid_set,
    )


# ---------------------------------------------------------------------------
# Panels


class _CameraPanel:
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "data"

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll() and tab_camera(context) is not None

    def settings_column(self, context: Any) -> tuple[Any, Any]:
        """A property column (off while the camera is locked) and its camera."""
        camera = tab_camera(context)
        layout = self.layout  # type: ignore[attr-defined]
        layout.use_property_split = True
        layout.use_property_decorate = False
        layout.enabled = not builder.is_locked(camera)
        return layout.column(), camera


class PLINTH_PT_camera_position(_CameraPanel, bpy.types.Panel):
    """Position and orientation: around the target, or as coordinates."""

    bl_idname = "PLINTH_PT_camera_position"
    bl_label = "Position and orientation"
    bl_options = {"DEFAULT_CLOSED"}
    bl_order = 10

    def draw(self, context: Any) -> None:
        col, camera = self.settings_column(context)
        settings = camera.plinth_camera
        row = col.row(align=True)
        row.use_property_split = False
        row.prop(settings, "mode", expand=True)
        if settings.mode == core.MODE_SPHERICAL:
            sub = col.column(align=True)
            sub.prop(settings, "distance")
            for name in ("azimuth", "inclination", "twist"):
                sub.prop(settings, name, slider=True)
        else:
            col.prop(settings, "position")
            col.prop(settings, "target")
            col.prop(settings, "keep_direction")
        col.prop(settings, "stay_above_ground")
        row = col.row(align=True)
        row.operator("plinth.cam_set_target", icon=icons.SET_TARGET)
        row.menu(PLINTH_MT_standard_views.bl_idname, text="Standard views")


class PLINTH_MT_standard_views(bpy.types.Menu):
    bl_idname = "PLINTH_MT_standard_views"
    bl_label = "Standard Views"

    def draw(self, _context: Any) -> None:
        for key, label in core.VIEW_CHOICES:
            operator = self.layout.operator("plinth.camera_set_control", text=label)
            operator.key = "camera:view"
            operator.choice = key


class PLINTH_PT_camera_lens(_CameraPanel, bpy.types.Panel):
    """Lens settings: lens type, then the settings of that type."""

    bl_idname = "PLINTH_PT_camera_lens"
    bl_label = "Lens settings"
    bl_order = 20

    def draw(self, context: Any) -> None:
        col, camera = self.settings_column(context)
        settings = camera.plinth_camera
        data = camera.data
        types = col.grid_flow(row_major=True, columns=2, even_columns=True, align=True)
        types.use_property_split = False
        types.prop(settings, "lens", expand=True)
        mode = settings.lens
        if mode == core.LENS_ORTHO:
            col.prop(data, "ortho_scale", text="Width in view")
        elif mode == core.LENS_PANO:
            col.prop(data, "panorama_type", text="Type")
            if data.panorama_type == "EQUIRECTANGULAR":
                sub = col.column(align=True)
                sub.prop(data, "latitude_min", text="Latitude min")
                sub.prop(data, "latitude_max", text="max")
                sub.prop(data, "longitude_min", text="Longitude min")
                sub.prop(data, "longitude_max", text="max")
        else:
            sub = col.column(align=True)
            sub.prop(settings, "focal_length", slider=True)
            sub.prop(settings, "field_of_view", slider=True)
        if mode == LENS_SHIFT:
            sub = col.column(align=True)
            sub.prop(data, "shift_x", slider=True, text="Shift X")
            sub.prop(data, "shift_y", slider=True, text="Y")
            operator = col.operator("plinth.camera_set_control", text="Straighten Upright Edges")
            operator.key = "camera:level_shift"
        col.prop(settings, "ground_grid")


class PLINTH_PT_camera_stereo(_CameraPanel, bpy.types.Panel):
    """Stereo: one render for each eye."""

    bl_idname = "PLINTH_PT_camera_stereo"
    bl_label = "Stereo"
    bl_options = {"DEFAULT_CLOSED"}
    bl_order = 30

    def draw_header(self, context: Any) -> None:
        self.layout.prop(context.scene.render, "use_multiview", text="")

    def draw(self, context: Any) -> None:
        col, camera = self.settings_column(context)
        render = context.scene.render
        stereo = camera.data.stereo
        col.active = render.use_multiview
        col.prop(stereo, "interocular_distance", text="Eye distance")
        col.prop(stereo, "convergence_mode", text="Convergence")
        row = col.row()
        row.active = stereo.convergence_mode != "PARALLEL"
        row.prop(stereo, "convergence_distance", text="Distance")
        if camera.data.type == core.LENS_PANO:
            col.prop(stereo, "use_spherical_stereo", text="For headsets")
        image = context.scene.render.image_settings
        col.prop(image, "views_format", text="Save as")
        if image.views_format == "STEREO_3D":
            col.prop(image.stereo_3d_format, "display_mode", text="Layout")


_CLASSES: tuple[type[Any], ...] = (
    PLINTH_PG_camera,
    PLINTH_MT_standard_views,
    PLINTH_PT_camera_position,
    PLINTH_PT_camera_lens,
    PLINTH_PT_camera_stereo,
)


def register() -> None:
    for cls in _CLASSES:
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    bpy.types.Object.plinth_camera = bpy.props.PointerProperty(  # type: ignore[attr-defined]
        type=PLINTH_PG_camera
    )


def unregister() -> None:
    if hasattr(bpy.types.Object, "plinth_camera"):
        del bpy.types.Object.plinth_camera
    for cls in reversed(_CLASSES):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)
