# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Staging prototype: part context menu and split-mode panel for Split Surfaces (Stage 07 §4).

Not imported by the add-on. ``PLINTH_MT_part_context`` is a real ``bpy.types.Menu`` appended
by ``register()`` to the 3D Viewport object context menu
(``VIEW3D_MT_object_context_menu``): Split Surfaces…, Update Geometry…, and the Material
(Link/Unlink), Labels (Copy/Paste) and Re-tessellate (Draft/Standard/High/Ultra/Custom…)
sub-menus, each item once. ``PLINTH_PT_split_mode`` is the small Object-tab panel shown only
while split mode is active: Split Angle, Picked Faces count and the Split / Done buttons.
Bind state to ``scene.plinth_staging_split``; see ``README.md``.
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

_MENU_APPENDED = False


class PLINTH_PG_staging_split(bpy.types.PropertyGroup):
    """Scene-level placeholder for the split-surface tool and part context menu."""

    plinth_target_part: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Part",
        description="Part key the modal Split Surfaces tool runs on (object['plinth_part_key'])",
        default="",
    )
    plinth_split_active: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Split Mode",
        description="Show the split-mode panel while the modal Split Surfaces tool is active",
        default=False,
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
    """Start the modal Split Surfaces tool on the clicked part (staging placeholder)"""

    bl_idname = "plinth.staging_split_surfaces"
    bl_label = "Split Surfaces\u2026"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Any) -> set[str]:
        group = context.scene.plinth_staging_split
        group.plinth_split_active = True
        self.report(
            {"INFO"},
            f"Staging placeholder: modal split tool on {group.plinth_target_part or 'part'} "
            f"at {math.degrees(group.plinth_split_angle):.0f}\u00b0 ",
        )
        return {"FINISHED"}


class PLINTH_OT_staging_split_apply(bpy.types.Operator):
    """Split the picked face regions into a new part (staging placeholder)"""

    bl_idname = "plinth.staging_split_apply"
    bl_label = "Split"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Any) -> set[str]:
        group = context.scene.plinth_staging_split
        self.report(
            {"INFO"},
            f"Staging placeholder: split {group.plinth_selected_faces} picked face(s) into a "
            "new part, one undo step",
        )
        return {"FINISHED"}


class PLINTH_OT_staging_split_done(bpy.types.Operator):
    """Close the split tool keeping the cuts; Esc cancels (staging placeholder)"""

    bl_idname = "plinth.staging_split_done"
    bl_label = "Done"

    def execute(self, context: Any) -> set[str]:
        group = context.scene.plinth_staging_split
        group.plinth_split_active = False
        group.plinth_selected_faces = 0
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


def draw_part_context_menu(layout: Any, context: Any) -> None:
    """Plinth entries of the part right-click menu (each item appears once)."""
    layout.operator(PLINTH_OT_staging_split_surfaces.bl_idname, icon="MESH_DATA")
    layout.operator(PLINTH_OT_staging_split_update_geometry.bl_idname, icon="FILE_REFRESH")
    layout.separator()
    layout.menu(PLINTH_MT_part_material.bl_idname, icon="MATERIAL")
    layout.menu(PLINTH_MT_part_labels.bl_idname, icon="IMAGE_DATA")
    layout.menu(PLINTH_MT_part_retessellate.bl_idname, icon="MOD_REMESH")


def draw_material_menu(layout: Any, context: Any) -> None:
    """Material submenu: Link / Unlink (Stage 06 §4)."""
    link = layout.operator(
        PLINTH_OT_staging_split_material.bl_idname, text="Link", icon="LINKED"
    )
    link.mode = "LINK"
    unlink = layout.operator(
        PLINTH_OT_staging_split_material.bl_idname, text="Unlink", icon="UNLINKED"
    )
    unlink.mode = "UNLINK"


def draw_labels_menu(layout: Any, context: Any) -> None:
    """Labels submenu: Copy / Paste (Stage 08 §3)."""
    copy = layout.operator(
        PLINTH_OT_staging_split_labels.bl_idname, text="Copy", icon="COPYDOWN"
    )
    copy.mode = "COPY"
    paste = layout.operator(
        PLINTH_OT_staging_split_labels.bl_idname, text="Paste", icon="PASTEDOWN"
    )
    paste.mode = "PASTE"


def draw_retessellate_menu(layout: Any, context: Any) -> None:
    """Re-tessellate submenu: quality choices sent to the worker (Stage 07 §1)."""
    for identifier, label, _description in _QUALITY_ITEMS:
        op = layout.operator(PLINTH_OT_staging_split_retessellate.bl_idname, text=label)
        op.quality = identifier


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


class PLINTH_MT_part_retessellate(bpy.types.Menu):
    """Part right-click > Re-tessellate submenu."""

    bl_idname = "PLINTH_MT_part_retessellate"
    bl_label = "Re-tessellate"

    def draw(self, context: Any) -> None:
        draw_retessellate_menu(self.layout, context)


class PLINTH_MT_part_context(bpy.types.Menu):
    """Part context menu appended to the 3D Viewport object context menu."""

    bl_idname = "PLINTH_MT_part_context"
    bl_label = "Part"

    def draw(self, context: Any) -> None:
        draw_part_context_menu(self.layout, context)


def _draw_object_context_menu(self: Any, context: Any) -> None:
    """Append the Plinth part submenu to the 3D Viewport object context menu."""
    self.layout.separator()
    self.layout.menu(PLINTH_MT_part_context.bl_idname, icon="OBJECT_DATA")


class PLINTH_PT_split_mode(bpy.types.Panel):
    """Object tab: split-tool controls, shown only while split mode is active."""

    bl_idname = "PLINTH_PT_split_mode"
    bl_label = "Split Surfaces"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "object"
    bl_order = -10

    @classmethod
    def poll(cls, context: Any) -> bool:
        group = getattr(context.scene, "plinth_staging_split", None)
        return bool(group is not None and group.plinth_split_active)

    def draw(self, context: Any) -> None:
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        group = context.scene.plinth_staging_split
        layout.label(
            text=f"Part: {group.plinth_target_part or 'none'}", icon="OBJECT_DATA"
        )
        layout.prop(group, "plinth_split_angle")
        row = layout.row()
        row.label(text="Picked Faces")
        sub = row.row()
        sub.alignment = "RIGHT"
        sub.label(text=str(group.plinth_selected_faces))
        row = layout.row(align=True)
        row.operator(PLINTH_OT_staging_split_apply.bl_idname, text="Split", icon="MESH_DATA")
        row.operator(PLINTH_OT_staging_split_done.bl_idname, text="Done", icon="CHECKMARK")


_staging_classes: tuple[type[Any], ...] = (
    PLINTH_PG_staging_split,
    PLINTH_OT_staging_split_surfaces,
    PLINTH_OT_staging_split_apply,
    PLINTH_OT_staging_split_done,
    PLINTH_OT_staging_split_retessellate,
    PLINTH_OT_staging_split_material,
    PLINTH_OT_staging_split_labels,
    PLINTH_OT_staging_split_update_geometry,
    PLINTH_MT_part_material,
    PLINTH_MT_part_labels,
    PLINTH_MT_part_retessellate,
    PLINTH_MT_part_context,
    PLINTH_PT_split_mode,
)


def register() -> None:
    """Register the staging part menu, split-mode panel and Scene property (idempotent)."""
    global _MENU_APPENDED
    for cls in _staging_classes:
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    if not hasattr(bpy.types.Scene, "plinth_staging_split"):
        bpy.types.Scene.plinth_staging_split = bpy.props.PointerProperty(  # type: ignore[attr-defined]
            type=PLINTH_PG_staging_split,
        )
    menu = getattr(bpy.types, "VIEW3D_MT_object_context_menu", None)
    if menu is not None and not _MENU_APPENDED:
        menu.append(_draw_object_context_menu)
        _MENU_APPENDED = True


def unregister() -> None:
    """Unregister the staging part menu, split-mode panel and Scene property (idempotent)."""
    global _MENU_APPENDED
    menu = getattr(bpy.types, "VIEW3D_MT_object_context_menu", None)
    if _MENU_APPENDED and menu is not None:
        try:
            menu.remove(_draw_object_context_menu)
        except Exception:  # noqa: BLE001
            pass
        _MENU_APPENDED = False
    if hasattr(bpy.types.Scene, "plinth_staging_split"):
        try:
            del bpy.types.Scene.plinth_staging_split  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass
    for cls in reversed(_staging_classes):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)
