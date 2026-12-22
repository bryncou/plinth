# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Scene tab: the panels for the active object, Scene info and Materials.

The first panel follows what is active: a part, a group of parts, a camera or a light.

The Scene tab uses ``space.context = "OBJECT"`` (``SCENE`` when nothing is active), unpinned so
it follows the active part. Blender's own ``OBJECT_PT_transform`` (shown as "Position") and
``OBJECT_PT_visibility`` (collapsed) are kept by the Studio whitelist; the Plinth panels here
add the active part's name, size in project units (mm), triangle count, finish name with
Edit / Unlink, the original CAD colour, and the Scene info when nothing is selected.
"""

from __future__ import annotations

import os
from typing import Any

import bpy
from mathutils import Vector

from ..core import lighting as lighting_core
from ..core import studio as studio_core
from ..core import units as units_core
from . import (
    camera_builder,
    finish_inspector,
    finish_rules,
    icons,
    lighting_builder,
    material_tab,
    model_sets,
)


def _studio_poll() -> bool:
    try:
        from . import studio_shell

        return bool(studio_shell.is_studio_mode())
    except Exception:  # noqa: BLE001
        return False


def _active_part(context: Any) -> Any:
    try:
        obj = context.view_layer.objects.active
    except Exception:  # noqa: BLE001
        return None
    if obj is None or obj.type != "MESH":
        return None
    return obj


def group_parts(obj: Any) -> list[Any]:
    """The mesh parts under an assembly."""
    return [child for child in obj.children_recursive if child.type == "MESH"]


def _active_group(context: Any) -> Any:
    obj = finish_inspector.active_object(context)
    if obj is None or obj.type != "EMPTY" or not group_parts(obj):
        return None
    return obj


def world_bounds(objects: Any) -> tuple[Vector, Vector]:
    """The lowest and highest corner around ``objects`` in world space."""
    corners = [
        obj.matrix_world @ Vector(corner) for obj in objects for corner in obj.bound_box
    ]
    axes = range(3)
    return (
        Vector([min(corner[axis] for corner in corners) for axis in axes]),
        Vector([max(corner[axis] for corner in corners) for axis in axes]),
    )


def triangle_count(obj: Any) -> int:
    """Number of triangles in the part's mesh (native tessellation, no modifiers)."""
    mesh = getattr(obj, "data", None)
    if mesh is None:
        return 0
    try:
        mesh.calc_loop_triangles()
        return len(mesh.loop_triangles)
    except Exception:  # noqa: BLE001
        return 0


def _size_text_mm(dims: Any) -> str:
    return " \u00d7 ".join(f"{units_core.m_to_mm(float(value)):.1f}" for value in dims) + " mm"


def _original_cad_colour(context: Any, obj: Any) -> str:
    """Original CAD colour for the active slot from ``plinth_cad_colours`` (or a dash)."""
    try:
        colours = finish_rules.stored_cad_colours(obj)
    except Exception:  # noqa: BLE001
        colours = []
    index = finish_inspector.material_slot_index(obj)
    colour = colours[index] if 0 <= index < len(colours) else ""
    if colour:
        return colour
    material = finish_inspector.active_material(context)
    if material is not None:
        name = str(getattr(material, "name", "") or "")
        if name.upper().startswith("CAD #"):
            return "#" + name[5:].strip()
    return "\u2014"


class PLINTH_OT_part_edit_finish(bpy.types.Operator):
    """Edit Finish: open the Material tab to edit the active part's finish."""

    bl_idname = "plinth.part_edit_finish"
    bl_label = "Edit Finish"
    bl_description = "Open the Material tab and edit the active part's finish"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll() and finish_inspector.active_material(context) is not None

    def execute(self, context: Any):
        from . import project_tabs

        project_tabs.set_tab(context, "MATERIAL")
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# Lock and place


def _lock_get(self: Any) -> bool:
    return all((*self.lock_location, *self.lock_rotation, *self.lock_scale))


def _lock_set(self: Any, value: bool) -> None:
    for obj in (self, *(self.children_recursive if self.type == "EMPTY" else ())):
        obj.lock_location = obj.lock_rotation = obj.lock_scale = (value,) * 3


def _movable_selection(context: Any) -> list[Any]:
    """Selected parts and groups that may move, without those moved by a selected parent."""
    selected = [
        obj
        for obj in context.selected_objects
        if lighting_builder.is_model_mesh(obj) or (obj.type == "EMPTY" and group_parts(obj))
    ]
    found = []
    for obj in selected:
        parent = obj.parent
        while parent is not None and parent not in selected:
            parent = parent.parent
        if parent is None and not obj.plinth_position_locked:
            found.append(obj)
    return found


def _selection_bounds(objects: list[Any]) -> tuple[Vector, Vector]:
    return world_bounds(
        {
            part
            for obj in objects
            for part in (obj, *obj.children_recursive)
            if part.type == "MESH"
        }
    )


def _ground_height(scene: Any) -> float:
    ground = lighting_builder.ground_objects(scene).get(lighting_core.GROUND_ROLE_SHADOW)
    return float(ground.matrix_world.translation.z) if ground is not None else 0.0


class _PlaceOperator:
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        return bool(_movable_selection(context))

    def offset(self, context: Any, low: Vector, high: Vector) -> Vector:
        raise NotImplementedError

    def execute(self, context: Any):
        context.view_layer.update()
        objects = _movable_selection(context)
        offset = self.offset(context, *_selection_bounds(objects))
        for obj in objects:
            matrix = obj.matrix_world.copy()
            matrix.translation += offset
            obj.matrix_world = matrix
        return {"FINISHED"}


class PLINTH_OT_snap_to_ground(_PlaceOperator, bpy.types.Operator):
    """Move the selected parts together until the lowest one stands on the ground"""

    bl_idname = "plinth.snap_to_ground"
    bl_label = "Snap to Ground"

    def offset(self, context: Any, low: Vector, _high: Vector) -> Vector:
        return Vector((0.0, 0.0, _ground_height(context.scene) - low.z))


class PLINTH_OT_centre_parts(_PlaceOperator, bpy.types.Operator):
    """Move the selected parts together to the centre of the scene, at the same height"""

    bl_idname = "plinth.centre_parts"
    bl_label = "Centre"

    def offset(self, _context: Any, low: Vector, high: Vector) -> Vector:
        middle = (low + high) / 2.0
        return Vector((-middle.x, -middle.y, 0.0))


# ---------------------------------------------------------------------------
# Operators of the group and camera panels


class PLINTH_OT_group_select_parts(bpy.types.Operator):
    """Select the parts of this group"""

    bl_idname = "plinth.group_select_parts"
    bl_label = "Select Parts"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _active_group(context) is not None

    def execute(self, context: Any):
        parts = [part for part in group_parts(_active_group(context)) if part.visible_get()]
        if not parts:
            self.report({"INFO"}, "The parts of this group are hidden")
            return {"CANCELLED"}
        for obj in context.view_layer.objects:
            obj.select_set(obj in parts)
        context.view_layer.objects.active = parts[0]
        return {"FINISHED"}


class PLINTH_OT_group_unlink(bpy.types.Operator):
    """Give each part of this group its own copy of its finish"""

    bl_idname = "plinth.group_unlink"
    bl_label = "Unlink Finishes"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _active_group(context) is not None

    def execute(self, context: Any):
        if not material_tab.unlink_finishes(context, group_parts(_active_group(context))):
            self.report({"INFO"}, "Nothing to unlink")
            return {"CANCELLED"}
        return {"FINISHED"}


class PLINTH_OT_camera_make_active(bpy.types.Operator):
    """Look through this camera and render from it"""

    bl_idname = "plinth.camera_make_active"
    bl_label = "Use This Camera"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        obj = finish_inspector.active_object(context)
        return camera_builder.is_camera(obj) and obj != context.scene.camera

    def execute(self, context: Any):
        context.scene.camera = finish_inspector.active_object(context)
        return {"FINISHED"}


class PLINTH_OT_open_tab(bpy.types.Operator):
    """Open the tab with the settings of this object"""

    bl_idname = "plinth.open_tab"
    bl_label = "Settings"
    bl_options = {"INTERNAL"}

    tab: bpy.props.StringProperty()  # type: ignore[valid-type]

    def execute(self, context: Any):
        from . import project_tabs

        project_tabs.set_tab(context, self.tab)
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# Panels


class _ScenePanel:
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "object"
    # First panel of the Scene tab; Blender's Transform (shown as "Position") follows at 10.
    bl_order = 0


def _name_row(layout: Any, obj: Any) -> tuple[Any, Any]:
    """The name; returns the column for the rows below and the name's own row."""
    col = layout.column(align=True)
    col.use_property_split = True
    col.use_property_decorate = False
    row = col.row(align=True)
    row.prop(obj, "name", text="Name")
    return col, row


def _lock_button(row: Any, owner: Any, prop: str) -> None:
    icon = icons.LOCK if getattr(owner, prop) else icons.UNLOCKED
    row.prop(owner, prop, text="", icon=icon)


def _split_row(col: Any, label: str, value: str) -> None:
    """Same property-split label column as Name (right-aligned label, value column)."""
    split = col.split(factor=0.4)
    row = split.row()
    row.alignment = "RIGHT"
    row.label(text=label)
    split.label(text=value)


class PLINTH_PT_scene_part(_ScenePanel, bpy.types.Panel):
    """Part: name, size, triangles, finish (Edit / Unlink) and original CAD colour."""

    bl_idname = "PLINTH_PT_scene_part"
    bl_label = "Part"

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll() and _active_part(context) is not None

    def draw(self, context: Any) -> None:
        layout = self.layout
        obj = _active_part(context)
        material = finish_inspector.active_material(context)
        col, row = _name_row(layout, obj)
        _lock_button(row, obj, "plinth_position_locked")
        _split_row(col, "Size", _size_text_mm(obj.dimensions))
        _split_row(col, "Triangles", f"{triangle_count(obj):,}")
        _split_row(col, "Original CAD colour", _original_cad_colour(context, obj))
        _split_row(col, "Finish", material.name if material is not None else "None")
        row = layout.row(align=True)
        row.active = material is not None
        row.operator("plinth.part_edit_finish", text="Edit", icon=icons.EDIT)
        row.operator("plinth.part_finish_unlink", text="Unlink", icon=icons.UNLINK)
        _place_buttons(layout)


def _place_buttons(layout: Any) -> None:
    row = layout.row(align=True)
    row.operator(PLINTH_OT_snap_to_ground.bl_idname, icon=icons.SNAP_GROUND)
    row.operator(PLINTH_OT_centre_parts.bl_idname, icon=icons.CENTRE)


class PLINTH_PT_scene_group(_ScenePanel, bpy.types.Panel):
    """Group: an assembly with its parts."""

    bl_idname = "PLINTH_PT_scene_group"
    bl_label = "Group"

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll() and _active_group(context) is not None

    def draw(self, context: Any) -> None:
        layout = self.layout
        group = _active_group(context)
        parts = group_parts(group)
        low, high = world_bounds(parts)
        col, row = _name_row(layout, group)
        _lock_button(row, group, "plinth_position_locked")
        _split_row(col, "Parts", f"{len(parts):,}")
        _split_row(col, "Size", _size_text_mm(high - low))
        _split_row(col, "Triangles", f"{sum(triangle_count(part) for part in parts):,}")
        row = layout.row(align=True)
        row.operator(PLINTH_OT_group_select_parts.bl_idname, icon=icons.SELECT)
        row.operator(PLINTH_OT_group_unlink.bl_idname, icon=icons.UNLINK)
        _place_buttons(layout)


class PLINTH_PT_scene_camera(_ScenePanel, bpy.types.Panel):
    """Camera: name, lock, use it, and its settings."""

    bl_idname = "PLINTH_PT_scene_camera"
    bl_label = "Camera"

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll() and camera_builder.is_camera(finish_inspector.active_object(context))

    def draw(self, context: Any) -> None:
        layout = self.layout
        camera = finish_inspector.active_object(context)
        col, row = _name_row(layout, camera)
        if camera_builder.is_free_camera(camera):
            row.enabled = False
        else:
            _lock_button(row, camera.plinth_camera, "locked")
        _split_row(col, "Used for the image", "Yes" if camera == context.scene.camera else "No")
        row = layout.row(align=True)
        row.operator(PLINTH_OT_camera_make_active.bl_idname, icon=icons.FROM_VIEW)
        settings = row.row(align=True)
        settings.enabled = camera == context.scene.camera
        settings.operator(PLINTH_OT_open_tab.bl_idname, icon=icons.FREE_CAMERA).tab = "CAMERA"


class PLINTH_PT_scene_light(_ScenePanel, bpy.types.Panel):
    """Light: name and its settings."""

    bl_idname = "PLINTH_PT_scene_light"
    bl_label = "Light"

    @classmethod
    def poll(cls, context: Any) -> bool:
        obj = finish_inspector.active_object(context)
        return _studio_poll() and obj is not None and obj.type == "LIGHT"

    def draw(self, context: Any) -> None:
        light = finish_inspector.active_object(context)
        _name_row(self.layout, light)
        self.layout.operator(
            PLINTH_OT_open_tab.bl_idname, icon=icons.PLACE_HIGHLIGHT
        ).tab = "LIGHTING"


class _SceneInfoPanel:
    """Scene info: name, file, units and counts."""

    bl_label = "Scene info"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"

    @classmethod
    def poll(cls, _context: Any) -> bool:
        return _studio_poll()

    def draw(self, context: Any) -> None:
        layout = self.layout  # type: ignore[attr-defined]
        scene = context.scene
        parts = lighting_builder.model_mesh_objects(scene)
        cameras = [obj for obj in scene.objects if obj.type == "CAMERA"]
        path = str(bpy.data.filepath)
        col = layout.column(align=True)
        col.use_property_split = True
        col.use_property_decorate = False
        col.prop(scene, "name", text="Name")
        unit = str(scene.unit_settings.length_unit).lower()
        rows = (
            ("File", os.path.basename(path) if path else "Untitled"),
            ("Units", f"{studio_core.UNIT_SYSTEM.title()}, {unit}"),
            ("Model sets", f"{len(model_sets.model_sets(scene)):,}"),
            ("Parts", f"{len(parts):,}"),
            ("Triangles", f"{sum(triangle_count(obj) for obj in parts):,}"),
            ("Materials", f"{len(material_tab._materials_used_in_scene(context)):,}"),
            ("Cameras", f"{len(cameras):,}"),
        )
        for label, value in rows:
            _split_row(col, label, value)


class PLINTH_PT_scene_info(_SceneInfoPanel, bpy.types.Panel):
    """First while nothing is active."""

    bl_idname = "PLINTH_PT_scene_info"
    bl_context = "scene"
    bl_order = 0


class PLINTH_PT_scene_info_object(_SceneInfoPanel, bpy.types.Panel):
    """At the end, collapsed, while something is active."""

    bl_idname = "PLINTH_PT_scene_info_object"
    bl_context = "object"
    bl_order = 50
    bl_options = {"DEFAULT_CLOSED"}


class _SceneMaterialsPanel:
    """Materials: every material of the scene, whatever is selected."""

    bl_label = "Materials"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_order = 40
    bl_options = {"DEFAULT_CLOSED"}

    @classmethod
    def poll(cls, _context: Any) -> bool:
        return _studio_poll()

    def draw(self, context: Any) -> None:
        layout = self.layout  # type: ignore[attr-defined]
        ui = context.window_manager.plinth_ui
        layout.template_list(
            "PLINTH_UL_scene_materials",
            "scene_tab",
            bpy.data,
            "materials",
            ui,
            "in_scene_material_index",
            rows=4,
        )
        index = ui.in_scene_material_index
        used = material_tab._materials_used_in_scene(context)
        material = bpy.data.materials[index] if index < len(bpy.data.materials) else None
        row = layout.row()
        row.enabled = material in used
        operator = row.operator("plinth.material_edit", text="Edit", icon=icons.EDIT)
        operator.material = material.name if material is not None else ""
        operator.open_tab = True


class PLINTH_PT_scene_materials_object(_SceneMaterialsPanel, bpy.types.Panel):
    bl_idname = "PLINTH_PT_scene_materials_object"
    bl_context = "object"


class PLINTH_PT_scene_materials_scene(_SceneMaterialsPanel, bpy.types.Panel):
    bl_idname = "PLINTH_PT_scene_materials_scene"
    bl_context = "scene"


_CLASSES: tuple[type[Any], ...] = (
    PLINTH_OT_part_edit_finish,
    PLINTH_OT_snap_to_ground,
    PLINTH_OT_centre_parts,
    PLINTH_OT_group_select_parts,
    PLINTH_OT_group_unlink,
    PLINTH_OT_camera_make_active,
    PLINTH_OT_open_tab,
    PLINTH_PT_scene_part,
    PLINTH_PT_scene_group,
    PLINTH_PT_scene_camera,
    PLINTH_PT_scene_light,
    PLINTH_PT_scene_info,
    PLINTH_PT_scene_info_object,
    PLINTH_PT_scene_materials_object,
    PLINTH_PT_scene_materials_scene,
)


def register() -> None:
    for cls in _CLASSES:
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    # Blender's own transform locks, as one switch.
    bpy.types.Object.plinth_position_locked = bpy.props.BoolProperty(  # type: ignore[attr-defined]
        name="Lock position",
        description="Keep this from being moved, turned or scaled in the view",
        get=_lock_get,
        set=_lock_set,
    )


def unregister() -> None:
    if hasattr(bpy.types.Object, "plinth_position_locked"):
        del bpy.types.Object.plinth_position_locked
    for cls in reversed(_CLASSES):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)
