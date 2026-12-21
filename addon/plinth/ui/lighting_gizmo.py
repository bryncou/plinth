# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Viewport Gizmos for a Softbox's size and aim (Stage 05).

Two custom Blender Gizmos are drawn at the active Softbox (started from
Blender 5.2's bundled ``templates_py/Gizmo/custom_geometry.py``):

- a size handle along the light's local +X: drag horizontally to scale the
  Softbox in millimetres (clamped to ``SIZE_MM_MIN``..``SIZE_MM_MAX``);
- an aim arrow along the light's local -Z: drag to swing the direction the
  Softbox faces in azimuth/elevation.

Both write ordinary Blender data (``light.size`` and ``rotation_euler``), so
the values stay native and the Gizmos work in any 3D Viewport when a Plinth
Softbox is the active object.
"""

from __future__ import annotations

from typing import Any

import bpy
from mathutils import Matrix, Vector

from ..core import lighting as core
from . import lighting_builder as builder


def arrow_triangles(
    axis: str = "X",
    *,
    length: float | None = None,
    head: float = 0.18,
    half_width: float = 0.075,
) -> tuple[tuple[float, float, float], ...]:
    """Return the triangles of an arrow-handle shape pointing along ``axis``.

    ``"X"`` points along local +X (the size handle); ``"Z"`` points along local
    -Z (the direction a Blender area light shines, the aim handle).
    """
    span = core.GIZMO_SHAPE_LENGTH if length is None else float(length)
    base = span - float(head)
    if axis == "Z":
        tip = (0.0, 0.0, -span)
        corners = (
            (-half_width, -half_width, -base),
            (half_width, -half_width, -base),
            (half_width, half_width, -base),
            (-half_width, half_width, -base),
        )
    else:
        tip = (span, 0.0, 0.0)
        corners = (
            (base, -half_width, -half_width),
            (base, half_width, -half_width),
            (base, half_width, half_width),
            (base, -half_width, half_width),
        )
    vertices: list[tuple[float, float, float]] = []
    for index in range(4):
        vertices.extend((tip, corners[index], corners[(index + 1) % 4]))
    return tuple(vertices)


def _header_text(context, text: str | None) -> None:
    area = getattr(context, "area", None)
    if area is None:
        return
    try:
        area.header_text_set(text)
    except Exception:  # noqa: BLE001
        pass


def _event_mouse(event) -> tuple[float, float]:
    return (
        float(getattr(event, "mouse_x", 0.0)),
        float(getattr(event, "mouse_y", 0.0)),
    )


def _softbox_from(context, name: str | None = None):
    obj = None
    if name:
        obj = bpy.data.objects.get(name)
    if obj is None or not obj.get(core.KEY_SOFTBOX):
        obj = builder.active_softbox(context)
    if obj is None or not obj.get(core.KEY_SOFTBOX):
        return None
    return obj


def _aim_distance(scene, obj) -> float:
    """Return the distance from the light to the model centre (aim pivot length)."""
    try:
        bounds = builder.model_bounds(scene)
        centre = Vector(bounds["centre"])
        distance = (Vector(obj.location) - centre).length
        if distance > 1.0e-6:
            return distance
        return max(float(max(bounds["dims"])) * 2.0, 1.0e-3)
    except Exception:  # noqa: BLE001
        return 1.0


def _gizmo_basis(obj, scene):
    """Return the light matrix with the handle scaled to the model's size."""
    matrix = obj.matrix_world.normalized()
    try:
        model_size = max(float(value) for value in builder.model_bounds(scene)["dims"])
    except Exception:  # noqa: BLE001
        model_size = core.DESIGN_SIZE
    factor = core.gizmo_scale(model_size)
    return matrix @ Matrix.Diagonal((factor, factor, factor, 1.0))


def configure_gizmo(gizmo, obj, scene, *, color, alpha) -> None:
    """Apply the shared handle colours and place the Gizmo at the Softbox."""
    gizmo.color = color
    gizmo.alpha = float(alpha)
    gizmo.color_highlight = (1.0, 1.0, 1.0)
    gizmo.alpha_highlight = 1.0
    try:
        gizmo.use_draw_modal = True
    except Exception:  # noqa: BLE001
        pass
    if obj is not None:
        gizmo.matrix_basis = _gizmo_basis(obj, scene)


SIZE_COLOR = (0.25, 0.62, 1.0)
AIM_COLOR = (1.0, 0.55, 0.15)
# Viewport navigation Gizmo colours (shared with the Studio shell until Step D swaps in
# Blender's own navigation Gizmo). Kept in the gizmo module so UI modules hold no colour
# literals.
NAV_GIZMO_COLOR = (0.78, 0.80, 0.85)
NAV_GIZMO_ALPHA = 0.85
NAV_GIZMO_BACKDROP_FILL_ALPHA = 0.72
NAV_GIZMO_COLOR_HIGHLIGHT = (1.0, 1.0, 1.0)
NAV_GIZMO_ALPHA_HIGHLIGHT = 1.0
NAV_GIZMO_LINE_WIDTH = 1.2
NAV_GIZMO_SCALE_BASIS = 14.0


class PLINTH_GT_softbox_size(bpy.types.Gizmo):
    """Softbox size Gizmo: drag along local +X to change the size in mm."""

    bl_idname = "PLINTH_GT_softbox_size"
    bl_label = "Softbox Size"

    __slots__ = ("custom_shape", "start_mouse_x", "start_mm", "light_name")

    def setup(self):
        if not hasattr(self, "custom_shape"):
            self.custom_shape = self.new_custom_shape("TRIS", arrow_triangles("X"))

    def draw(self, context):
        self.draw_custom_shape(self.custom_shape)

    def draw_select(self, context, select_id):
        self.draw_custom_shape(self.custom_shape, select_id=select_id)

    def invoke(self, context, event):
        obj = _softbox_from(context)
        if obj is None:
            return {"CANCELLED"}
        self.light_name = obj.name
        self.start_mouse_x = _event_mouse(event)[0]
        self.start_mm = float(obj.data.size) * 1000.0
        _header_text(context, f"Softbox size: {self.start_mm:.0f} mm")
        return {"RUNNING_MODAL"}

    def modal(self, context, event, tweak):
        del tweak
        obj = _softbox_from(context, self.light_name)
        if obj is None:
            _header_text(context, None)
            return {"FINISHED"}
        delta = _event_mouse(event)[0] - self.start_mouse_x
        size_mm = core.nudge_size_mm(self.start_mm, delta)
        builder.set_softbox_control(obj, "size", value=size_mm)
        _header_text(context, f"Softbox size: {size_mm:.0f} mm")
        return {"RUNNING_MODAL"}

    def exit(self, context, cancel):
        del cancel
        _header_text(context, None)


class PLINTH_GT_softbox_aim(bpy.types.Gizmo):
    """Softbox aim Gizmo: drag the -Z arrow to swing the light's direction."""

    bl_idname = "PLINTH_GT_softbox_aim"
    bl_label = "Softbox Aim"

    __slots__ = (
        "custom_shape",
        "start_mouse_x",
        "start_mouse_y",
        "start_direction",
        "light_name",
        "distance",
    )

    def setup(self):
        if not hasattr(self, "custom_shape"):
            self.custom_shape = self.new_custom_shape("TRIS", arrow_triangles("Z"))

    def draw(self, context):
        self.draw_custom_shape(self.custom_shape)

    def draw_select(self, context, select_id):
        self.draw_custom_shape(self.custom_shape, select_id=select_id)

    def invoke(self, context, event):
        obj = _softbox_from(context)
        if obj is None:
            return {"CANCELLED"}
        forward = obj.matrix_world.to_3x3() @ Vector((0.0, 0.0, -1.0))
        if forward.length <= 1.0e-9:
            return {"CANCELLED"}
        self.light_name = obj.name
        self.start_direction = tuple(forward.normalized())
        self.start_mouse_x, self.start_mouse_y = _event_mouse(event)
        self.distance = _aim_distance(getattr(context, "scene", None), obj)
        azimuth, elevation = core.direction_angles(self.start_direction)
        _header_text(context, f"Softbox aim: {azimuth:.0f}\u00b0 / {elevation:.0f}\u00b0")
        return {"RUNNING_MODAL"}

    def modal(self, context, event, tweak):
        del tweak
        obj = _softbox_from(context, self.light_name)
        if obj is None:
            _header_text(context, None)
            return {"FINISHED"}
        mouse_x, mouse_y = _event_mouse(event)
        direction = core.nudge_aim_direction(
            self.start_direction,
            mouse_x - self.start_mouse_x,
            mouse_y - self.start_mouse_y,
        )
        target = Vector(obj.location) + Vector(direction) * float(self.distance)
        obj.rotation_euler = builder.aim_euler(tuple(obj.location), tuple(target))
        scene = getattr(context, "scene", None)
        if scene is not None:
            self.matrix_basis = _gizmo_basis(obj, scene)
        azimuth, elevation = core.direction_angles(direction)
        _header_text(context, f"Softbox aim: {azimuth:.0f}\u00b0 / {elevation:.0f}\u00b0")
        return {"RUNNING_MODAL"}

    def exit(self, context, cancel):
        del cancel
        _header_text(context, None)


class PLINTH_GGT_softbox(bpy.types.GizmoGroup):
    """Size and aim Gizmos on the active Softbox."""

    bl_idname = "PLINTH_GGT_softbox"
    bl_label = "Softbox Size and Aim"
    bl_space_type = "VIEW_3D"
    bl_region_type = "WINDOW"
    bl_options = {"3D", "PERSISTENT"}

    @classmethod
    def poll(cls, context):
        obj = getattr(context, "active_object", None)
        return bool(obj is not None and obj.get(core.KEY_SOFTBOX) and not obj.hide_render)

    def setup(self, context):
        scene = getattr(context, "scene", None)
        obj = getattr(context, "active_object", None)
        size = self.gizmos.new(PLINTH_GT_softbox_size.bl_idname)
        configure_gizmo(size, obj, scene, color=SIZE_COLOR, alpha=0.85)
        aim = self.gizmos.new(PLINTH_GT_softbox_aim.bl_idname)
        configure_gizmo(aim, obj, scene, color=AIM_COLOR, alpha=0.85)
        self.size_gizmo = size
        self.aim_gizmo = aim

    def refresh(self, context):
        obj = getattr(context, "active_object", None)
        scene = getattr(context, "scene", None)
        if obj is None or scene is None:
            return
        basis = _gizmo_basis(obj, scene)
        self.size_gizmo.matrix_basis = basis
        self.aim_gizmo.matrix_basis = basis


gizmo_classes: tuple[type[Any], ...] = (
    PLINTH_GT_softbox_size,
    PLINTH_GT_softbox_aim,
    PLINTH_GGT_softbox,
)


def register() -> None:
    """Register the Gizmo classes. Safe to call repeatedly."""
    for cls in gizmo_classes:
        try:
            bpy.utils.register_class(cls)
        except (RuntimeError, ValueError) as exc:
            # Gizmo classes have no is_registered; Blender raises when already registered.
            if "already registered" not in str(exc).lower():
                raise


def unregister() -> None:
    """Unregister the Gizmo classes. Safe to call repeatedly."""
    for cls in reversed(gizmo_classes):
        try:
            bpy.utils.unregister_class(cls)
        except (RuntimeError, ValueError) as exc:
            # Blender says "missing bl_rna attribute ... (may not be registered)" when the
            # Gizmo subclass has already been unregistered.
            if "registered" not in str(exc).lower():
                raise
