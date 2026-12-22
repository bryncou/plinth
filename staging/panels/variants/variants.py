# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Staging prototype: Variants panel for the Material tab (Stage 06 §3, layout spec §2.4).

Not imported by the add-on. Bind it to ``scene.plinth_staging_variants``; every property
below is a placeholder whose real drop-in target is listed in ``README.md``.
"""

from __future__ import annotations

from typing import Any

import bpy

# Finish swatch preview icon ids: injected by ``shot.py`` (or, later, the finish preview
# cache). Keyed by finish reference (plinth_finish_id / asset:<library>/<name> / material).
_STAGING_SWATCH_ICONS: dict[str, int] = {}


def set_staging_swatch_icons(icons: dict[str, int]) -> None:
    """Supply preview icon ids for finish swatches (staging helper)."""
    _STAGING_SWATCH_ICONS.clear()
    _STAGING_SWATCH_ICONS.update(icons)


def _draw_swatch(layout: Any, finish_ref: str) -> None:
    """Draw one finish swatch at a fixed icon size: preview icon or material icon."""
    icon_id = _STAGING_SWATCH_ICONS.get(finish_ref)
    if icon_id:
        # ``label(icon_value=...)`` keeps a fixed icon size per row; ``template_icon``
        # stretches or shrinks depending on the number of swatches in the row.
        layout.label(text="", icon_value=icon_id)
    else:
        layout.label(icon="MATERIAL")


class PLINTH_PG_staging_variant_assignment(bpy.types.PropertyGroup):
    """One part mapping in a Variant: part key -> finish reference (+ optional hide)."""

    plinth_part_key: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Part Key",
        description="Stable part key (object['plinth_part_key'], Stage 02), not the object name",
        default="",
    )
    plinth_finish_ref: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Finish",
        description=(
            "Finish reference: plinth_finish_id, asset:<library>/<material name>, or a "
            "material datablock name already in the file"
        ),
        default="",
    )
    plinth_hidden: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Hidden",
        description="Hide this part while the Variant is active",
        default=False,
    )


class PLINTH_PG_staging_variant(bpy.types.PropertyGroup):
    """One placeholder Variant: a named mapping of part key -> finish reference."""

    plinth_name: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Name",
        description="Variant name (stored as plinth metadata)",
        default="Variant",
    )
    plinth_assignments: bpy.props.CollectionProperty(  # type: ignore[valid-type]
        name="Changes",
        type=PLINTH_PG_staging_variant_assignment,
    )
    plinth_active_assignment_index: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Active Change",
        default=0,
        min=0,
    )


class PLINTH_PG_staging_variants(bpy.types.PropertyGroup):
    """Scene-level placeholder list for the Variants prototype (``scene.plinth_staging_variants``)."""

    plinth_variants: bpy.props.CollectionProperty(  # type: ignore[valid-type]
        name="Variants",
        type=PLINTH_PG_staging_variant,
    )
    plinth_active_index: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Active Variant",
        default=0,
        min=0,
    )


class PLINTH_UL_variants(bpy.types.UIList):
    """Variants list rows: up to three finish swatches and the editable name."""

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
        swatches = row.row(align=True)
        assignments = item.plinth_assignments
        if assignments:
            for assignment in list(assignments)[:3]:
                _draw_swatch(swatches, assignment.plinth_finish_ref)
        else:
            swatches.label(icon="MATERIAL")
        row.prop(item, "plinth_name", text="", emboss=False)


class PLINTH_UL_variant_assignments(bpy.types.UIList):
    """Changes list rows: finish swatch and part key."""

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
        _draw_swatch(row, item.plinth_finish_ref)
        row.label(text=item.plinth_part_key or "(part)")


def _copy_variant(source: Any, target: Any) -> None:
    """Copy a placeholder Variant and its part mappings (staging helper)."""
    target.plinth_name = f"{source.plinth_name} Copy"
    for assignment in source.plinth_assignments:
        copy = target.plinth_assignments.add()
        copy.plinth_part_key = assignment.plinth_part_key
        copy.plinth_finish_ref = assignment.plinth_finish_ref
        copy.plinth_hidden = assignment.plinth_hidden


class PLINTH_OT_staging_variants_add(bpy.types.Operator):
    """Capture the current finishes as a new Variant (staging placeholder)"""

    bl_idname = "plinth.staging_variants_add"
    bl_label = "Add Variant"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Any) -> set[str]:
        group = context.scene.plinth_staging_variants
        variant = group.plinth_variants.add()
        variant.plinth_name = f"Variant {len(group.plinth_variants)}"
        group.plinth_active_index = len(group.plinth_variants) - 1
        self.report({"INFO"}, "Staging placeholder: captured the current finishes")
        return {"FINISHED"}


class PLINTH_OT_staging_variants_duplicate(bpy.types.Operator):
    """Duplicate the active Variant (staging placeholder)"""

    bl_idname = "plinth.staging_variants_duplicate"
    bl_label = "Duplicate Variant"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Any) -> set[str]:
        group = context.scene.plinth_staging_variants
        if not group.plinth_variants:
            return {"CANCELLED"}
        index = min(max(group.plinth_active_index, 0), len(group.plinth_variants) - 1)
        source = group.plinth_variants[index]
        target = group.plinth_variants.add()
        _copy_variant(source, target)
        group.plinth_variants.move(len(group.plinth_variants) - 1, index + 1)
        group.plinth_active_index = index + 1
        return {"FINISHED"}


class PLINTH_OT_staging_variants_delete(bpy.types.Operator):
    """Delete the active Variant (staging placeholder)"""

    bl_idname = "plinth.staging_variants_delete"
    bl_label = "Delete Variant"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Any) -> set[str]:
        group = context.scene.plinth_staging_variants
        if not group.plinth_variants:
            return {"CANCELLED"}
        index = min(max(group.plinth_active_index, 0), len(group.plinth_variants) - 1)
        group.plinth_variants.remove(index)
        group.plinth_active_index = max(0, min(index, len(group.plinth_variants) - 1))
        return {"FINISHED"}


class PLINTH_OT_staging_variants_move(bpy.types.Operator):
    """Move the active Variant up or down in the list (staging placeholder)"""

    bl_idname = "plinth.staging_variants_move"
    bl_label = "Move Variant"
    bl_options = {"REGISTER", "UNDO"}

    direction: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Direction",
        items=(("UP", "Up", ""), ("DOWN", "Down", "")),
        default="UP",
    )

    def execute(self, context: Any) -> set[str]:
        group = context.scene.plinth_staging_variants
        count = len(group.plinth_variants)
        index = group.plinth_active_index
        target = index - 1 if self.direction == "UP" else index + 1
        if not (0 <= index < count and 0 <= target < count):
            return {"CANCELLED"}
        group.plinth_variants.move(index, target)
        group.plinth_active_index = target
        return {"FINISHED"}


class PLINTH_OT_staging_variants_colourway(bpy.types.Operator):
    """Open the Colourway Builder dialog (staging placeholder)"""

    bl_idname = "plinth.staging_variants_colourway"
    bl_label = "Colourway Builder"

    def execute(self, context: Any) -> set[str]:
        self.report(
            {"INFO"},
            "Staging placeholder: parts on rows, finishes on columns, one Variant per combination",
        )
        return {"FINISHED"}


class PLINTH_OT_staging_variants_add_assignment(bpy.types.Operator):
    """Add a part-to-finish change to the active Variant (staging placeholder)"""

    bl_idname = "plinth.staging_variants_add_assignment"
    bl_label = "Add Change"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Any) -> set[str]:
        group = context.scene.plinth_staging_variants
        if not group.plinth_variants:
            return {"CANCELLED"}
        index = min(max(group.plinth_active_index, 0), len(group.plinth_variants) - 1)
        variant = group.plinth_variants[index]
        variant.plinth_assignments.add()
        variant.plinth_active_assignment_index = len(variant.plinth_assignments) - 1
        return {"FINISHED"}


class PLINTH_OT_staging_variants_remove_assignment(bpy.types.Operator):
    """Remove the active part mapping from the active Variant (staging placeholder)"""

    bl_idname = "plinth.staging_variants_remove_assignment"
    bl_label = "Remove Change"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Any) -> set[str]:
        group = context.scene.plinth_staging_variants
        if not group.plinth_variants:
            return {"CANCELLED"}
        index = min(max(group.plinth_active_index, 0), len(group.plinth_variants) - 1)
        variant = group.plinth_variants[index]
        if not variant.plinth_assignments:
            return {"CANCELLED"}
        slot = min(max(variant.plinth_active_assignment_index, 0), len(variant.plinth_assignments) - 1)
        variant.plinth_assignments.remove(slot)
        variant.plinth_active_assignment_index = max(
            0, min(slot, len(variant.plinth_assignments) - 1)
        )
        return {"FINISHED"}


class PLINTH_PT_variants(bpy.types.Panel):
    """Material tab: Variants list, swatches and the part mappings each Variant changes."""

    bl_idname = "PLINTH_PT_variants"
    bl_label = "Variants"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "material"
    # Staging prototype: keep the panel at the top of the Material tab for the screenshot.
    bl_order = -10

    def draw(self, context: Any) -> None:
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        group = context.scene.plinth_staging_variants
        variants = group.plinth_variants

        row = layout.row()
        row.template_list(
            "PLINTH_UL_variants",
            "",
            group,
            "plinth_variants",
            group,
            "plinth_active_index",
            rows=3,
        )
        col = row.column(align=True)
        col.operator(PLINTH_OT_staging_variants_add.bl_idname, text="", icon="ADD")
        col.operator(PLINTH_OT_staging_variants_duplicate.bl_idname, text="", icon="DUPLICATE")
        col.operator(PLINTH_OT_staging_variants_delete.bl_idname, text="", icon="TRASH")
        move_up = col.operator(PLINTH_OT_staging_variants_move.bl_idname, text="", icon="TRIA_UP")
        move_up.direction = "UP"
        move_down = col.operator(
            PLINTH_OT_staging_variants_move.bl_idname, text="", icon="TRIA_DOWN"
        )
        move_down.direction = "DOWN"

        row = layout.row(align=True)
        row.operator(
            PLINTH_OT_staging_variants_colourway.bl_idname,
            text="Colourway Builder\u2026",
            icon="GRID",
        )

        if not variants:
            layout.label(text="Use + to capture the current finishes", icon="INFO")
            return

        index = min(max(group.plinth_active_index, 0), len(variants) - 1)
        variant = variants[index]
        header, panel = layout.panel("plinth_staging_variant_changes", default_closed=False)
        header.label(text="Changes")
        if panel:
            panel.use_property_split = True
            panel.use_property_decorate = False
            row = panel.row()
            row.template_list(
                "PLINTH_UL_variant_assignments",
                "",
                variant,
                "plinth_assignments",
                variant,
                "plinth_active_assignment_index",
                rows=3,
            )
            col = row.column(align=True)
            col.operator(
                PLINTH_OT_staging_variants_add_assignment.bl_idname, text="", icon="ADD"
            )
            col.operator(
                PLINTH_OT_staging_variants_remove_assignment.bl_idname, text="", icon="REMOVE"
            )
            assignments = variant.plinth_assignments
            if not assignments:
                panel.label(text="No changes: uses the current finishes", icon="INFO")
                return
            slot = min(
                max(variant.plinth_active_assignment_index, 0), len(assignments) - 1
            )
            assignment = assignments[slot]
            panel.prop(assignment, "plinth_part_key", text="Part")
            panel.prop(assignment, "plinth_finish_ref", text="Finish")
            panel.prop(assignment, "plinth_hidden")


_staging_classes: tuple[type[Any], ...] = (
    PLINTH_PG_staging_variant_assignment,
    PLINTH_PG_staging_variant,
    PLINTH_PG_staging_variants,
    PLINTH_UL_variants,
    PLINTH_UL_variant_assignments,
    PLINTH_OT_staging_variants_add,
    PLINTH_OT_staging_variants_duplicate,
    PLINTH_OT_staging_variants_delete,
    PLINTH_OT_staging_variants_move,
    PLINTH_OT_staging_variants_colourway,
    PLINTH_OT_staging_variants_add_assignment,
    PLINTH_OT_staging_variants_remove_assignment,
    PLINTH_PT_variants,
)


def register() -> None:
    """Register the staging Variants panel and its placeholder Scene property (idempotent)."""
    for cls in _staging_classes:
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    if not hasattr(bpy.types.Scene, "plinth_staging_variants"):
        bpy.types.Scene.plinth_staging_variants = bpy.props.PointerProperty(  # type: ignore[attr-defined]
            type=PLINTH_PG_staging_variants,
        )


def unregister() -> None:
    """Unregister the staging Variants panel and detach its Scene property (idempotent)."""
    if hasattr(bpy.types.Scene, "plinth_staging_variants"):
        try:
            del bpy.types.Scene.plinth_staging_variants  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass
    for cls in reversed(_staging_classes):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)
