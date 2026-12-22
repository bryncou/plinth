# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Environment tab: Environments, Adjustments, Transform, Background, Ground.

Layout-spec §2.4 and §5.1 (Environment tab, ``space.context = "WORLD"``, pinned to
``scene.world``). The panels follow KeyShot's order. Every control reads and writes ordinary
Blender data: world nodes through :mod:`environment_rig`, and the three Ground planes through
:mod:`lighting_builder`.

* **Environments**: ``UIList`` of the worlds in this file with New / Duplicate / Remove, a
  preview of the active HDRI, and its file with Open and Reload.
* **Adjustments**: Brightness (EV, Background Strength) and Contrast.
* **Transform**: Size and Height (they shape Flatten ground, as a Cycles world has no size)
  and Rotation (Mapping node Z).
* **Background**: what the camera sees: the HDRI, a colour, a gradient or a backplate image.
* **Ground**: shadows, occlusion shadows, reflections, Flatten ground and Ground size.

Not offered: a ground shadow colour. A Cycles shadow catcher only darkens, so a tint would
need the compositor.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import bpy
import bpy.utils.previews

from ..core import environment as env_core
from ..core import lighting as lighting_core
from . import environment_rig as rig
from . import icons, scene_collections
from . import lighting_builder as builder

BACKDROP_NODE = rig.BACKGROUND_NODE
MAPPING_NODE = rig.MAPPING_NODE
HDRI_FILTER = "*.hdr;*.exr;*.png;*.jpg;*.jpeg;*.tif;*.tiff"
PREVIEW_SCALE = 8.0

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
    """Return the Background node that lights the scene in ``world`` (or None)."""
    return rig.background_node(world)


def is_backdrop_world(world: Any) -> bool:
    """Whether the tab can edit ``world`` (it is lit by one Background node)."""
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
    if not rig.adopt(world):
        return
    node = backdrop_node(world)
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
    return rig.hdri_image(world)


# HDRI thumbnails. Blender's own image previews never finished for packed EXR files in the
# Studio (the spinner stayed), so the tab makes its own from the image's pixels.
_PREVIEWS: Any = None
_PENDING: set[str] = set()


def _preview_name(image: Any) -> str:
    return repr(rig.image_key(image))


def build_preview(image: Any) -> int:
    """Make the thumbnail of ``image`` now; returns its icon id (0 if it has no pixels)."""
    if image is None or _PREVIEWS is None:
        return 0
    pixels = rig.thumbnail(image)
    if pixels is None:
        return 0
    name = _preview_name(image)
    preview = _PREVIEWS.get(name)
    if preview is None:
        preview = _PREVIEWS.new(name)
        preview.image_size = rig.THUMB_SIZE
        preview.image_pixels_float.foreach_set(pixels.ravel())
    return int(preview.icon_id)


def _forget_preview(image: Any) -> None:
    if _PREVIEWS is not None:
        _PREVIEWS.pop(_preview_name(image), None)
    rig.forget_image(image)


def _build_pending() -> None:
    for name in list(_PENDING):
        image = bpy.data.images.get(name)
        if image is not None:
            build_preview(image)
    _PENDING.clear()
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "PROPERTIES":
                area.tag_redraw()


def preview_icon_id(image: Any) -> int:
    """Icon id of the HDRI thumbnail, or 0 while it is being made (reading a large HDRI
    takes a moment, so drawing the panel never waits for it)."""
    if image is None or _PREVIEWS is None:
        return 0
    if rig.thumbnail_ready(image):
        return build_preview(image)
    if image.name not in _PENDING:
        _PENDING.add(image.name)
        if not bpy.app.timers.is_registered(_build_pending):
            bpy.app.timers.register(_build_pending, first_interval=0.05)
    return 0


def mapping_node(world: Any) -> Any:
    """Return the HDRI's Mapping node of ``world`` (or None)."""
    return rig.mapping_node(world)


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
    """Write the world mapping node Z rotation (added on first use)."""
    node = rig.ensure_mapping(world)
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
    node = backdrop_node(scene.world if scene is not None else None)
    return node is not None and float(node.inputs["Strength"].default_value) > 1.0e-5


def _set_background_on(self: Any, value: bool) -> None:
    scene = _scene()
    if scene is None or not rig.adopt(scene.world):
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


def _ground_occlusion_get(self: Any) -> bool:
    return bool(_ground_get("occlusion", False))


def _ground_occlusion_set(self: Any, value: bool) -> None:
    _ground_set("occlusion", bool(value))


def _ground_occlusion_strength_get(self: Any) -> float:
    return float(_ground_get("occlusion_strength", 0.5))


def _ground_occlusion_strength_set(self: Any, value: float) -> None:
    _ground_set("occlusion_strength", float(value))


# The Ground stores one reflection amount, 0 = off; this remembers the amount while off.
KEY_REFLECTIONS_WHEN_ON = "plinth_ground_reflections_when_on"


def _ground_reflections_on_get(self: Any) -> bool:
    return float(_ground_get("reflections", 0.0)) > 0.0


def _ground_reflections_on_set(self: Any, value: bool) -> None:
    ground = ground_object(_scene())
    if ground is None or bool(value) == _ground_reflections_on_get(self):
        return
    if value:
        default = lighting_core.GroundSpec().reflections
        amount = float(ground.get(KEY_REFLECTIONS_WHEN_ON, default)) or default
        _ground_set("reflections", amount * 100.0)
    else:
        ground[KEY_REFLECTIONS_WHEN_ON] = float(_ground_get("reflections", 0.0))
        _ground_set("reflections", 0.0)


def _ground_size_get(self: Any) -> float:
    return float(_ground_get("size_m", None) or 0.0)


def _ground_size_set(self: Any, value: float) -> None:
    _ground_set("size", float(value) * 1000.0)


def _world() -> Any:
    scene = _scene()
    return scene.world if scene is not None else None


def _contrast_get(self: Any) -> float:
    return rig.contrast(_world())


def _contrast_set(self: Any, value: float) -> None:
    rig.set_contrast(_world(), value)


_MODE_IDS = tuple(mode[0] for mode in env_core.BACKGROUND_MODES)


def _background_mode_get(self: Any) -> int:
    return _MODE_IDS.index(rig.background_mode(_world()))


def _background_mode_set(self: Any, value: int) -> None:
    rig.set_background_mode(_world(), _MODE_IDS[value])


def _background_colour_get(self: Any) -> Any:
    return rig.background_colour(_world())


def _background_colour_set(self: Any, value: Any) -> None:
    rig.set_background_colour(_world(), value)


def _gradient_bottom_get(self: Any) -> Any:
    return rig.gradient_colour(_world(), 0)


def _gradient_bottom_set(self: Any, value: Any) -> None:
    rig.set_gradient_colour(_world(), 0, value)


def _gradient_top_get(self: Any) -> Any:
    return rig.gradient_colour(_world(), 1)


def _gradient_top_set(self: Any, value: Any) -> None:
    rig.set_gradient_colour(_world(), 1, value)


def _flatten_get(self: Any) -> bool:
    return rig.flatten_ground(_world())


def _flatten_set(self: Any, value: bool) -> None:
    rig.set_flatten_ground(_scene(), _world(), bool(value))


def _dome_size_get(self: Any) -> float:
    return rig.dome_size(_world())


def _dome_size_set(self: Any, value: float) -> None:
    rig.set_dome(_world(), size=value)


def _dome_height_get(self: Any) -> float:
    return rig.dome_height(_world())


def _dome_height_set(self: Any, value: float) -> None:
    rig.set_dome(_world(), height=value)


def _colour_property(name: str, description: str, getter: Any, setter: Any) -> Any:
    return bpy.props.FloatVectorProperty(
        name=name,
        description=description,
        subtype="COLOR",
        size=3,
        min=0.0,
        soft_max=1.0,
        get=getter,
        set=setter,
    )


class PLINTH_PG_environment(bpy.types.PropertyGroup):
    """UI-only Environment proxies (``wm.plinth_env``); every value reads/writes real data."""

    rotation: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Rotation",
        description="Turns the HDRI around the product",
        subtype="ANGLE",
        get=_get_rotation,
        set=_set_rotation,
    )
    background_on: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Light the scene",
        description="The HDRI lights the scene and shows in reflections",
        get=_get_background_on,
        set=_set_background_on,
    )
    contrast: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Contrast",
        description="Contrast of the HDRI. Its average brightness stays the same",
        min=env_core.CONTRAST_MIN,
        max=env_core.CONTRAST_MAX,
        soft_min=0.5,
        soft_max=2.0,
        precision=2,
        step=1,
        get=_contrast_get,
        set=_contrast_set,
    )
    size: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Size",
        description="Radius of the space the HDRI is projected on when Flatten ground is on",
        subtype="DISTANCE",
        min=env_core.DOME_SIZE_MIN,
        max=env_core.DOME_SIZE_MAX,
        get=_dome_size_get,
        set=_dome_size_set,
    )
    height: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Height",
        description="Raises or lowers the HDRI's horizon when Flatten ground is on",
        subtype="DISTANCE",
        get=_dome_height_get,
        set=_dome_height_set,
    )
    background_mode: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Background",
        description="What the camera sees behind the product",
        items=env_core.BACKGROUND_MODES,
        get=_background_mode_get,
        set=_background_mode_set,
    )
    background_colour: _colour_property(  # type: ignore[valid-type]
        "Colour", "Background colour", _background_colour_get, _background_colour_set
    )
    gradient_top: _colour_property(  # type: ignore[valid-type]
        "Top", "Colour at the top of the frame", _gradient_top_get, _gradient_top_set
    )
    gradient_bottom: _colour_property(  # type: ignore[valid-type]
        "Bottom", "Colour at the bottom of the frame", _gradient_bottom_get, _gradient_bottom_set
    )
    flatten_ground: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Flatten ground",
        description="Lay the floor in the HDRI flat under the product so it looks like it is "
        "standing there. Needs Background set to Lighting environment",
        get=_flatten_get,
        set=_flatten_set,
    )
    ground_occlusion: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Occlusion shadows",
        description="Soft contact shadow where the product meets the ground",
        get=_ground_occlusion_get,
        set=_ground_occlusion_set,
    )
    ground_occlusion_strength: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Occlusion strength",
        description="How dark the contact shadow is",
        subtype="FACTOR",
        min=0.0,
        max=1.0,
        get=_ground_occlusion_strength_get,
        set=_ground_occlusion_strength_set,
    )
    ground_reflections_on: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Ground reflections",
        description="The ground reflects the product",
        get=_ground_reflections_on_get,
        set=_ground_reflections_on_set,
    )
    ground_size: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Ground size",
        description="Edge length of the ground that catches shadows and reflections",
        subtype="DISTANCE",
        min=lighting_core.GROUND_SIZE_MM_MIN / 1000.0,
        max=lighting_core.GROUND_SIZE_MM_MAX / 1000.0,
        get=_ground_size_get,
        set=_ground_size_set,
    )
    ground_enabled: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Show ground",
        description="Show the ground in the view and in renders",
        get=_ground_enabled_get,
        set=_ground_enabled_set,
    )
    ground_shadows: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Ground shadows",
        description="The product casts shadows on the ground",
        get=_ground_shadows_get,
        set=_ground_shadows_set,
    )
    ground_shadow_strength: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Shadow strength",
        description="How dark the ground shadows are",
        min=0.0,
        max=1.0,
        get=_ground_shadow_strength_get,
        set=_ground_shadow_strength_set,
    )
    ground_reflections: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Reflections",
        description="How strongly the ground reflects the product",
        subtype="PERCENTAGE",
        min=0.0,
        max=100.0,
        get=_ground_reflections_get,
        set=_ground_reflections_set,
    )
    ground_roughness: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Roughness",
        description="Blurs the ground reflections",
        min=0.0,
        max=1.0,
        get=_ground_roughness_get,
        set=_ground_roughness_set,
    )
    ground_transparent: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Transparent background",
        description="Render only the product and its shadow, for a PNG with transparency",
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
        rig.activate(scene, worlds[index])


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
        world = rig.new_environment("Environment")
        rig.activate(scene, world)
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
        rig.activate(scene, world)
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
        rig.activate(scene, bpy.data.worlds[0])
        context.window_manager.plinth_ui.environment_index = 0
        return {"FINISHED"}


class _OpenImage:
    """Shared file dialog for the HDRI and backplate operators."""

    bl_options = {"REGISTER", "UNDO"}

    if TYPE_CHECKING:  # Provided by the operator that uses this mixin.
        filepath: str
        report: Any
        execute: Any

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll() and _writable(context) and context.scene is not None

    def invoke(self, context: Any, _event: Any):
        if self.filepath:  # Dropped on the view.
            return self.execute(context)
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def load(self) -> Any:
        try:
            return bpy.data.images.load(self.filepath, check_existing=True)
        except RuntimeError as error:
            self.report({"ERROR"}, str(error))
            return None


class PLINTH_OT_env_open_hdri(_OpenImage, bpy.types.Operator):
    """Light the scene with an HDRI file."""

    bl_idname = "plinth.env_open_hdri"
    bl_label = "Open HDRI"
    bl_description = "Choose the HDRI image that lights the scene"

    filepath: bpy.props.StringProperty(subtype="FILE_PATH", options={"SKIP_SAVE"})  # type: ignore[valid-type]
    filter_glob: bpy.props.StringProperty(default=HDRI_FILTER, options={"HIDDEN"})  # type: ignore[valid-type]

    def execute(self, context: Any):
        image = self.load()
        if image is None:
            return {"CANCELLED"}
        rig.set_hdri(context.scene, image)
        sync_index(context)
        return {"FINISHED"}


class PLINTH_OT_env_reload_hdri(bpy.types.Operator):
    """Read the HDRI file again."""

    bl_idname = "plinth.env_reload_hdri"
    bl_label = "Reload HDRI"
    bl_description = "Read the HDRI file again after it changed on disk"
    bl_options = {"REGISTER"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        return (
            _studio_poll()
            and _writable(context)
            and environment_image(context.scene.world) is not None
        )

    def execute(self, context: Any):
        world = context.scene.world
        image = environment_image(world)
        _forget_preview(image)
        image.reload()
        _forget_preview(image)
        if rig.contrast(world) != env_core.CONTRAST_NEUTRAL:
            rig.set_contrast(world, rig.contrast(world))
        return {"FINISHED"}


class PLINTH_OT_env_open_backplate(_OpenImage, bpy.types.Operator):
    """Choose the backplate picture."""

    bl_idname = "plinth.env_open_backplate"
    bl_label = "Open Backplate"
    bl_description = "Choose the picture shown behind the product"

    filepath: bpy.props.StringProperty(subtype="FILE_PATH", options={"SKIP_SAVE"})  # type: ignore[valid-type]
    filter_glob: bpy.props.StringProperty(default=HDRI_FILTER, options={"HIDDEN"})  # type: ignore[valid-type]

    def execute(self, context: Any):
        image = self.load()
        if image is None:
            return {"CANCELLED"}
        rig.set_backplate_image(context.scene, context.scene.world, image)
        return {"FINISHED"}


class PLINTH_OT_env_add_ground(bpy.types.Operator):
    """Add the ground under the model."""

    bl_idname = "plinth.env_add_ground"
    bl_label = "Add Ground"
    bl_description = "Add a ground under the model that catches shadows and reflections"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll() and _writable(context) and ground_object(context.scene) is None

    def execute(self, context: Any):
        scene = context.scene
        builder.apply_ground_settings(
            scene,
            lighting_core.GroundSpec(),
            collection=scene_collections.studio_collection(scene),
        )
        if rig.background_node(scene.world) is not None:
            builder.ensure_floor_reflection_mask(scene.world)
        return {"FINISHED"}


class PLINTH_FH_hdri(bpy.types.FileHandler):
    """Drop an .hdr or .exr file on the view to light the scene with it."""

    bl_idname = "PLINTH_FH_hdri"
    bl_label = "Light the scene (HDRI)"
    bl_import_operator = "plinth.env_open_hdri"
    bl_file_extensions = ".hdr;.exr"

    @classmethod
    def poll_drop(cls, context: Any) -> bool:
        return _studio_poll() and context.area is not None and context.area.type == "VIEW_3D"


# ---------------------------------------------------------------------------
# Values that follow the scene


def follow_scene(scene: Any) -> None:
    """Keep the backplate crop on the render frame and the flat floor under the model."""
    world = scene.world
    if world is None or world.library is not None:
        return
    rig.fit_backplate(scene, world)
    if rig.flatten_ground(world):
        rig.place_floor(scene, world)


@bpy.app.handlers.persistent
def _on_depsgraph_update(scene: Any, *_args: Any) -> None:
    # Only in the Studio: opening a file elsewhere in Blender changes nothing. Both calls
    # write only when a value is stale, so the update they cause ends here.
    if not _studio_poll() or bpy.app.is_job_running("RENDER"):
        return
    if _writable(bpy.context):
        follow_scene(scene)


# ---------------------------------------------------------------------------
# Panels


def _draw_custom_world(layout: Any) -> None:
    """Shown for a world whose nodes the tab cannot map to its controls."""
    layout.label(text="This environment has custom nodes", icon=icons.INFO)
    layout.operator("plinth.env_add", icon=icons.ADD)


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
        world = context.scene.world
        image = environment_image(world)
        col = layout.column(align=True)
        col.use_property_decorate = False
        if image is not None:
            icon_id = preview_icon_id(image)
            if icon_id:
                col.template_icon(icon_value=icon_id, scale=PREVIEW_SCALE)
            elif rig.thumbnail_ready(image):
                col.label(text="The HDRI file is missing", icon=icons.WARNING)
            else:
                col.label(text="Loading preview…", icon=icons.INFO)
        row = col.row(align=True)
        if image is not None:
            row.prop(image, "name", text="")
        else:
            row.label(text="No HDRI")
        row.operator("plinth.env_open_hdri", text="", icon=icons.OPEN_FILE)
        row.operator("plinth.env_reload_hdri", text="", icon=icons.RELOAD)


class _EnvironmentPanel:
    if TYPE_CHECKING:
        layout: Any

    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "world"

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll()

    def column(self) -> Any:
        col = self.layout.column()
        col.use_property_split = True
        col.use_property_decorate = False
        return col


class PLINTH_PT_environment_adjustments(_EnvironmentPanel, bpy.types.Panel):
    """Adjustments: Brightness and Contrast of the HDRI."""

    bl_idname = "PLINTH_PT_environment_adjustments"
    bl_label = "Adjustments"
    bl_order = 10

    def draw(self, context: Any) -> None:
        world = context.scene.world
        if not is_backdrop_world(world):
            _draw_custom_world(self.layout)
            return
        env = context.window_manager.plinth_env
        col = self.column()
        sub = col.column()
        sub.active = env.background_on
        # Signed EV (Stage 05 presets sit below 0 EV): a plain number field, not a slider.
        sub.prop(context.window_manager.plinth_ui, "environment_brightness", text="Brightness")
        sub = sub.column()
        sub.enabled = environment_image(world) is not None
        sub.prop(env, "contrast", slider=True)
        col.prop(env, "background_on")


class PLINTH_PT_environment_transform(_EnvironmentPanel, bpy.types.Panel):
    """Transform: Size, Height and Rotation of the HDRI."""

    bl_idname = "PLINTH_PT_environment_transform"
    bl_label = "Transform"
    bl_order = 20

    def draw(self, context: Any) -> None:
        world = context.scene.world
        env = context.window_manager.plinth_env
        col = self.column()
        col.enabled = environment_image(world) is not None
        # A Cycles world is infinitely large: these need the flat floor to mean anything.
        sub = col.column()
        sub.enabled = env.flatten_ground and rig.background_mode(world) == env_core.MODE_LIGHTING
        sub.prop(env, "size")
        sub.prop(env, "height")
        col.prop(env, "rotation")


class PLINTH_PT_environment_background(_EnvironmentPanel, bpy.types.Panel):
    """Background: what the camera sees behind the product."""

    bl_idname = "PLINTH_PT_environment_background"
    bl_label = "Background"
    bl_order = 30

    def draw(self, context: Any) -> None:
        world = context.scene.world
        if not is_backdrop_world(world):
            _draw_custom_world(self.layout)
            return
        env = context.window_manager.plinth_env
        self.layout.column(align=True).prop(env, "background_mode", expand=True)
        mode = env.background_mode
        col = self.column()
        if mode == env_core.MODE_COLOUR:
            col.prop(env, "background_colour")
        elif mode == env_core.MODE_GRADIENT:
            col.prop(env, "gradient_top")
            col.prop(env, "gradient_bottom")
        elif mode == env_core.MODE_BACKPLATE:
            image = rig.backplate_image(world)
            row = self.layout.row(align=True)
            if image is not None:
                row.prop(image, "name", text="")
            else:
                row.label(text="No picture")
            row.operator("plinth.env_open_backplate", text="", icon=icons.OPEN_FILE)


class PLINTH_PT_environment_ground(_EnvironmentPanel, bpy.types.Panel):
    """Ground: shadows, occlusion shadows, reflections, Flatten ground and size."""

    bl_idname = "PLINTH_PT_environment_ground"
    bl_label = "Ground"
    bl_order = 40

    def draw_header(self, context: Any) -> None:
        if ground_object(context.scene) is not None:
            self.layout.prop(context.window_manager.plinth_env, "ground_enabled", text="")

    def draw(self, context: Any) -> None:
        scene = context.scene
        world = scene.world
        env = context.window_manager.plinth_env
        has_ground = ground_object(scene) is not None
        if has_ground:
            col = self.column()
            col.active = env.ground_enabled
            col.prop(env, "ground_shadows")
            sub = col.column()
            sub.active = env.ground_shadows
            sub.prop(env, "ground_shadow_strength", text="Strength", slider=True)
            col.prop(env, "ground_occlusion")
            sub = col.column()
            sub.active = env.ground_occlusion
            sub.prop(env, "ground_occlusion_strength", text="Strength")
            col.prop(env, "ground_reflections_on")
            sub = col.column()
            sub.active = env.ground_reflections_on
            sub.prop(env, "ground_reflections", text="Amount")
            sub.prop(env, "ground_roughness", slider=True)
        else:
            self.layout.operator("plinth.env_add_ground", icon=icons.ADD)
        # Flatten ground belongs to the HDRI, so it works without the ground planes.
        col = self.column()
        sub = col.column()
        sub.enabled = (
            environment_image(world) is not None
            and rig.background_mode(world) == env_core.MODE_LIGHTING
        )
        sub.prop(env, "flatten_ground")
        if has_ground:
            sub = col.column()
            sub.active = env.ground_enabled
            sub.prop(env, "ground_size")
            sub.prop(env, "ground_transparent")


def ensure_panel_order() -> None:
    """Environment has no Blender panels in Studio (raw World Surface not whitelisted)."""
    return None


_CLASSES: tuple[type[Any], ...] = (
    PLINTH_UL_environments,
    PLINTH_OT_env_add,
    PLINTH_OT_env_duplicate,
    PLINTH_OT_env_remove,
    PLINTH_OT_env_open_hdri,
    PLINTH_OT_env_reload_hdri,
    PLINTH_OT_env_open_backplate,
    PLINTH_OT_env_add_ground,
    PLINTH_FH_hdri,
    PLINTH_PG_environment,
    PLINTH_PT_environments,
    PLINTH_PT_environment_adjustments,
    PLINTH_PT_environment_transform,
    PLINTH_PT_environment_background,
    PLINTH_PT_environment_ground,
)


def register() -> None:
    global _PREVIEWS
    if _PREVIEWS is None:
        _PREVIEWS = bpy.utils.previews.new()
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
    if _on_depsgraph_update not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(_on_depsgraph_update)


def unregister() -> None:
    global _PREVIEWS
    if _on_depsgraph_update in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(_on_depsgraph_update)
    if bpy.app.timers.is_registered(_build_pending):
        bpy.app.timers.unregister(_build_pending)
    _PENDING.clear()
    if _PREVIEWS is not None:
        bpy.utils.previews.remove(_PREVIEWS)
        _PREVIEWS = None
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
