# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Scene tab: the Part panel and the Scene info panel (layout-spec §2.4, Step C item 4).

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

from ..core import studio as studio_core
from ..core import units as units_core
from . import finish_inspector, finish_rules, icons, lighting_builder, plinth_props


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


def _size_text_mm(obj: Any) -> str:
    dims = obj.dimensions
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


class PLINTH_PT_scene_part(bpy.types.Panel):
    """Part: name, size, triangles, finish (Edit / Unlink) and original CAD colour."""

    bl_idname = "PLINTH_PT_scene_part"
    bl_label = "Part"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "object"
    # First panel of the Scene tab; Blender's Transform (shown as "Position") follows at 10.
    bl_order = 0

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll()

    def draw(self, context: Any) -> None:
        layout = self.layout
        obj = _active_part(context)
        if obj is None:
            layout.label(text="No active part", icon=icons.INFO)
            return
        material = finish_inspector.active_material(context)

        col = layout.column(align=True)
        col.use_property_split = True
        col.use_property_decorate = False
        col.prop(obj, "name", text="Name")

        def split_row(label: str, value: str) -> None:
            """Same property-split label column as Name (right-aligned label, value column)."""
            split = col.split(factor=0.4)
            row = split.row()
            row.alignment = "RIGHT"
            row.label(text=label)
            split.label(text=value)

        split_row("Size", _size_text_mm(obj))
        split_row("Triangles", f"{triangle_count(obj):,}")

        finish_label = (
            plinth_props.material_finish_label(material) if material is not None else "None"
        )
        split_row("Finish", finish_label)
        if material is not None:
            count = 0
            for other in context.scene.objects:
                if other.type == "MESH" and any(
                    slot.material == material for slot in other.material_slots
                ):
                    count += 1
            if count > 1:
                layout.label(text=f"Shared by {count} parts", icon=icons.LINKED)
            else:
                layout.label(text="Unique finish", icon=icons.UNLINK)
        row = layout.row(align=True)
        row.active = material is not None
        row.operator("plinth.part_edit_finish", text="Edit", icon=icons.EDIT)
        row.operator("plinth.part_finish_unlink", text="Unlink", icon=icons.UNLINK)

        split_row("Original CAD colour", _original_cad_colour(context, obj))


class PLINTH_PT_scene_info(bpy.types.Panel):
    """Scene info: file, units, parts, triangles, materials and cameras (nothing active)."""

    bl_idname = "PLINTH_PT_scene_info"
    bl_label = "Scene info"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "scene"
    bl_order = 0

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll() and _active_part(context) is None

    def draw(self, context: Any) -> None:
        layout = self.layout
        scene = context.scene
        parts = lighting_builder.model_mesh_objects(scene)
        triangles = sum(triangle_count(obj) for obj in parts)
        materials: list[Any] = []
        for obj in scene.objects:
            for slot in getattr(obj, "material_slots", ()):
                if slot.material is not None and slot.material not in materials:
                    materials.append(slot.material)
        cameras = [obj for obj in scene.objects if obj.type == "CAMERA"]
        path = str(getattr(bpy.data, "filepath", "") or "")
        file_label = os.path.basename(path) if path else "Untitled"
        unit_label = str(scene.unit_settings.length_unit).lower()
        units_label = f"{studio_core.UNIT_SYSTEM.title()}, {unit_label}"

        col = layout.column(align=True)
        col.use_property_split = False
        rows = (
            ("File", file_label),
            ("Units", units_label),
            ("Parts", f"{len(parts):,}"),
            ("Triangles", f"{triangles:,}"),
            ("Materials", f"{len(materials):,}"),
            ("Cameras", f"{len(cameras):,}"),
        )
        for label, value in rows:
            split = col.split(factor=0.4)
            split.label(text=label)
            split.label(text=value)


_CLASSES: tuple[type[Any], ...] = (
    PLINTH_OT_part_edit_finish,
    PLINTH_PT_scene_part,
    PLINTH_PT_scene_info,
)


def register() -> None:
    for cls in _CLASSES:
        if not cls.is_registered:
            try:
                bpy.utils.register_class(cls)
            except Exception:  # noqa: BLE001
                pass


def unregister() -> None:
    for cls in reversed(_CLASSES):
        if cls.is_registered:
            try:
                bpy.utils.unregister_class(cls)
            except Exception:  # noqa: BLE001
                pass
