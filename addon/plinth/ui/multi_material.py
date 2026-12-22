# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Multi-material: alternatives for one material, swapped on every part that uses it.

A set lives on the scene and only points at ordinary materials. Choosing an alternative puts
that material in the parts' slots, so the file always holds, and stock Blender always renders,
the chosen one.
"""

from __future__ import annotations

from typing import Any

import bpy

from . import finish_inspector, icons, part_slots


def _studio_poll() -> bool:
    from . import studio_shell

    return bool(studio_shell.is_studio_mode())


def find_set(scene: Any, material: Any) -> Any:
    """The set ``material`` is an alternative in, or ``None``."""
    if material is None:
        return None
    for group in scene.plinth_multi_materials:
        if any(item.material == material for item in group.items):
            return group
    return None


def replace_in_scene(scene: Any, old: Any, new: Any) -> int:
    """Put ``new`` in every slot of the scene that holds ``old``; returns the slot count."""
    changed = 0
    for obj in scene.objects:
        for index, slot in enumerate(obj.material_slots):
            if slot.material == old:
                part_slots.assign(obj, index, new)
                changed += 1
    return changed


def create_set(scene: Any, material: Any) -> Any:
    group = scene.plinth_multi_materials.add()
    group.items.add().material = material
    return group


def add_alternative(scene: Any, group: Any, current: Any, material: Any = None) -> Any:
    """Add ``material``, or a copy of the current one, and switch to it."""
    added = material if material is not None else current.copy()
    group.items.add().material = added
    replace_in_scene(scene, current, added)
    return added


def remove_alternative(scene: Any, group: Any, material: Any) -> None:
    """Take ``material`` out of the set; the parts get the one before it.

    A set of one is no choice any more, so the set goes and the parts keep the last material.
    """
    materials = [item.material for item in group.items]
    index = materials.index(material)
    group.items.remove(index)
    if group.items:
        replace_in_scene(scene, material, group.items[max(0, index - 1)].material)
    if len(group.items) <= 1:
        remove_set(scene, group)


def remove_set(scene: Any, group: Any) -> None:
    pointers = [item.as_pointer() for item in scene.plinth_multi_materials]
    scene.plinth_multi_materials.remove(pointers.index(group.as_pointer()))


def _index_get(self: Any) -> int:
    current = finish_inspector.active_material(bpy.context)
    materials = [item.material for item in self.items]
    return materials.index(current) if current in materials else -1


def _index_set(self: Any, value: int) -> None:
    current = finish_inspector.active_material(bpy.context)
    if 0 <= value < len(self.items) and self.items[value].material is not None:
        replace_in_scene(self.id_data, current, self.items[value].material)


class PLINTH_PG_alternative(bpy.types.PropertyGroup):
    material: bpy.props.PointerProperty(type=bpy.types.Material)  # type: ignore[valid-type]


class PLINTH_PG_multi_material(bpy.types.PropertyGroup):
    items: bpy.props.CollectionProperty(type=PLINTH_PG_alternative)  # type: ignore[valid-type]
    index: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Alternative",
        description="Use this alternative on every part with this material",
        get=_index_get,
        set=_index_set,
    )


class _MultiMaterialOperator:
    bl_options = {"REGISTER", "UNDO"}
    needs_set = True

    @classmethod
    def poll(cls, context: Any) -> bool:
        material = finish_inspector.active_material(context)
        if material is None:
            return False
        return (find_set(context.scene, material) is not None) == cls.needs_set


class PLINTH_OT_multi_material_create(_MultiMaterialOperator, bpy.types.Operator):
    """Keep alternatives for this material, and switch between them on all its parts"""

    bl_idname = "plinth.multi_material_create"
    bl_label = "Multi-Material"
    needs_set = False

    def execute(self, context: Any):
        material = finish_inspector.active_material(context)
        group = create_set(context.scene, material)
        add_alternative(context.scene, group, material)
        return {"FINISHED"}


class PLINTH_OT_multi_material_add(_MultiMaterialOperator, bpy.types.Operator):
    """Add a copy of this material as another alternative"""

    bl_idname = "plinth.multi_material_add"
    bl_label = "Add Alternative"

    material: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Material", description="Material to add instead of a copy", options={"SKIP_SAVE"}
    )

    def execute(self, context: Any):
        current = finish_inspector.active_material(context)
        chosen = bpy.data.materials.get(self.material) if self.material else None
        if self.material and (chosen is None or find_set(context.scene, chosen) is not None):
            self.report({"WARNING"}, "That material can't be added")
            return {"CANCELLED"}
        add_alternative(context.scene, find_set(context.scene, current), current, chosen)
        return {"FINISHED"}


class PLINTH_OT_multi_material_remove(_MultiMaterialOperator, bpy.types.Operator):
    """Remove this alternative. The material itself stays in the file until it is saved"""

    bl_idname = "plinth.multi_material_remove"
    bl_label = "Remove Alternative"

    def execute(self, context: Any):
        material = finish_inspector.active_material(context)
        remove_alternative(context.scene, find_set(context.scene, material), material)
        return {"FINISHED"}


class PLINTH_MT_multi_material_scene(bpy.types.Menu):
    """Materials of this scene that can become an alternative"""

    bl_idname = "PLINTH_MT_multi_material_scene"
    bl_label = "Add From This Scene"

    def draw(self, context: Any) -> None:
        from . import material_tab

        free = [
            material
            for material in material_tab._materials_used_in_scene(context)
            if find_set(context.scene, material) is None
        ]
        if not free:
            self.layout.label(text="No other materials in this scene")
        for material in free:
            self.layout.operator(
                PLINTH_OT_multi_material_add.bl_idname,
                text=material.name,
                icon_value=self.layout.icon(material),
            ).material = material.name


class PLINTH_UL_multi_material(bpy.types.UIList):
    bl_idname = "PLINTH_UL_multi_material"

    def draw_item(
        self,
        _context: Any,
        layout: Any,
        _data: Any,
        item: Any,
        _icon: int,
        _active_data: Any,
        _active_property: str,
        _index: int = 0,
        _flt_flag: int = 0,
    ) -> None:
        if item.material is None:
            layout.label(text="Deleted material", icon=icons.MATERIAL)
            return
        layout.prop(
            item.material, "name", text="", emboss=False, icon_value=layout.icon(item.material)
        )


class PLINTH_PT_multi_material(bpy.types.Panel):
    """Multi-material: the alternatives of the active material."""

    bl_idname = "PLINTH_PT_multi_material"
    bl_label = "Multi-material"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "material"
    bl_order = 5

    @classmethod
    def poll(cls, context: Any) -> bool:
        if not _studio_poll():
            return False
        return find_set(context.scene, finish_inspector.active_material(context)) is not None

    def draw(self, context: Any) -> None:
        group = find_set(context.scene, finish_inspector.active_material(context))
        row = self.layout.row()
        row.template_list("PLINTH_UL_multi_material", "", group, "items", group, "index", rows=3)
        col = row.column(align=True)
        col.operator(PLINTH_OT_multi_material_add.bl_idname, text="", icon=icons.ADD)
        col.menu(PLINTH_MT_multi_material_scene.bl_idname, text="", icon=icons.MATERIAL)
        col.operator(PLINTH_OT_multi_material_remove.bl_idname, text="", icon=icons.DELETE)


_CLASSES: tuple[type[Any], ...] = (
    PLINTH_PG_alternative,
    PLINTH_PG_multi_material,
    PLINTH_OT_multi_material_create,
    PLINTH_OT_multi_material_add,
    PLINTH_OT_multi_material_remove,
    PLINTH_MT_multi_material_scene,
    PLINTH_UL_multi_material,
    PLINTH_PT_multi_material,
)


def register() -> None:
    for cls in _CLASSES:
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    bpy.types.Scene.plinth_multi_materials = (  # type: ignore[attr-defined]
        bpy.props.CollectionProperty(type=PLINTH_PG_multi_material)
    )


def unregister() -> None:
    if hasattr(bpy.types.Scene, "plinth_multi_materials"):
        del bpy.types.Scene.plinth_multi_materials
    for cls in reversed(_CLASSES):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)
