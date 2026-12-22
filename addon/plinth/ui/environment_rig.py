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

Built-in nodes only, no drivers: the file renders the same in Blender without Plinth.
"""

from __future__ import annotations

from typing import Any

import bpy
import numpy as np

from ..core import environment as core
from ..core import lighting as lighting_core
from . import lighting_builder as builder

BACKGROUND_NODE = "Backdrop Background"
HDRI_NODE = "Backdrop HDRI"
MAPPING_NODE = "Backdrop Rotation"
COORDS_NODE = "Backdrop Coordinates"
DESIGNED_NODE = "Designed Backdrop"
GRADIENT_NODE = "Backdrop Gradient"
CAMERA_MIX_NODE = "Camera Backdrop Mix"
CAMERA_RAY_NODE = "Camera Ray"
BACKPLATE_NODE = "Plinth Backplate"
BACKPLATE_IMAGE_NODE = "Plinth Backplate Image"
BACKPLATE_FIT_NODE = "Plinth Backplate Fit"
CONTRAST_NODE = "Plinth Contrast"
FLATTEN_NODE = "Plinth Flatten Ground"
CONTRAST_GROUP = "Plinth Contrast"
FLATTEN_GROUP = "Plinth Flatten Ground"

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
_MAX_SAMPLES = 200_000
THUMB_SIZE = (256, 128)


def image_key(image: Any) -> tuple:
    return (image.name_full, image.filepath, tuple(image.size))


def forget_image(image: Any) -> None:
    """Drop cached samples (the file was reloaded)."""
    for cache in (_SAMPLES, _THUMBS):
        cache.pop(image_key(image), None)


def _analyse(image: Any) -> None:
    key = image_key(image)
    width, height = image.size
    channels = int(image.channels)
    if width * height <= 0 or len(image.pixels) != width * height * channels:
        _SAMPLES[key] = _THUMBS[key] = None
        return
    buffer = np.empty(width * height * channels, dtype=np.float32)
    image.pixels.foreach_get(buffer)
    pixels = buffer.reshape(height, width, channels)
    if channels < 3:
        pixels = np.repeat(pixels[:, :, :1], 3, axis=2)
    pixels = pixels[:, :, :3]

    # Thumbnail: nearest rows and columns, exposed so the brightest 2 % just clip.
    rows = (np.arange(THUMB_SIZE[1]) + 0.5) * height / THUMB_SIZE[1]
    cols = (np.arange(THUMB_SIZE[0]) + 0.5) * width / THUMB_SIZE[0]
    small = np.nan_to_num(pixels[rows.astype(int)][:, cols.astype(int)]).clip(0.0)
    if image.is_float:
        small = small / max(float(np.quantile(small.max(axis=2), 0.98)), 1.0e-6)
        small = small.clip(0.0, 1.0) ** (1.0 / 2.2)
    thumb = np.ones((THUMB_SIZE[1], THUMB_SIZE[0], 4), dtype=np.float32)
    thumb[:, :, :3] = small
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
# Background


def _camera_mix(world: Any) -> Any:
    return _node(world, CAMERA_MIX_NODE, "ShaderNodeMixShader")


def _ensure_camera_mix(world: Any) -> Any:
    """Split camera rays from lighting rays; the camera keeps seeing the HDRI at first."""
    mix = _camera_mix(world)
    if mix is not None or not adopt(world):
        return mix
    tree = world.node_tree
    background = background_node(world)
    targets = [link.to_socket for link in background.outputs["Background"].links]
    mix = _new(tree, "ShaderNodeMixShader", CAMERA_MIX_NODE, (380.0, 0.0))
    mix.label = "Camera rays see the background"
    light_path = _new(tree, "ShaderNodeLightPath", CAMERA_RAY_NODE, (-360.0, -620.0))
    tree.links.new(light_path.outputs["Is Camera Ray"], mix.inputs["Fac"])
    for index in (1, 2):
        tree.links.new(background.outputs["Background"], mix.inputs[index])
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
    name = source.name if source is not None else ""
    if name == BACKPLATE_NODE:
        return core.MODE_BACKPLATE
    if source is not None and name == DESIGNED_NODE:
        linked = source.inputs["Color"].is_linked
        return core.MODE_GRADIENT if linked else core.MODE_COLOUR
    return core.MODE_LIGHTING


def set_background_mode(world: Any, mode: str) -> None:
    mix = _ensure_camera_mix(world)
    if mix is None or mode == background_mode(world):
        return
    tree = world.node_tree
    if mode == core.MODE_LIGHTING:
        source = background_node(world)
    elif mode == core.MODE_BACKPLATE:
        source = _ensure_backplate(world)
    else:
        source = _ensure_designed(world)
        colour = source.inputs["Color"]
        if mode == core.MODE_GRADIENT:
            tree.links.new(_ensure_gradient(world).outputs["Color"], colour)
        elif colour.is_linked:
            # Start from the colour the bottom of the gradient showed.
            ends = _gradient_ends(world)
            if ends is not None:
                colour.default_value = ends[0].color
            tree.links.remove(colour.links[0])
    tree.links.new(source.outputs["Background"], mix.inputs[2])


def background_colour(world: Any) -> tuple[float, float, float]:
    node = _node(world, DESIGNED_NODE, "ShaderNodeBackground")
    return tuple(node.inputs["Color"].default_value)[:3] if node is not None else DEFAULT_COLOUR


def set_background_colour(world: Any, colour: Any) -> None:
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


def activate(scene: Any, world: Any) -> None:
    """Make ``world`` the scene's environment and keep the others in the saved file."""
    for other in (scene.world, world):
        # Blender drops a world nothing uses when the file is saved.
        if other is not None and other.library is None:
            other.use_fake_user = True
    scene.world = world
    if world is None or world.library is not None or world.lightgroup:
        return
    # LightMix only adds up lights that are in a light group.
    groups = {group.name for layer in scene.view_layers for group in layer.lightgroups}
    if lighting_core.BACKDROP_GROUP in groups:
        world.lightgroup = lighting_core.BACKDROP_GROUP


def set_hdri(scene: Any, image: Any) -> Any:
    """Light the scene with ``image``: replaces the current HDRI, keeping the settings."""
    world = scene.world
    background = background_node(world) if world is not None else None
    if background is None:
        world = new_environment(image.name, image)
        activate(scene, world)
        return world
    adopt(world)
    texture = hdri_node(world)
    if texture is None:
        tree = world.node_tree
        texture = _new(tree, "ShaderNodeTexEnvironment", HDRI_NODE, (-260.0, 140.0))
        tree.links.new(texture.outputs["Color"], background.inputs["Color"])
        ensure_mapping(world)
    texture.image = image
    if _node(world, CONTRAST_NODE, "ShaderNodeGroup") is not None:
        set_contrast(world, contrast(world))
    return world
