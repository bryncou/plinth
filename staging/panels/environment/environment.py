# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Environment tab panels (layout spec §2.4, §5.1; Stage 05b requirement 2).

Prototype drop-in panels for the Environment tab:

* ``PLINTH_PT_environments`` — the Environments UIList (worlds in this file)
  with New / Duplicate / Remove and the HDRI file row.
* ``PLINTH_PT_environment_settings`` — Adjustments, Transform, Background and
  Ground sub-sections.

All controls bind to the placeholder group ``scene.plinth_staging_environment``
(``PLINTH_PG_staging_environment``) so the UI works standalone.  The README
lists the real Blender data target for every property.  No drivers, no colour
literals used as styling, built-in icons only, native Blender widgets only.
"""

from __future__ import annotations

from typing import Any

import bpy

BACKGROUND_LIGHTING = "LIGHTING"
BACKGROUND_COLOUR = "COLOUR"
BACKGROUND_BACKPLATE = "BACKPLATE"


_BACKGROUND_MODES = (
    (
        BACKGROUND_LIGHTING,
        "Lighting environment",
        "Camera rays see the HDRI; the HDRI lights the scene",
    ),
    (BACKGROUND_COLOUR, "Colour", "Camera rays see a flat colour; the HDRI lights the scene"),
    (
        BACKGROUND_BACKPLATE,
        "Backplate",
        "Camera rays see a backplate image; the HDRI lights the scene",
    ),
)


def _sync_active_world(self: Any, context: Any) -> None:
    """Keep ``scene.world`` in step with the Environments list selection."""
    scene = getattr(context, "scene", None)
    if scene is None:
        return
    worlds = bpy.data.worlds
    index = int(self.plinth_active_index)
    if 0 <= index < len(worlds) and scene.world != worlds[index]:
        scene.world = worlds[index]


class PLINTH_PG_staging_environment(bpy.types.PropertyGroup):
    """Placeholder values for the Environment tab (real wiring in the README)."""

    plinth_active_index: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Active Environment",
        description="Active row in the Environments list (mirrors scene.world)",
        default=0,
        min=0,
        update=_sync_active_world,
    )
    plinth_brightness_ev: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Brightness",
        description="Background strength in EV (Stage 05 Backdrop EV)",
        default=0.0,
        min=0.0,
        max=10.0,
        soft_min=0.0,
        soft_max=5.0,
        precision=2,
    )
    plinth_contrast: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Contrast",
        description="Contrast around the HDRI mean luminance (50% = neutral)",
        default=50.0,
        min=0.0,
        max=100.0,
        soft_min=25.0,
        soft_max=75.0,
        precision=1,
        subtype="PERCENTAGE",
    )
    plinth_size_mm: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Size (mm)",
        description="Projection dome radius in millimetres (needs Flatten ground)",
        default=2000.0,
        min=100.0,
        max=20000.0,
        soft_min=500.0,
        soft_max=5000.0,
        precision=0,
    )
    plinth_height_mm: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Height (mm)",
        description="Projection dome floor height in millimetres (needs Flatten ground)",
        default=0.0,
        min=-5000.0,
        max=5000.0,
        soft_min=-1000.0,
        soft_max=1000.0,
        precision=0,
    )
    plinth_rotation_deg: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Rotation (°)",
        description="Environment rotation around Z in degrees",
        default=0.0,
        min=0.0,
        max=360.0,
        soft_min=0.0,
        soft_max=360.0,
        precision=1,
    )
    plinth_background_mode: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Background",
        description="What camera rays see; the HDRI always lights the scene",
        items=_BACKGROUND_MODES,
        default=BACKGROUND_LIGHTING,
    )
    plinth_background_colour: bpy.props.FloatVectorProperty(  # type: ignore[valid-type]
        name="Colour",
        description="Camera-ray background colour (placeholder data default)",
        subtype="COLOR",
        size=3,
        min=0.0,
        max=1.0,
        default=(0.8, 0.8, 0.8),
    )
    plinth_backplate_image: bpy.props.PointerProperty(  # type: ignore[valid-type]
        type=bpy.types.Image,
        name="Backplate",
        description="Image Texture in the camera-ray branch",
    )
    plinth_hdri_image: bpy.props.PointerProperty(  # type: ignore[valid-type]
        type=bpy.types.Image,
        name="HDRI",
        description="Environment Texture image (packed or relative path)",
    )
    plinth_shadows: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Shadows",
        description="Ground shadows (Stage 05 shadow catcher)",
        default=True,
    )
    plinth_shadow_colour: bpy.props.FloatVectorProperty(  # type: ignore[valid-type]
        name="Colour",
        description="Shadow Catcher pass tint (placeholder data default)",
        subtype="COLOR",
        size=3,
        min=0.0,
        max=1.0,
        default=(1.0, 1.0, 1.0),
    )
    plinth_occlusion: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Occlusion",
        description="Ambient-occlusion ground shadows strength",
        default=50.0,
        min=0.0,
        max=100.0,
        soft_min=0.0,
        soft_max=100.0,
        precision=0,
        subtype="PERCENTAGE",
    )
    plinth_reflections: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Reflections",
        description="Ground reflections (Stage 05 ground material)",
        default=35.0,
        min=0.0,
        max=100.0,
        soft_min=0.0,
        soft_max=100.0,
        precision=0,
        subtype="PERCENTAGE",
    )
    plinth_flatten_ground: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Flatten ground",
        description="Show the projection dome so Size and Height shape the ground",
        default=False,
    )
    plinth_ground_size: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Ground size",
        description="Ground plane scale relative to Stage 05's automatic ground size",
        default=100.0,
        min=25.0,
        max=400.0,
        soft_min=50.0,
        soft_max=300.0,
        precision=0,
        subtype="PERCENTAGE",
    )


class PLINTH_UL_environments(bpy.types.UIList):
    """UIList over ``bpy.data.worlds``: one row per environment."""

    bl_idname = "PLINTH_UL_environments"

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
        preview = getattr(item, "preview", None)
        if preview is not None and getattr(preview, "icon_id", 0):
            row.template_icon(icon_value=preview.icon_id, scale=1.4)
        else:
            row.label(text="", icon="WORLD")
        row.label(text=item.name)


class PLINTH_STAGING_OT_world_add(bpy.types.Operator):
    """Add a world to the file and make it the active environment."""

    bl_idname = "plinth_staging.world_add"
    bl_label = "New Environment"
    bl_description = "Add a new world and make it the active environment"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Any):
        scene = context.scene
        world = bpy.data.worlds.new("Environment")
        scene.world = world
        scene.plinth_staging_environment.plinth_active_index = list(bpy.data.worlds).index(world)
        return {"FINISHED"}


class PLINTH_STAGING_OT_world_duplicate(bpy.types.Operator):
    """Duplicate the active environment."""

    bl_idname = "plinth_staging.world_duplicate"
    bl_label = "Duplicate Environment"
    bl_description = "Duplicate the active world"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Any):
        scene = context.scene
        source = scene.world
        if source is None:
            self.report({"ERROR"}, "No active environment to duplicate")
            return {"CANCELLED"}
        world = source.copy()
        world.name = f"{source.name} Copy"
        scene.world = world
        scene.plinth_staging_environment.plinth_active_index = list(bpy.data.worlds).index(world)
        return {"FINISHED"}


class PLINTH_STAGING_OT_world_remove(bpy.types.Operator):
    """Remove the active environment from the file."""

    bl_idname = "plinth_staging.world_remove"
    bl_label = "Remove Environment"
    bl_description = "Remove the active world from the file"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Any):
        scene = context.scene
        world = scene.world
        if world is None:
            return {"CANCELLED"}
        if len(bpy.data.worlds) <= 1:
            self.report({"INFO"}, "Keeping the last environment")
            return {"CANCELLED"}
        bpy.data.worlds.remove(world)
        scene.world = bpy.data.worlds[0]
        scene.plinth_staging_environment.plinth_active_index = 0
        return {"FINISHED"}


class PLINTH_STAGING_OT_image_open(bpy.types.Operator):
    """Open an image into the HDRI or backplate placeholder slot."""

    bl_idname = "plinth_staging.image_open"
    bl_label = "Open Environment Image"
    bl_description = "Open an .hdr/.exr HDRI or a backplate image"
    bl_options = {"REGISTER", "UNDO"}

    target: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Target",
        items=[
            ("plinth_hdri_image", "HDRI", "Environment HDRI image"),
            ("plinth_backplate_image", "Backplate", "Backplate image"),
        ],
        default="plinth_hdri_image",
    )
    filepath: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="File Path",
        description="Path to the image file",
        subtype="FILE_PATH",
    )
    filter_glob: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Filter",
        default="*.hdr;*.exr;*.png;*.jpg;*.jpeg",
        options={"HIDDEN"},
    )

    def invoke(self, context: Any, _event: Any):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context: Any):
        if not self.filepath:
            return {"CANCELLED"}
        image = bpy.data.images.load(self.filepath, check_existing=True)
        setattr(context.scene.plinth_staging_environment, self.target, image)
        return {"FINISHED"}


class PLINTH_PT_environments(bpy.types.Panel):
    """Environments: UIList of worlds in this file with header buttons."""

    bl_idname = "PLINTH_PT_environments"
    bl_label = "Environments"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "world"

    def draw_header_preset(self, _context: Any) -> None:
        row = self.layout.row(align=True)
        row.operator("plinth_staging.world_add", text="", icon="ADD")
        row.operator("plinth_staging.world_duplicate", text="", icon="DUPLICATE")
        row.operator("plinth_staging.world_remove", text="", icon="REMOVE")

    def draw(self, context: Any) -> None:
        layout = self.layout
        scene = context.scene
        env = scene.plinth_staging_environment

        row = layout.row()
        row.template_list(
            "PLINTH_UL_environments",
            "",
            bpy.data,
            "worlds",
            env,
            "plinth_active_index",
            rows=2,
            maxrows=2,
        )

        if scene.world is not None:
            row = layout.row(align=True)
            row.prop(env, "plinth_hdri_image", text="HDRI")
            op = row.operator("plinth_staging.image_open", text="", icon="FILEBROWSER")
            op.target = "plinth_hdri_image"


class PLINTH_PT_environment_adjustments(bpy.types.Panel):
    """Adjustments: Brightness and Contrast."""

    bl_idname = "PLINTH_PT_environment_adjustments"
    bl_label = "Adjustments"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "world"

    def draw(self, context: Any) -> None:
        layout = self.layout
        env = context.scene.plinth_staging_environment
        col = layout.column(align=True)
        col.use_property_split = True
        col.use_property_decorate = True
        col.prop(env, "plinth_brightness_ev", slider=True)
        col.prop(env, "plinth_contrast", slider=True)


class PLINTH_PT_environment_transform(bpy.types.Panel):
    """Transform: Size, Height and Rotation (Size/Height need Flatten ground)."""

    bl_idname = "PLINTH_PT_environment_transform"
    bl_label = "Transform"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "world"

    def draw(self, context: Any) -> None:
        layout = self.layout
        env = context.scene.plinth_staging_environment
        col = layout.column(align=True)
        col.use_property_split = True
        col.use_property_decorate = True
        sub = col.column(align=True)
        sub.active = env.plinth_flatten_ground
        sub.prop(env, "plinth_size_mm", slider=True)
        sub.prop(env, "plinth_height_mm", slider=True)
        col.prop(env, "plinth_rotation_deg", slider=True)
        if not env.plinth_flatten_ground:
            layout.label(text="Enable Flatten ground to use Size and Height", icon="INFO")


class PLINTH_PT_environment_background(bpy.types.Panel):
    """Background: Lighting environment / Colour / Backplate."""

    bl_idname = "PLINTH_PT_environment_background"
    bl_label = "Background"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "world"

    def draw(self, context: Any) -> None:
        layout = self.layout
        env = context.scene.plinth_staging_environment
        layout.use_property_split = False
        layout.use_property_decorate = False
        layout.prop(env, "plinth_background_mode", text="")
        col = layout.column(align=True)
        col.use_property_split = True
        col.use_property_decorate = True
        mode = env.plinth_background_mode
        if mode == BACKGROUND_COLOUR:
            col.prop(env, "plinth_background_colour", text="Colour")
        elif mode == BACKGROUND_BACKPLATE:
            row = col.row(align=True)
            row.use_property_split = False
            row.use_property_decorate = False
            row.prop(env, "plinth_backplate_image", text="Image")
            op = row.operator("plinth_staging.image_open", text="", icon="FILEBROWSER")
            op.target = "plinth_backplate_image"


class PLINTH_PT_environment_ground(bpy.types.Panel):
    """Ground: Shadows + colour, Occlusion, Reflections, Flatten ground, Ground size."""

    bl_idname = "PLINTH_PT_environment_ground"
    bl_label = "Ground"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "world"

    def draw(self, context: Any) -> None:
        layout = self.layout
        env = context.scene.plinth_staging_environment
        col = layout.column(align=True)
        col.use_property_split = True
        col.use_property_decorate = True
        row = col.row(align=True)
        row.use_property_split = False
        row.use_property_decorate = False
        row.prop(env, "plinth_shadows", text="Shadows")
        sub = row.row(align=True)
        sub.active = env.plinth_shadows
        sub.prop(env, "plinth_shadow_colour", text="")
        col.prop(env, "plinth_occlusion", slider=True)
        col.prop(env, "plinth_reflections", slider=True)
        col.prop(env, "plinth_flatten_ground")
        col.prop(env, "plinth_ground_size", slider=True)


_CLASSES: tuple[type[Any], ...] = (
    PLINTH_PG_staging_environment,
    PLINTH_UL_environments,
    PLINTH_STAGING_OT_world_add,
    PLINTH_STAGING_OT_world_duplicate,
    PLINTH_STAGING_OT_world_remove,
    PLINTH_STAGING_OT_image_open,
    PLINTH_PT_environments,
    PLINTH_PT_environment_adjustments,
    PLINTH_PT_environment_transform,
    PLINTH_PT_environment_background,
    PLINTH_PT_environment_ground,
)

_SCENE_PROPERTY = "plinth_staging_environment"


def register() -> None:
    """Register the placeholder group, operators, list and panels (idempotent)."""
    for cls in _CLASSES:
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    if not hasattr(bpy.types.Scene, _SCENE_PROPERTY):
        setattr(
            bpy.types.Scene,
            _SCENE_PROPERTY,
            bpy.props.PointerProperty(type=PLINTH_PG_staging_environment),
        )


def unregister() -> None:
    """Unregister the placeholder group, operators, list and panels (idempotent)."""
    if hasattr(bpy.types.Scene, _SCENE_PROPERTY):
        try:
            delattr(bpy.types.Scene, _SCENE_PROPERTY)
        except Exception:  # noqa: BLE001
            pass
    for cls in reversed(_CLASSES):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)
