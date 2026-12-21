# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Staging prototype: Labels panel for the Material tab (Stage 08, layout spec §2.4).

Not imported by the add-on. Bind it to ``scene.plinth_staging_labels``; every property
below is a placeholder whose real drop-in target is listed in ``README.md``.
"""

from __future__ import annotations

from typing import Any

import bpy

# Image preview icon ids for label thumbnails: injected by ``shot.py`` (or, later, the
# image preview cache). Keyed by image datablock name.
_STAGING_LABEL_ICONS: dict[str, int] = {}

# Prototype "Copy labels" clipboard (real target: WindowManager clipboard / part selection).
_CLIPBOARD: list[dict[str, Any]] = []

_PLACEMENT_ITEMS = (
    ("PLANAR", "Planar", "Project along the projector Empty's -Z axis (default)"),
    ("BOX", "Box", "Project along the nearest box axis of the projector"),
    ("CYLINDRICAL", "Cylindrical", "Wrap around the projector's Z axis"),
    ("SPHERICAL", "Spherical", "Wrap around the projector origin"),
    ("UV", "UV", "Use the mesh UV map when Stage 02 provided one"),
)


def set_staging_label_icons(icons: dict[str, int]) -> None:
    """Supply preview icon ids for label thumbnails (staging helper)."""
    _STAGING_LABEL_ICONS.clear()
    _STAGING_LABEL_ICONS.update(icons)


class PLINTH_PG_staging_label(bpy.types.PropertyGroup):
    """One label in a finish's ordered label stack (Stage 08 §1)."""

    plinth_name: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Label",
        description="Label name in the finish's label stack",
        default="Label",
    )
    plinth_image: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Image",
        description=(
            "Shared image datablock name (bpy.data.images; loaded via "
            "bpy_extras.image_utils.load_image, never duplicated)"
        ),
        default="",
    )
    plinth_projector: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Projector",
        description=(
            "Projector Empty (parented to the part, hidden from the scene tree; its "
            "transform is the label placement)"
        ),
        default="",
    )
    plinth_placement: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Placement",
        description="Projection mode (Texture Coordinate Object -> Mapping -> Image Texture)",
        items=_PLACEMENT_ITEMS,
        default="PLANAR",
    )
    plinth_size_mm: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Size",
        description="Label width in millimetres (stored in metres, shown in mm)",
        unit="LENGTH",
        min=0.0001,
        max=10.0,
        soft_min=0.001,
        soft_max=0.5,
        default=0.04,
    )
    plinth_aspect_lock: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Lock Aspect",
        description="Keep the image's pixel aspect ratio when resizing in mm",
        default=True,
    )
    plinth_opacity: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Opacity",
        description="Label alpha multiplier mixed into base colour, roughness and normal",
        subtype="PERCENTAGE",
        precision=0,
        min=0.0,
        max=100.0,
        default=100.0,
    )
    plinth_gloss: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Gloss",
        description="Label gloss (remaps the finish roughness under the label alpha)",
        subtype="PERCENTAGE",
        precision=0,
        min=0.0,
        max=100.0,
        default=60.0,
    )
    plinth_metallic: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Metallic",
        description="Metallic foil amount (blends Principled metallic under the label)",
        subtype="PERCENTAGE",
        precision=0,
        min=0.0,
        max=100.0,
        default=0.0,
    )
    plinth_emboss: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Emboss (mm)",
        description="Bump / emboss height in millimetres (0-1 mm), fed into the finish normal chain",
        subtype="FACTOR",
        min=0.0,
        max=1.0,
        default=0.15,
    )
    plinth_tint: bpy.props.FloatVectorProperty(  # type: ignore[valid-type]
        name="Tint",
        description="Multiplied into the label image colour",
        subtype="COLOR",
        size=3,
        min=0.0,
        max=1.0,
        default=(1.0, 1.0, 1.0),
    )
    plinth_face_mask: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Face Mask",
        description=(
            "Restrict to picked B-rep face IDs (object attribute plinth_face_id); "
            "comma-separated, empty = no mask. Edited with Pick Faces, shown as a count"
        ),
        default="",
    )


def _face_mask_count_text(mask: str) -> str:
    """Format the number of picked face IDs stored in the mask for the UI."""
    count = len([part for part in mask.split(",") if part.strip()])
    if count == 0:
        return "All faces"
    return f"{count} face" if count == 1 else f"{count} faces"


class PLINTH_PG_staging_labels(bpy.types.PropertyGroup):
    """Scene-level placeholder for the Labels prototype (``scene.plinth_staging_labels``)."""

    plinth_labels: bpy.props.CollectionProperty(  # type: ignore[valid-type]
        type=PLINTH_PG_staging_label,
    )
    plinth_active_index: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Active Label",
        default=0,
    )


class PLINTH_UL_labels(bpy.types.UIList):
    """Ordered label stack: thumbnail, label name and width in mm."""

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
        icon_id = _STAGING_LABEL_ICONS.get(item.plinth_image)
        if icon_id:
            row.template_icon(icon_value=icon_id, scale=1.0)
        else:
            row.label(icon="IMAGE_DATA")
        row.label(text=item.plinth_name)
        size = row.row()
        size.alignment = "RIGHT"
        size.label(text=f"{item.plinth_size_mm * 1000.0:.0f} mm")


class PLINTH_OT_staging_labels_add(bpy.types.Operator):
    """Add a label to the finish's label stack (staging placeholder)"""

    bl_idname = "plinth.staging_labels_add"
    bl_label = "Add Label"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Any) -> set[str]:
        group = context.scene.plinth_staging_labels
        label = group.plinth_labels.add()
        label.plinth_name = f"Label {len(group.plinth_labels)}"
        group.plinth_active_index = len(group.plinth_labels) - 1
        return {"FINISHED"}


class PLINTH_OT_staging_labels_delete(bpy.types.Operator):
    """Remove the active label from the stack (staging placeholder)"""

    bl_idname = "plinth.staging_labels_delete"
    bl_label = "Remove Label"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Any) -> set[str]:
        group = context.scene.plinth_staging_labels
        if group.plinth_labels and 0 <= group.plinth_active_index < len(group.plinth_labels):
            group.plinth_labels.remove(group.plinth_active_index)
            group.plinth_active_index = min(
                group.plinth_active_index, max(0, len(group.plinth_labels) - 1)
            )
        return {"FINISHED"}


class PLINTH_OT_staging_labels_copy(bpy.types.Operator):
    """Copy the active label's stack entry (right-click > Copy labels, staging placeholder)"""

    bl_idname = "plinth.staging_labels_copy"
    bl_label = "Copy Labels"

    def execute(self, context: Any) -> set[str]:
        group = context.scene.plinth_staging_labels
        if not group.plinth_labels:
            return {"CANCELLED"}
        index = min(max(group.plinth_active_index, 0), len(group.plinth_labels) - 1)
        item = group.plinth_labels[index]
        _CLIPBOARD.clear()
        _CLIPBOARD.append(
            {
                "name": item.plinth_name,
                "image": item.plinth_image,
                "placement": item.plinth_placement,
                "size_mm": item.plinth_size_mm,
                "aspect_lock": item.plinth_aspect_lock,
                "opacity": item.plinth_opacity,
                "gloss": item.plinth_gloss,
                "metallic": item.plinth_metallic,
                "emboss": item.plinth_emboss,
                "tint": tuple(item.plinth_tint),
                "face_mask": item.plinth_face_mask,
            }
        )
        self.report({"INFO"}, "Staging placeholder: label copied (shared image, not duplicated)")
        return {"FINISHED"}


class PLINTH_OT_staging_labels_paste(bpy.types.Operator):
    """Paste copied labels onto the target part (right-click > Paste labels, staging placeholder)"""

    bl_idname = "plinth.staging_labels_paste"
    bl_label = "Paste Labels"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Any) -> set[str]:
        group = context.scene.plinth_staging_labels
        if not _CLIPBOARD:
            self.report({"INFO"}, "Staging placeholder: nothing to paste")
            return {"CANCELLED"}
        for entry in _CLIPBOARD:
            label = group.plinth_labels.add()
            label.plinth_name = entry["name"]
            label.plinth_image = entry["image"]
            label.plinth_placement = entry["placement"]
            label.plinth_size_mm = entry["size_mm"]
            label.plinth_aspect_lock = entry["aspect_lock"]
            label.plinth_opacity = entry["opacity"]
            label.plinth_gloss = entry["gloss"]
            label.plinth_metallic = entry["metallic"]
            label.plinth_emboss = entry["emboss"]
            label.plinth_tint = entry["tint"]
            label.plinth_face_mask = entry["face_mask"]
        group.plinth_active_index = len(group.plinth_labels) - 1
        self.report({"INFO"}, "Staging placeholder: labels pasted, re-anchored to nearest faces")
        return {"FINISHED"}


class PLINTH_OT_staging_labels_move(bpy.types.Operator):
    """Reorder the active label in the stack (staging placeholder)"""

    bl_idname = "plinth.staging_labels_move"
    bl_label = "Move Label"
    bl_options = {"REGISTER", "UNDO"}

    direction: bpy.props.EnumProperty(  # type: ignore[valid-type]
        items=(("UP", "Up", ""), ("DOWN", "Down", "")),
    )

    def execute(self, context: Any) -> set[str]:
        group = context.scene.plinth_staging_labels
        labels = group.plinth_labels
        index = group.plinth_active_index
        target = index - 1 if self.direction == "UP" else index + 1
        if 0 <= index < len(labels) and 0 <= target < len(labels):
            labels.move(index, target)
            group.plinth_active_index = target
        return {"FINISHED"}


class PLINTH_OT_staging_labels_restrict_faces(bpy.types.Operator):
    """Pick faces to restrict the active label to (staging placeholder)"""

    bl_idname = "plinth.staging_labels_restrict_faces"
    bl_label = "Pick Faces"

    def execute(self, context: Any) -> set[str]:
        self.report(
            {"INFO"},
            "Staging placeholder: click faces to toggle plinth_face_id mask entries (Stage 08)",
        )
        return {"FINISHED"}


class PLINTH_PT_labels(bpy.types.Panel):
    """Material tab: label stack and the active label's properties."""

    bl_idname = "PLINTH_PT_labels"
    bl_label = "Labels"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "material"
    # Staging prototype: keep the panel at the top of the Material tab for the screenshot.
    bl_order = -10

    def draw(self, context: Any) -> None:
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        group = context.scene.plinth_staging_labels
        labels = group.plinth_labels

        row = layout.row()
        row.template_list(
            "PLINTH_UL_labels",
            "",
            group,
            "plinth_labels",
            group,
            "plinth_active_index",
            rows=2,
        )
        col = row.column(align=True)
        col.operator(PLINTH_OT_staging_labels_add.bl_idname, text="", icon="ADD")
        col.operator(PLINTH_OT_staging_labels_copy.bl_idname, text="", icon="COPYDOWN")
        col.operator(PLINTH_OT_staging_labels_paste.bl_idname, text="", icon="PASTEDOWN")
        col.operator(PLINTH_OT_staging_labels_delete.bl_idname, text="", icon="TRASH")
        move_up = col.operator(PLINTH_OT_staging_labels_move.bl_idname, text="", icon="TRIA_UP")
        move_up.direction = "UP"
        move_down = col.operator(PLINTH_OT_staging_labels_move.bl_idname, text="", icon="TRIA_DOWN")
        move_down.direction = "DOWN"

        if not labels:
            layout.label(text="Drop a label image onto a part", icon="INFO")
            return

        index = min(max(group.plinth_active_index, 0), len(labels) - 1)
        label = labels[index]
        layout.prop(label, "plinth_image")
        layout.prop(label, "plinth_projector")
        layout.prop(label, "plinth_placement")
        layout.prop(label, "plinth_size_mm", text="Size")
        layout.prop(label, "plinth_aspect_lock")
        layout.prop(label, "plinth_opacity")
        layout.prop(label, "plinth_gloss")
        layout.prop(label, "plinth_metallic")
        layout.prop(label, "plinth_emboss")
        layout.prop(label, "plinth_tint")
        row = layout.row()
        row.label(text="Face Mask")
        row.label(text=_face_mask_count_text(label.plinth_face_mask))
        row = layout.row()
        row.operator(
            PLINTH_OT_staging_labels_restrict_faces.bl_idname, text="Pick Faces", icon="FACESEL"
        )


_staging_classes: tuple[type[Any], ...] = (
    PLINTH_PG_staging_label,
    PLINTH_PG_staging_labels,
    PLINTH_UL_labels,
    PLINTH_OT_staging_labels_add,
    PLINTH_OT_staging_labels_delete,
    PLINTH_OT_staging_labels_copy,
    PLINTH_OT_staging_labels_paste,
    PLINTH_OT_staging_labels_move,
    PLINTH_OT_staging_labels_restrict_faces,
    PLINTH_PT_labels,
)


def register() -> None:
    """Register the staging Labels panel and its placeholder Scene property (idempotent)."""
    for cls in _staging_classes:
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    if not hasattr(bpy.types.Scene, "plinth_staging_labels"):
        bpy.types.Scene.plinth_staging_labels = bpy.props.PointerProperty(  # type: ignore[attr-defined]
            type=PLINTH_PG_staging_labels,
        )


def unregister() -> None:
    """Unregister the staging Labels panel and detach its Scene property (idempotent)."""
    if hasattr(bpy.types.Scene, "plinth_staging_labels"):
        try:
            del bpy.types.Scene.plinth_staging_labels  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass
    for cls in reversed(_staging_classes):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)
