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

_SYNCING = False

PAGE_SETTINGS = "SETTINGS"
PAGE_EDITOR = "EDITOR"

# The invisible button grid over the picture. Blender does not keep an EnumProperty's
# item strings alive, so the items live here for as long as the module does.
PIN_GRID_STRIDE = 64
PIN_GRID_COLUMNS = 32
PIN_GRID_ROWS = 16
PIN_GRID_ITEMS = [
    (f"{column}_{row}", "", "Drag to move the light", row * PIN_GRID_STRIDE + column)
    for row in range(PIN_GRID_ROWS)
    for column in range(PIN_GRID_COLUMNS)
]
# Where the last press was and the size of the picture on screen (pixels and cells).
# ``busy``: the panel is drawn without the grid, so Blender lets go of the pressed button.
# ``done``: the drag is over, and the grid comes back after one drawing without it.
_GRID: dict[str, Any] = {
    "cell": (0, 0),
    "size": (32, 16),
    "width": 1.0,
    "busy": False,
    "done": False,
}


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
    node = rig.light_node(world)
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
    node = rig.light_node(world)
    value = max(-10.0, min(10.0, float(ev)))
    try:
        node.inputs["Strength"].default_value = lighting_core.backdrop_strength_from_ev(value)
    except Exception:  # noqa: BLE001
        return
    if rig.designed_lights(world):
        return  # The HDRI keeps its own Brightness.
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
# What each preview currently shows (the pins change without the image changing).
_SHOWN: dict[str, tuple] = {}


def _preview_name(image: Any) -> str:
    return repr(rig.image_key(image)) if image is not None else "no HDRI"


def _pins_shown(world: Any) -> tuple:
    """Everything that the preview draws: the HDRI settings and the pins."""
    active = active_pin(world)
    pins = tuple(
        (
            node == active,
            node.mute,
            rig.pin_shape(node),
            *rig.pin_values(node).values(),
            *node.inputs[rig.PIN_LIGHT_COLOUR].default_value,
        )
        for node in rig.light_pins(world)
    )
    base = rig.base_look(world)
    rotation = rotation_radians(world)
    return (
        get_brightness(world),
        rig.contrast(world),
        rig.contrast_gain(world),
        rig.lighting_on(world),
        0.0 if rotation is None else float(rotation),
        pins,
        base,
    )


def build_preview(world: Any) -> int:
    """Draw the HDRI of ``world`` with its pins; returns the icon id (0 if unreadable)."""
    if world is None or _PREVIEWS is None:
        return 0
    name = _preview_name(environment_image(world))
    shown = _pins_shown(world)
    preview = _PREVIEWS.get(name)
    if preview is None or _SHOWN.get(name) != shown:
        pixels = rig.thumbnail_with_pins(world, active_pin(world), get_brightness(world))
        if pixels is None:
            return 0
        if preview is None:
            preview = _PREVIEWS.new(name)
            preview.image_size = rig.THUMB_SIZE
        preview.image_pixels_float.foreach_set(pixels.ravel())
        _SHOWN[name] = shown
    return int(preview.icon_id)


def _forget_preview(image: Any) -> None:
    if _PREVIEWS is not None:
        _PREVIEWS.pop(_preview_name(image), None)
    rig.forget_image(image)


def _build_pending() -> None:
    for name in list(_PENDING):
        world = bpy.data.worlds.get(name)
        if world is not None:
            build_preview(world)
    _PENDING.clear()
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "PROPERTIES":
                area.tag_redraw()


def preview_icon_id(world: Any) -> int:
    """Icon id of the HDRI thumbnail, or 0 while it is being made (reading a large HDRI
    takes a moment, so drawing the panel never waits for it)."""
    if world is None or _PREVIEWS is None:
        return 0
    image = environment_image(world)
    # A colour or gradient that replaces the HDRI doesn't need the HDRI's pixels.
    if image is None or rig.designed_lights(world) or rig.thumbnail_ready(image):
        return build_preview(world)
    if world.name not in _PENDING:
        _PENDING.add(world.name)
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
    world = _world()
    if world is None or _MODE_IDS[value] == rig.background_mode(world):
        return
    keep = bool(world.get(env_core.KEY_HDRI_LIGHTS, False))
    rig.set_background_mode(world, _MODE_IDS[value], hdri_lights=keep)


def _hdri_lights_get(self: Any) -> bool:
    return not rig.designed_lights(_world())


def _hdri_lights_set(self: Any, value: bool) -> None:
    world = _world()
    if world is None:
        return
    world[env_core.KEY_HDRI_LIGHTS] = bool(value)
    rig.set_background_mode(world, rig.background_mode(world), hdri_lights=bool(value))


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


def _pin_index_get(self: Any) -> int:
    """Row of the active pin: its place among all the world's nodes, which the list filters."""
    world = _world()
    node = active_pin(world)
    return list(world.node_tree.nodes).index(node) if node is not None else -1


def _pin_index_set(self: Any, value: int) -> None:
    world = _world()
    if world is None or world.node_tree is None:
        return
    nodes = world.node_tree.nodes
    if 0 <= value < len(nodes) and rig.is_pin(nodes[value]):
        self["pin"] = nodes[value].name


def active_pin(world: Any) -> Any:
    """The pin selected in the list (the first one when none was picked yet)."""
    pins = rig.light_pins(world)
    chosen = bpy.context.window_manager.plinth_env.get("pin", "")
    return next((node for node in pins if node.name == chosen), pins[0] if pins else None)


class PLINTH_PG_environment(bpy.types.PropertyGroup):
    """UI-only Environment proxies (``wm.plinth_env``); every value reads/writes real data."""

    page: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Page",
        items=(
            (PAGE_SETTINGS, "Settings", "Adjust the HDRI, the background and the ground"),
            (PAGE_EDITOR, "HDRI Editor", "Paint light pins into the HDRI"),
        ),
    )
    pin_index: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Light Pin",
        options={"SKIP_SAVE"},
        get=_pin_index_get,
        set=_pin_index_set,
    )

    rotation: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Rotation",
        description="Turns the HDRI around the product",
        subtype="ANGLE",
        get=_get_rotation,
        set=_set_rotation,
    )
    background_on: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Light the scene",
        description="The HDRI lights the scene and shows in reflections. "
        "Light pins have their own switch",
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
        description="What surrounds the product",
        items=env_core.BACKGROUND_MODES,
        get=_background_mode_get,
        set=_background_mode_set,
    )
    hdri_lights: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Light with the HDRI",
        description="Only the camera sees the colour or gradient; the hidden HDRI lights the "
        "product and shows in reflections",
        get=_hdri_lights_get,
        set=_hdri_lights_set,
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
        "standing there. Needs Background set to HDRI",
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

    def filter_items(self, _context: Any, data: Any, propname: str) -> tuple[list, list]:
        worlds = getattr(data, propname)
        shown = rig.environments()
        flags = bpy.types.UI_UL_list.filter_items_by_name(
            self.filter_name, self.bitflag_filter_item, worlds, "name"
        ) or [self.bitflag_filter_item] * len(worlds)
        return [
            flag if world in shown else 0 for flag, world in zip(flags, worlds, strict=True)
        ], []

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
        # Double-click renames, as in Blender's own lists.
        row.prop(item, "name", text="", emboss=False, icon=icons.WORLD)
        locked = rig.is_locked(item)
        row.operator(
            "plinth.env_lock",
            text="",
            icon=icons.LOCK if locked else icons.UNLOCKED,
            emboss=False,
        ).world_name = item.name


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
            _studio_poll() and _writable(context) and scene is not None and scene.world is not None
        )

    def execute(self, context: Any):
        scene = context.scene
        source = scene.world
        if source is None:
            self.report({"ERROR"}, "No active environment to duplicate")
            return {"CANCELLED"}
        world = source.copy()
        rig.set_locked(world, False)  # A copy is made to be changed.
        world.name = f"{source.name} Copy"
        rig.activate(scene, world)
        worlds = list(bpy.data.worlds)
        if world in worlds:
            context.window_manager.plinth_ui.environment_index = worlds.index(world)
        return {"FINISHED"}


class PLINTH_OT_env_lock(bpy.types.Operator):
    """Lock or unlock one environment of the list."""

    bl_idname = "plinth.env_lock"
    bl_label = "Lock Environment"
    bl_description = "Keep this environment's settings as they are, and stop it being removed"
    bl_options = {"REGISTER", "UNDO"}

    world_name: bpy.props.StringProperty(options={"HIDDEN", "SKIP_SAVE"})  # type: ignore[valid-type]

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll() and _writable(context)

    def execute(self, _context: Any):
        world = bpy.data.worlds.get((self.world_name, None))
        if world is None:
            return {"CANCELLED"}
        rig.set_locked(world, not rig.is_locked(world))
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
            and len(rig.environments()) > 1
            and getattr(context, "scene", None) is not None
            and context.scene.world is not None
            and not rig.is_locked(context.scene.world)
        )

    def execute(self, context: Any):
        scene = context.scene
        world = scene.world
        if world is None:
            return {"CANCELLED"}
        if len(rig.environments()) <= 1:
            self.report({"INFO"}, "Keeping the last environment")
            return {"CANCELLED"}
        bpy.data.worlds.remove(world)
        rig.activate(scene, rig.environments()[0])
        sync_index(context)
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


class PLINTH_OT_env_remove_hdri(bpy.types.Operator):
    """Replace the HDRI with plain white."""

    bl_idname = "plinth.env_remove_hdri"
    bl_label = "Remove HDRI"
    bl_description = (
        "Surround and light the product with plain white instead of the HDRI. "
        "Pick another colour, or the HDRI again, under Background"
    )
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        world = context.scene.world
        return (
            _studio_poll()
            and _writable(context)
            and environment_image(world) is not None
            and not rig.is_locked(world)
        )

    def execute(self, context: Any):
        world = context.scene.world
        rig.set_background_mode(world, env_core.MODE_COLOUR, hdri_lights=False)
        if not rig.designed_lights(world):
            return {"CANCELLED"}
        world[env_core.KEY_HDRI_LIGHTS] = False
        rig.set_background_colour(world, lighting_core.SHADER_WHITE)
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

    @classmethod
    def poll(cls, context: Any) -> bool:
        return super().poll(context) and not rig.is_locked(context.scene.world)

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


class _PinOperator:
    """Shared poll of the light pin operators."""

    bl_options = {"REGISTER", "UNDO"}
    needs_pin = True

    @classmethod
    def poll(cls, context: Any) -> bool:
        world = context.scene.world if context.scene is not None else None
        return (
            _studio_poll()
            and _writable(context)
            and rig.background_node(world) is not None
            and not rig.is_locked(world)
            and (not cls.needs_pin or active_pin(world) is not None)
        )


class PLINTH_OT_env_pin_add(_PinOperator, bpy.types.Operator):
    """Add a light pin."""

    bl_idname = "plinth.env_pin_add"
    bl_label = "Add Light Pin"
    bl_description = "Add a light to the HDRI, up and to the left of the camera"
    needs_pin = False

    def execute(self, context: Any):
        node = rig.add_pin(context.scene, context.scene.world)
        context.window_manager.plinth_env["pin"] = node.name
        return {"FINISHED"}


class PLINTH_OT_env_pin_duplicate(_PinOperator, bpy.types.Operator):
    """Duplicate the selected light pin."""

    bl_idname = "plinth.env_pin_duplicate"
    bl_label = "Duplicate Light Pin"
    bl_description = "Copy the selected light pin"

    def execute(self, context: Any):
        world = context.scene.world
        node = rig.add_pin(context.scene, world, copy_of=active_pin(world))
        context.window_manager.plinth_env["pin"] = node.name
        return {"FINISHED"}


class PLINTH_OT_env_pin_remove(_PinOperator, bpy.types.Operator):
    """Remove the selected light pin."""

    bl_idname = "plinth.env_pin_remove"
    bl_label = "Remove Light Pin"
    bl_description = "Remove the selected light pin"

    def execute(self, context: Any):
        world = context.scene.world
        node = active_pin(world)
        pins = rig.light_pins(world)
        row = pins.index(node)
        rig.remove_pin(world, node)
        pins = rig.light_pins(world)
        # Like Blender's lists: the row above becomes the active one.
        name = pins[max(0, row - 1)].name if pins else ""
        context.window_manager.plinth_env["pin"] = name
        return {"FINISHED"}


def _grid_done(area: Any = None) -> None:
    """The drag is over. The grid returns once the panel was drawn without it: a quick
    click can end before that, and Blender would then ignore the next press."""
    _GRID["done"] = True
    if area is not None:
        area.tag_redraw()


def _grid_back() -> None:
    _GRID["busy"] = _GRID["done"] = False
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "PROPERTIES":
                area.tag_redraw()


def _pin_grid_press(_self: Any, value: int) -> None:
    """A press on the invisible grid: remember the cell and start the drag.

    Blender is still inside the pressed button here. Starting an operator now can free that
    button under it and crash, so the drag starts from a timer, right after the event.
    """
    if _GRID["busy"]:
        return
    context = bpy.context
    _GRID["cell"] = (int(value) % PIN_GRID_STRIDE, int(value) // PIN_GRID_STRIDE)
    _GRID["busy"], _GRID["done"] = True, False
    window, area, region = context.window, context.area, context.region

    def start() -> None:
        try:
            with context.temp_override(window=window, area=area, region=region):
                result = bpy.ops.plinth.env_pin_drag("INVOKE_DEFAULT", True)
        except Exception:  # noqa: BLE001
            result = {"CANCELLED"}
        if "RUNNING_MODAL" not in result:
            _grid_done(area)

    bpy.app.timers.register(start, first_interval=0.0)


class PLINTH_OT_env_pin_drag(bpy.types.Operator):
    """Drag a light pin on the HDRI picture."""

    bl_idname = "plinth.env_pin_drag"
    bl_label = "Drag Light Pin"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll() and _writable(context)

    def _pin_at(
        self,
        pins: list[Any],
        active: Any,
        u: float,
        v: float,
        columns: int,
        rows: int,
    ) -> Any:
        """The pin under the press: the active one, else the topmost."""
        pressed = env_core.pin_direction(*env_core.picture_angles(u, v, self.rotation))
        for pin in (active, *reversed(pins)):
            if pin is None:
                continue
            pu, pv = env_core.picture_uv(
                pin.inputs["Azimuth"].default_value,
                pin.inputs["Elevation"].default_value,
                self.rotation,
            )
            across = abs((u - pu + 0.5) % 1.0 - 0.5) * columns
            down = abs(v - pv) * rows
            inside = rig.pin_covers(pin, pressed)
            # A small pin is easy to miss, so its neighbouring cells count too.
            if inside or (across < 1.5 and down < 1.5):
                return pin
        return None

    def _stop(self, restore: bool) -> None:
        _grid_done(self.area)
        try:
            if restore and self.node is not None:
                self.node.inputs["Azimuth"].default_value = self.start_angles[0]
                self.node.inputs["Elevation"].default_value = self.start_angles[1]
            if restore and self.env is not None:
                self.env["pin"] = self.prev_pin
        except Exception:  # noqa: BLE001
            pass

    def cancel(self, _context: Any) -> None:
        """Blender ended the drag itself, for example because a file was opened."""
        _grid_done()

    def invoke(self, context: Any, event: Any) -> set[str]:
        self.area = context.area
        self.node = None
        self.env = None
        self.prev_pin = ""
        self.start_angles = (0.0, 0.0)
        self.rotation = 0.0
        self.start: tuple[float, float, float, float] = (0.0, 0.0, 0, 0)
        try:
            world = context.scene.world if context.scene is not None else None
            node = active_pin(world)
            if (
                node is None
                or not is_backdrop_world(world)
                or rig.is_locked(world)
                or not _writable(context)
            ):
                return {"CANCELLED"}
            env = context.window_manager.plinth_env
            self.env = env
            self.prev_pin = str(env.get("pin", ""))
            columns, rows = _GRID["size"]
            column, row = _GRID["cell"]
            u = (column + 0.5) / columns
            v = 1.0 - (row + 0.5) / rows
            self.rotation = rotation_radians(world) or 0.0
            hit = self._pin_at(rig.light_pins(world), node, u, v, columns, rows)
            if hit is not None:
                node = hit
                env["pin"] = node.name
                u, v = env_core.picture_uv(
                    node.inputs["Azimuth"].default_value,
                    node.inputs["Elevation"].default_value,
                    self.rotation,
                )
            self.node = node
            self.start_angles = (
                float(node.inputs["Azimuth"].default_value),
                float(node.inputs["Elevation"].default_value),
            )
            self.start = (u, v, float(event.mouse_x), float(event.mouse_y))
            if hit is None:
                # Pressed away from a pin: the active pin jumps there.
                azimuth, elevation = env_core.picture_angles(u, v, self.rotation)
                node.inputs["Azimuth"].default_value = azimuth
                node.inputs["Elevation"].default_value = elevation
            _GRID["busy"], _GRID["done"] = True, False
            if self.area is not None:
                self.area.tag_redraw()
            if event.type == "LEFTMOUSE" and event.value == "RELEASE":
                # A quick click: the button was let go before the drag could start.
                self._stop(restore=False)
                return {"FINISHED"}
            context.window_manager.modal_handler_add(self)
            return {"RUNNING_MODAL"}
        except Exception:  # noqa: BLE001
            self._stop(restore=True)
            return {"CANCELLED"}

    def modal(self, context: Any, event: Any) -> set[str]:
        try:
            if event.type == "MOUSEMOVE":
                node = self.node
                if node is None:
                    raise RuntimeError("no pin to drag")
                u, v, x, y = self.start
                width = max(float(_GRID["width"]), 1.0)
                across = (u + (event.mouse_x - x) / width) % 1.0
                down = v + (event.mouse_y - y) / (width / 2.0)
                down = max(0.0, min(1.0, down))
                azimuth, elevation = env_core.picture_angles(across, down, self.rotation)
                node.inputs["Azimuth"].default_value = azimuth
                node.inputs["Elevation"].default_value = elevation
                if self.area is not None:
                    self.area.tag_redraw()
            elif event.type == "LEFTMOUSE" and event.value == "RELEASE":
                self._stop(restore=False)
                return {"FINISHED"}
            elif event.type in {"ESC", "RIGHTMOUSE"}:
                self._stop(restore=True)
                return {"CANCELLED"}
        except Exception:  # noqa: BLE001
            self._stop(restore=True)
            return {"CANCELLED"}
        return {"RUNNING_MODAL"}


class PLINTH_UL_light_pins(bpy.types.UIList):
    """The light pins: the pin nodes among the world's nodes, by label."""

    bl_idname = "PLINTH_UL_light_pins"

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
        row.use_property_decorate = False
        name = row.row(align=True)
        name.active = not item.mute
        name.prop(item, "label", text="", emboss=False, icon=icons.LIGHT_PIN)
        row.prop(
            item,
            "mute",
            text="",
            icon=icons.PIN_OFF if item.mute else icons.PIN_ON,
            emboss=False,
        )

    def draw_filter(self, _context: Any, _layout: Any) -> None:
        """No filter options: the list is short."""

    def filter_items(self, _context: Any, data: Any, propname: str) -> tuple[list, list]:
        shown = self.bitflag_filter_item
        return [shown if rig.is_pin(node) else 0 for node in getattr(data, propname)], []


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
    """Keep the backplate crop on the render frame and the flat floor under the model.

    Files from older builds also get their light pins separated from the HDRI's Brightness,
    and Shape, Stretch and Angle for them.
    """
    rig.update_pin_groups()
    for item in bpy.data.worlds:
        rig.separate_pins(item)
    world = scene.world
    if world is None or world.library is not None:
        return
    rig.fit_backplate(scene, world)
    if rig.flatten_ground(world):
        rig.place_floor(scene, world)


@bpy.app.handlers.persistent
def _on_depsgraph_update(scene: Any, *_args: Any) -> None:
    # Only in the Studio: opening a file elsewhere in Blender changes nothing. These calls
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


def _grid_allowed(context: Any, world: Any) -> bool:
    """Whether the HDRI Editor page may draw the drag grid over the picture."""
    return (
        world is not None
        and context.window_manager.plinth_env.page == PAGE_EDITOR
        and is_backdrop_world(world)
        and active_pin(world) is not None
        and not rig.is_locked(world)
        and _writable(context)
    )


def _draw_picture(layout: Any, context: Any, world: Any, icon_id: int) -> None:
    """The HDRI picture, as wide as the panel, with the drag grid over it when allowed."""
    unit = 20.0 * context.preferences.system.ui_scale
    units = max(1, min(16, int(context.region.width / unit - 2.6)))
    columns, rows = units * 2, units
    _GRID["size"], _GRID["width"] = (columns, rows), units * unit
    col = layout.column(align=True)
    if _GRID["busy"] and _GRID["done"] and not bpy.app.timers.is_registered(_grid_back):
        bpy.app.timers.register(_grid_back, first_interval=0.0)
    if _grid_allowed(context, world) and not _GRID["busy"]:
        over = col.column(align=True)
        over.ui_units_y = 0.01  # Takes no room, so the picture is drawn over it.
        over.emboss = "NONE"
        gap = over.column()
        gap.ui_units_y = units / 4  # Empty quarter above a 2:1 picture in a square icon.
        gap.label(text="")
        for row in range(rows):
            line = over.row(align=True)
            line.alignment = "CENTER"
            line.scale_y = 0.5
            line = line.row(align=True)
            line.ui_units_x = units
            for column in range(columns):
                cell = line.row(align=True)
                cell.scale_x = 1.0
                cell.prop_enum(
                    context.window_manager,
                    "plinth_pin_cell",
                    f"{column}_{row}",
                    text="",
                    icon="BLANK1",
                )
    picture = col.column()
    picture.ui_units_y = units * 0.75
    picture.template_icon(icon_value=icon_id, scale=units)


class PLINTH_PT_environments(bpy.types.Panel):
    """Environments: the worlds in this file, with New / Remove / Duplicate and a lock."""

    bl_idname = "PLINTH_PT_environments"
    bl_label = "Environments"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "world"
    bl_order = 0

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll()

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
            rows=3,
            maxrows=5,
        )
        buttons = row.column(align=True)
        buttons.operator("plinth.env_add", text="", icon=icons.ADD)
        buttons.operator("plinth.env_remove", text="", icon=icons.REMOVE)
        buttons.separator()
        buttons.operator("plinth.env_duplicate", text="", icon=icons.DUPLICATE)
        world = context.scene.world
        image = environment_image(world)
        env = context.window_manager.plinth_env
        col = layout.column(align=True)
        col.use_property_decorate = False
        designed = rig.designed_lights(world)
        if image is not None or designed or rig.light_pins(world):
            icon_id = preview_icon_id(world)
            if icon_id:
                _draw_picture(layout, context, world, icon_id)
            elif rig.thumbnail_ready(image):
                col.label(text="The HDRI file is missing", icon=icons.WARNING)
            else:
                col.label(text="Loading preview…", icon=icons.INFO)
        layout.row(align=True).prop(env, "page", expand=True)
        if env.page != PAGE_SETTINGS:
            return
        row = layout.row(align=True)
        if designed:
            gradient = env.background_mode == env_core.MODE_GRADIENT
            row.label(text="Gradient, no HDRI" if gradient else "Plain colour, no HDRI")
        elif image is not None:
            name = row.row(align=True)
            name.enabled = not rig.is_locked(world)
            name.prop(image, "name", text="")
        else:
            row.label(text="No HDRI")
        row.operator("plinth.env_open_hdri", text="", icon=icons.OPEN_FILE)
        if image is not None and not designed:
            row.operator("plinth.env_reload_hdri", text="", icon=icons.RELOAD)
            row.operator("plinth.env_remove_hdri", text="", icon=icons.CLEAR)


class _EnvironmentPanel:
    if TYPE_CHECKING:
        layout: Any

    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "world"

    page = PAGE_SETTINGS

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll() and context.window_manager.plinth_env.page == cls.page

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
        col.enabled = not rig.is_locked(world)
        designed = rig.designed_lights(world)
        sub = col.column()
        sub.active = env.background_on or designed
        # Signed EV (Stage 05 presets sit below 0 EV): a plain number field, not a slider.
        sub.prop(context.window_manager.plinth_ui, "environment_brightness", text="Brightness")
        sub = sub.column()
        if designed:
            return  # Contrast and the switch belong to the HDRI.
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
        has_hdri = environment_image(world) is not None and not rig.designed_lights(world)
        has_picture = has_hdri or bool(rig.light_pins(world))
        col.enabled = has_picture and not rig.is_locked(world)
        # A Cycles world is infinitely large: these need the flat floor to mean anything.
        sub = col.column()
        sub.enabled = env.flatten_ground and rig.background_mode(world) == env_core.MODE_LIGHTING
        sub.prop(env, "size")
        sub.prop(env, "height")
        col.prop(env, "rotation")


class PLINTH_PT_environment_background(_EnvironmentPanel, bpy.types.Panel):
    """Background: what surrounds the product, or only what the camera sees behind it."""

    bl_idname = "PLINTH_PT_environment_background"
    bl_label = "Background"
    bl_order = 30

    def draw(self, context: Any) -> None:
        world = context.scene.world
        if not is_backdrop_world(world):
            _draw_custom_world(self.layout)
            return
        env = context.window_manager.plinth_env
        self.layout.enabled = not rig.is_locked(world)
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
        designed = mode in (env_core.MODE_COLOUR, env_core.MODE_GRADIENT)
        if designed and environment_image(world) is not None:
            col.prop(env, "hdri_lights")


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
            and not rig.is_locked(world)
        )
        sub.prop(env, "flatten_ground")
        if has_ground:
            sub = col.column()
            sub.active = env.ground_enabled
            sub.prop(env, "ground_size")
            sub.prop(env, "ground_transparent")


class PLINTH_PT_environment_pins(_EnvironmentPanel, bpy.types.Panel):
    """HDRI Editor: the light pins and the settings of the selected one."""

    bl_idname = "PLINTH_PT_environment_pins"
    bl_label = "Light Pins"
    bl_order = 50
    page = PAGE_EDITOR

    def draw(self, context: Any) -> None:
        layout = self.layout
        world = context.scene.world
        if not is_backdrop_world(world):
            _draw_custom_world(layout)
            return
        layout.enabled = not rig.is_locked(world)
        row = layout.row()
        row.template_list(
            "PLINTH_UL_light_pins",
            "",
            world.node_tree,
            "nodes",
            context.window_manager.plinth_env,
            "pin_index",
            rows=3,
            maxrows=6,
        )
        buttons = row.column(align=True)
        buttons.operator("plinth.env_pin_add", text="", icon=icons.ADD)
        buttons.operator("plinth.env_pin_remove", text="", icon=icons.REMOVE)
        buttons.separator()
        buttons.operator("plinth.env_pin_duplicate", text="", icon=icons.DUPLICATE)
        node = active_pin(world)
        if node is None:
            return
        # The node's own inputs, so the values can be undone and keyframed like any other.
        col = self.column()
        col.active = not node.mute
        stretched = rig.pin_values(node)["Stretch"] > env_core.PIN_ROUND
        turns = stretched or rig.pin_shape(node) == env_core.PIN_SHAPE_BOX
        for name in (rig.PIN_SHAPE, *rig.PIN_FLOATS, rig.PIN_LIGHT_COLOUR):
            if name not in node.inputs:
                continue  # A pin linked from a file of an older build.
            row = col.row()
            row.active = name != "Angle" or turns
            row.prop(node.inputs[name], "default_value", text=name.removeprefix("Light "))


def ensure_panel_order() -> None:
    """Environment has no Blender panels in Studio (raw World Surface not whitelisted)."""
    return None


_CLASSES: tuple[type[Any], ...] = (
    PLINTH_UL_environments,
    PLINTH_OT_env_add,
    PLINTH_OT_env_duplicate,
    PLINTH_OT_env_lock,
    PLINTH_OT_env_remove,
    PLINTH_OT_env_open_hdri,
    PLINTH_OT_env_remove_hdri,
    PLINTH_OT_env_reload_hdri,
    PLINTH_OT_env_open_backplate,
    PLINTH_OT_env_add_ground,
    PLINTH_OT_env_pin_add,
    PLINTH_OT_env_pin_duplicate,
    PLINTH_OT_env_pin_remove,
    PLINTH_OT_env_pin_drag,
    PLINTH_UL_light_pins,
    PLINTH_FH_hdri,
    PLINTH_PG_environment,
    PLINTH_PT_environments,
    PLINTH_PT_environment_adjustments,
    PLINTH_PT_environment_transform,
    PLINTH_PT_environment_background,
    PLINTH_PT_environment_ground,
    PLINTH_PT_environment_pins,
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
    if not hasattr(bpy.types.WindowManager, "plinth_pin_cell"):
        try:
            bpy.types.WindowManager.plinth_pin_cell = bpy.props.EnumProperty(  # type: ignore[attr-defined]
                items=PIN_GRID_ITEMS,
                get=lambda _self: 0,
                set=_pin_grid_press,
                options={"SKIP_SAVE"},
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
    _SHOWN.clear()
    if bpy.app.timers.is_registered(_grid_back):
        bpy.app.timers.unregister(_grid_back)
    _GRID["busy"] = _GRID["done"] = False
    if hasattr(bpy.types.WindowManager, "plinth_pin_cell"):
        try:
            delattr(bpy.types.WindowManager, "plinth_pin_cell")
        except Exception:  # noqa: BLE001
            pass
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
