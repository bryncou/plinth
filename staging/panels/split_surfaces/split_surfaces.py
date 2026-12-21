# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Staging prototype: part context-menu entries for Split Surfaces (Stage 07 §4).

Not imported by the add-on. The drop-in UX lives in the Outliner and viewport right-click
menus on a part: these ``Menu`` draw functions are the prototype. Blender menus are
separate popup windows that ``screen.screenshot_area`` does not capture, so the companion
``PLINTH_PT_part_menu_preview`` panel renders the very same draw functions in the Object
tab for the staging screenshot. Bind state to ``scene.plinth_staging_split``.
"""

from __future__ import annotations

import math
from typing import Any

import bpy

_QUALITY_ITEMS = (
    ("DRAFT", "Draft", "Coarse tessellation for previews"),
    ("STANDARD", "Standard", "Default CAD tessellation quality"),
    ("HIGH", "High", "Finer tessellation for close-ups"),
    ("ULTRA", "Ultra", "Finest tessellation; slowest"),
    ("CUSTOM", "Custom\u2026", "Ask the worker for a custom quality"),
)


class PLINTH_PG_staging_split(bpy.types.PropertyGroup):
    """Scene-level placeholder for the split-surface tool and part menus."""

    plinth_target_part: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Part",
        description="Part key the modal Split Surfaces tool runs on (object['plinth_part_key'])",
        default="",
    )
    plinth_split_angle: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Split Angle",
        description=(
            "Grow the selected region while the angle to neighbouring faces stays under "
            "this value (B-rep faces preferred, mesh flood fill fallback)"
        ),
        unit="ROTATION",
        min=math.radians(1.0),
        max=math.radians(89.0),
        soft_min=math.radians(10.0),
        soft_max=math.radians(60.0),
        default=math.radians(30.0),
    )
    plinth_selected_faces: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Picked Faces",
        description="Faces picked for the next Split (adds regions on Shift-click)",
        default=0,
        min=0,
    )
    plinth_retessellate_quality: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Re-tessellate Quality",
        description="Quality sent to the worker when re-meshing from plinth_brep_path",
        items=_QUALITY_ITEMS,
        default="STANDARD",
    )


class PLINTH_OT_staging_split_surfaces(bpy.types.Operator):
    """Split the picked face regions into a new part (staging placeholder)"""

    bl_idname = "plinth.staging_split_surfaces"
    bl_label = "Split Surfaces\u2026"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Any) -> set[str]:
        group = context.scene.plinth_staging_split
        self.report(
            {"INFO"},
            f"Staging placeholder: modal split tool on {group.plinth_target_part or 'part'} "
            f"at {math.degrees(group.plinth_split_angle):.0f}\u00b0 ",
        )
        return {"FINISHED"}


class PLINTH_OT_staging_split_done(bpy.types.Operator):
    """Close the split tool keeping the cuts; Esc cancels (staging placeholder)"""

    bl_idname = "plinth.staging_split_done"
    bl_label = "Done"

    def execute(self, context: Any) -> set[str]:
        self.report({"INFO"}, "Staging placeholder: split tool closed, one undo step per Split")
        return {"FINISHED"}


class PLINTH_OT_staging_split_retessellate(bpy.types.Operator):
    """Re-mesh selected parts from plinth_brep_path at the chosen quality (staging placeholder)"""

    bl_idname = "plinth.staging_split_retessellate"
    bl_label = "Re-tessellate"
    bl_options = {"REGISTER", "UNDO"}

    quality: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Quality",
        items=_QUALITY_ITEMS,
        default="STANDARD",
    )

    def execute(self, context: Any) -> set[str]:
        self.report(
            {"INFO"},
            f"Staging placeholder: re-tessellate at {self.quality} quality, swap mesh in place",
        )
        return {"FINISHED"}


class PLINTH_OT_staging_split_material(bpy.types.Operator):
    """Link or unlink material slots on the selected parts (Stage 06 §4, staging placeholder)"""

    bl_idname = "plinth.staging_split_material"
    bl_label = "Material"
    bl_options = {"REGISTER", "UNDO"}

    mode: bpy.props.EnumProperty(  # type: ignore[valid-type]
        items=(("LINK", "Link", ""), ("UNLINK", "Unlink", "")),
    )

    def execute(self, context: Any) -> set[str]:
        verb = "Unlink (material.copy() per part)" if self.mode == "UNLINK" else "Link"
        self.report({"INFO"}, f"Staging placeholder: Material > {verb}")
        return {"FINISHED"}


class PLINTH_OT_staging_split_labels(bpy.types.Operator):
    """Copy or paste labels on the picked parts (Stage 08 §3, staging placeholder)"""

    bl_idname = "plinth.staging_split_labels"
    bl_label = "Labels"
    bl_options = {"REGISTER", "UNDO"}

    mode: bpy.props.EnumProperty(  # type: ignore[valid-type]
        items=(("COPY", "Copy", ""), ("PASTE", "Paste", "")),
    )

    def execute(self, context: Any) -> set[str]:
        self.report({"INFO"}, f"Staging placeholder: Labels > {self.mode.title()} labels")
        return {"FINISHED"}


class PLINTH_OT_staging_split_update_geometry(bpy.types.Operator):
    """Open the Update Geometry review dialog (staging placeholder)"""

    bl_idname = "plinth.staging_split_update_geometry"
    bl_label = "Update Geometry\u2026"

    def execute(self, context: Any) -> set[str]:
        self.report({"INFO"}, "Staging placeholder: Update Geometry review dialog (Stage 07 §2)")
        return {"FINISHED"}


def draw_part_menu(layout: Any, context: Any) -> None:
    """Entries of the part right-click menu (shared by the Menu and preview panel)."""
    layout.operator(PLINTH_OT_staging_split_surfaces.bl_idname, icon="MESH_DATA")
    layout.separator()
    layout.menu(PLINTH_MT_part_re_tessellate.bl_idname, icon="MOD_REMESH")
    layout.menu(PLINTH_MT_part_material.bl_idname, icon="MATERIAL")
    layout.menu(PLINTH_MT_part_labels.bl_idname, icon="IMAGE_DATA")
    layout.separator()
    layout.operator(PLINTH_OT_staging_split_update_geometry.bl_idname, icon="FILE_REFRESH")


def draw_material_menu(layout: Any, context: Any) -> None:
    """Material submenu: Link / Unlink (Stage 06 §4)."""
    unlink = layout.operator(PLINTH_OT_staging_split_material.bl_idname, text="Unlink")
    unlink.mode = "UNLINK"
    link = layout.operator(PLINTH_OT_staging_split_material.bl_idname, text="Link")
    link.mode = "LINK"


def draw_labels_menu(layout: Any, context: Any) -> None:
    """Labels submenu: Copy labels / Paste labels (Stage 08 §3)."""
    copy = layout.operator(PLINTH_OT_staging_split_labels.bl_idname, text="Copy Labels")
    copy.mode = "COPY"
    paste = layout.operator(PLINTH_OT_staging_split_labels.bl_idname, text="Paste Labels")
    paste.mode = "PASTE"


def draw_retessellate_menu(layout: Any, context: Any) -> None:
    """Re-tessellate submenu: quality choices sent to the worker (Stage 07 §1)."""
    for identifier, label, description in _QUALITY_ITEMS:
        op = layout.operator(PLINTH_OT_staging_split_retessellate.bl_idname, text=label)
        op.quality = identifier


class PLINTH_MT_part_re_tessellate(bpy.types.Menu):
    """Part right-click > Re-tessellate submenu."""

    bl_idname = "PLINTH_MT_part_re_tessellate"
    bl_label = "Re-tessellate"

    def draw(self, context: Any) -> None:
        draw_retessellate_menu(self.layout, context)


class PLINTH_MT_part_material(bpy.types.Menu):
    """Part right-click > Material submenu."""

    bl_idname = "PLINTH_MT_part_material"
    bl_label = "Material"

    def draw(self, context: Any) -> None:
        draw_material_menu(self.layout, context)


class PLINTH_MT_part_labels(bpy.types.Menu):
    """Part right-click > Labels submenu."""

    bl_idname = "PLINTH_MT_part_labels"
    bl_label = "Labels"

    def draw(self, context: Any) -> None:
        draw_labels_menu(self.layout, context)


class PLINTH_MT_part_menu(bpy.types.Menu):
    """Part right-click menu: Split Surfaces, Re-tessellate, Material, Labels, Update."""

    bl_idname = "PLINTH_MT_part_menu"
    bl_label = "Part"

    def draw(self, context: Any) -> None:
        draw_part_menu(self.layout, context)


class PLINTH_PT_part_menu_preview(bpy.types.Panel):
    """Object tab: screenshot preview of the part right-click Menu draw functions."""

    bl_idname = "PLINTH_PT_part_menu_preview"
    bl_label = "Part Menu (Split Surfaces)"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "object"
    bl_order = -10

    def draw(self, context: Any) -> None:
        layout = self.layout
        group = context.scene.plinth_staging_split
        layout.use_property_split = True
        layout.use_property_decorate = False

        layout.label(
            text=f"Right-click part: {group.plinth_target_part or 'none'}",
            icon="OBJECT_DATA",
        )
        col = layout.column(align=True)
        col.use_property_split = False
        draw_part_menu(col, context)

        layout.use_property_split = True
        layout.prop(group, "plinth_split_angle")
        layout.prop(group, "plinth_selected_faces")
        row = layout.row(align=True)
        row.operator(PLINTH_OT_staging_split_surfaces.bl_idname, text="Split", icon="MESH_DATA")
        row.operator(PLINTH_OT_staging_split_done.bl_idname, text="Done", icon="CHECKMARK")

        # Submenus expanded so the screenshot documents every entry.
        for title, draw_fn in (
            ("Material \u25b8", draw_material_menu),
            ("Labels \u25b8", draw_labels_menu),
            ("Re-tessellate \u25b8", draw_retessellate_menu),
        ):
            box = layout.box()
            box.label(text=title)
            sub = box.column(align=True)
            sub.use_property_split = False
            sub.scale_y = 0.9
            draw_fn(sub, context)


_staging_classes: tuple[type[Any], ...] = (
    PLINTH_PG_staging_split,
    PLINTH_OT_staging_split_surfaces,
    PLINTH_OT_staging_split_done,
    PLINTH_OT_staging_split_retessellate,
    PLINTH_OT_staging_split_material,
    PLINTH_OT_staging_split_labels,
    PLINTH_OT_staging_split_update_geometry,
    PLINTH_MT_part_re_tessellate,
    PLINTH_MT_part_material,
    PLINTH_MT_part_labels,
    PLINTH_MT_part_menu,
    PLINTH_PT_part_menu_preview,
)


def register() -> None:
    """Register the staging part menus and preview panel (idempotent)."""
    for cls in _staging_classes:
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    if not hasattr(bpy.types.Scene, "plinth_staging_split"):
        bpy.types.Scene.plinth_staging_split = bpy.props.PointerProperty(  # type: ignore[attr-defined]
            type=PLINTH_PG_staging_split,
        )


def unregister() -> None:
    """Unregister the staging part menus and preview panel (idempotent)."""
    if hasattr(bpy.types.Scene, "plinth_staging_split"):
        try:
            del bpy.types.Scene.plinth_staging_split  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass
    for cls in reversed(_staging_classes):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)
