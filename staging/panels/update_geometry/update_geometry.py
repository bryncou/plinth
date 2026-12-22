# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Staging prototype: Update Geometry review dialog (Stage 07 §2).

Not imported by the add-on. Bind state to ``scene.plinth_staging_update``. The final UX
is a modal review dialog opened after a dry run (``invoke_props_dialog``); Blender dialogs
are separate popup windows that ``screen.screenshot_area`` does not capture, so
``PLINTH_PT_update_geometry`` in the Scene tab renders the same shared draw function for
the staging screenshot. Every property is a placeholder; see ``README.md``.
"""

from __future__ import annotations

from typing import Any

import bpy

_STATUS_ITEMS = (
    ("EXACT", "Matched (exact)", "Matched on plinth_part_key"),
    ("NAME", "Matched (name)", "Matched on product-name path, occurrence index ignored"),
    ("SHAPE", "Matched (shape)", "Matched on geometric fingerprint, score >= 0.9"),
    ("PROBABLE", "Probable", "Shape score 0.7-0.9: needs confirmation"),
    ("ADDED", "Added", "New part; gets Finish Rules (Stage 04)"),
    ("REMOVED", "Removed", "Kept hidden in the 'Removed in update' collection"),
)

_STATUS_ICONS = {
    "EXACT": "CHECKMARK",
    "NAME": "CHECKMARK",
    "SHAPE": "CHECKMARK",
    "PROBABLE": "QUESTION",
    "ADDED": "ADD",
    "REMOVED": "TRASH",
}

_QUALITY_ITEMS = (
    ("DRAFT", "Draft", "Coarse tessellation for previews"),
    ("STANDARD", "Standard", "Default CAD tessellation quality"),
    ("HIGH", "High", "Finer tessellation for close-ups"),
    ("ULTRA", "Ultra", "Finest tessellation; slowest"),
    ("CUSTOM", "Custom\u2026", "Ask the worker for a custom quality"),
)


class PLINTH_PG_staging_update_part(bpy.types.PropertyGroup):
    """One row in the dry-run review list (probable, added or removed part)."""

    plinth_name: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Part",
        description="Part name shown in the review dialog",
        default="Part",
    )
    plinth_status: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Status",
        description="Matching result from core/matching.py (Stage 07 §2)",
        items=_STATUS_ITEMS,
        default="PROBABLE",
    )
    plinth_old_key: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Old Key",
        description="Existing part key (object['plinth_part_key']), empty for Added parts",
        default="",
    )
    plinth_new_key: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="New Key",
        description="Incoming part key from the dry run, empty for Removed parts",
        default="",
    )
    plinth_detail: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Detail",
        description="Short review note, e.g. 'shape 0.84', 'new part', 'kept hidden'",
        default="",
    )
    plinth_locked: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Locked Finish",
        description="Manual finish lock from Stage 04 that Apply must keep",
        default=False,
    )


class PLINTH_PG_staging_update(bpy.types.PropertyGroup):
    """Scene-level placeholder for the Update Geometry dry-run report."""

    plinth_source_path: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="STEP File",
        description=(
            "Same or new STEP path for the dry run (real target: the worker reads "
            "plinth_brep_path / the chosen .step file)"
        ),
        default="speaker_v2.step",
    )
    plinth_report: bpy.props.CollectionProperty(  # type: ignore[valid-type]
        name="Review Parts",
        type=PLINTH_PG_staging_update_part,
    )
    plinth_active_index: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Active Review Part",
        default=0,
    )
    # Dry-run counts by matching stage (core/matching.py: key, name, shape >= 0.9).
    plinth_count_exact: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Exact", default=0, min=0,
    )
    plinth_count_name: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="By Name", default=0, min=0,
    )
    plinth_count_shape: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="By Shape", default=0, min=0,
    )
    plinth_count_probable: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Probable", default=0, min=0,
    )
    plinth_count_added: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Added", default=0, min=0,
    )
    plinth_count_removed: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Removed", default=0, min=0,
    )
    plinth_quality: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Quality",
        description="Tessellation quality for the incoming geometry (Stage 07 §1)",
        items=_QUALITY_ITEMS,
        default="STANDARD",
    )
    plinth_keep_removed: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Keep Removed",
        description=(
            "Keep removed parts hidden in the 'Removed in update' collection until the "
            "user empties it"
        ),
        default=True,
    )
    plinth_preserve: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Keep Finishes",
        description=(
            "Apply keeps finishes (incl. manual locks), Variant mappings re-keyed to new "
            "part keys, Shots, visibility and plinth_user_* properties; one undo step"
        ),
        default=True,
    )


class PLINTH_UL_update_parts(bpy.types.UIList):
    """Probable, added and removed parts with their match status and finish lock."""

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
        status_icon = _STATUS_ICONS.get(item.plinth_status, "QUESTION")
        if item.plinth_status == "REMOVED" and item.plinth_detail == "kept hidden":
            # Kept-hidden removed parts are not deleted: show the hidden icon, not a trash can.
            status_icon = "HIDE_OFF"
        row.label(icon=status_icon)
        row.label(text=item.plinth_name)
        sub = row.row()
        sub.alignment = "RIGHT"
        sub.label(text=item.plinth_detail)
        if item.plinth_locked:
            row.label(icon="DECORATE_LOCKED")


class PLINTH_OT_staging_update_pair(bpy.types.Operator):
    """Pair or unpair the selected review row with a part (staging placeholder)"""

    bl_idname = "plinth.staging_update_pair"
    bl_label = "Pair"
    bl_options = {"REGISTER", "UNDO"}

    mode: bpy.props.EnumProperty(  # type: ignore[valid-type]
        items=(("PAIR", "Pair", ""), ("UNPAIR", "Unpair", "")),
    )

    def execute(self, context: Any) -> set[str]:
        group = context.scene.plinth_staging_update
        parts = group.plinth_report
        index = group.plinth_active_index
        if 0 <= index < len(parts):
            part = parts[index]
            if self.mode == "PAIR":
                part.plinth_status = "EXACT"
                part.plinth_detail = "paired"
            else:
                part.plinth_status = "PROBABLE"
                part.plinth_detail = "unpaired"
        self.report({"INFO"}, f"Staging placeholder: {self.mode.title()} review part")
        return {"FINISHED"}


class PLINTH_OT_staging_update_highlight(bpy.types.Operator):
    """Click-to-highlight the part in the viewport, old vs new (staging placeholder)"""

    bl_idname = "plinth.staging_update_highlight"
    bl_label = "Highlight"

    def execute(self, context: Any) -> set[str]:
        group = context.scene.plinth_staging_update
        parts = group.plinth_report
        index = group.plinth_active_index
        key = parts[index].plinth_old_key if 0 <= index < len(parts) else ""
        target = next(
            (obj for obj in context.scene.objects if obj.get("plinth_part_key") == key), None
        )
        if target is not None:
            for obj in context.view_layer.objects:
                obj.select_set(False)
            target.select_set(True)
            context.view_layer.objects.active = target
        self.report(
            {"INFO"},
            f"Staging placeholder: highlight {key or 'incoming part'} (old vs new ghost overlay)",
        )
        return {"FINISHED"}


class PLINTH_OT_staging_update_apply(bpy.types.Operator):
    """Apply the Update Geometry dry run as one undo step (staging placeholder)"""

    bl_idname = "plinth.staging_update_apply"
    bl_label = "Apply Update"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Any) -> set[str]:
        self.report(
            {"INFO"},
            "Staging placeholder: one undo step, keeps finishes, Variants, Shots and visibility",
        )
        return {"FINISHED"}


class PLINTH_OT_staging_update_retessellate(bpy.types.Operator):
    """Re-mesh selected parts from plinth_brep_path, swapping mesh data in place (staging placeholder)"""

    bl_idname = "plinth.staging_update_retessellate"
    bl_label = "Re-tessellate"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Any) -> set[str]:
        quality = context.scene.plinth_staging_update.plinth_quality
        self.report(
            {"INFO"},
            f"Staging placeholder: re-tessellate at {quality}, mesh data swapped in place",
        )
        return {"FINISHED"}


class PLINTH_OT_staging_update_geometry(bpy.types.Operator):
    """Open the Update Geometry review dialog after a dry run (staging placeholder)"""

    bl_idname = "plinth.staging_update_geometry"
    bl_label = "Update Geometry"
    bl_options = {"REGISTER"}

    def invoke(self, context: Any, event: Any) -> set[str]:
        return context.window_manager.invoke_props_dialog(self, width=420)

    def draw(self, context: Any) -> None:
        _draw_update_contents(self.layout, context)

    def execute(self, context: Any) -> set[str]:
        self.report(
            {"INFO"},
            "Staging placeholder: one undo step, keeps finishes, Variants, Shots and visibility",
        )
        return {"FINISHED"}


def _draw_update_contents(layout: Any, context: Any) -> None:
    """Review dialog contents (shared by the modal dialog and the staging panel)."""
    group = context.scene.plinth_staging_update
    layout.use_property_split = True
    layout.use_property_decorate = False

    layout.prop(group, "plinth_source_path")
    matched = group.plinth_count_exact + group.plinth_count_name + group.plinth_count_shape
    grid = layout.grid_flow(row_major=True, columns=2, even_columns=False, align=True)
    grid.label(text=f"Matched {matched}")
    grid.label(text=f"Probable {group.plinth_count_probable}")
    grid.label(text=f"Added {group.plinth_count_added}")
    grid.label(text=f"Removed {group.plinth_count_removed}")
    layout.label(
        text=(
            f"Exact {group.plinth_count_exact}  \u00b7  Name {group.plinth_count_name}  "
            f"\u00b7  Shape {group.plinth_count_shape}"
        )
    )

    row = layout.row()
    row.template_list(
        "PLINTH_UL_update_parts",
        "",
        group,
        "plinth_report",
        group,
        "plinth_active_index",
        rows=4,
    )
    col = row.column(align=True)
    pair = col.operator(PLINTH_OT_staging_update_pair.bl_idname, text="", icon="LINKED")
    pair.mode = "PAIR"
    unpair = col.operator(PLINTH_OT_staging_update_pair.bl_idname, text="", icon="UNLINKED")
    unpair.mode = "UNPAIR"
    col.operator(PLINTH_OT_staging_update_highlight.bl_idname, text="", icon="VIEWZOOM")

    layout.prop(group, "plinth_keep_removed")
    layout.prop(group, "plinth_preserve")
    layout.prop(group, "plinth_quality")
    row = layout.row(align=True)
    row.operator(PLINTH_OT_staging_update_apply.bl_idname, icon="CHECKMARK")
    row.operator(PLINTH_OT_staging_update_retessellate.bl_idname, icon="MOD_REMESH")


class PLINTH_PT_update_geometry(bpy.types.Panel):
    """Scene tab: screenshot preview of the Update Geometry review dialog."""

    bl_idname = "PLINTH_PT_update_geometry"
    bl_label = "Update Geometry"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "scene"
    bl_order = -10

    def draw(self, context: Any) -> None:
        _draw_update_contents(self.layout, context)


_staging_classes: tuple[type[Any], ...] = (
    PLINTH_PG_staging_update_part,
    PLINTH_PG_staging_update,
    PLINTH_UL_update_parts,
    PLINTH_OT_staging_update_pair,
    PLINTH_OT_staging_update_highlight,
    PLINTH_OT_staging_update_apply,
    PLINTH_OT_staging_update_retessellate,
    PLINTH_OT_staging_update_geometry,
    PLINTH_PT_update_geometry,
)


def register() -> None:
    """Register the staging Update Geometry prototype (idempotent)."""
    for cls in _staging_classes:
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    if not hasattr(bpy.types.Scene, "plinth_staging_update"):
        bpy.types.Scene.plinth_staging_update = bpy.props.PointerProperty(  # type: ignore[attr-defined]
            type=PLINTH_PG_staging_update,
        )


def unregister() -> None:
    """Unregister the staging Update Geometry prototype (idempotent)."""
    if hasattr(bpy.types.Scene, "plinth_staging_update"):
        try:
            del bpy.types.Scene.plinth_staging_update  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass
    for cls in reversed(_staging_classes):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)
