# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender adapter for Stage 05b Image controls: curves, response curve and Plinth Image.

The controls write ordinary Blender data only (``view_settings.curve_mapping``,
``view_settings.look``, and the native ``Plinth Image`` compositor node group), so the
project renders the same in stock Blender with the add-on disabled. There are no Python
drivers or handlers.

Plinth Image is chained after the LightMix tree: its group node sits between the LightMix
result (``Keep alpha`` / the node feeding the tree output) and the tree output, with a
``Noisy Image`` input from the Render Layers node for the denoise blend. Every section has
an ``<section> on`` group input (0/1) so a panel header checkbox can bypass it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import bpy

from ..core import image_rig as core

CURVE_COMPOSITE_INDEX = 3  # CurveMapping curves are C, R, G, B in that order.


def redraw_areas(context=None) -> None:
    """Tag every 3D Viewport for redraw (safe headlessly)."""
    try:
        for window in bpy.context.window_manager.windows:
            screen = window.screen
            if screen is None:
                continue
            for area in screen.areas:
                if area.type == "VIEW_3D":
                    area.tag_redraw()
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------------------
# Curve shortcuts


def _composite_curve(view):
    """Return ``(curve_mapping, composite curve)`` for the view settings."""
    mapping = view.curve_mapping
    curves = list(mapping.curves)
    index = CURVE_COMPOSITE_INDEX if len(curves) > CURVE_COMPOSITE_INDEX else 0
    return mapping, curves[index]


def _curve_points(curve) -> list[tuple[float, float]]:
    return [(float(point.location.x), float(point.location.y)) for point in curve.points]


def _write_curve_points(mapping, curve, points: Sequence[tuple[float, float]]) -> None:
    """Replace a curve mapping curve's points with ``points`` (ascending x).

    Blender keeps at least two points on a CurveMapping curve, so the first two points are
    moved in place and any further points are appended.
    """
    ordered = sorted((float(x), float(y)) for x, y in points)
    if len(ordered) < 2:
        raise ValueError("a curve needs at least two points")
    while len(curve.points) > 2:
        curve.points.remove(curve.points[-1])
    curve.points[0].location = ordered[0]
    curve.points[1].location = ordered[1]
    for x, y in ordered[2:]:
        curve.points.new(x, y)
    mapping.update()


def curve_shortcut_values(scene) -> dict[str, float]:
    """Read the five curve-shortcut sliders back from the composite curve."""
    _mapping, curve = _composite_curve(scene.view_settings)
    return core.shortcut_values(_curve_points(curve))


def set_curve_shortcuts(scene, values: Mapping[str, float]) -> dict[str, float]:
    """Write one or more curve-shortcut sliders onto the composite curve."""
    current = curve_shortcut_values(scene)
    for key, value in values.items():
        name = str(key)
        if name not in core.CURVE_SHORTCUT_KEYS:
            raise KeyError(f"unknown curve shortcut {key!r}")
        current[name] = core.clamp_curve_shortcut(float(value))
    view = scene.view_settings
    mapping, curve = _composite_curve(view)
    _write_curve_points(mapping, curve, core.shortcut_points(current))
    view.use_curve_mapping = True
    return current


def set_curve_shortcut(scene, key: str, value: float) -> dict[str, float]:
    """Move one curve-shortcut slider (Shadows, Midtones, Lights, Whites or Highlights)."""
    return set_curve_shortcuts(scene, {key: value})


def reset_curve_shortcuts(scene) -> dict[str, float]:
    """Return the composite curve to its default linear form and switch curves off."""
    view = scene.view_settings
    mapping, curve = _composite_curve(view)
    _write_curve_points(mapping, curve, core.CURVE_DEFAULT_POINTS)
    view.use_curve_mapping = False
    return core.shortcut_values(core.CURVE_DEFAULT_POINTS)


# ---------------------------------------------------------------------------
# Response curve


def response_curve(scene) -> str:
    """Return the response curve in effect, read from the look and the curve themselves.

    Reading the real settings keeps the choice right after the user changes Look or the curve.
    """
    view = scene.view_settings
    look = str(view.look)
    contrast_choices = (core.RESPONSE_LOW_CONTRAST, core.RESPONSE_HIGH_CONTRAST)
    for response in contrast_choices:
        if look in core.look_candidates(response):
            return response
    if view.use_curve_mapping:
        _mapping, curve = _composite_curve(view)
        preset = core.response_curve_preset_of(_curve_points(curve))
        if preset in contrast_choices:
            return str(preset)
    return core.RESPONSE_LINEAR


def set_response_curve(scene, choice: str) -> dict[str, Any]:
    """Apply Linear / Low contrast / High contrast as a look or a curve preset.

    When the current view transform accepts one of the response's look names (AgX uses
    ``AgX - Low Contrast`` / ``AgX - High Contrast``; Standard, Khronos PBR Neutral and
    Filmic use the bare names) the look is set. Otherwise the composite curve gets the
    response-curve preset.
    """
    response = core.normalize_response(choice)
    view = scene.view_settings
    mapping, curve = _composite_curve(view)
    applied_look = ""
    for candidate in core.look_candidates(response):
        try:
            view.look = candidate
            applied_look = str(view.look)
            break
        except Exception:  # noqa: BLE001 - invalid enum value for this view transform
            continue
    if applied_look:
        # If a previous response wrote one of our curve presets, return the curve to identity.
        if core.response_curve_preset_of(_curve_points(curve)) is not None:
            _write_curve_points(mapping, curve, core.CURVE_DEFAULT_POINTS)
            view.use_curve_mapping = False
        scene[core.KEY_RESPONSE_CURVE] = response
        return {"response": response, "mode": "look", "look": applied_look}
    # No matching look for this view transform: use the curve preset instead.
    _write_curve_points(mapping, curve, core.response_curve_points(response))
    view.use_curve_mapping = response != core.RESPONSE_LINEAR
    try:
        if str(view.look) not in {"None", "NONE", ""}:
            view.look = "None"
    except Exception:  # noqa: BLE001
        pass
    scene[core.KEY_RESPONSE_CURVE] = response
    return {"response": response, "mode": "curve", "look": ""}



# ---------------------------------------------------------------------------
# Plinth Image compositor node group


def _input_socket(node, name: str, socket_type: str | None = None):
    for socket in node.inputs:
        if socket.name == name and (socket_type is None or socket.type == socket_type):
            return socket
    raise KeyError(f"{node.bl_idname} has no input {name!r} ({socket_type})")


def _set_or_link(tree, value, socket) -> None:
    if isinstance(value, bpy.types.NodeSocket):
        tree.links.new(value, socket)
    else:
        socket.default_value = float(value)


def _math(
    tree,
    operation: str,
    first,
    second=None,
    *,
    name: str = "",
    clamp: bool = False,
):
    node = tree.nodes.new("ShaderNodeMath")
    node.operation = operation
    node.use_clamp = bool(clamp)
    if name:
        node.name = name
        node.label = name
    _set_or_link(tree, first, node.inputs[0])
    if second is not None:
        _set_or_link(tree, second, node.inputs[1])
    return node.outputs[0]


def _mix_rgba(tree, blend_type: str, first, second, factor, *, name: str):
    node = tree.nodes.new("ShaderNodeMix")
    node.data_type = "RGBA"
    node.blend_type = blend_type
    node.label = name
    node.name = name
    for socket in node.inputs:
        if socket.name == "Factor" and socket.type == "VALUE":
            _set_or_link(tree, factor, socket)
        elif socket.name == "A" and socket.type == "RGBA":
            _set_or_link(tree, first, socket)
        elif socket.name == "B" and socket.type == "RGBA":
            _set_or_link(tree, second, socket)
    result = next(
        output for output in node.outputs if output.name == "Result" and output.type == "RGBA"
    )
    return node, result


def _interface_socket(group, name: str, in_out: str) -> bool:
    for item in group.interface.items_tree:
        if item.item_type == "SOCKET" and item.in_out == in_out and item.name == name:
            return True
    return False


def _group_is_valid(group) -> bool:
    if group is None or group.bl_idname != "CompositorNodeTree":
        return False
    if not group.get(core.KEY_IMAGE_GROUP):
        return False
    try:
        version = int(group.get(core.KEY_IMAGE_VERSION, 0))
    except (TypeError, ValueError):
        version = 0
    if version < core.IMAGE_GROUP_VERSION:
        return False
    if not _interface_socket(group, core.GROUP_INPUT_NOISY, "INPUT"):
        return False
    if not _interface_socket(group, core.GROUP_OUTPUT_IMAGE, "OUTPUT"):
        return False
    return all(
        _interface_socket(group, control.label, "INPUT") for control in core.IMAGE_CONTROLS
    )



def build_plinth_image_group(*, replace: bool = False):
    """Create (or rebuild in place) the ``Plinth Image`` compositor node group.

    Built-in compositor nodes only: Color Balance (ASC-CDL) for Contrast, Hue/Saturation
    for Saturation, Separate/Combine Color plus Math nodes for Vibrance, a Mix for the
    Denoise blend with the Noisy Image pass (gated on the pass having alpha, as the live
    view has no such pass), and a Glare node (Type Bloom) for Bloom.
    """
    group = bpy.data.node_groups.get(core.IMAGE_GROUP_NAME)
    if group is not None and not replace and _group_is_valid(group):
        return group
    if group is None:
        group = bpy.data.node_groups.new(core.IMAGE_GROUP_NAME, "CompositorNodeTree")
    group[core.KEY_IMAGE_GROUP] = True
    group[core.KEY_IMAGE_VERSION] = core.IMAGE_GROUP_VERSION
    group.nodes.clear()
    # Sockets already there stay, so a node using an older group keeps its values and links.
    for name in (core.GROUP_INPUT_IMAGE, core.GROUP_INPUT_NOISY):
        if not _interface_socket(group, name, "INPUT"):
            group.interface.new_socket(name=name, in_out="INPUT", socket_type="NodeSocketColor")
    for control in core.IMAGE_CONTROLS:
        if _interface_socket(group, control.label, "INPUT"):
            continue
        item = group.interface.new_socket(
            name=control.label, in_out="INPUT", socket_type="NodeSocketFloat"
        )
        item.default_value = float(control.default)
        item.min_value = float(control.minimum)
        item.max_value = float(control.maximum)
        item.description = f"Plinth Image: {control.label}"
    if not _interface_socket(group, core.GROUP_OUTPUT_IMAGE, "OUTPUT"):
        group.interface.new_socket(
            name=core.GROUP_OUTPUT_IMAGE, in_out="OUTPUT", socket_type="NodeSocketColor"
        )
    gin = group.nodes.new("NodeGroupInput")
    gin.name = "Controls"
    gin.location = (-1400.0, 0.0)
    gout = group.nodes.new("NodeGroupOutput")
    gout.name = "Image Output"
    gout.location = (1200.0, 0.0)

    def control_socket(key: str):
        return gin.outputs[core.IMAGE_CONTROL_BY_KEY[key].label]

    image = gin.outputs[core.GROUP_INPUT_IMAGE]
    noisy = gin.outputs[core.GROUP_INPUT_NOISY]

    # Contrast: ASC-CDL slope 2**contrast around a fixed mid-grey pivot.
    contrast_amount = _math(
        group, "MULTIPLY", control_socket("contrast"), control_socket("contrast_on"),
        name="Contrast Amount",
    )
    slope = _math(group, "POWER", 2.0, contrast_amount, name="Contrast Slope")
    one_minus = _math(group, "SUBTRACT", 1.0, slope, name="Contrast One Minus Slope")
    offset = _math(
        group, "MULTIPLY", one_minus, core.CONTRAST_PIVOT, name="Contrast Offset"
    )
    balance = group.nodes.new("CompositorNodeColorBalance")
    balance.name = "Contrast"
    balance.label = "Contrast"
    balance.location = (-1040.0, 0.0)
    _input_socket(balance, "Type", "MENU").default_value = "Offset/Power/Slope (ASC-CDL)"
    group.links.new(image, _input_socket(balance, "Image", "RGBA"))
    group.links.new(slope, _input_socket(balance, "Slope", "VALUE"))
    group.links.new(offset, _input_socket(balance, "Offset", "VALUE"))
    _input_socket(balance, "Power", "VALUE").default_value = 1.0

    # Saturation: Hue/Saturation node, 1 + saturation * on.
    saturation_amount = _math(
        group, "MULTIPLY", control_socket("saturation"), control_socket("saturation_on"),
        name="Saturation Amount",
    )
    saturation_raw = _math(
        group, "ADD", 1.0, saturation_amount, name="Saturation Value Raw"
    )
    saturation = _math(group, "MAXIMUM", saturation_raw, 0.0, name="Saturation Value")
    hue_sat = group.nodes.new("CompositorNodeHueSat")
    hue_sat.name = "Saturation"
    hue_sat.label = "Saturation"
    hue_sat.location = (-760.0, 0.0)
    group.links.new(balance.outputs[0], _input_socket(hue_sat, "Image", "RGBA"))
    _input_socket(hue_sat, "Hue", "VALUE").default_value = 0.5
    _input_socket(hue_sat, "Value", "VALUE").default_value = 1.0
    _input_socket(hue_sat, "Factor", "VALUE").default_value = 1.0
    group.links.new(saturation, _input_socket(hue_sat, "Saturation", "VALUE"))



    # Vibrance: saturation weighted by (1 - current saturation) per pixel.
    separate = group.nodes.new("CompositorNodeSeparateColor")
    separate.name = "Vibrance Separate"
    separate.location = (-500.0, 220.0)
    group.links.new(hue_sat.outputs[0], _input_socket(separate, "Image", "RGBA"))
    red = separate.outputs["Red"]
    green = separate.outputs["Green"]
    blue = separate.outputs["Blue"]
    max_rg = _math(group, "MAXIMUM", red, green, name="Vibrance Max RG")
    maximum = _math(group, "MAXIMUM", max_rg, blue, name="Vibrance Max")
    min_rg = _math(group, "MINIMUM", red, green, name="Vibrance Min RG")
    minimum = _math(group, "MINIMUM", min_rg, blue, name="Vibrance Min")
    chroma = _math(group, "SUBTRACT", maximum, minimum, name="Vibrance Chroma")
    safe_max = _math(group, "MAXIMUM", maximum, 1.0e-6, name="Vibrance Safe Max")
    current_sat = _math(group, "DIVIDE", chroma, safe_max, name="Vibrance Saturation")
    inverse = _math(group, "SUBTRACT", 1.0, current_sat, name="Vibrance Weight", clamp=True)
    vibrance_amount = _math(
        group, "MULTIPLY", control_socket("vibrance"), control_socket("vibrance_on"),
        name="Vibrance Amount",
    )
    weight = _math(group, "MULTIPLY", inverse, vibrance_amount, name="Vibrance Boost")
    raw_factor = _math(group, "ADD", 1.0, weight, name="Vibrance Factor Raw")
    factor = _math(group, "MAXIMUM", raw_factor, 0.0, name="Vibrance Factor")
    luma_r = _math(group, "MULTIPLY", red, 0.2126, name="Vibrance Luma R")
    luma_g = _math(group, "MULTIPLY", green, 0.7152, name="Vibrance Luma G")
    luma_b = _math(group, "MULTIPLY", blue, 0.0722, name="Vibrance Luma B")
    luma_rg = _math(group, "ADD", luma_r, luma_g, name="Vibrance Luma RG")
    luma = _math(group, "ADD", luma_rg, luma_b, name="Vibrance Luma")
    out_channels = []
    for label, channel in (("Red", red), ("Green", green), ("Blue", blue)):
        distance = _math(
            group, "SUBTRACT", channel, luma, name=f"Vibrance {label} Distance"
        )
        scaled = _math(
            group, "MULTIPLY", distance, factor, name=f"Vibrance {label} Scaled"
        )
        out_channels.append(_math(group, "ADD", luma, scaled, name=f"Vibrance {label} Out"))
    combine = group.nodes.new("CompositorNodeCombineColor")
    combine.name = "Vibrance Combine"
    combine.location = (-200.0, 220.0)
    for label, socket in zip(("Red", "Green", "Blue"), out_channels, strict=True):
        group.links.new(socket, _input_socket(combine, label, "VALUE"))
    group.links.new(separate.outputs["Alpha"], _input_socket(combine, "Alpha", "VALUE"))

    # Denoise blend: mix the LightMix result with the Noisy Image pass. The live view has no
    # Noisy Image pass (empty, alpha 0), so the blend fades out when the pass is missing.
    denoise_amount = _math(
        group, "MULTIPLY", control_socket("denoise_blend"), control_socket("denoise_on"),
        name="Denoise Blend Amount", clamp=True,
    )
    noisy_separate = group.nodes.new("CompositorNodeSeparateColor")
    noisy_separate.name = "Noisy Image Separate"
    noisy_separate.location = (-200.0, -220.0)
    group.links.new(noisy, _input_socket(noisy_separate, "Image", "RGBA"))
    noisy_present = _math(
        group,
        "GREATER_THAN",
        noisy_separate.outputs["Alpha"],
        0.0,
        name="Noisy Image Present",
    )
    denoise_live = _math(
        group, "MULTIPLY", denoise_amount, noisy_present, name="Denoise Blend Amount Live"
    )
    _denoise_node, denoised = _mix_rgba(
        group, "MIX", combine.outputs[0], noisy, denoise_live, name="Denoise Blend"
    )

    # Bloom: Glare node Type Bloom, bypassed by a Mix when Bloom on is 0.
    glare = group.nodes.new("CompositorNodeGlare")
    glare.name = "Bloom"
    glare.label = "Bloom"
    glare.location = (240.0, 0.0)
    group.links.new(denoised, _input_socket(glare, "Image", "RGBA"))
    _input_socket(glare, "Type", "MENU").default_value = core.BLOOM_TYPE
    _input_socket(glare, "Quality", "MENU").default_value = core.BLOOM_QUALITY
    group.links.new(control_socket("bloom_threshold"), _input_socket(glare, "Threshold", "VALUE"))
    group.links.new(control_socket("bloom_intensity"), _input_socket(glare, "Strength", "VALUE"))
    group.links.new(control_socket("bloom_radius"), _input_socket(glare, "Size", "VALUE"))
    bloom_on_raw = _math(
        group, "MAXIMUM", control_socket("bloom_on"), 0.0, name="Bloom On Clamped Low"
    )
    bloom_on = _math(group, "MINIMUM", bloom_on_raw, 1.0, name="Bloom On Clamped")
    _bloom_node, final = _mix_rgba(
        group, "MIX", denoised, glare.outputs["Image"], bloom_on, name="Bloom Bypass"
    )
    group.links.new(
        _add_vignette(group, _add_aberration(group, final, control_socket), control_socket),
        gout.inputs[0],
    )
    return group


def _add_aberration(group, image, control_socket):
    """Chromatic aberration: a Lens Distortion node's Dispersion, bypassed when off."""
    lens = group.nodes.new("CompositorNodeLensdist")
    lens.name = lens.label = "Chromatic Aberration"
    group.links.new(image, _input_socket(lens, "Image", "RGBA"))
    # Fit crops the frame a little, so no coloured border shows at the edges.
    _input_socket(lens, "Fit", "BOOLEAN").default_value = True
    dispersion = _math(
        group, "MULTIPLY", control_socket("aberration"), core.ABERRATION_DISPERSION,
        name="Aberration Dispersion",
    )
    group.links.new(dispersion, _input_socket(lens, "Dispersion", "VALUE"))
    _node, result = _mix_rgba(
        group, "MIX", image, lens.outputs["Image"], control_socket("aberration_on"),
        name="Aberration Bypass",
    )
    return result


def _add_vignette(group, image, control_socket):
    """Vignette: darken by the squared distance from the centre (``core.vignette_factor``)."""
    coordinates = group.nodes.new("CompositorNodeImageCoordinates")
    coordinates.name = "Vignette Coordinates"
    group.links.new(image, _input_socket(coordinates, "Image", "RGBA"))
    axes = group.nodes.new("ShaderNodeSeparateXYZ")
    axes.name = "Vignette Axes"
    group.links.new(coordinates.outputs["Normalized"], axes.inputs[0])
    squares = []
    for axis in ("X", "Y"):
        centred = _math(
            group, "SUBTRACT", axes.outputs[axis], 0.5, name=f"Vignette {axis} Centred"
        )
        squares.append(_math(group, "MULTIPLY", centred, centred, name=f"Vignette {axis} Squared"))
    # A corner is at a squared distance of 0.5, so doubling puts the corners at 1.
    total = _math(group, "ADD", *squares, name="Vignette Sum")
    doubled = _math(group, "MULTIPLY", total, 2.0, name="Vignette Doubled")
    distance = _math(group, "SQRT", doubled, name="Vignette Distance")
    start = _math(
        group, "MULTIPLY", control_socket("vignette_size"), core.VIGNETTE_START_MAX,
        name="Vignette Start",
    )
    beyond = _math(group, "SUBTRACT", distance, start, name="Vignette Beyond Start")
    span = _math(group, "SUBTRACT", 1.0, start, name="Vignette Span")
    ramp = _math(group, "DIVIDE", beyond, span, name="Vignette Ramp", clamp=True)
    falloff = _math(group, "MULTIPLY", ramp, ramp, name="Vignette Falloff")
    strength = _math(
        group, "MULTIPLY", control_socket("vignette_strength"), control_socket("vignette_on"),
        name="Vignette Amount",
    )
    darkening = _math(group, "MULTIPLY", strength, falloff, name="Vignette Darkening")
    factor = _math(group, "SUBTRACT", 1.0, darkening, name="Vignette Factor", clamp=True)
    # Colour only: the alpha of a transparent render stays as it is.
    separate = group.nodes.new("CompositorNodeSeparateColor")
    separate.name = "Vignette Separate"
    group.links.new(image, _input_socket(separate, "Image", "RGBA"))
    combine = group.nodes.new("CompositorNodeCombineColor")
    combine.name = "Vignette Combine"
    for label in ("Red", "Green", "Blue"):
        channel = _math(
            group, "MULTIPLY", separate.outputs[label], factor, name=f"Vignette {label}"
        )
        group.links.new(channel, _input_socket(combine, label, "VALUE"))
    group.links.new(separate.outputs["Alpha"], _input_socket(combine, "Alpha", "VALUE"))
    return combine.outputs[0]



# ---------------------------------------------------------------------------
# Chaining after LightMix and editing the controls


def _output_node(tree):
    output = tree.nodes.get("Composite")
    if output is not None and output.bl_idname == "NodeGroupOutput":
        return output
    return next(
        (node for node in tree.nodes if node.bl_idname == "NodeGroupOutput"), None
    )


def _output_image_socket(output):
    if output is None:
        return None
    socket = output.inputs.get("Image")
    if socket is not None and socket.type == "RGBA":
        return socket
    return next((socket for socket in output.inputs if socket.type == "RGBA"), None)


def _find_image_node(tree):
    for node in tree.nodes:
        if (
            node.bl_idname == "CompositorNodeGroup"
            and node.node_tree is not None
            and node.node_tree.name == core.IMAGE_GROUP_NAME
        ):
            return node
    return None


def _fallback_tree(scene):
    tree = bpy.data.node_groups.get(core.IMAGE_TREE_NAME)
    if tree is None:
        tree = bpy.data.node_groups.new(core.IMAGE_TREE_NAME, "CompositorNodeTree")
    tree.nodes.clear()
    for item in list(tree.interface.items_tree):
        tree.interface.remove(item)
    tree.interface.new_socket(
        name=core.GROUP_OUTPUT_IMAGE, in_out="OUTPUT", socket_type="NodeSocketColor"
    )
    scene.compositing_node_group = tree
    layers = scene.view_layers[0] if scene.view_layers else None
    render_layers = tree.nodes.new("CompositorNodeRLayers")
    render_layers.name = "Render Layers"
    if layers is not None:
        try:
            render_layers.scene = scene
            render_layers.layer = layers.name
        except Exception:  # noqa: BLE001
            pass
    output = tree.nodes.new("NodeGroupOutput")
    output.name = "Composite"
    render_layers.location = (-400.0, 0.0)
    output.location = (520.0, 0.0)
    tree.links.new(render_layers.outputs["Image"], _output_image_socket(output))
    return tree


def has_plinth_image(scene) -> bool:
    """Whether the scene's compositor already contains the ``Plinth Image`` node."""
    tree = scene.compositing_node_group
    return tree is not None and _find_image_node(tree) is not None


def ensure_plinth_image(scene, *, rebuild_group: bool = False):
    """Return the ``Plinth Image`` group node chained after the LightMix tree.

    If the scene has no compositor tree yet, a small ``PLINTH Image`` tree with a Render
    Layers node is created. The group node is inserted between whatever feeds the tree
    output and the output itself, so the LightMix mix and its pass writer stay intact.
    """
    group = build_plinth_image_group(replace=rebuild_group)
    # Declare the Noisy Image pass before inspecting Render Layers outputs so the
    # denoise blend can link it on a fresh tree.
    for layer in getattr(scene, "view_layers", []):
        cycles = getattr(layer, "cycles", None)
        if cycles is not None and hasattr(cycles, "denoising_store_passes"):
            cycles.denoising_store_passes = True
    tree = scene.compositing_node_group
    if tree is None or tree.bl_idname != "CompositorNodeTree":
        tree = _fallback_tree(scene)
    node = _find_image_node(tree)
    if node is None:
        output = _output_node(tree)
        target = _output_image_socket(output)
        source = None
        if target is not None and target.is_linked:
            link = target.links[0]
            source = link.from_socket
            tree.links.remove(link)
        elif target is not None:
            render_layers = next(
                (n for n in tree.nodes if n.bl_idname == "CompositorNodeRLayers"), None
            )
            if render_layers is not None:
                source = render_layers.outputs.get("Image")
        node = tree.nodes.new("CompositorNodeGroup")
        node.node_tree = group
        node.name = core.IMAGE_NODE_NAME
        node.label = core.IMAGE_NODE_NAME
        node.location = (280.0, 0.0)
        if source is not None:
            tree.links.new(source, _input_socket(node, core.GROUP_INPUT_IMAGE, "RGBA"))
        noisy_source = None
        for candidate in tree.nodes:
            if candidate.bl_idname == "CompositorNodeRLayers":
                noisy_source = candidate.outputs.get("Noisy Image")
                if noisy_source is not None:
                    break
        if noisy_source is not None:
            tree.links.new(
                noisy_source, _input_socket(node, core.GROUP_INPUT_NOISY, "RGBA")
            )
        elif node.inputs[core.GROUP_INPUT_IMAGE].is_linked:
            # Without a Noisy Image pass yet, feed the image into it so the blend is a no-op.
            image_source = node.inputs[core.GROUP_INPUT_IMAGE].links[0].from_socket
            tree.links.new(
                image_source, _input_socket(node, core.GROUP_INPUT_NOISY, "RGBA")
            )
        if target is not None:
            tree.links.new(node.outputs[0], target)
    try:
        scene.render.use_compositing = True
    except Exception:  # noqa: BLE001
        pass
    # Run the image composite on the CPU so a headless machine without a working GPU
    # compositor (e.g. Windows CI, stock Blender) renders the same result without
    # crashing; same reason as the LightMix tree in ui/lighting_builder.py.
    try:
        scene.render.compositor_device = "CPU"
    except Exception:  # noqa: BLE001
        pass
    return node



def image_controls(scene) -> dict[str, float]:
    """Read every Plinth Image control from the group node inputs (defaults if absent)."""
    values = core.default_image_controls()
    tree = getattr(scene, "compositing_node_group", None)
    node = _find_image_node(tree) if tree is not None else None
    if node is None:
        return values
    for control in core.IMAGE_CONTROLS:
        socket = node.inputs.get(control.label)
        if socket is not None and hasattr(socket, "default_value"):
            values[control.key] = float(socket.default_value)
    return values


def _resolve_control_value(control, value, choice) -> float:
    text = str(choice or "").strip().lower()
    if text:
        if text in {"on", "true", "yes"}:
            return 1.0
        if text in {"off", "false", "no"}:
            return 0.0
        try:
            return float(text)
        except ValueError as exc:
            raise ValueError(f"invalid choice {choice!r} for {control.key}") from exc
    if value is None:
        return float(control.default)
    return float(value)


def set_image_control(scene, key: str, *, value: float | None = None, choice: str = ""):
    """Write one Plinth Image control to the group node input (ensuring the group exists)."""
    name = str(key)
    if name not in core.IMAGE_CONTROL_BY_KEY:
        raise KeyError(f"unknown image control {key!r}")
    control = core.IMAGE_CONTROL_BY_KEY[name]
    raw = _resolve_control_value(control, value, choice)
    clamped = core.clamp_image_control(name, raw)
    node = ensure_plinth_image(scene)
    _input_socket(node, control.label, "VALUE").default_value = clamped
    return {"key": name, "value": clamped}


def reset_image_controls(scene) -> dict[str, float]:
    """Return every Plinth Image control to its identity default."""
    defaults = core.default_image_controls()
    tree = getattr(scene, "compositing_node_group", None)
    node = _find_image_node(tree) if tree is not None else None
    if node is None:
        return defaults
    for control in core.IMAGE_CONTROLS:
        socket = node.inputs.get(control.label)
        if socket is not None:
            socket.default_value = float(control.default)
    return defaults



# ---------------------------------------------------------------------------
# Operators


def _scene_read_only(context) -> bool:
    from . import plinth_props

    scene = getattr(context, "scene", None)
    return bool(scene is not None and plinth_props.scene_is_read_only(scene))


class PLINTH_OT_curve_shortcut_set(bpy.types.Operator):
    """Move one curve-shortcut slider (Shadows, Midtones, Lights, Whites, Highlights)."""

    bl_idname = "plinth.curve_shortcut_set"
    bl_label = "Set Curve Shortcut"
    bl_description = "Move one fixed curve point: Shadows, Midtones, Lights, Whites or Highlights"
    bl_options = {"REGISTER", "UNDO"}

    key: bpy.props.StringProperty(name="Curve", default="midtones")  # type: ignore[valid-type]
    value: bpy.props.FloatProperty(name="Value", default=0.0)  # type: ignore[valid-type]

    @classmethod
    def poll(cls, context):
        return not _scene_read_only(context)

    def execute(self, context):
        try:
            values = set_curve_shortcut(context.scene, str(self.key), float(self.value))
        except (KeyError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        redraw_areas(context)
        self.report({"INFO"}, f"Curve {self.key}: {values[str(self.key)]:+.2f}")
        return {"FINISHED"}


class PLINTH_OT_curve_shortcut_reset(bpy.types.Operator):
    """Reset the composite curve and the five curve-shortcut sliders to linear."""

    bl_idname = "plinth.curve_shortcut_reset"
    bl_label = "Reset Curve"
    bl_description = "Reset the curve and all five curve-shortcut sliders"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return not _scene_read_only(context)

    def execute(self, context):
        reset_curve_shortcuts(context.scene)
        redraw_areas(context)
        return {"FINISHED"}


class PLINTH_OT_response_curve_set(bpy.types.Operator):
    """Set the response curve (Linear, Low contrast or High contrast)."""

    bl_idname = "plinth.response_curve_set"
    bl_label = "Set Response Curve"
    bl_description = "Map the response curve to the view transform's look or a curve preset"
    bl_options = {"REGISTER", "UNDO"}

    choice: bpy.props.StringProperty(name="Response", default="linear")  # type: ignore[valid-type]

    @classmethod
    def poll(cls, context):
        return not _scene_read_only(context)

    def execute(self, context):
        try:
            result = set_response_curve(context.scene, str(self.choice))
        except ValueError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        redraw_areas(context)
        self.report({"INFO"}, f"Response curve: {core.RESPONSE_LABELS[result['response']]}")
        return {"FINISHED"}


class PLINTH_OT_image_set_control(bpy.types.Operator):
    """Set one Plinth Image compositor control, such as contrast or bloom."""

    bl_idname = "plinth.image_set_control"
    bl_label = "Set Image Control"
    bl_description = "Change one Plinth Image compositor control"
    bl_options = {"REGISTER", "UNDO"}

    key: bpy.props.StringProperty(name="Control", default="contrast")  # type: ignore[valid-type]
    value: bpy.props.FloatProperty(name="Value", default=0.0)  # type: ignore[valid-type]
    choice: bpy.props.StringProperty(name="Choice", default="")  # type: ignore[valid-type]

    @classmethod
    def poll(cls, context):
        return not _scene_read_only(context)

    def execute(self, context):
        try:
            result = set_image_control(
                context.scene, str(self.key), value=float(self.value), choice=str(self.choice)
            )
        except (KeyError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        redraw_areas(context)
        self.report({"INFO"}, f"{result['key']}: {result['value']:.2f}")
        return {"FINISHED"}


class PLINTH_OT_image_reset(bpy.types.Operator):
    """Reset every Plinth Image compositor control to its identity default."""

    bl_idname = "plinth.image_reset"
    bl_label = "Reset Image Controls"
    bl_description = "Reset every compositor control of the image, from contrast to vignette"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return not _scene_read_only(context)

    def execute(self, context):
        reset_image_controls(context.scene)
        redraw_areas(context)
        return {"FINISHED"}


image_operator_classes: tuple[type[Any], ...] = (
    PLINTH_OT_curve_shortcut_set,
    PLINTH_OT_curve_shortcut_reset,
    PLINTH_OT_response_curve_set,
    PLINTH_OT_image_set_control,
    PLINTH_OT_image_reset,
)

