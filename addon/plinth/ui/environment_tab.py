# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Environment tab: Environments list + preview, Adjustments, Transform, Background, Ground.

Layout-spec §2.4 (Environment tab, ``space.context = "WORLD"``, pinned to ``scene.world``),
Step C item 4 and Gap G6. Every control reads and writes real Stage 05 data; nothing
without real data is invented:

* **Environments**: ``UIList`` of the worlds in this file with New / Duplicate / Remove,
  plus a preview thumbnail of the active environment image (the world's Environment
  Texture node image, shown through ``layout.template_icon``).
* **Adjustments**: Brightness (EV) bound to the real ``Backdrop Background`` node Strength
  (``log2(strength)``; ``plinth_backdrop_ev`` / ``plinth_backdrop_on`` kept in sync).
  Contrast has no Stage 05 data yet (needs Stage 05b) and is not shown.
* **Transform**: Rotation = the Stage 05 world's ``Backdrop Rotation`` Mapping node Z
  rotation. Size/Height have no Stage 05 data yet (needs Stage 05b) and are not shown.
* **Background**: the real Stage 05 backdrop on/off switch (``set_backdrop_control("on")``
  / ``backdrop_on``).
* **Ground**: the real Stage 05 Ground object settings (show, shadows, shadow strength,
  reflections, roughness, transparent). Occlusion / Flatten / Ground size have no Stage 05
  data yet (needs Stage 05b) and are not shown.

Blender's raw World Surface node panel and the world Settings panel are not whitelisted
in Studio any more (panel_whitelist); they come back on Open in Blender.
"""

from __future__ import annotations

from typing import Any

import bpy

from ..core import lighting as lighting_core
from . import icons
from . import lighting_builder as builder

BACKDROP_NODE = "Backdrop Background"
MAPPING_NODE = "Backdrop Rotation"
PREVIEW_SCALE = 10.0

_SYNCING = False


def _studio_poll() -> bool:
    try:
        from . import studio_shell

        return bool(studio_shell.is_studio_mode())
    except Exception:  # noqa: BLE001
        return False


def _writable(context: Any) -> bool:
    try:
        from . import plinth_props

        scene = getattr(context, "scene", None)
        return scene is not None and not plinth_props.scene_is_read_only(scene)
    except Exception:  # noqa: BLE001
        return True


# ---------------------------------------------------------------------------
# Real Stage 05 backdrop data helpers


def backdrop_node(world: Any) -> Any:
    """Return the Stage 05 ``Backdrop Background`` node of ``world`` (or None)."""
    if world is None:
        return None
    try:
        tree = world.node_tree
        if tree is None:
            return None
        return tree.nodes.get(BACKDROP_NODE)
    except Exception:  # noqa: BLE001
        return None


def is_backdrop_world(world: Any) -> bool:
    """Whether ``world`` is a Stage 05 Backdrop world (has the Background node)."""
    return backdrop_node(world) is not None


def backdrop_ev(world: Any) -> float | None:
    """Return the real Backdrop strength in EV (``log2(strength)``) or None."""
    node = backdrop_node(world)
    if node is None:
        return None
    try:
        strength = float(node.inputs["Strength"].default_value)
    except Exception:  # noqa: BLE001
        return None
    return lighting_core.backdrop_ev(strength)


def get_brightness(world: Any) -> float:
    """Brightness (EV) for the panel, clamped to the property range."""
    ev = backdrop_ev(world)
    if ev is None:
        return 0.0
    return max(-10.0, min(10.0, float(ev)))


def set_brightness(world: Any, ev: float) -> None:
    """Write Brightness (EV) to the real world Background Strength node."""
    node = backdrop_node(world)
    if node is None:
        return
    value = max(-10.0, min(10.0, float(ev)))
    try:
        node.inputs["Strength"].default_value = lighting_core.backdrop_strength_from_ev(value)
    except Exception:  # noqa: BLE001
        return
    try:
        world[lighting_core.KEY_BACKDROP_EV] = float(value)
        world[lighting_core.KEY_BACKDROP_ON] = True
    except Exception:  # noqa: BLE001
        pass


def environment_image(world: Any) -> Any:
    """Return the image of the world's Environment Texture node (the environment image)."""
    if world is None:
        return None
    try:
        tree = world.node_tree
        if tree is None:
            return None
    except Exception:  # noqa: BLE001
        return None
    preferred = tree.nodes.get("Backdrop HDRI")
    nodes = [preferred] if preferred is not None else []
    nodes.extend(node for node in tree.nodes if node != preferred)
    for node in nodes:
        if getattr(node, "type", "") != "TEX_ENVIRONMENT":
            continue
        image = getattr(node, "image", None)
        if image is not None:
            return image
    return None


def preview_icon_id(image: Any) -> int:
    """Return the preview icon id of an environment image (ensuring its preview)."""
    if image is None:
        return 0
    try:
        preview = getattr(image, "preview", None)
        if preview is None or not int(getattr(preview, "icon_id", 0) or 0):
            image.preview_ensure()
    except Exception:  # noqa: BLE001
        pass
    preview = getattr(image, "preview", None)
    return int(getattr(preview, "icon_id", 0) or 0)


def mapping_node(world: Any) -> Any:
    """Return the Stage 05 ``Backdrop Rotation`` Mapping node of ``world`` (or None)."""
    if world is None:
        return None
    try:
        tree = world.node_tree
        if tree is None:
            return None
        node = tree.nodes.get(MAPPING_NODE)
        if node is not None and getattr(node, "type", "") == "MAPPING":
            return node
    except Exception:  # noqa: BLE001
        return None
    return None


def rotation_radians(world: Any) -> float | None:
    """Return the world mapping node Z rotation in radians (or None)."""
    node = mapping_node(world)
    if node is None:
        return None
    try:
        return float(node.inputs["Rotation"].default_value[2])
    except Exception:  # noqa: BLE001
        return None


def set_rotation_radians(world: Any, radians: float) -> None:
    """Write the world mapping node Z rotation (real Stage 05 Mapping node data)."""
    node = mapping_node(world)
    if node is None:
        return
    try:
        rotation = node.inputs["Rotation"]
        values = list(rotation.default_value)
        values[2] = float(radians)
        rotation.default_value = values
    except Exception:  # noqa: BLE001
        pass


def ground_object(scene: Any) -> Any:
    """Return the Stage 05 Ground object of ``scene`` if it exists (or None)."""
    if scene is None:
        return None
    try:
        obj = scene.objects.get(builder.GROUND_OBJECT_NAME) or bpy.data.objects.get(
            builder.GROUND_OBJECT_NAME
        )
    except Exception:  # noqa: BLE001
        return None
    if obj is None or not bool(obj.get(lighting_core.KEY_GROUND, False)):
        return None
    return obj


def ground_spec(scene: Any) -> Any:
    """Return the real Stage 05 GroundSpec of ``scene`` (or None when no Ground exists)."""
    obj = ground_object(scene)
    if obj is None:
        return None
    try:
        return builder.ground_spec_from_object(obj)
    except Exception:  # noqa: BLE001
        return None


def _scene() -> Any:
    try:
        return bpy.context.scene
    except Exception:  # noqa: BLE001
        return None


def _get_rotation(self: Any) -> float:
    scene = _scene()
    value = rotation_radians(scene.world if scene is not None else None)
    return 0.0 if value is None else float(value)


def _set_rotation(self: Any, value: float) -> None:
    scene = _scene()
    set_rotation_radians(scene.world if scene is not None else None, float(value))


def _get_background_on(self: Any) -> bool:
    scene = _scene()
    try:
        return bool(builder.backdrop_on(scene))
    except Exception:  # noqa: BLE001
        return False


def _set_background_on(self: Any, value: bool) -> None:
    scene = _scene()
    if scene is None or not is_backdrop_world(scene.world):
        return
    try:
        builder.set_backdrop_control(scene, "on", value=bool(value))
    except Exception:  # noqa: BLE001
        pass


def _ground_get(name: str, default: Any) -> Any:
    spec = ground_spec(_scene())
    if spec is None:
        return default
    return getattr(spec, name, default)


def _ground_set(key: str, value: Any) -> None:
    scene = _scene()
    if scene is None or ground_object(scene) is None:
        return
    try:
        builder.set_ground_control(scene, key, value=value)
    except Exception:  # noqa: BLE001
        pass


def _ground_enabled_get(self: Any) -> bool:
    return bool(_ground_get("enabled", False))


def _ground_enabled_set(self: Any, value: bool) -> None:
    _ground_set("enabled", bool(value))


def _ground_shadows_get(self: Any) -> bool:
    return bool(_ground_get("shadows", False))


def _ground_shadows_set(self: Any, value: bool) -> None:
    _ground_set("shadows", bool(value))


def _ground_shadow_strength_get(self: Any) -> float:
    return float(_ground_get("shadow_strength", 1.0))


def _ground_shadow_strength_set(self: Any, value: float) -> None:
    _ground_set("shadow_strength", float(value))


def _ground_reflections_get(self: Any) -> float:
    return float(_ground_get("reflections", 0.0)) * 100.0


def _ground_reflections_set(self: Any, value: float) -> None:
    _ground_set("reflections", float(value))


def _ground_roughness_get(self: Any) -> float:
    return float(_ground_get("roughness", 0.35))


def _ground_roughness_set(self: Any, value: float) -> None:
    _ground_set("roughness", float(value))


def _ground_transparent_get(self: Any) -> bool:
    return bool(_ground_get("transparent", False))


def _ground_transparent_set(self: Any, value: bool) -> None:
    _ground_set("transparent", bool(value))


class PLINTH_PG_environment(bpy.types.PropertyGroup):
    """UI-only Environment proxies (``wm.plinth_env``); every value reads/writes real data."""

    rotation: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Rotation",
        description="Stage 05 world Mapping node Z rotation",
        subtype="ANGLE",
        get=_get_rotation,
        set=_set_rotation,
    )
    background_on: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Lighting environment",
        description="Stage 05 backdrop Background switch (world Background Strength)",
        get=_get_background_on,
        set=_set_background_on,
    )
    ground_enabled: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Show ground",
        description="Stage 05 Ground is visible and rendered",
        get=_ground_enabled_get,
        set=_ground_enabled_set,
    )
    ground_shadows: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Ground shadows",
        description="Stage 05 Ground shadows",
        get=_ground_shadows_get,
        set=_ground_shadows_set,
    )
    ground_shadow_strength: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Shadow strength",
        description="Stage 05 Ground shadow strength",
        min=0.0,
        max=1.0,
        get=_ground_shadow_strength_get,
        set=_ground_shadow_strength_set,
    )
    ground_reflections: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Reflections",
        description="Stage 05 Ground reflections (percent)",
        subtype="PERCENTAGE",
        min=0.0,
        max=100.0,
        get=_ground_reflections_get,
        set=_ground_reflections_set,
    )
    ground_roughness: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Roughness",
        description="Stage 05 Ground roughness",
        min=0.0,
        max=1.0,
        get=_ground_roughness_get,
        set=_ground_roughness_set,
    )
    ground_transparent: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Transparent",
        description="Stage 05 Ground is a transparent Shadow Catcher",
        get=_ground_transparent_get,
        set=_ground_transparent_set,
    )


# --- ``wm.plinth_ui`` property callbacks -----------------------------------


def on_index_changed(self: Any, context: Any) -> None:
    """Selecting an Environments row makes that world ``scene.world``."""
    global _SYNCING
    if _SYNCING:
        return
    scene = getattr(context, "scene", None) or bpy.context.scene
    if scene is None:
        return
    worlds = list(bpy.data.worlds)
    try:
        index = int(self.environment_index)
    except Exception:  # noqa: BLE001
        return
    if 0 <= index < len(worlds) and scene.world != worlds[index]:
        scene.world = worlds[index]


def sync_index(context: Any) -> None:
    """Mirror ``scene.world`` into the Environments list's active row."""
    global _SYNCING
    if _SYNCING:
        return
    try:
        ui = context.window_manager.plinth_ui
        scene = context.scene
        worlds = list(bpy.data.worlds)
        world = scene.world if scene is not None else None
        index = worlds.index(world) if world in worlds else 0
        if int(ui.environment_index) != index:
            _SYNCING = True
            try:
                ui.environment_index = index
            finally:
                _SYNCING = False
    except Exception:  # noqa: BLE001
        _SYNCING = False


def _get_brightness(self: Any) -> float:
    try:
        world = bpy.context.scene.world
    except Exception:  # noqa: BLE001
        world = None
    return get_brightness(world)


def _set_brightness(self: Any, value: float) -> None:
    try:
        world = bpy.context.scene.world
    except Exception:  # noqa: BLE001
        world = None
    set_brightness(world, float(value))


# ---------------------------------------------------------------------------
# UIList and operators


class PLINTH_UL_environments(bpy.types.UIList):
    """One row per world in ``bpy.data.worlds``; active row mirrors ``scene.world``."""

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
        layout.use_property_decorate = False
        row = layout.row(align=True)
        row.use_property_decorate = False
        row.label(text=item.name, icon=icons.WORLD)


class PLINTH_OT_env_add(bpy.types.Operator):
    """Add a world to the file and make it the active environment."""

    bl_idname = "plinth.env_add"
    bl_label = "New Environment"
    bl_description = "Add a new world and make it the active environment"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll() and _writable(context)

    def execute(self, context: Any):
        scene = context.scene
        world = bpy.data.worlds.new("Environment")
        scene.world = world
        worlds = list(bpy.data.worlds)
        if world in worlds:
            context.window_manager.plinth_ui.environment_index = worlds.index(world)
        return {"FINISHED"}


class PLINTH_OT_env_duplicate(bpy.types.Operator):
    """Duplicate the active environment world."""

    bl_idname = "plinth.env_duplicate"
    bl_label = "Duplicate Environment"
    bl_description = "Duplicate the active world and make the copy the active environment"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        scene = getattr(context, "scene", None)
        return (
            _studio_poll()
            and _writable(context)
            and scene is not None
            and scene.world is not None
        )

    def execute(self, context: Any):
        scene = context.scene
        source = scene.world
        if source is None:
            self.report({"ERROR"}, "No active environment to duplicate")
            return {"CANCELLED"}
        world = source.copy()
        world.name = f"{source.name} Copy"
        scene.world = world
        worlds = list(bpy.data.worlds)
        if world in worlds:
            context.window_manager.plinth_ui.environment_index = worlds.index(world)
        return {"FINISHED"}


class PLINTH_OT_env_remove(bpy.types.Operator):
    """Remove the active environment world from the file."""

    bl_idname = "plinth.env_remove"
    bl_label = "Remove Environment"
    bl_description = "Remove the active world from the file"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        return (
            _studio_poll()
            and _writable(context)
            and len(bpy.data.worlds) > 1
            and getattr(context, "scene", None) is not None
            and context.scene.world is not None
        )

    def execute(self, context: Any):
        scene = context.scene
        world = scene.world
        if world is None:
            return {"CANCELLED"}
        if len(bpy.data.worlds) <= 1:
            self.report({"INFO"}, "Keeping the last environment")
            return {"CANCELLED"}
        bpy.data.worlds.remove(world)
        remaining = list(bpy.data.worlds)
        scene.world = remaining[0] if remaining else None
        context.window_manager.plinth_ui.environment_index = 0
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# Panels


class PLINTH_PT_environments(bpy.types.Panel):
    """Environments: the worlds in this file, with New / Duplicate / Remove."""

    bl_idname = "PLINTH_PT_environments"
    bl_label = "Environments"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "world"
    bl_order = 0

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll()

    def draw_header_preset(self, _context: Any) -> None:
        row = self.layout.row(align=True)
        row.use_property_decorate = False
        row.operator("plinth.env_add", text="", icon=icons.ADD)
        row.operator("plinth.env_duplicate", text="", icon=icons.DUPLICATE)
        row.operator("plinth.env_remove", text="", icon=icons.REMOVE)

    def draw(self, context: Any) -> None:
        layout = self.layout
        ui = context.window_manager.plinth_ui
        sync_index(context)
        if len(bpy.data.worlds) == 0:
            layout.label(text="No environments in this file", icon=icons.INFO)
            return
        row = layout.row()
        row.template_list(
            "PLINTH_UL_environments",
            "",
            bpy.data,
            "worlds",
            ui,
            "environment_index",
            rows=2,
            maxrows=3,
        )
        world = getattr(context, "world", None) or getattr(context.scene, "world", None)
        image = environment_image(world)
        if image is None:
            layout.label(text="No environment image in this world", icon=icons.INFO)
            return
        icon_id = preview_icon_id(image)
        col = layout.column(align=True)
        col.use_property_decorate = False
        if icon_id:
            col.template_icon(icon_value=icon_id, scale=PREVIEW_SCALE)
        col.label(text=image.name)


class PLINTH_PT_environment_adjustments(bpy.types.Panel):
    """Adjustments: Brightness (EV) on the real Stage 05 Backdrop Background strength."""

    bl_idname = "PLINTH_PT_environment_adjustments"
    bl_label = "Adjustments"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "world"
    bl_order = 10

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll()

    def draw(self, context: Any) -> None:
        layout = self.layout
        world = getattr(context, "world", None) or getattr(context.scene, "world", None)
        if world is None:
            layout.label(text="No environment", icon=icons.INFO)
            return
        if not is_backdrop_world(world):
            layout.label(text="No Stage 05 backdrop in this world", icon=icons.INFO)
            return
        ui = context.window_manager.plinth_ui
        col = layout.column(align=True)
        col.use_property_split = True
        col.use_property_decorate = False
        # Signed EV (Stage 05 presets sit below 0 EV): a plain number field, not a slider.
        col.prop(ui, "environment_brightness", text="Brightness")


class PLINTH_PT_environment_transform(bpy.types.Panel):
    """Transform: Rotation from the real Stage 05 world Backdrop Rotation Mapping node."""

    bl_idname = "PLINTH_PT_environment_transform"
    bl_label = "Transform"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "world"
    bl_order = 20

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll()

    def draw(self, context: Any) -> None:
        layout = self.layout
        world = getattr(context, "world", None) or getattr(context.scene, "world", None)
        if mapping_node(world) is None:
            layout.label(text="No Stage 05 backdrop rotation in this world", icon=icons.INFO)
            return
        env = context.window_manager.plinth_env
        col = layout.column(align=True)
        col.use_property_split = True
        col.use_property_decorate = False
        col.prop(env, "rotation", text="Rotation")


class PLINTH_PT_environment_background(bpy.types.Panel):
    """Background: the real Stage 05 backdrop on/off switch."""

    bl_idname = "PLINTH_PT_environment_background"
    bl_label = "Background"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "world"
    bl_order = 30

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll()

    def draw(self, context: Any) -> None:
        layout = self.layout
        world = getattr(context, "world", None) or getattr(context.scene, "world", None)
        if not is_backdrop_world(world):
            layout.label(text="No Stage 05 backdrop in this world", icon=icons.INFO)
            return
        env = context.window_manager.plinth_env
        col = layout.column(align=True)
        col.use_property_split = True
        col.use_property_decorate = False
        col.prop(env, "background_on", text="Lighting environment")


class PLINTH_PT_environment_ground(bpy.types.Panel):
    """Ground: the real Stage 05 Ground object settings."""

    bl_idname = "PLINTH_PT_environment_ground"
    bl_label = "Ground"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "world"
    bl_order = 40

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll()

    def draw(self, context: Any) -> None:
        layout = self.layout
        scene = getattr(context, "scene", None)
        if ground_object(scene) is None:
            layout.label(text="No Stage 05 ground in this scene", icon=icons.INFO)
            return
        env = context.window_manager.plinth_env
        col = layout.column(align=True)
        col.use_property_split = True
        col.use_property_decorate = False
        col.prop(env, "ground_enabled", text="Show ground")
        col.prop(env, "ground_shadows", text="Ground shadows")
        sub = col.column(align=True)
        sub.active = bool(env.ground_shadows)
        sub.prop(env, "ground_shadow_strength", text="Shadow strength")
        sub.prop(env, "ground_reflections", text="Reflections")
        col.prop(env, "ground_roughness", text="Roughness")
        col.prop(env, "ground_transparent", text="Transparent")


def ensure_panel_order() -> None:
    """Environment has no Blender panels in Studio (raw World Surface not whitelisted)."""
    return None


_CLASSES: tuple[type[Any], ...] = (
    PLINTH_UL_environments,
    PLINTH_OT_env_add,
    PLINTH_OT_env_duplicate,
    PLINTH_OT_env_remove,
    PLINTH_PG_environment,
    PLINTH_PT_environments,
    PLINTH_PT_environment_adjustments,
    PLINTH_PT_environment_transform,
    PLINTH_PT_environment_background,
    PLINTH_PT_environment_ground,
)


def register() -> None:
    for cls in _CLASSES:
        if not cls.is_registered:
            try:
                bpy.utils.register_class(cls)
            except Exception:  # noqa: BLE001
                pass
    if not hasattr(bpy.types.WindowManager, "plinth_env"):
        try:
            bpy.types.WindowManager.plinth_env = bpy.props.PointerProperty(  # type: ignore[attr-defined]
                type=PLINTH_PG_environment
            )
        except Exception:  # noqa: BLE001
            pass


def unregister() -> None:
    if hasattr(bpy.types.WindowManager, "plinth_env"):
        try:
            delattr(bpy.types.WindowManager, "plinth_env")
        except Exception:  # noqa: BLE001
            pass
    for cls in reversed(_CLASSES):
        if cls.is_registered:
            try:
                bpy.utils.unregister_class(cls)
            except Exception:  # noqa: BLE001
                pass
