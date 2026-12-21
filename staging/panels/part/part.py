# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Material tab Part panel (layout spec §2.4; Stage 06 §4 Link / Unlink).

Prototype drop-in panel for the active part's finish in the Material tab:

* ``PLINTH_PT_part`` — "Part": the finish name, whether the finish is shared
  ("Shared by N parts") or unique ("Unique finish"), and the **Link** /
  **Unlink** buttons that share or split the finish between the selected parts.

The finish name placeholder lives on ``scene.plinth_staging_part``
(``PLINTH_PG_staging_part``).  The shared/unique state and the Link / Unlink
operators work on the real material slots of the selected mesh parts:
Unlink gives each selected part its own single-user copy named
``<material> (<part name>)``; Link gives every selected part the active part's
finish, slot by slot (Stage 06 §4).  All of it is native material assignment,
with no Plinth data needed.  The README lists the real targets.  No drivers,
no colour literals used as styling, built-in icons only.
"""

from __future__ import annotations

from typing import Any

import bpy


def _selected_mesh_parts(context: Any) -> list[Any]:
    return [obj for obj in context.selected_objects if obj.type == "MESH"]


def _active_part(context: Any) -> Any:
    obj = context.view_layer.objects.active
    if obj is None or obj.type != "MESH":
        return None
    return obj


def _active_material(context: Any) -> Any:
    """Return the material on the active part's active slot, or ``None``."""
    obj = _active_part(context)
    if obj is None or not obj.material_slots:
        return None
    index = int(getattr(obj, "active_material_index", 0))
    index = max(0, min(len(obj.material_slots) - 1, index))
    return obj.material_slots[index].material


def _shared_part_count(context: Any, material: Any) -> int:
    """Count the scene's mesh parts that use ``material`` in any slot."""
    if material is None:
        return 0
    count = 0
    for obj in context.scene.objects:
        if obj.type != "MESH":
            continue
        if any(slot.material == material for slot in obj.material_slots):
            count += 1
    return count


class PLINTH_PG_staging_part(bpy.types.PropertyGroup):
    """Placeholder values for the Material tab Part panel (real wiring in README)."""

    plinth_finish_name: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Finish",
        description="Finish name of the active part (the active material / finish name)",
        default="Satin Black",
    )


class PLINTH_STAGING_OT_finish_unlink(bpy.types.Operator):
    """Unlink Finish: give each selected part its own single-user finish copy."""

    bl_idname = "plinth_staging.finish_unlink"
    bl_label = "Unlink Finish"
    bl_description = (
        "Give each selected part its own single-user copy of its finish, "
        "named <material> (<part>) (Stage 06 Unlink)"
    )
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        material = _active_material(context)
        if material is None or not _selected_mesh_parts(context):
            return False
        return _shared_part_count(context, material) > 1

    def execute(self, context: Any):
        parts = _selected_mesh_parts(context)
        if not parts:
            self.report({"INFO"}, "Select one or more parts")
            return {"CANCELLED"}
        shared = {
            slot.material
            for obj in parts
            for slot in obj.material_slots
            if slot.material is not None
            and _shared_part_count(context, slot.material) > 1
        }
        if not shared:
            self.report({"INFO"}, "Nothing to unlink")
            return {"CANCELLED"}
        copies: dict[tuple[str, str], Any] = {}
        changed = 0
        for obj in parts:
            for slot in obj.material_slots:
                material = slot.material
                if material is None or material not in shared:
                    continue
                key = (obj.name, material.name)
                copy = copies.get(key)
                if copy is None:
                    copy = material.copy()
                    copy.name = f"{material.name} ({obj.name})"
                    copies[key] = copy
                if slot.material != copy:
                    slot.material = copy
                    changed += 1
        if not changed:
            self.report({"INFO"}, "Nothing to unlink")
            return {"CANCELLED"}
        return {"FINISHED"}


class PLINTH_STAGING_OT_finish_link(bpy.types.Operator):
    """Link Finish: give every selected part the active part's finish."""

    bl_idname = "plinth_staging.finish_link"
    bl_label = "Link Finish"
    bl_description = (
        "Give every selected part the active part's finish, slot by slot "
        "(Stage 06 Link)"
    )
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        active = _active_part(context)
        if active is None or not active.material_slots:
            return False
        if not any(slot.material for slot in active.material_slots):
            return False
        return any(obj != active for obj in _selected_mesh_parts(context))

    def execute(self, context: Any):
        active = _active_part(context)
        if active is None or not active.material_slots:
            self.report({"INFO"}, "Make a part with a finish active")
            return {"CANCELLED"}
        source = [slot.material for slot in active.material_slots]
        if not any(source):
            self.report({"INFO"}, "The active part has no finish")
            return {"CANCELLED"}
        targets = [obj for obj in _selected_mesh_parts(context) if obj != active]
        if not targets:
            self.report({"INFO"}, "Select two or more parts")
            return {"CANCELLED"}
        changed = 0
        for obj in targets:
            for index, slot in enumerate(obj.material_slots):
                material = source[min(index, len(source) - 1)]
                if material is not None and slot.material != material:
                    slot.material = material
                    changed += 1
        if not changed:
            self.report({"INFO"}, "Already sharing the active finish")
            return {"CANCELLED"}
        return {"FINISHED"}


class PLINTH_PT_part(bpy.types.Panel):
    """Part: finish name, shared/unique state and Link / Unlink."""

    bl_idname = "PLINTH_PT_part"
    bl_label = "Part"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "material"

    def draw(self, context: Any) -> None:
        layout = self.layout
        props = context.scene.plinth_staging_part
        material = _active_material(context)

        col = layout.column(align=True)
        col.use_property_split = True
        col.use_property_decorate = False
        col.prop(props, "plinth_finish_name", text="Finish")

        if material is None:
            layout.label(text="No finish on this part", icon="INFO")
        else:
            count = _shared_part_count(context, material)
            if count > 1:
                layout.label(text=f"Shared by {count} parts", icon="LINKED")
            else:
                layout.label(text="Unique finish", icon="UNLINKED")

        row = layout.row(align=True)
        row.active = material is not None
        row.operator("plinth_staging.finish_link", text="Link", icon="LINKED")
        row.operator("plinth_staging.finish_unlink", text="Unlink", icon="UNLINKED")


_CLASSES: tuple[type[Any], ...] = (
    PLINTH_PG_staging_part,
    PLINTH_STAGING_OT_finish_unlink,
    PLINTH_STAGING_OT_finish_link,
    PLINTH_PT_part,
)


def register() -> None:
    for cls in _CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.plinth_staging_part = bpy.props.PointerProperty(  # type: ignore[attr-defined]
        type=PLINTH_PG_staging_part
    )


def unregister() -> None:
    if hasattr(bpy.types.Scene, "plinth_staging_part"):
        del bpy.types.Scene.plinth_staging_part  # type: ignore[attr-defined]
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
