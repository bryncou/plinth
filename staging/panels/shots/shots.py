# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Staging prototype: Shots panel for the Camera tab (Stage 06 §2, layout spec §2.4/§5.3).

Not imported by the add-on. Bind it to ``scene.plinth_staging_shots``; every property
below is a placeholder whose real drop-in target is listed in ``README.md``.
"""

from __future__ import annotations

import math
from typing import Any

import bpy

# Preview icon ids for the thumbnail column: injected by ``shot.py`` (or, later, by the
# real shot thumbnail cache). Keyed by shot name.
_STAGING_PREVIEW_ICONS: dict[str, int] = {}

_ASPECT_ITEMS = (
    ("CUSTOM", "Custom", "Custom output width and height"),
    ("1_1", "1:1", "Square output"),
    ("4_5", "4:5", "Portrait 4:5 output"),
    ("16_9", "16:9", "Widescreen 16:9 output"),
    ("3_2", "3:2", "Classic 3:2 output"),
    ("A_PORTRAIT", "A-series Portrait", "A-series paper, portrait"),
    ("A_LANDSCAPE", "A-series Landscape", "A-series paper, landscape"),
)

_VIEW_TRANSFORM_ITEMS = (
    ("AGX", "AgX", "Blender's AgX view transform"),
    ("KHRONOS_PBR_NEUTRAL", "Khronos PBR Neutral", "Plinth's default view transform"),
    ("STANDARD", "Standard", "Standard sRGB view transform"),
    ("FILMIC", "Filmic", "Filmic view transform"),
)


def set_staging_preview_icons(icons: dict[str, int]) -> None:
    """Supply preview icon ids for the shot thumbnail slot (staging helper)."""
    _STAGING_PREVIEW_ICONS.clear()
    _STAGING_PREVIEW_ICONS.update(icons)


class PLINTH_PG_staging_shot(bpy.types.PropertyGroup):
    """One placeholder Shot: camera, output and captured state (Stage 06 §2)."""

    plinth_name: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Name",
        description="Shot name (stored as plinth metadata)",
        default="Shot",
    )
    plinth_camera: bpy.props.PointerProperty(  # type: ignore[valid-type]
        name="Camera",
        description="Camera object in the 'Plinth Shots' collection",
        type=bpy.types.Object,
    )
    plinth_variant: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Variant",
        description="Variant rendered with this Shot, or 'Current' for the active Variant",
        default="Current",
    )

    # Camera: orbit pose around the Camera Target empty (layout spec §5.3).
    plinth_distance: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Distance",
        description="Distance from the Camera Target empty (camera local Z)",
        unit="LENGTH",
        min=0.0,
        max=1000.0,
        soft_min=0.1,
        soft_max=10.0,
        default=1.2,
    )
    plinth_azimuth: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Azimuth",
        description="Orbit around the Camera Target (empty Z rotation)",
        unit="ROTATION",
        min=-2.0 * math.pi,
        max=2.0 * math.pi,
        soft_min=0.0,
        soft_max=2.0 * math.pi,
        default=math.radians(30.0),
    )
    plinth_inclination: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Inclination",
        description="Height of the camera above the Camera Target (empty X rotation)",
        unit="ROTATION",
        min=math.radians(-90.0),
        max=math.radians(90.0),
        soft_min=math.radians(-90.0),
        soft_max=math.radians(90.0),
        default=math.radians(12.0),
    )
    plinth_twist: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Twist",
        description="Camera roll around its forward axis",
        unit="ROTATION",
        min=-math.pi,
        max=math.pi,
        soft_min=-math.pi,
        soft_max=math.pi,
        default=0.0,
    )
    plinth_lens: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Focal Length",
        description="Lens focal length in mm (camera.data.lens)",
        unit="CAMERA",
        min=1.0,
        max=10000.0,
        soft_min=1.0,
        soft_max=300.0,
        default=55.0,
        precision=1,
    )
    plinth_shift_x: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Shift X",
        description="Horizontal lens shift (camera.data.shift_x)",
        min=-2.0,
        max=2.0,
        soft_min=-2.0,
        soft_max=2.0,
        default=0.0,
        precision=3,
    )
    plinth_shift_y: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Shift Y",
        description="Vertical lens shift (camera.data.shift_y)",
        min=-2.0,
        max=2.0,
        soft_min=-2.0,
        soft_max=2.0,
        default=0.0,
        precision=3,
    )
    plinth_use_dof: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Depth of Field",
        description="Depth of Field state captured by this Shot (camera.data.dof.use_dof)",
        default=True,
    )
    plinth_fstop: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="f-stop",
        description="Aperture f-stop (camera.data.dof.aperture_fstop)",
        min=0.0,
        max=1000.0,
        soft_min=0.1,
        soft_max=128.0,
        default=2.8,
        precision=1,
    )
    plinth_focus_distance: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Focus Distance",
        description="Focus distance (camera.data.dof.focus_distance)",
        unit="LENGTH",
        min=0.0,
        max=1000.0,
        soft_min=0.0,
        soft_max=10.0,
        default=0.9,
    )

    # Output resolution (Stage 06 §2; layout spec §5.4).
    plinth_aspect: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Aspect",
        description="Output aspect preset (Stage 06 §1 frame presets)",
        items=_ASPECT_ITEMS,
        default="16_9",
    )
    plinth_resolution_x: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Width",
        description="Output width in pixels (render.resolution_x)",
        min=4,
        max=65536,
        soft_min=64,
        soft_max=16384,
        default=1920,
    )
    plinth_resolution_y: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Height",
        description="Output height in pixels (render.resolution_y)",
        min=4,
        max=65536,
        soft_min=64,
        soft_max=16384,
        default=1080,
    )
    plinth_resolution_percentage: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Scale",
        description="Resolution percentage (render.resolution_percentage)",
        subtype="PERCENTAGE",
        min=1,
        max=32767,
        soft_min=1,
        soft_max=100,
        default=100,
    )

    # Captured state restored when the Shot is applied (Stage 06 §2).
    plinth_lighting_preset: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Lighting Preset",
        description="Stage 05 lighting preset/rig captured by this Shot",
        default="Studio",
    )
    plinth_backdrop_rotation: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Backdrop Rotation",
        description="Backdrop rotation (Plinth Environment Mapping node Z rotation)",
        unit="ROTATION",
        min=-2.0 * math.pi,
        max=2.0 * math.pi,
        soft_min=-math.pi,
        soft_max=math.pi,
        default=0.0,
    )
    plinth_exposure: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Exposure",
        description="Exposure in EV (view_settings.exposure)",
        subtype="FACTOR",
        min=-32.0,
        max=32.0,
        soft_min=-10.0,
        soft_max=10.0,
        default=0.0,
    )
    plinth_white_balance_temperature: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="White Balance",
        description="White balance temperature in K (view_settings.white_balance_temperature)",
        unit="COLOR_TEMPERATURE",
        min=1800.0,
        max=100000.0,
        soft_min=2000.0,
        soft_max=11000.0,
        default=6500.0,
        precision=0,
    )
    plinth_view_transform: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="View Transform",
        description="Colour management view transform captured by this Shot",
        items=_VIEW_TRANSFORM_ITEMS,
        default="KHRONOS_PBR_NEUTRAL",
    )
    plinth_image_style: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Image Style",
        description="Saved image style (Stage 10 stub; 'None' when unused)",
        default="None",
    )


class PLINTH_PG_staging_shots(bpy.types.PropertyGroup):
    """Scene-level placeholder list for the Shots prototype (``scene.plinth_staging_shots``)."""

    plinth_shots: bpy.props.CollectionProperty(  # type: ignore[valid-type]
        name="Shots",
        type=PLINTH_PG_staging_shot,
    )
    plinth_active_index: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Active Shot",
        default=0,
        min=0,
    )


class PLINTH_UL_shots(bpy.types.UIList):
    """Shots list rows: thumbnail slot, editable name and output resolution."""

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
        preview_id = _STAGING_PREVIEW_ICONS.get(item.plinth_name)
        if preview_id:
            row.template_icon(icon_value=preview_id, scale=1.0)
        else:
            row.label(icon="CAMERA_DATA")
        row.prop(item, "plinth_name", text="", emboss=False)
        sub = row.row()
        sub.alignment = "RIGHT"
        sub.label(text=f"{item.plinth_resolution_x} \u00d7 {item.plinth_resolution_y}")


def _copy_shot(source: Any, target: Any) -> None:
    """Copy the placeholder shot fields (staging list helper)."""
    for prop in source.bl_rna.properties:
        identifier = prop.identifier
        if identifier in {"rna_type", "name"} or not prop.is_runtime:
            continue
        try:
            setattr(target, identifier, getattr(source, identifier))
        except (AttributeError, TypeError, ValueError):
            pass


class PLINTH_OT_staging_shots_add(bpy.types.Operator):
    """Add a Shot from the current view (staging placeholder)"""

    bl_idname = "plinth.staging_shots_add"
    bl_label = "Add Shot"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Any) -> set[str]:
        group = context.scene.plinth_staging_shots
        shot = group.plinth_shots.add()
        shot.plinth_name = f"Shot {len(group.plinth_shots)}"
        shot.plinth_camera = context.scene.camera
        group.plinth_active_index = len(group.plinth_shots) - 1
        self.report({"INFO"}, "Staging placeholder: Shot added from the current view")
        return {"FINISHED"}


class PLINTH_OT_staging_shots_duplicate(bpy.types.Operator):
    """Duplicate the active Shot (staging placeholder)"""

    bl_idname = "plinth.staging_shots_duplicate"
    bl_label = "Duplicate Shot"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Any) -> set[str]:
        group = context.scene.plinth_staging_shots
        if not group.plinth_shots:
            return {"CANCELLED"}
        index = min(max(group.plinth_active_index, 0), len(group.plinth_shots) - 1)
        source = group.plinth_shots[index]
        shot = group.plinth_shots.add()
        _copy_shot(source, shot)
        shot.plinth_name = f"{source.plinth_name} Copy"
        group.plinth_shots.move(len(group.plinth_shots) - 1, index + 1)
        group.plinth_active_index = index + 1
        return {"FINISHED"}


class PLINTH_OT_staging_shots_update(bpy.types.Operator):
    """Recapture the current scene state into the active Shot (staging placeholder)"""

    bl_idname = "plinth.staging_shots_update"
    bl_label = "Update Shot from Current"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Any) -> set[str]:
        self.report({"INFO"}, "Staging placeholder: recaptures the current state into the Shot")
        return {"FINISHED"}


class PLINTH_OT_staging_shots_delete(bpy.types.Operator):
    """Delete the active Shot (staging placeholder)"""

    bl_idname = "plinth.staging_shots_delete"
    bl_label = "Delete Shot"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Any) -> set[str]:
        group = context.scene.plinth_staging_shots
        if not group.plinth_shots:
            return {"CANCELLED"}
        index = min(max(group.plinth_active_index, 0), len(group.plinth_shots) - 1)
        group.plinth_shots.remove(index)
        group.plinth_active_index = max(0, min(index, len(group.plinth_shots) - 1))
        return {"FINISHED"}


class PLINTH_OT_staging_shots_move(bpy.types.Operator):
    """Move the active Shot up or down in the list (staging placeholder)"""

    bl_idname = "plinth.staging_shots_move"
    bl_label = "Move Shot"
    bl_options = {"REGISTER", "UNDO"}

    direction: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Direction",
        items=(("UP", "Up", ""), ("DOWN", "Down", "")),
        default="UP",
    )

    def execute(self, context: Any) -> set[str]:
        group = context.scene.plinth_staging_shots
        count = len(group.plinth_shots)
        index = group.plinth_active_index
        target = index - 1 if self.direction == "UP" else index + 1
        if not (0 <= index < count and 0 <= target < count):
            return {"CANCELLED"}
        group.plinth_shots.move(index, target)
        group.plinth_active_index = target
        return {"FINISHED"}


class PLINTH_PT_shots(bpy.types.Panel):
    """Camera tab: Shots list with per-shot camera, output and captured state."""

    bl_idname = "PLINTH_PT_shots"
    bl_label = "Shots"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "data"
    # Staging prototype: keep the panel at the top of the Camera tab for the screenshot.
    bl_order = -10

    def draw(self, context: Any) -> None:
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        group = context.scene.plinth_staging_shots
        shots = group.plinth_shots

        row = layout.row()
        row.template_list(
            "PLINTH_UL_shots",
            "",
            group,
            "plinth_shots",
            group,
            "plinth_active_index",
            rows=3,
        )
        col = row.column(align=True)
        col.operator(PLINTH_OT_staging_shots_add.bl_idname, text="", icon="ADD")
        col.operator(PLINTH_OT_staging_shots_duplicate.bl_idname, text="", icon="DUPLICATE")
        col.operator(PLINTH_OT_staging_shots_update.bl_idname, text="", icon="FILE_REFRESH")
        col.operator(PLINTH_OT_staging_shots_delete.bl_idname, text="", icon="TRASH")
        move_up = col.operator(PLINTH_OT_staging_shots_move.bl_idname, text="", icon="TRIA_UP")
        move_up.direction = "UP"
        move_down = col.operator(PLINTH_OT_staging_shots_move.bl_idname, text="", icon="TRIA_DOWN")
        move_down.direction = "DOWN"

        if not shots:
            layout.label(text="Use + to add a Shot from the current view", icon="INFO")
            return

        index = min(max(group.plinth_active_index, 0), len(shots) - 1)
        shot = shots[index]
        layout.prop(shot, "plinth_variant")

        header, panel = layout.panel("plinth_staging_shot_camera", default_closed=False)
        header.label(text="Camera")
        if panel:
            panel.use_property_split = True
            panel.use_property_decorate = False
            panel.prop(shot, "plinth_camera")
            panel.prop(shot, "plinth_lens")
            panel.prop(shot, "plinth_use_dof")
            sub = panel.column(align=True)
            sub.active = shot.plinth_use_dof
            sub.prop(shot, "plinth_fstop")
            sub.prop(shot, "plinth_focus_distance", text="Focus")

        header, panel = layout.panel("plinth_staging_shot_orbit", default_closed=True)
        header.label(text="Position and Orientation")
        if panel:
            panel.use_property_split = True
            panel.use_property_decorate = False
            panel.prop(shot, "plinth_distance")
            # Signed values use plain number fields (slider=False): a slider from a
            # negative min fills from the left and misreads e.g. -30 deg as ~45%.
            panel.prop(shot, "plinth_azimuth", slider=False)
            panel.prop(shot, "plinth_inclination", slider=False)
            panel.prop(shot, "plinth_twist", slider=False)
            panel.prop(shot, "plinth_shift_x", slider=False)
            panel.prop(shot, "plinth_shift_y", slider=False)

        header, panel = layout.panel("plinth_staging_shot_output", default_closed=False)
        header.label(text="Output")
        if panel:
            panel.use_property_split = True
            panel.use_property_decorate = False
            panel.prop(shot, "plinth_aspect")
            panel.prop(shot, "plinth_resolution_x")
            panel.prop(shot, "plinth_resolution_y")
            panel.prop(shot, "plinth_resolution_percentage")

        header, panel = layout.panel("plinth_staging_shot_state", default_closed=True)
        header.label(text="Captured State")
        if panel:
            panel.use_property_split = True
            panel.use_property_decorate = False
            panel.prop(shot, "plinth_lighting_preset", text="Lighting")
            panel.prop(shot, "plinth_backdrop_rotation", text="Rotation", slider=False)
            panel.prop(shot, "plinth_exposure", slider=False)
            panel.prop(shot, "plinth_white_balance_temperature", text="White Bal.")
            panel.prop(shot, "plinth_view_transform", text="View")
            panel.prop(shot, "plinth_image_style")


_staging_classes: tuple[type[Any], ...] = (
    PLINTH_PG_staging_shot,
    PLINTH_PG_staging_shots,
    PLINTH_UL_shots,
    PLINTH_OT_staging_shots_add,
    PLINTH_OT_staging_shots_duplicate,
    PLINTH_OT_staging_shots_update,
    PLINTH_OT_staging_shots_delete,
    PLINTH_OT_staging_shots_move,
    PLINTH_PT_shots,
)


def register() -> None:
    """Register the staging Shots panel and its placeholder Scene property (idempotent)."""
    for cls in _staging_classes:
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    if not hasattr(bpy.types.Scene, "plinth_staging_shots"):
        bpy.types.Scene.plinth_staging_shots = bpy.props.PointerProperty(  # type: ignore[attr-defined]
            type=PLINTH_PG_staging_shots,
        )


def unregister() -> None:
    """Unregister the staging Shots panel and detach its Scene property (idempotent)."""
    if hasattr(bpy.types.Scene, "plinth_staging_shots"):
        try:
            del bpy.types.Scene.plinth_staging_shots  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass
    for cls in reversed(_staging_classes):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)
