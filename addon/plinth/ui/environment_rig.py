# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Environment tab data: reads and edits the ordinary world nodes behind each control.

Works on Stage 05 studio worlds and on any world whose output is lit by a Background node
(Blender's default world, an HDRI world from another file). Reading never changes a world;
the first edit names the nodes Plinth uses and inserts only what that control needs:

* **Contrast**: a ``Plinth Contrast`` group (Gamma, then a gain that keeps the HDRI's mean
  luminance) between the Environment Texture and the Background.
* **Background**: the node linked to the camera side of ``Camera Backdrop Mix``.
* **Flatten ground**: a ``Plinth Flatten Ground`` group in front of the HDRI's Mapping node.
  For camera rays it replaces the view direction with the direction from the projection point
  to where the ray meets a flat floor or the dome around it. It is world shading and not a
  mesh because a Cycles shadow catcher only composites over the world: a dome mesh behind the
  catcher is not drawn.

* **Light pins**: one ``Plinth Light Pin`` group per pin, in a row between the HDRI (after
  Contrast) and the Background. The node's inputs are the pin's settings, its label is the
  name and muting it switches the pin off.

Built-in nodes only, no drivers: the file renders the same in Blender without Plinth.
"""

from __future__ import annotations

import math
from typing import Any

import bpy
import numpy as np
from mathutils import Euler, Vector

from ..core import environment as core
from ..core import lighting as lighting_core
from . import lighting_builder as builder
from . import surround

BACKGROUND_NODE = "Backdrop Background"
HDRI_NODE = "Backdrop HDRI"
MAPPING_NODE = "Backdrop Rotation"
COORDS_NODE = "Backdrop Coordinates"
DESIGNED_NODE = "Designed Backdrop"
GRADIENT_NODE = "Backdrop Gradient"
CAMERA_MIX_NODE = "Camera Backdrop Mix"
CAMERA_RAY_NODE = "Camera Ray"
GRADIENT_HEIGHT_NODE = "Backdrop Gradient Height"
BACKPLATE_NODE = "Plinth Backplate"
BACKPLATE_IMAGE_NODE = "Plinth Backplate Image"
BACKPLATE_FIT_NODE = "Plinth Backplate Fit"
CONTRAST_NODE = "Plinth Contrast"
FLATTEN_NODE = "Plinth Flatten Ground"
CONTRAST_GROUP = "Plinth Contrast"
FLATTEN_GROUP = "Plinth Flatten Ground"
PIN_GROUP = "Plinth Light Pin"
PIN_BACKGROUND_NODE = "Plinth Pin Light"
PIN_ADD_NODE = "Plinth Add Pin Light"
PIN_LIGHT_COLOUR = "Light Colour"

DEFAULT_HDRI = "studio.exr"
DEFAULT_COLOUR = lighting_core.BACKGROUND_COLOUR
DEFAULT_GRADIENT_TOP = lighting_core.BACKGROUND_GRADIENT_TOP

# ---------------------------------------------------------------------------
# Finding nodes


def _node(world: Any, name: str, idname: str) -> Any:
    tree = getattr(world, "node_tree", None)
    node = tree.nodes.get(name) if tree is not None else None
    return node if node is not None and node.bl_idname == idname else None


def _source(socket: Any) -> Any:
    """The node linked into ``socket`` (or None)."""
    return socket.links[0].from_node if socket.is_linked else None


def background_node(world: Any) -> Any:
    """The Background node that lights the scene, or None when the world is custom."""
    node = _node(world, BACKGROUND_NODE, "ShaderNodeBackground")
    if node is not None:
        return node
    tree = getattr(world, "node_tree", None)
    if tree is None:
        return None
    output = tree.get_output_node("CYCLES")
    node = _source(output.inputs["Surface"]) if output is not None else None
    return node if node is not None and node.bl_idname == "ShaderNodeBackground" else None


def hdri_node(world: Any) -> Any:
    """The Environment Texture that lights the scene (or None)."""
    node = _node(world, HDRI_NODE, "ShaderNodeTexEnvironment")
    if node is not None:
        return node
    background = background_node(world)
    source = _source(background.inputs["Color"]) if background is not None else None
    while source is not None and is_pin(source):
        source = _source(source.inputs["Color"])
    if source is not None and source.name == CONTRAST_NODE:
        source = _source(source.inputs["Color"])
    if source is not None and source.bl_idname == "ShaderNodeTexEnvironment":
        return source
    return None


def hdri_image(world: Any) -> Any:
    node = hdri_node(world)
    return node.image if node is not None else None


def mapping_node(world: Any) -> Any:
    node = _node(world, MAPPING_NODE, "ShaderNodeMapping")
    if node is not None:
        return node
    texture = hdri_node(world)
    source = _source(texture.inputs["Vector"]) if texture is not None else None
    return source if source is not None and source.bl_idname == "ShaderNodeMapping" else None


def adopt(world: Any) -> bool:
    """Give the lighting nodes the names Plinth's tools look for. False for a custom world."""
    background = background_node(world)
    if background is None:
        return False
    texture = hdri_node(world)
    mapping = mapping_node(world)
    background.name = BACKGROUND_NODE
    if texture is not None:
        texture.name = HDRI_NODE
    if mapping is not None:
        mapping.name = MAPPING_NODE
    return True


def _new(tree: Any, idname: str, name: str, location: tuple[float, float]) -> Any:
    node = tree.nodes.get(name)
    if node is None or node.bl_idname != idname:
        node = tree.nodes.new(idname)
        node.name = name
        node.location = location
    return node


# ---------------------------------------------------------------------------
# HDRI samples: the mean for Contrast and the preview thumbnail

_SAMPLES: dict[tuple, tuple[np.ndarray, np.ndarray] | None] = {}
_THUMBS: dict[tuple, np.ndarray | None] = {}
# Linear thumbnail (already divided by the 98 % exposure), so the settings redraw
# without reading the image's pixels again.
_THUMBS_LINEAR: dict[tuple, np.ndarray | None] = {}
# What the thumbnail was divided by, so pins are drawn at the same exposure.
_THUMB_EXPOSURE: dict[tuple, float] = {}
_MAX_SAMPLES = 200_000
THUMB_SIZE = (256, 128)


def image_key(image: Any) -> tuple:
    return (image.name_full, image.filepath, tuple(image.size))


def forget_image(image: Any) -> None:
    """Drop cached samples (the file was reloaded)."""
    for cache in (_SAMPLES, _THUMBS, _THUMBS_LINEAR):
        cache.pop(image_key(image), None)


def _analyse(image: Any) -> None:
    key = image_key(image)
    width, height = image.size
    channels = int(image.channels)
    if width * height <= 0 or len(image.pixels) != width * height * channels:
        _SAMPLES[key] = _THUMBS[key] = _THUMBS_LINEAR[key] = None
        return
    buffer = np.empty(width * height * channels, dtype=np.float32)
    image.pixels.foreach_get(buffer)
    pixels = buffer.reshape(height, width, channels)
    if channels < 3:
        pixels = np.repeat(pixels[:, :, :1], 3, axis=2)
    pixels = pixels[:, :, :3]

    # Thumbnail: nearest rows and columns, exposed so the brightest 2 % just clip.
    # Never brightened: a dark HDRI has to look dark, like the light it gives.
    rows = (np.arange(THUMB_SIZE[1]) + 0.5) * height / THUMB_SIZE[1]
    cols = (np.arange(THUMB_SIZE[0]) + 0.5) * width / THUMB_SIZE[0]
    small = np.nan_to_num(pixels[rows.astype(int)][:, cols.astype(int)]).clip(0.0)
    if image.is_float:
        exposure = max(float(np.quantile(small.max(axis=2), 0.98)), 1.0)
        linear = small / exposure
    else:
        # A display-encoded picture (a PNG) is converted, so the same sums hold.
        exposure = 1.0
        linear = small**2.2
    _THUMB_EXPOSURE[key] = exposure
    _THUMBS_LINEAR[key] = linear.astype(np.float32)
    thumb = np.ones((THUMB_SIZE[1], THUMB_SIZE[0], 4), dtype=np.float32)
    thumb[:, :, :3] = linear.clip(0.0, 1.0) ** (1.0 / 2.2)
    _THUMBS[key] = thumb

    # Samples: every very bright pixel (a sun is a handful of them) plus an even stride of
    # the rest, weighted by how much of the sphere each row covers.
    row_weight = np.sin((np.arange(height) + 0.5) / height * np.pi).astype(np.float32)
    weight = np.repeat(row_weight, width)
    flat = np.nan_to_num(pixels.reshape(-1, 3)).clip(0.0)
    count = len(flat)
    if count > _MAX_SAMPLES:
        peak = flat.max(axis=1)
        bright = peak >= np.partition(peak, count - _MAX_SAMPLES // 4)[count - _MAX_SAMPLES // 4]
        rest = np.flatnonzero(~bright)
        # An odd stride does not line up with the image columns.
        stride = max(1, len(rest) // (_MAX_SAMPLES // 2)) | 1
        picked = rest[::stride]
        flat = np.concatenate([flat[bright], flat[picked]])
        scale = len(rest) / max(1, len(picked))
        weight = np.concatenate([weight[bright], weight[picked] * scale])
    _SAMPLES[key] = (flat, weight)


def thumbnail_ready(image: Any) -> bool:
    return image_key(image) in _THUMBS


def thumbnail(image: Any) -> np.ndarray | None:
    """RGBA display pixels (128 rows, 256 columns, bottom row first), None if unreadable."""
    if not thumbnail_ready(image):
        _analyse(image)
    return _THUMBS[image_key(image)]


def _linear_thumbnail(image: Any) -> np.ndarray | None:
    """The cached linear thumbnail (divided by the 98 % exposure), bottom row first."""
    if not thumbnail_ready(image):
        _analyse(image)
    return _THUMBS_LINEAR[image_key(image)]


def _roll_columns(pixels: np.ndarray, shift: float) -> np.ndarray:
    """Move the columns right by ``shift`` pixels, interpolating and wrapping."""
    width = pixels.shape[1]
    shift = shift % width
    if shift == 0.0:
        return pixels
    source = (np.arange(width) - shift) % width
    low = np.floor(source).astype(int)
    high = (low + 1) % width
    frac = (source - low).astype(np.float32)[None, :, None]
    return pixels[:, low] * (1.0 - frac) + pixels[:, high] * frac


def contrast_gain(world: Any) -> float:
    """The Gain input of the ``Plinth Contrast`` node (1 when the world has none)."""
    node = _node(world, CONTRAST_NODE, "ShaderNodeGroup")
    return float(node.inputs["Gain"].default_value) if node is not None else 1.0


def lighting_on(world: Any) -> bool:
    """Whether the HDRI still lights the scene (Background Strength above zero)."""
    node = background_node(world)
    return node is None or float(node.inputs["Strength"].default_value) > 1.0e-5


def designed_lights(world: Any) -> bool:
    """Whether the colour or gradient surrounds and lights the product, not the HDRI."""
    if _camera_mix(world) is None:
        return False
    node = light_node(world)
    return node is not None and node.name == DESIGNED_NODE


def _designed_picture(world: Any) -> np.ndarray:
    """The colour or gradient that lights the product, by height (linear, 1 x 1 or rows x 1)."""
    if background_mode(world) != core.MODE_GRADIENT:
        return np.array(background_colour(world), dtype=np.float32)[None, None, :]
    ramp = _node(world, GRADIENT_NODE, "ShaderNodeValToRGB").color_ramp
    height = THUMB_SIZE[1]
    up = np.sin(np.pi * ((np.arange(height) + 0.5) / height - 0.5))
    rows = [tuple(ramp.evaluate(0.5 + 0.5 * float(value)))[:3] for value in up]
    return np.array(rows, dtype=np.float32)[:, None, :]


def base_look(world: Any) -> tuple:
    """What lights the product besides the pins when that is not the HDRI, to compare."""
    if designed_lights(world):
        return tuple(_designed_picture(world).ravel().tolist())
    return tuple(_pins_base_colour(world)) if hdri_image(world) is None else ()


def thumbnail_with_pins(
    world: Any, active: Any = None, brightness: float = 0.0
) -> np.ndarray | None:
    """The HDRI picture as the product sees it, with all settings and the light pins.

    ``brightness`` is the tab's Brightness in EV. Pins are blended in display space, so
    Softness, Brightness and Colour show, and they do not get the HDRI Brightness.
    """
    image = hdri_image(world)
    width, height = THUMB_SIZE
    designed = designed_lights(world)
    if designed:
        look = (_designed_picture(world) * 2.0 ** float(brightness)).clip(0.0, 1.0)
        picture = np.broadcast_to(look ** (1.0 / 2.2), (height, width, 3)).astype(np.float32)
    elif image is not None:
        linear = _linear_thumbnail(image)
        if linear is None:
            return None
        exposure = _THUMB_EXPOSURE.get(image_key(image), 1.0)
        adjusted = (
            (linear * exposure) ** contrast(world)
            * contrast_gain(world)
            * (2.0 ** float(brightness))
            / exposure
        )
        picture = adjusted.clip(0.0, 1.0) ** (1.0 / 2.2)
    else:
        colour = _pins_base_colour(world).clip(0.0, 1.0) ** (1.0 / 2.2)
        picture = np.broadcast_to(colour, (height, width, 3)).astype(np.float32).copy()
    rotation = 0.0
    mapping = mapping_node(world)
    if mapping is not None:
        rotation = float(mapping.inputs["Rotation"].default_value[2])
    picture = _roll_columns(picture, rotation / (2.0 * np.pi) * width)
    if not designed and not lighting_on(world):
        picture = picture * 0.25
    pins = light_pins(world)
    outline = np.zeros((height, width), dtype=np.float32)
    if pins:
        azimuth = -2.0 * np.pi * ((np.arange(width) + 0.5) / width - 0.5)
        elevation = np.pi * ((np.arange(height) + 0.5) / height - 0.5)[:, None]
        for node in pins:
            values = pin_values(node)
            # The picture shows world azimuths: a pin sits at its azimuth - rotation.
            pin_azimuth = core.wrap_angle(values["Azimuth"] - rotation)
            flat = np.cos(elevation)
            rays = np.stack(
                np.broadcast_arrays(
                    flat * np.cos(azimuth), flat * np.sin(azimuth), np.sin(elevation)
                ),
                axis=2,
            )
            shape = pin_shape(node)
            angle = _pin_distance(rays, values, shape, pin_azimuth)
            outer = values["Size"] / 2.0
            if node == active:
                # Just outside the light, two pixels wide with smooth edges.
                pixels = (angle - outer) * height / np.pi
                outline = (1.5 - np.abs(pixels - 1.0)).clip(0.0, 1.0).astype(np.float32)
            if node.mute:
                continue
            if shape == core.PIN_SHAPE_RING:
                angle = np.abs(angle - core.PIN_RING_MIDDLE * outer) / core.PIN_RING_HALF_WIDTH
            edge = outer * max(values["Softness"], core.PIN_MIN_SOFTNESS)
            mask = ((outer - angle) / edge).clip(0.0, 1.0)
            mask = mask * mask * (3.0 - 2.0 * mask)
            strength = float(values["Brightness"])
            alpha = (mask * strength / (strength + 3.0)).astype(np.float32)[:, :, None]
            colour = np.array(node.inputs[PIN_LIGHT_COLOUR].default_value[:3], dtype=np.float32)
            display = colour.clip(0.0, 1.0) ** (1.0 / 2.2)
            picture = picture * (1.0 - alpha) + display[None, None, :] * alpha
    result = np.ones((height, width, 4), dtype=np.float32)
    result[:, :, :3] = picture.clip(0.0, 1.0)
    if outline.any():
        # A white or black outline would look like part of the light.
        colour = np.array(
            surround.selection_colour() or lighting_core.SHADER_WHITE[:3], dtype=np.float32
        )
        alpha = outline[:, :, None]
        result[:, :, :3] = result[:, :, :3] * (1.0 - alpha) + colour * alpha
    return result


def _luminance(colours: np.ndarray) -> np.ndarray:
    return colours @ np.array(lighting_core.LUMINANCE_WEIGHTS, dtype=np.float32)


def _gain_for(image: Any, contrast: float) -> float:
    if image is None:
        return 1.0
    key = image_key(image)
    if key not in _SAMPLES:
        _analyse(image)
    samples = _SAMPLES[key]
    if samples is None:
        return 1.0
    colours, weight = samples
    before = float(np.average(_luminance(colours), weights=weight))
    after = float(np.average(_luminance(colours**contrast), weights=weight))
    return core.contrast_gain(before, after)


# ---------------------------------------------------------------------------
# Contrast


def _contrast_group() -> Any:
    group = bpy.data.node_groups.get(CONTRAST_GROUP)
    if group is not None:
        return group
    group = bpy.data.node_groups.new(CONTRAST_GROUP, "ShaderNodeTree")
    face = group.interface
    face.new_socket("Color", in_out="INPUT", socket_type="NodeSocketColor")
    for name in ("Contrast", "Gain"):
        socket = face.new_socket(name, in_out="INPUT", socket_type="NodeSocketFloat")
        socket.default_value = 1.0
        socket.min_value = 0.0
    face.new_socket("Color", in_out="OUTPUT", socket_type="NodeSocketColor")
    source = _new(group, "NodeGroupInput", "Input", (-400.0, 0.0))
    power = _new(group, "ShaderNodeGamma", "Contrast", (-180.0, 0.0))
    gain = _new(group, "ShaderNodeVectorMath", "Gain", (20.0, 0.0))
    gain.operation = "SCALE"
    sink = _new(group, "NodeGroupOutput", "Output", (220.0, 0.0))
    group.links.new(source.outputs["Color"], power.inputs["Color"])
    group.links.new(source.outputs["Contrast"], power.inputs["Gamma"])
    group.links.new(power.outputs["Color"], gain.inputs[0])
    group.links.new(source.outputs["Gain"], gain.inputs["Scale"])
    group.links.new(gain.outputs["Vector"], sink.inputs["Color"])
    return group


def contrast(world: Any) -> float:
    node = _node(world, CONTRAST_NODE, "ShaderNodeGroup")
    return float(node.inputs["Contrast"].default_value) if node is not None else 1.0


def set_contrast(world: Any, value: float) -> None:
    if hdri_node(world) is None or not adopt(world):
        return
    value = core.clamp_contrast(value)
    tree = world.node_tree
    texture = hdri_node(world)
    node = _node(world, CONTRAST_NODE, "ShaderNodeGroup")
    if node is None:
        node = _new(tree, "ShaderNodeGroup", CONTRAST_NODE, (-40.0, 300.0))
        node.node_tree = _contrast_group()
        for link in list(texture.outputs["Color"].links):
            tree.links.new(node.outputs["Color"], link.to_socket)
        tree.links.new(texture.outputs["Color"], node.inputs["Color"])
    node.inputs["Contrast"].default_value = value
    node.inputs["Gain"].default_value = _gain_for(texture.image, value)


# ---------------------------------------------------------------------------
# Rotation


def ensure_mapping(world: Any) -> Any:
    """The HDRI's Mapping node, inserted when the world has none yet."""
    node = mapping_node(world)
    if node is not None or hdri_node(world) is None or not adopt(world):
        return node
    tree = world.node_tree
    vector = hdri_node(world).inputs["Vector"]
    node = _new(tree, "ShaderNodeMapping", MAPPING_NODE, (-580.0, 160.0))
    if vector.is_linked:
        source = vector.links[0].from_socket
    else:
        coords = _new(tree, "ShaderNodeTexCoord", COORDS_NODE, (-900.0, 160.0))
        source = coords.outputs["Generated"]
    tree.links.new(source, node.inputs["Vector"])
    tree.links.new(node.outputs["Vector"], vector)
    return node


# ---------------------------------------------------------------------------
# Light pins

PIN_SHAPE = "Shape"
PIN_FLOATS = ("Azimuth", "Elevation", "Size", "Stretch", "Angle", "Softness", "Brightness")
# What a pin from a build without these inputs does.
_PIN_MISSING = {"Stretch": core.PIN_ROUND, "Angle": 0.0}


def pin_values(node: Any) -> dict[str, float]:
    """The number settings of a pin node."""
    values = {}
    for name in PIN_FLOATS:
        socket = node.inputs.get(name)
        values[name] = float(socket.default_value) if socket else _PIN_MISSING.get(name, 0.0)
    return values


def pin_shape(node: Any) -> str:
    socket = node.inputs.get(PIN_SHAPE)
    shape = socket.default_value if socket is not None else ""
    return shape if shape in core.PIN_SHAPES else core.PIN_SHAPE_ROUND


def _pin_distance(
    rays: np.ndarray, values: dict[str, float], shape: str, azimuth: float
) -> np.ndarray:
    """How far each unit direction is from the pin's middle, as the shape measures it: the
    pin is everything up to half its Size. The hole of a ring counts as the ring."""
    centre = np.array(core.pin_direction(azimuth, values["Elevation"]))
    along, across = core.pin_axes(azimuth, values["Elevation"], values["Angle"])
    half = core.pin_half_line(values["Size"], values["Stretch"])
    forward = rays @ centre
    side = np.abs(rays @ np.array(along))
    to_end = np.arccos((side * np.sin(half) + forward * np.cos(half)).clip(-1.0, 1.0))
    to_line = np.arcsin(np.abs(rays @ np.array(across)).clip(0.0, 1.0))
    way = np.arctan2(side, forward)
    if shape == core.PIN_SHAPE_BOX:
        return np.maximum(way - half, to_line)
    return np.where(way < half, to_line, to_end)


def pin_covers(node: Any, direction: tuple[float, float, float]) -> bool:
    """Whether the pin's light reaches the unit ``direction`` (in the HDRI's own space)."""
    values = pin_values(node)
    distance = _pin_distance(np.array(direction), values, pin_shape(node), values["Azimuth"])
    return float(distance) <= values["Size"] / 2.0


def _is_pin_group(group: Any) -> bool:
    # Appending from another file can add a number: "Plinth Light Pin.001".
    return group.name == PIN_GROUP or group.name.rpartition(".")[0] == PIN_GROUP


def update_pin_groups() -> bool:
    """Give the pins of files from build v15 or older Shape, Stretch and Angle; they stay round."""
    changed = False
    for group in bpy.data.node_groups:
        if _is_pin_group(group) and group.library is None:
            if PIN_SHAPE not in group.interface.items_tree:
                _build_pin_group(group)
                changed = True
                for world in bpy.data.worlds:
                    for node in light_pins(world):
                        if node.node_tree == group:  # New inputs start at zero.
                            node.inputs[PIN_SHAPE].default_value = core.PIN_SHAPE_ROUND
                            for name, value in _PIN_MISSING.items():
                                node.inputs[name].default_value = value
    return changed


def _pin_group() -> Any:
    update_pin_groups()
    group = bpy.data.node_groups.get(PIN_GROUP)
    if group is None:
        group = bpy.data.node_groups.new(PIN_GROUP, "ShaderNodeTree")
        _build_pin_group(group)
    return group


def _build_pin_group(group: Any) -> None:
    """Adds a soft-edged light around one direction to the incoming colour: a round, box
    or ring shape that can be stretched into a strip. Existing inputs keep their values."""
    face, links = group.interface, group.links
    existing = {
        item.name
        for item in face.items_tree
        if item.item_type == "SOCKET" and item.in_out == "INPUT"
    }
    group.nodes.clear()
    if not existing:
        face.new_socket("Color", in_out="INPUT", socket_type="NodeSocketColor")
        face.new_socket("Vector", in_out="INPUT", socket_type="NodeSocketVector")
    if PIN_SHAPE not in existing:
        face.new_socket(PIN_SHAPE, in_out="INPUT", socket_type="NodeSocketMenu")
    half = math.pi / 2.0
    for name, subtype, default, low, high, tip in (
        ("Azimuth", "ANGLE", 0.0, -math.pi, math.pi, "Where the light is around the product"),
        ("Elevation", "ANGLE", 0.0, -half, half, "How high the light is"),
        (
            "Size",
            "ANGLE",
            core.PIN_SIZE,
            core.PIN_MIN_SIZE,
            core.PIN_MAX_SIZE,
            "How wide the light is, seen from the product",
        ),
        (
            "Stretch",
            "NONE",
            core.PIN_ROUND,
            core.PIN_ROUND,
            core.PIN_MAX_STRETCH,
            "How many times longer than wide the light is; 1 is round",
        ),
        ("Angle", "ANGLE", 0.0, -math.pi, math.pi, "Turns a stretched light; 0 lies flat"),
        ("Softness", "FACTOR", core.PIN_SOFTNESS, 0.0, 1.0, "How much the edge fades out"),
        ("Brightness", "NONE", core.PIN_BRIGHTNESS, 0.0, 1.0e6, "How bright the light is"),
    ):
        if name in existing:
            continue
        socket = face.new_socket(name, in_out="INPUT", socket_type="NodeSocketFloat")
        socket.subtype = subtype
        socket.default_value = default
        socket.min_value = low
        socket.max_value = high
        socket.description = tip
    if not existing:
        socket = face.new_socket(PIN_LIGHT_COLOUR, in_out="INPUT", socket_type="NodeSocketColor")
        socket.default_value = lighting_core.SHADER_WHITE
        socket.description = "Colour of the light"
        face.new_socket("Color", in_out="OUTPUT", socket_type="NodeSocketColor")
    column = 0

    def add(idname: str, name: str, operation: str = "", *inputs: Any) -> Any:
        nonlocal column
        node = _new(group, idname, name, (column * 180.0 - 1200.0, (column % 3) * -180.0))
        column += 1
        if operation:
            node.operation = operation
        for socket, value in zip(node.inputs, inputs, strict=False):
            if isinstance(value, bpy.types.NodeSocket):
                links.new(value, socket)
            else:
                socket.default_value = value
        return node

    def scalar(name: str, operation: str, *inputs: Any) -> Any:
        return add("ShaderNodeMath", name, operation, *inputs).outputs["Value"]

    source = add("NodeGroupInput", "Input").outputs
    flat = scalar("Flat", "COSINE", source["Elevation"])
    cos = scalar("Cos", "COSINE", source["Azimuth"])
    sin = scalar("Sin", "SINE", source["Azimuth"])
    x = scalar("X", "MULTIPLY", flat, cos)
    y = scalar("Y", "MULTIPLY", flat, sin)
    z = scalar("Z", "SINE", source["Elevation"])
    centre = add("ShaderNodeCombineXYZ", "Pin Direction", "", x, y, z).outputs["Vector"]
    ray = add("ShaderNodeVectorMath", "Ray", "NORMALIZE", source["Vector"]).outputs["Vector"]
    outer = scalar("Radius", "MULTIPLY", source["Size"], 0.5)

    def dot(name: str, direction: Any) -> Any:
        return add("ShaderNodeVectorMath", name, "DOT_PRODUCT", ray, direction).outputs["Value"]

    # The pin's own flat direction (to the right in the picture) and up, then turned by Angle.
    right = add(
        "ShaderNodeCombineXYZ", "Right", "", sin, scalar("-Cos", "MULTIPLY", cos, -1.0), 0.0
    ).outputs["Vector"]
    up = add("ShaderNodeVectorMath", "Up", "CROSS_PRODUCT", right, centre).outputs["Vector"]
    turn_cos = scalar("Turn Cos", "COSINE", source["Angle"])
    turn_sin = scalar("Turn Sin", "SINE", source["Angle"])
    to_right, to_up, forward = dot("To Right", right), dot("To Up", up), dot("Forward", centre)
    along = scalar(
        "Along",
        "ADD",
        scalar("Along Right", "MULTIPLY", to_right, turn_cos),
        scalar("Along Up", "MULTIPLY", to_up, turn_sin),
    )
    across = scalar(
        "Across",
        "SUBTRACT",
        scalar("Across Up", "MULTIPLY", to_up, turn_cos),
        scalar("Across Right", "MULTIPLY", to_right, turn_sin),
    )
    # A line of this half length through the centre; the light is everything near it.
    longer = scalar("Extra Length", "SUBTRACT", source["Stretch"], core.PIN_ROUND)
    longer = scalar("Never Shorter", "MAXIMUM", longer, 0.0)
    line = scalar("Half Line", "MINIMUM", scalar("Line", "MULTIPLY", outer, longer), math.pi)
    side = scalar("Side", "ABSOLUTE", along)
    cosine = scalar(
        "End Cosine",
        "ADD",
        scalar("End Side", "MULTIPLY", side, scalar("Line Sin", "SINE", line)),
        scalar("End Forward", "MULTIPLY", forward, scalar("Line Cos", "COSINE", line)),
    )
    cosine = scalar("At most 1", "MINIMUM", scalar("At least -1", "MAXIMUM", cosine, -1.0), 1.0)
    to_end = scalar("Angle from End", "ARCCOSINE", cosine)
    sine = scalar("Line Sine", "MINIMUM", scalar("Off Line", "ABSOLUTE", across), 1.0)
    to_line = scalar("Angle from Line", "ARCSINE", sine)
    way = scalar("Way", "ARCTAN2", side, forward)
    beside = scalar("Beside Line", "LESS_THAN", way, line)
    pick = add("ShaderNodeMix", "Nearest")
    pick.data_type = "FLOAT"
    for name, value in (("Factor", beside), ("A", to_end), ("B", to_line)):
        links.new(value, pick.inputs[name])
    round_angle = pick.outputs["Result"]
    box = scalar("Box", "MAXIMUM", scalar("Past Line", "SUBTRACT", way, line), to_line)
    band = scalar("Ring Middle", "MULTIPLY", outer, core.PIN_RING_MIDDLE)
    band = scalar("Off Ring", "ABSOLUTE", scalar("From Ring", "SUBTRACT", round_angle, band))
    ring = scalar("Ring", "DIVIDE", band, core.PIN_RING_HALF_WIDTH)
    shapes = add("GeometryNodeMenuSwitch", "Shape")
    shapes.data_type = "FLOAT"
    shapes.enum_items.clear()
    for name in core.PIN_SHAPES:
        shapes.enum_items.new(name)
    links.new(source[PIN_SHAPE], shapes.inputs["Menu"])
    for name, value in zip(core.PIN_SHAPES, (round_angle, box, ring), strict=True):
        links.new(value, shapes.inputs[name])
    face.items_tree[PIN_SHAPE].default_value = core.PIN_SHAPE_ROUND
    face.items_tree[PIN_SHAPE].description = "Outline of the light"
    angle = shapes.outputs["Output"]
    soft = scalar("Softness at least", "MAXIMUM", source["Softness"], core.PIN_MIN_SOFTNESS)
    inner = scalar("Hard Radius", "MULTIPLY", outer, scalar("Hard Part", "SUBTRACT", 1.0, soft))
    edge = add("ShaderNodeMapRange", "Edge")
    edge.interpolation_type = "SMOOTHSTEP"
    for name, value in (("Value", angle), ("From Min", inner), ("From Max", outer)):
        links.new(value, edge.inputs[name])
    edge.inputs["To Min"].default_value = 1.0
    edge.inputs["To Max"].default_value = 0.0
    amount = scalar("Amount", "MULTIPLY", edge.outputs["Result"], source["Brightness"])
    light = add("ShaderNodeVectorMath", "Light", "SCALE", source[PIN_LIGHT_COLOUR])
    links.new(amount, light.inputs["Scale"])
    total = add("ShaderNodeVectorMath", "Add", "ADD", source["Color"], light.outputs["Vector"])
    sink = add("NodeGroupOutput", "Output")
    links.new(total.outputs["Vector"], sink.inputs["Color"])


def is_pin(node: Any) -> bool:
    if node is None or node.bl_idname != "ShaderNodeGroup" or node.node_tree is None:
        return False
    return _is_pin_group(node.node_tree)


def light_pins(world: Any) -> list[Any]:
    """The pin nodes of ``world`` in the order the list shows them."""
    tree = getattr(world, "node_tree", None)
    return [node for node in tree.nodes if is_pin(node)] if tree is not None else []


def lighting_output(world: Any) -> Any:
    """The shader socket with all the light of the environment: the HDRI plus the pins."""
    node = _node(world, PIN_ADD_NODE, "ShaderNodeAddShader")
    if node is not None:
        return node.outputs["Shader"]
    return light_node(world).outputs["Background"]


def light_node(world: Any) -> Any:
    """The Background node that lights the product besides the pins: the HDRI's, or the
    colour or gradient that replaces it. Its Strength is the tab's Brightness."""
    background = background_node(world)
    if background is None:
        return None
    add = _node(world, PIN_ADD_NODE, "ShaderNodeAddShader")
    mix = _camera_mix(world)
    source = _source(add.inputs[0]) if add is not None else None
    if add is None and mix is not None:
        source = _source(mix.inputs[1])
    return source if source is not None and source.name == DESIGNED_NODE else background


def _ensure_pin_background(world: Any) -> Any:
    """The Background node of the pins, added to the HDRI's.

    Its Strength stays 1, so neither the HDRI's Brightness nor "Light the scene" dims them.
    """
    node = _node(world, PIN_BACKGROUND_NODE, "ShaderNodeBackground")
    if node is not None:
        return node
    tree = world.node_tree
    source = light_node(world).outputs["Background"]
    targets = [link.to_socket for link in source.links]
    node = _new(tree, "ShaderNodeBackground", PIN_BACKGROUND_NODE, (140.0, 340.0))
    node.label = "Light pins"
    node.inputs["Color"].default_value = lighting_core.SHADER_BLACK
    node.inputs["Strength"].default_value = 1.0
    add = _new(tree, "ShaderNodeAddShader", PIN_ADD_NODE, (260.0, 240.0))
    add.label = "HDRI + light pins"
    tree.links.new(source, add.inputs[0])
    tree.links.new(node.outputs["Background"], add.inputs[1])
    for socket in targets:
        tree.links.new(add.outputs["Shader"], socket)
    return node


def _remove_pin_background(world: Any) -> None:
    """Take the pins' Background out again and give its place back to the HDRI."""
    tree = world.node_tree
    add = _node(world, PIN_ADD_NODE, "ShaderNodeAddShader")
    if add is not None:
        source = light_node(world).outputs["Background"]
        for link in list(add.outputs["Shader"].links):
            tree.links.new(source, link.to_socket)
        tree.nodes.remove(add)
    node = _node(world, PIN_BACKGROUND_NODE, "ShaderNodeBackground")
    if node is not None:
        tree.nodes.remove(node)


def separate_pins(world: Any) -> bool:
    """Rewire a world from build v11 or older, where the HDRI's Brightness dimmed the pins.

    True if it changed anything.
    """
    background = background_node(world)
    if background is None or world.library is not None:
        return False
    colour = background.inputs["Color"]
    last = first = _source(colour)
    if not is_pin(last):
        return False
    adopt(world)
    while is_pin(_source(first.inputs["Color"])):
        first = _source(first.inputs["Color"])
    tree = world.node_tree
    base = first.inputs["Color"]
    if base.is_linked:
        tree.links.new(base.links[0].from_socket, colour)
        tree.links.remove(base.links[0])
    else:
        tree.links.remove(colour.links[0])
        colour.default_value = base.default_value
    base.default_value = lighting_core.SHADER_BLACK
    tree.links.new(last.outputs["Color"], _ensure_pin_background(world).inputs["Color"])
    return True


def _pins_base_colour(world: Any) -> np.ndarray:
    """The plain colour the pins are added to in a world without an HDRI."""
    background = background_node(world)
    socket = background.inputs["Color"] if background is not None else None
    if socket is None or socket.is_linked:
        return np.zeros(3, dtype=np.float32)
    return np.array(socket.default_value[:3], dtype=np.float32)


def _pin_vector(world: Any) -> Any:
    """The direction socket the pins read: the HDRI's own, so both turn together."""
    tree = world.node_tree
    mapping = ensure_mapping(world)
    if mapping is None:  # No HDRI: the pins get a Mapping node of their own.
        coords = _new(tree, "ShaderNodeTexCoord", COORDS_NODE, (-900.0, 160.0))
        mapping = _new(tree, "ShaderNodeMapping", MAPPING_NODE, (-580.0, 160.0))
        tree.links.new(coords.outputs["Generated"], mapping.inputs["Vector"])
    return mapping.outputs["Vector"]


def new_pin_angles(scene: Any, world: Any) -> tuple[float, float]:
    """In front of the product, up and to the left as the camera sees it."""
    camera = scene.camera
    if camera is None:
        direction = Vector((-0.5, -1.0, 1.0))
    else:
        direction = camera.matrix_world.to_3x3().normalized() @ Vector((-1.0, 0.8, 1.0))
    mapping = mapping_node(world)
    if mapping is not None:
        direction = Euler(mapping.inputs["Rotation"].default_value).to_matrix() @ direction
    return core.pin_angles(tuple(direction))


def add_pin(scene: Any, world: Any, copy_of: Any = None) -> Any:
    """Add a light pin at the end of the row, or a copy of ``copy_of``."""
    if not adopt(world):
        return None
    separate_pins(world)
    tree = world.node_tree
    vector = _pin_vector(world)
    names = [pin.label for pin in light_pins(world)]
    target = _ensure_pin_background(world).inputs["Color"]
    node = tree.nodes.new("ShaderNodeGroup")
    node.node_tree = _pin_group()
    node.name = PIN_GROUP
    node.inputs[PIN_SHAPE].default_value = core.PIN_SHAPE_ROUND
    node.label = core.next_pin_name(names)
    node.location = (-20.0 + 20.0 * len(names), 520.0 + 260.0 * len(names))
    if target.is_linked:
        tree.links.new(target.links[0].from_socket, node.inputs["Color"])
    else:
        node.inputs["Color"].default_value = target.default_value
    tree.links.new(vector, node.inputs["Vector"])
    tree.links.new(node.outputs["Color"], target)
    if copy_of is None:
        azimuth, elevation = new_pin_angles(scene, world)
        node.inputs["Azimuth"].default_value = azimuth
        node.inputs["Elevation"].default_value = elevation
    else:
        for name in (PIN_SHAPE, *PIN_FLOATS, PIN_LIGHT_COLOUR):
            if name in copy_of.inputs:
                node.inputs[name].default_value = copy_of.inputs[name].default_value
    return node


def remove_pin(world: Any, node: Any) -> None:
    """Take one pin out of the row and join its neighbours."""
    separate_pins(world)
    tree = world.node_tree
    source = node.inputs["Color"]
    for link in list(node.outputs["Color"].links):
        target = link.to_socket
        if source.is_linked:
            tree.links.new(source.links[0].from_socket, target)
        else:
            tree.links.remove(link)
            target.default_value = source.default_value
    tree.nodes.remove(node)
    if not light_pins(world):
        _remove_pin_background(world)


# ---------------------------------------------------------------------------
# Background


def _camera_mix(world: Any) -> Any:
    return _node(world, CAMERA_MIX_NODE, "ShaderNodeMixShader")


def _ensure_camera_mix(world: Any) -> Any:
    """Split camera rays from lighting rays; the camera keeps seeing the HDRI at first."""
    mix = _camera_mix(world)
    if mix is not None or not adopt(world):
        return mix
    tree = world.node_tree
    source = lighting_output(world)
    targets = [link.to_socket for link in source.links]
    mix = _new(tree, "ShaderNodeMixShader", CAMERA_MIX_NODE, (380.0, 0.0))
    mix.label = "Camera rays see the background"
    light_path = _new(tree, "ShaderNodeLightPath", CAMERA_RAY_NODE, (-360.0, -620.0))
    tree.links.new(light_path.outputs["Is Camera Ray"], mix.inputs["Fac"])
    for index in (1, 2):
        tree.links.new(source, mix.inputs[index])
    for socket in targets:
        tree.links.new(mix.outputs["Shader"], socket)
    return mix


def _ensure_designed(world: Any) -> Any:
    tree = world.node_tree
    node = _node(world, DESIGNED_NODE, "ShaderNodeBackground")
    if node is None:
        node = _new(tree, "ShaderNodeBackground", DESIGNED_NODE, (140.0, -180.0))
        node.inputs["Color"].default_value = (*DEFAULT_COLOUR, 1.0)
        node.inputs["Strength"].default_value = 1.0
    return node


def background_mode(world: Any) -> str:
    mix = _camera_mix(world)
    source = _source(mix.inputs[2]) if mix is not None else None
    if source is not None and source.name == BACKPLATE_NODE:
        return core.MODE_BACKPLATE
    if designed_lights(world):
        source = light_node(world)
    if source is not None and source.name == DESIGNED_NODE:
        linked = source.inputs["Color"].is_linked
        return core.MODE_GRADIENT if linked else core.MODE_COLOUR
    return core.MODE_LIGHTING


def set_background_mode(world: Any, mode: str, *, hdri_lights: bool = True) -> None:
    """Choose what surrounds the product.

    With ``hdri_lights`` off, Colour and Gradient take the HDRI's place: they light the
    product and show in reflections, with the light pins on top. With it on, only the
    camera sees them.
    """
    mix = _ensure_camera_mix(world)
    if mix is None:
        return
    replaces = mode in (core.MODE_COLOUR, core.MODE_GRADIENT) and not hdri_lights
    if mode == background_mode(world) and replaces == designed_lights(world):
        return
    tree = world.node_tree
    background = background_node(world)
    source = None
    if mode == core.MODE_BACKPLATE:
        source = _ensure_backplate(world)
    elif mode != core.MODE_LIGHTING:
        source = _ensure_designed(world)
        _show_gradient(world, source, mode == core.MODE_GRADIENT)
        if replaces != designed_lights(world):
            source.inputs["Strength"].default_value = 1.0  # Shows the colour as picked.
        if replaces and mode == core.MODE_GRADIENT:
            _gradient_all_around(world)
    light_source = source if replaces and source is not None else background
    light = light_source.outputs["Background"]
    add = _node(world, PIN_ADD_NODE, "ShaderNodeAddShader")
    if add is not None:
        tree.links.new(light, add.inputs[0])
        light = add.outputs["Shader"]
    tree.links.new(light, mix.inputs[1])
    seen = light if replaces or source is None else source.outputs["Background"]
    tree.links.new(seen, mix.inputs[2])


def _show_gradient(world: Any, designed: Any, gradient: bool) -> None:
    tree = world.node_tree
    colour = designed.inputs["Color"]
    if gradient:
        tree.links.new(_ensure_gradient(world).outputs["Color"], colour)
    elif colour.is_linked:
        # Start from the colour the bottom of the gradient showed.
        ends = _gradient_ends(world)
        if ends is not None:
            colour.default_value = ends[0].color
        tree.links.remove(colour.links[0])


def _gradient_all_around(world: Any) -> None:
    """The camera keeps seeing the gradient over the frame; light and reflections get it
    from straight down to straight up, so it does not depend on the camera."""
    tree = world.node_tree
    if tree.nodes.get(GRADIENT_HEIGHT_NODE) is not None:
        return
    fac = _node(world, GRADIENT_NODE, "ShaderNodeValToRGB").inputs["Fac"]
    if not fac.is_linked:
        return
    height = _new(tree, "ShaderNodeMix", GRADIENT_HEIGHT_NODE, (-440.0, -480.0))
    height.data_type = "FLOAT"
    height.label = "Camera: frame height, light: direction"
    coords = _new(tree, "ShaderNodeTexCoord", COORDS_NODE, (-900.0, 160.0))
    separate = _new(tree, "ShaderNodeSeparateXYZ", "Backdrop Direction", (-800.0, -480.0))
    half = _new(tree, "ShaderNodeMath", "Backdrop Direction Height", (-620.0, -480.0))
    half.operation = "MULTIPLY_ADD"
    half.inputs[1].default_value = half.inputs[2].default_value = 0.5
    rays = _new(tree, "ShaderNodeLightPath", CAMERA_RAY_NODE, (-360.0, -620.0))
    tree.links.new(coords.outputs["Generated"], separate.inputs["Vector"])
    tree.links.new(separate.outputs["Z"], half.inputs[0])
    tree.links.new(rays.outputs["Is Camera Ray"], height.inputs["Factor"])
    tree.links.new(half.outputs["Value"], height.inputs["A"])
    tree.links.new(fac.links[0].from_socket, height.inputs["B"])
    tree.links.new(height.outputs["Result"], fac)


def background_colour(world: Any) -> tuple[float, float, float]:
    node = _node(world, DESIGNED_NODE, "ShaderNodeBackground")
    return tuple(node.inputs["Color"].default_value)[:3] if node is not None else DEFAULT_COLOUR


def set_background_colour(world: Any, colour: Any) -> None:
    if background_mode(world) != core.MODE_COLOUR:
        set_background_mode(world, core.MODE_COLOUR)
    if background_mode(world) == core.MODE_COLOUR:
        _ensure_designed(world).inputs["Color"].default_value = (*tuple(colour)[:3], 1.0)


def _ensure_gradient(world: Any) -> Any:
    """Colour ramp over the frame height (Window Y), as the Stage 05 presets build it."""
    ramp = _node(world, GRADIENT_NODE, "ShaderNodeValToRGB")
    if ramp is not None:
        return ramp
    tree = world.node_tree
    coords = _new(tree, "ShaderNodeTexCoord", COORDS_NODE, (-900.0, 160.0))
    separate = _new(tree, "ShaderNodeSeparateXYZ", "Backdrop Window", (-620.0, -320.0))
    ramp = _new(tree, "ShaderNodeValToRGB", GRADIENT_NODE, (-360.0, -320.0))
    tree.links.new(coords.outputs["Window"], separate.inputs["Vector"])
    tree.links.new(separate.outputs["Y"], ramp.inputs["Fac"])
    bottom, top = ramp.color_ramp.elements
    bottom.color = (*background_colour(world), 1.0)
    top.color = (*DEFAULT_GRADIENT_TOP, 1.0)
    return ramp


def _gradient_ends(world: Any) -> tuple[Any, Any] | None:
    ramp = _node(world, GRADIENT_NODE, "ShaderNodeValToRGB")
    if ramp is None:
        return None
    elements = ramp.color_ramp.elements
    return elements[0], elements[len(elements) - 1]


def gradient_colour(world: Any, end: int) -> tuple[float, float, float]:
    """Gradient colour at the bottom (``end`` 0) or the top (``end`` 1)."""
    ends = _gradient_ends(world)
    return tuple(ends[end].color)[:3] if ends is not None else DEFAULT_COLOUR


def set_gradient_colour(world: Any, end: int, colour: Any) -> None:
    ends = _gradient_ends(world)
    if ends is not None:
        ends[end].color = (*tuple(colour)[:3], 1.0)


def _ensure_backplate(world: Any) -> Any:
    tree = world.node_tree
    node = _node(world, BACKPLATE_NODE, "ShaderNodeBackground")
    if node is not None:
        return node
    node = _new(tree, "ShaderNodeBackground", BACKPLATE_NODE, (140.0, -360.0))
    # Shown until a picture is chosen.
    node.inputs["Color"].default_value = (*background_colour(world), 1.0)
    coords = _new(tree, "ShaderNodeTexCoord", COORDS_NODE, (-900.0, 160.0))
    fit = _new(tree, "ShaderNodeMapping", BACKPLATE_FIT_NODE, (-580.0, -860.0))
    texture = _new(tree, "ShaderNodeTexImage", BACKPLATE_IMAGE_NODE, (-260.0, -860.0))
    texture.extension = "EXTEND"
    tree.links.new(coords.outputs["Window"], fit.inputs["Vector"])
    tree.links.new(fit.outputs["Vector"], texture.inputs["Vector"])
    return node


def backplate_image(world: Any) -> Any:
    node = _node(world, BACKPLATE_IMAGE_NODE, "ShaderNodeTexImage")
    return node.image if node is not None else None


def set_backplate_image(scene: Any, world: Any, image: Any) -> None:
    set_background_mode(world, core.MODE_BACKPLATE)
    if background_mode(world) != core.MODE_BACKPLATE:
        return
    texture = _node(world, BACKPLATE_IMAGE_NODE, "ShaderNodeTexImage")
    texture.image = image
    colour = _node(world, BACKPLATE_NODE, "ShaderNodeBackground").inputs["Color"]
    world.node_tree.links.new(texture.outputs["Color"], colour)
    fit_backplate(scene, world)


def fit_backplate(scene: Any, world: Any) -> bool:
    """Crop the backplate to the render frame so it is never stretched. True if changed."""
    image = backplate_image(world)
    fit = _node(world, BACKPLATE_FIT_NODE, "ShaderNodeMapping")
    if image is None or fit is None or min(image.size) <= 0:
        return False
    render = scene.render
    frame = (
        render.resolution_x * render.pixel_aspect_x,
        render.resolution_y * render.pixel_aspect_y,
    )
    location, scale = core.cover_fit(tuple(image.size), frame)
    wanted = ((*location, 0.0), (*scale, 1.0))
    sockets = (fit.inputs["Location"], fit.inputs["Scale"])
    if all(
        abs(have - want) < 1.0e-5
        for socket, values in zip(sockets, wanted, strict=True)
        for have, want in zip(socket.default_value, values, strict=True)
    ):
        return False
    for socket, values in zip(sockets, wanted, strict=True):
        socket.default_value = values
    return True


# ---------------------------------------------------------------------------
# Flatten ground


def _flatten_group() -> Any:
    """Direction from the projection point to where a camera ray meets the floor or dome."""
    group = bpy.data.node_groups.get(FLATTEN_GROUP)
    if group is not None:
        return group
    group = bpy.data.node_groups.new(FLATTEN_GROUP, "ShaderNodeTree")
    face = group.interface
    face.new_socket("Vector", in_out="INPUT", socket_type="NodeSocketVector")
    for name, default in (("Flatten", 0.0), ("Size", 1.0), ("Projection Height", 0.15)):
        socket = face.new_socket(name, in_out="INPUT", socket_type="NodeSocketFloat")
        socket.default_value = default
        socket.min_value = 0.0
    face.new_socket("Floor Centre", in_out="INPUT", socket_type="NodeSocketVector")
    face.new_socket("Vector", in_out="OUTPUT", socket_type="NodeSocketVector")
    links = group.links
    column = 0

    def add(idname: str, name: str, operation: str = "", *inputs: Any) -> Any:
        nonlocal column
        node = _new(group, idname, name, (column * 180.0 - 1800.0, (column % 3) * -180.0))
        column += 1
        if operation:
            node.operation = operation
        for socket, value in zip(node.inputs, inputs, strict=False):
            if isinstance(value, bpy.types.NodeSocket):
                links.new(value, socket)
            else:
                socket.default_value = value
        return node

    def scalar(name: str, operation: str, *inputs: Any) -> Any:
        return add("ShaderNodeMath", name, operation, *inputs).outputs["Value"]

    def vector(name: str, operation: str, *inputs: Any) -> Any:
        node = add("ShaderNodeVectorMath", name, operation, *inputs)
        return node.outputs["Value" if operation == "DOT_PRODUCT" else "Vector"]

    source = add("NodeGroupInput", "Input").outputs
    # A world shader has no position input. The camera's own origin moved to world space is
    # the camera position, in renders and in the live view, with nothing to keep in sync.
    camera = add("ShaderNodeVectorTransform", "Camera Position")
    camera.vector_type = "POINT"
    camera.convert_from = "CAMERA"
    camera.convert_to = "WORLD"
    camera.inputs["Vector"].default_value = (0.0, 0.0, 0.0)

    ray = vector("Ray", "NORMALIZE", source["Vector"])
    camera_position = camera.outputs["Vector"]
    origin = vector("Camera from Floor", "SUBTRACT", camera_position, source["Floor Centre"])
    along = vector("Origin . Ray", "DOT_PRODUCT", origin, ray)
    squared = vector("Origin . Origin", "DOT_PRODUCT", origin, origin)
    radius = scalar("Size Squared", "MULTIPLY", source["Size"], source["Size"])
    # Dome: the far crossing of a sphere of radius Size around the floor centre.
    outside = scalar("Outside", "SUBTRACT", squared, radius)
    along_squared = scalar("Along Squared", "MULTIPLY", along, along)
    root = scalar("Discriminant", "SUBTRACT", along_squared, outside)
    root = scalar("Root", "SQRT", scalar("Discriminant at least 0", "MAXIMUM", root, 0.0))
    dome = scalar("Dome Distance", "SUBTRACT", root, along)
    # A ray that misses the dome goes on "forever", which leaves its direction unchanged.
    far = scalar("Far", "MULTIPLY", source["Size"], 10000.0)
    hits = scalar("Hits Dome", "GREATER_THAN", dome, 0.0)
    crosses = scalar("Crosses Dome", "GREATER_THAN", root, 0.0)
    hits = scalar("Hits", "MULTIPLY", hits, crosses)
    misses = scalar("Misses", "SUBTRACT", 1.0, hits)
    dome = scalar("Dome if Hit", "MULTIPLY", dome, hits)
    dome = scalar("Dome or Far", "MULTIPLY_ADD", misses, far, dome)
    # Floor: rays pointing down from above it.
    down = add("ShaderNodeSeparateXYZ", "Ray Parts", "", ray).outputs["Z"]
    above = add("ShaderNodeSeparateXYZ", "Origin Parts", "", origin).outputs["Z"]
    drop = scalar("Drop", "MULTIPLY", down, -1.0)
    drop = scalar("Drop at least", "MAXIMUM", drop, 1.0e-6)
    floor = scalar("Floor Distance", "DIVIDE", above, drop)
    below = scalar("Camera below Floor", "LESS_THAN", above, 0.0)
    beyond = scalar("Beyond Far", "MULTIPLY", far, 1.0e6)
    floor = scalar("Floor or Far", "MULTIPLY_ADD", below, beyond, floor)
    distance = scalar("Distance", "MINIMUM", dome, floor)

    travel = add("ShaderNodeVectorMath", "Travel", "SCALE", ray)
    links.new(distance, travel.inputs["Scale"])
    point = vector("Point", "ADD", origin, travel.outputs["Vector"])
    eye = add("ShaderNodeCombineXYZ", "Projection Point", "", 0.0, 0.0, source["Projection Height"])
    projected = vector("Projected", "SUBTRACT", point, eye.outputs["Vector"])
    projected = vector("Projected Direction", "NORMALIZE", projected)
    light_path = add("ShaderNodeLightPath", "Ray Kind")
    camera_ray = light_path.outputs["Is Camera Ray"]
    factor = scalar("Camera Only", "MULTIPLY", camera_ray, source["Flatten"])
    mix = add("ShaderNodeMix", "Mix")
    mix.data_type = "VECTOR"
    for name, socket in (("Factor", factor), ("A", source["Vector"]), ("B", projected)):
        links.new(socket, next(s for s in mix.inputs if s.name == name and s.enabled))
    sink = add("NodeGroupOutput", "Output")
    result = next(s for s in mix.outputs if s.enabled)
    links.new(result, sink.inputs["Vector"])
    return group


def _flatten(world: Any) -> Any:
    return _node(world, FLATTEN_NODE, "ShaderNodeGroup")


def flatten_ground(world: Any) -> bool:
    node = _flatten(world)
    return node is not None and node.inputs["Flatten"].default_value > 0.5


def set_flatten_ground(scene: Any, world: Any, on: bool) -> None:
    node = _flatten(world)
    if node is None:
        if not on:
            return
        mapping = ensure_mapping(world)
        if mapping is None:
            return
        tree = world.node_tree
        node = _new(tree, "ShaderNodeGroup", FLATTEN_NODE, (-740.0, 300.0))
        node.node_tree = _flatten_group()
        vector = mapping.inputs["Vector"]
        if vector.is_linked:
            source = vector.links[0].from_socket
        else:
            coords = _new(tree, "ShaderNodeTexCoord", COORDS_NODE, (-900.0, 160.0))
            source = coords.outputs["Generated"]
        tree.links.new(source, node.inputs["Vector"])
        tree.links.new(node.outputs["Vector"], vector)
        size = core.default_dome_size(builder.model_bounds(scene)["size"])
        node.inputs["Size"].default_value = size
        node.inputs["Projection Height"].default_value = core.dome_eye_height(size, 0.0)
    node.inputs["Flatten"].default_value = 1.0 if on else 0.0
    if on:
        place_floor(scene, world)


def place_floor(scene: Any, world: Any) -> bool:
    """Put the projected floor under the model. True if it moved."""
    node = _flatten(world)
    if node is None:
        return False
    ground = builder.ground_objects(scene).get(lighting_core.GROUND_ROLE_SHADOW)
    if ground is not None:
        centre = tuple(ground.location)
    else:
        bounds = builder.model_bounds(scene)
        centre = (bounds["centre"][0], bounds["centre"][1], bounds["min_z"])
    socket = node.inputs["Floor Centre"]
    if all(abs(a - b) < 1.0e-6 for a, b in zip(socket.default_value, centre, strict=True)):
        return False
    socket.default_value = centre
    return True


def dome_size(world: Any) -> float:
    node = _flatten(world)
    return float(node.inputs["Size"].default_value) if node is not None else 0.0


def dome_height(world: Any) -> float:
    node = _flatten(world)
    if node is None:
        return 0.0
    return core.dome_height(
        node.inputs["Size"].default_value, node.inputs["Projection Height"].default_value
    )


def set_dome(world: Any, *, size: float | None = None, height: float | None = None) -> None:
    node = _flatten(world)
    if node is None:
        return
    height = dome_height(world) if height is None else float(height)
    size = dome_size(world) if size is None else core.clamp_dome_size(size)
    node.inputs["Size"].default_value = size
    node.inputs["Projection Height"].default_value = core.dome_eye_height(size, height)


# ---------------------------------------------------------------------------
# Environments


def new_environment(name: str, image: Any = None) -> Any:
    """A new HDRI world (Blender's bundled studio HDRI when no image is given)."""
    world = bpy.data.worlds.new(name)
    tree = world.node_tree
    tree.nodes.clear()
    output = _new(tree, "ShaderNodeOutputWorld", "World Output", (620.0, 0.0))
    background = _new(tree, "ShaderNodeBackground", BACKGROUND_NODE, (140.0, 140.0))
    texture = _new(tree, "ShaderNodeTexEnvironment", HDRI_NODE, (-260.0, 140.0))
    texture.image = image or builder.load_hdri_image(DEFAULT_HDRI)
    tree.links.new(texture.outputs["Color"], background.inputs["Color"])
    tree.links.new(background.outputs["Background"], output.inputs["Surface"])
    ensure_mapping(world)
    builder.ensure_floor_reflection_mask(world)
    return world


def environments() -> list[Any]:
    """The environments of this file, without the hidden copies that saved setups keep.

    Blender's own menus hide a name that starts with a dot too.
    """
    return [world for world in bpy.data.worlds if not world.name.startswith(".")]


def is_locked(world: Any) -> bool:
    return world is not None and bool(world.get(core.KEY_LOCKED, False))


def set_locked(world: Any, locked: bool) -> None:
    if locked:
        world[core.KEY_LOCKED] = True
        world.use_fake_user = True
    elif core.KEY_LOCKED in world:
        del world[core.KEY_LOCKED]


def activate(scene: Any, world: Any) -> None:
    """Make ``world`` the scene's environment and keep the others in the saved file."""
    for other in (scene.world, world):
        # Blender drops a world nothing uses when the file is saved.
        if other is not None and other.library is None:
            other.use_fake_user = True
    if world is not None:
        separate_pins(world)
    scene.world = world
    if world is None or world.library is not None or world.lightgroup:
        return
    # LightMix only adds up lights that are in a light group.
    groups = {group.name for layer in scene.view_layers for group in layer.lightgroups}
    if lighting_core.BACKDROP_GROUP in groups:
        world.lightgroup = lighting_core.BACKDROP_GROUP


def set_hdri(scene: Any, image: Any) -> Any:
    """Light the scene with ``image``: replaces the current HDRI, keeping the settings.

    A locked environment, or one with custom nodes, is kept; the image gets a new one.
    """
    world = scene.world
    background = background_node(world) if world is not None else None
    if background is None or is_locked(world):
        world = new_environment(image.name, image)
        activate(scene, world)
        return world
    adopt(world)
    separate_pins(world)
    if designed_lights(world):
        set_background_mode(world, core.MODE_LIGHTING)  # Or the new HDRI would do nothing.
    texture = hdri_node(world)
    if texture is None:
        tree = world.node_tree
        texture = _new(tree, "ShaderNodeTexEnvironment", HDRI_NODE, (-260.0, 140.0))
        target = background.inputs["Color"]
        tree.links.new(texture.outputs["Color"], target)
        mapping = mapping_node(world)  # Pins may have added it already.
        if mapping is not None:
            tree.links.new(mapping.outputs["Vector"], texture.inputs["Vector"])
        else:
            ensure_mapping(world)
    texture.image = image
    if _node(world, CONTRAST_NODE, "ShaderNodeGroup") is not None:
        set_contrast(world, contrast(world))
    return world
