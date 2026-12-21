# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build Plinth finish-type node groups and Finishes from the pure specs (Stage 03).

``tools/build_finish_types.py`` and ``tools/build_finishes.py`` use these functions to
author ``assets/finish_types.blend`` and ``assets/finishes.blend``; the runtime uses the
same code to append the node groups and to create a Finish for a spec. Only built-in
shader nodes are used (no custom node classes, drivers or OSL), so a saved material renders
the same in plain Blender 5.2 with Plinth not installed.
"""

from __future__ import annotations

from typing import Any

import bpy

from ..core import finishes as core

ASSETS_DIR = "assets"
FINISH_TYPES_FILE = "finish_types.blend"
FINISHES_FILE = "finishes.blend"
TEXTURE_PROJECT = "polyhaven"


class FinishBuildError(RuntimeError):
    """Raised when a finish graph or asset cannot be built."""


def assets_dir():
    """Return the bundled ``addon/plinth/assets`` directory."""
    from pathlib import Path

    return Path(__file__).resolve().parents[1] / ASSETS_DIR


def finish_types_path():
    return assets_dir() / FINISH_TYPES_FILE


def finishes_library_path():
    return assets_dir() / FINISHES_FILE


def texture_path(filename: str):
    return assets_dir() / "third_party" / TEXTURE_PROJECT / filename


def _link(tree, source: Any, target: Any) -> None:
    """Connect ``source`` (a socket) to ``target`` or assign a constant value."""
    if isinstance(source, bpy.types.NodeSocket):
        tree.links.new(source, target)
    elif isinstance(source, (tuple, list)) and len(source) == 3:
        target.default_value = (float(source[0]), float(source[1]), float(source[2]))
    else:
        target.default_value = source



def _input(node, name: str):
    """Return a node input socket by name, even when Blender disables it.

    Some Principled BSDF inputs (for example ``Subsurface IOR``) are conditionally
    unavailable, and Blender hides them from the ``inputs[name]`` lookup. Iterating
    finds them anyway, which keeps the graph builder independent of the option state.
    """
    for socket in node.inputs:
        if socket.name == name:
            return socket
    raise FinishBuildError(f"{node.bl_idname} has no input named {name!r}")


def _input_or_none(node, name: str):
    for socket in node.inputs:
        if socket.name == name:
            return socket
    return None


def _output_or_none(node, name: str):
    for socket in node.outputs:
        if socket.name == name:
            return socket
    return None


def _mix_socket(node, name: str, socket_type: str):
    for socket in node.inputs:
        if socket.name == name and socket.type == socket_type:
            return socket
    raise FinishBuildError(f"mix node has no {name} {socket_type} input")


def _mix_output(node, socket_type: str):
    for socket in node.outputs:
        if socket.name == "Result" and socket.type == socket_type:
            return socket
    raise FinishBuildError(f"mix node has no {socket_type} result")


def _map_range(
    tree,
    value: Any,
    from_min: float,
    from_max: float,
    to_min: float,
    to_max: float,
    *,
    clamp: bool = True,
):
    node = tree.nodes.new("ShaderNodeMapRange")
    node.clamp = clamp
    _link(tree, value, _input(node, "Value"))
    _input(node, "From Min").default_value = float(from_min)
    _input(node, "From Max").default_value = float(from_max)
    _input(node, "To Min").default_value = float(to_min)
    _input(node, "To Max").default_value = float(to_max)
    return node.outputs["Result"]


def _math(tree, operation: str, first: Any, second: Any, *, clamp: bool = False):
    node = tree.nodes.new("ShaderNodeMath")
    node.operation = operation
    node.use_clamp = clamp
    _link(tree, first, node.inputs[0])
    _link(tree, second, node.inputs[1])
    return node.outputs[0]


def _mix_colour(tree, factor: Any, first: Any, second: Any):
    node = tree.nodes.new("ShaderNodeMix")
    node.data_type = "RGBA"
    node.blend_type = "MIX"
    _link(tree, factor, _mix_socket(node, "Factor", "VALUE"))
    _link(tree, first, _mix_socket(node, "A", "RGBA"))
    _link(tree, second, _mix_socket(node, "B", "RGBA"))
    return _mix_output(node, "RGBA")


def _mix_vector(tree, factor: Any, first: Any, second: Any):
    node = tree.nodes.new("ShaderNodeMix")
    node.data_type = "VECTOR"
    _link(tree, factor, _mix_socket(node, "Factor", "VALUE"))
    _link(tree, first, _mix_socket(node, "A", "VECTOR"))
    _link(tree, second, _mix_socket(node, "B", "VECTOR"))
    return _mix_output(node, "VECTOR")


def _mix_value(tree, factor: Any, first: Any, second: Any):
    node = tree.nodes.new("ShaderNodeMix")
    node.data_type = "FLOAT"
    node.blend_type = "MIX"
    _link(tree, factor, _mix_socket(node, "Factor", "VALUE"))
    _link(tree, first, _mix_socket(node, "A", "VALUE"))
    _link(tree, second, _mix_socket(node, "B", "VALUE"))
    return _mix_output(node, "VALUE")


def _separate_xyz(tree, vector: Any):
    node = tree.nodes.new("ShaderNodeSeparateXYZ")
    _link(tree, vector, _input(node, "Vector"))
    return node


def _combine_xyz(tree, x: Any, y: Any, z: Any):
    node = tree.nodes.new("ShaderNodeCombineXYZ")
    _link(tree, x, _input(node, "X"))
    _link(tree, y, _input(node, "Y"))
    _link(tree, z, _input(node, "Z"))
    return node.outputs["Vector"]


def _vector_math(tree, operation: str, first: Any, second: Any = None):
    node = tree.nodes.new("ShaderNodeVectorMath")
    node.operation = operation
    _link(tree, first, node.inputs[0])
    if second is not None:
        _link(tree, second, node.inputs[1])
    value = _output_or_none(node, "Value")
    if value is not None and value.enabled:
        return value
    return node.outputs["Vector"]


def _object_coords(tree):
    node = tree.nodes.new("ShaderNodeTexCoord")
    return node.outputs["Object"]


def _noise(tree, vector: Any, scale: float, detail: float = 4.0, roughness: float = 0.55):
    node = tree.nodes.new("ShaderNodeTexNoise")
    node.noise_dimensions = "3D"
    _link(tree, vector, _input(node, "Vector"))
    _input(node, "Scale").default_value = float(scale)
    _input(node, "Detail").default_value = float(detail)
    _input(node, "Roughness").default_value = float(roughness)
    return node.outputs["Fac"]


def _bump(tree, height: Any, strength: Any, distance: float):
    node = tree.nodes.new("ShaderNodeBump")
    _link(tree, strength, _input(node, "Strength"))
    _link(tree, height, _input(node, "Height"))
    _input(node, "Distance").default_value = float(distance)
    return node.outputs["Normal"]


def _principled(tree):
    node = tree.nodes.new("ShaderNodeBsdfPrincipled")
    return node


def _glossy_roughness(tree, gloss: Any):
    """Gloss 0..100 maps to roughness 1..0, so Gloss 0 is fully matte."""
    return _map_range(tree, gloss, 0.0, 100.0, 1.0, 0.0)


def _percent_to_unit(tree, percent: Any):
    return _map_range(tree, percent, 0.0, 100.0, 0.0, 1.0)


def _graph_plastic(tree, gin, gout) -> None:
    shader = _principled(tree)
    _link(tree, gin.outputs["Colour"], _input(shader, "Base Color"))
    _input(shader, "Metallic").default_value = 0.0
    _link(tree, gin.outputs["IOR"], _input(shader, "IOR"))
    _link(tree, _glossy_roughness(tree, gin.outputs["Gloss"]), _input(shader, "Roughness"))
    _link(
        tree,
        _percent_to_unit(tree, gin.outputs["Specular"]),
        _input(shader, "Specular IOR Level"),
    )
    _link(tree, _percent_to_unit(tree, gin.outputs["Coat"]), _input(shader, "Coat Weight"))
    height = _noise(tree, _object_coords(tree), 60.0)
    normal = _bump(tree, height, _percent_to_unit(tree, gin.outputs["Texture strength"]), 0.0006)
    _link(tree, normal, _input(shader, "Normal"))
    _link(tree, shader.outputs[0], _input(gout, "Surface"))


def _graph_soft_touch(tree, gin, gout) -> None:
    shader = _principled(tree)
    _link(tree, gin.outputs["Colour"], _input(shader, "Base Color"))
    _link(
        tree,
        _map_range(tree, gin.outputs["Softness"], 0.0, 100.0, 0.88, 0.55),
        _input(shader, "Roughness"),
    )
    sheen_level = _percent_to_unit(tree, gin.outputs["Sheen"])
    softness_sheen = _map_range(tree, gin.outputs["Softness"], 0.0, 100.0, 0.45, 1.0)
    _link(
        tree,
        _math(tree, "MULTIPLY", sheen_level, softness_sheen, clamp=True),
        _input(shader, "Sheen Weight"),
    )
    _link(
        tree,
        _map_range(tree, gin.outputs["Sheen roughness"], 0.0, 100.0, 0.25, 0.85),
        _input(shader, "Sheen Roughness"),
    )
    _link(tree, gin.outputs["IOR"], _input(shader, "IOR"))
    _link(tree, shader.outputs[0], _input(gout, "Surface"))


def _graph_clear_plastic(tree, gin, gout) -> None:
    shader = _principled(tree)
    _link(tree, gin.outputs["Tint"], _input(shader, "Base Color"))
    _link(
        tree,
        _percent_to_unit(tree, gin.outputs["Clarity"]),
        _input(shader, "Transmission Weight"),
    )
    _link(tree, _glossy_roughness(tree, gin.outputs["Gloss"]), _input(shader, "Roughness"))
    _link(tree, gin.outputs["IOR"], _input(shader, "IOR"))
    _link(
        tree,
        _percent_to_unit(tree, gin.outputs["Specular"]),
        _input(shader, "Specular IOR Level"),
    )
    _link(tree, shader.outputs[0], _input(gout, "Surface"))
    volume = tree.nodes.new("ShaderNodeVolumeAbsorption")
    _link(tree, gin.outputs["Tint"], _input(volume, "Color"))
    _link(tree, gin.outputs["Absorption density"], _input(volume, "Density"))
    _link(tree, volume.outputs[0], _input(gout, "Volume"))


def _graph_translucent(tree, gin, gout) -> None:
    shader = _principled(tree)
    _link(tree, gin.outputs["Colour"], _input(shader, "Base Color"))
    _link(
        tree,
        _percent_to_unit(tree, gin.outputs["Light pass-through"]),
        _input(shader, "Subsurface Weight"),
    )
    # A warm, fairly long scattering radius (metres after scale) lets light cross a
    # product-sized wall and exit as a backlit glow instead of staying in the surface.
    _input(shader, "Subsurface Radius").default_value = (1.0, 0.72, 0.5)
    _input(shader, "Subsurface Scale").default_value = 0.05
    _input(shader, "Subsurface IOR").default_value = 1.4
    _input(shader, "Roughness").default_value = 0.28
    _link(
        tree,
        _percent_to_unit(tree, gin.outputs["Scatter anisotropy"]),
        _input(shader, "Subsurface Anisotropy"),
    )
    _link(tree, gin.outputs["IOR"], _input(shader, "IOR"))
    _link(tree, _percent_to_unit(tree, gin.outputs["Sheen"]), _input(shader, "Sheen Weight"))
    _link(tree, gin.outputs["Thin wall"], _input(shader, "Thin Wall"))
    _link(tree, shader.outputs[0], _input(gout, "Surface"))


def _graph_rubber(tree, gin, gout) -> None:
    shader = _principled(tree)
    _link(tree, gin.outputs["Colour"], _input(shader, "Base Color"))
    _link(
        tree,
        _map_range(tree, gin.outputs["Gloss"], 0.0, 100.0, 0.8, 0.5),
        _input(shader, "Roughness"),
    )
    _link(
        tree,
        _map_range(tree, gin.outputs["Sheen"], 0.0, 100.0, 0.0, 0.4),
        _input(shader, "Sheen Weight"),
    )
    _input(shader, "Sheen Roughness").default_value = 0.55
    _link(tree, gin.outputs["IOR"], _input(shader, "IOR"))
    _link(
        tree,
        _percent_to_unit(tree, gin.outputs["Specular"]),
        _input(shader, "Specular IOR Level"),
    )
    _link(tree, shader.outputs[0], _input(gout, "Surface"))


def _graph_metal(tree, gin, gout) -> None:
    shader = tree.nodes.new("ShaderNodeBsdfMetallic")
    _link(tree, gin.outputs["Colour"], _input(shader, "Base Color"))
    _link(tree, gin.outputs["Edge tint"], _input(shader, "Edge Tint"))
    _link(tree, _glossy_roughness(tree, gin.outputs["Gloss"]), _input(shader, "Roughness"))
    _link(
        tree,
        _percent_to_unit(tree, gin.outputs["Anisotropy"]),
        _input(shader, "Anisotropy"),
    )
    _link(
        tree,
        _map_range(tree, gin.outputs["Rotation"], 0.0, 360.0, 0.0, 1.0),
        _input(shader, "Rotation"),
    )
    _link(tree, shader.outputs[0], _input(gout, "Surface"))


def _graph_brushed_metal(tree, gin, gout) -> None:
    shader = _principled(tree)
    _link(tree, gin.outputs["Colour"], _input(shader, "Base Color"))
    _input(shader, "Metallic").default_value = 1.0
    brush = _percent_to_unit(tree, gin.outputs["Brush strength"])
    _link(tree, brush, _input(shader, "Anisotropic"))
    _link(
        tree,
        _map_range(tree, gin.outputs["Rotation"], 0.0, 360.0, 0.0, 1.0),
        _input(shader, "Anisotropic Rotation"),
    )
    _link(
        tree,
        _percent_to_unit(tree, gin.outputs["Specular"]),
        _input(shader, "Specular IOR Level"),
    )
    _link(tree, _percent_to_unit(tree, gin.outputs["Coat"]), _input(shader, "Coat Weight"))
    # Brush direction: 0 = linear streaks parallel to object Z, 1 = concentric/radial
    # streaks about object Z. The factor comes from a Compare-style Math node so
    # changing the socket default only changes a value, never the graph.
    radial_mask = _math(tree, "GREATER_THAN", gin.outputs["Brush direction"], 0.5)
    coords = tree.nodes.new("ShaderNodeTexCoord")
    obj = coords.outputs["Object"]
    obj_normal = coords.outputs["Normal"]
    sep = _separate_xyz(tree, obj)
    # Linear tangent: object Z projected onto the surface tangent plane.
    z_axis = _combine_xyz(tree, 0.0, 0.0, 1.0)
    dot_z = _vector_math(tree, "DOT_PRODUCT", z_axis, obj_normal)
    dot_vector = _combine_xyz(tree, dot_z, dot_z, dot_z)
    linear_tangent = _vector_math(
        tree,
        "NORMALIZE",
        _vector_math(
            tree,
            "SUBTRACT",
            z_axis,
            _vector_math(tree, "MULTIPLY", obj_normal, dot_vector),
        ),
    )
    # Radial tangent: azimuthal direction around object Z, (-y, x, 0).
    radial_tangent = _vector_math(
        tree,
        "NORMALIZE",
        _combine_xyz(
            tree,
            _math(tree, "MULTIPLY", sep.outputs["Y"], -1.0),
            sep.outputs["X"],
            0.0,
        ),
    )
    tangent = _mix_vector(tree, radial_mask, linear_tangent, radial_tangent)
    _link(tree, tangent, _input(shader, "Tangent"))
    # Fine brushing noise: straight streaks parallel to Z for linear, rings of
    # constant radius for radial about Z. Both are evaluated and mixed by a factor,
    # so changing the Brush direction socket default never relinks or recompiles.
    linear_vec = _combine_xyz(
        tree,
        _math(tree, "MULTIPLY", sep.outputs["X"], 700.0),
        _math(tree, "MULTIPLY", sep.outputs["Y"], 700.0),
        _math(tree, "MULTIPLY", sep.outputs["Z"], 2.0),
    )
    radius = _vector_math(
        tree,
        "LENGTH",
        _combine_xyz(tree, sep.outputs["X"], sep.outputs["Y"], 0.0),
    )
    radial_vec = _combine_xyz(
        tree,
        _math(tree, "MULTIPLY", radius, 900.0),
        _math(tree, "MULTIPLY", sep.outputs["Z"], 4.0),
        0.0,
    )
    linear_height = _noise(tree, linear_vec, 1.0, detail=2.0, roughness=0.55)
    radial_height = _noise(tree, radial_vec, 1.0, detail=2.0, roughness=0.55)
    height = _mix_value(tree, radial_mask, linear_height, radial_height)
    # Streaks vary the roughness and add a fine bump so they read at product scale.
    streak = _map_range(tree, height, 0.0, 1.0, 0.0, 0.22)
    roughness = _math(
        tree,
        "ADD",
        _glossy_roughness(tree, gin.outputs["Gloss"]),
        _math(tree, "MULTIPLY", streak, brush),
        clamp=True,
    )
    _link(tree, roughness, _input(shader, "Roughness"))
    bump_strength = _math(tree, "MULTIPLY", brush, 0.6)
    _link(tree, _bump(tree, height, bump_strength, 0.0004), _input(shader, "Normal"))
    _link(tree, shader.outputs[0], _input(gout, "Surface"))


def _graph_anodised(tree, gin, gout) -> None:
    shader = _principled(tree)
    _link(tree, gin.outputs["Colour"], _input(shader, "Base Color"))
    _input(shader, "Metallic").default_value = 1.0
    # Anodised aluminium is a satin oxide layer over coloured metal: keep the gloss range
    # away from a mirror (0.85..0.18 roughness) so it never reads as polished chrome.
    _link(
        tree,
        _map_range(tree, gin.outputs["Gloss"], 0.0, 100.0, 0.85, 0.18),
        _input(shader, "Roughness"),
    )
    _link(
        tree,
        _percent_to_unit(tree, gin.outputs["Coat"]),
        _input(shader, "Coat Weight"),
    )
    _link(
        tree,
        _map_range(tree, gin.outputs["Coat roughness"], 0.0, 100.0, 0.0, 0.5),
        _input(shader, "Coat Roughness"),
    )
    _link(tree, gin.outputs["IOR"], _input(shader, "IOR"))
    # Bead-blast toggle: a fine noise drives a bump whose strength is masked by the toggle.
    height = _noise(tree, _object_coords(tree), 900.0, detail=2.0, roughness=0.5)
    bead_strength = _math(tree, "MULTIPLY", gin.outputs["Bead-blast"], 0.45)
    normal = _bump(tree, height, bead_strength, 0.0002)
    _link(tree, normal, _input(shader, "Normal"))
    _link(tree, shader.outputs[0], _input(gout, "Surface"))


def _graph_paint(tree, gin, gout) -> None:
    shader = _principled(tree)
    _link(tree, gin.outputs["Colour"], _input(shader, "Base Color"))
    _link(tree, _glossy_roughness(tree, gin.outputs["Gloss"]), _input(shader, "Roughness"))
    _link(
        tree,
        _percent_to_unit(tree, gin.outputs["Specular"]),
        _input(shader, "Specular IOR Level"),
    )
    _link(tree, gin.outputs["IOR"], _input(shader, "IOR"))
    _link(
        tree,
        _percent_to_unit(tree, gin.outputs["Clearcoat"]),
        _input(shader, "Coat Weight"),
    )
    _link(
        tree,
        _map_range(tree, gin.outputs["Coat roughness"], 0.0, 100.0, 0.0, 0.4),
        _input(shader, "Coat Roughness"),
    )
    _link(tree, shader.outputs[0], _input(gout, "Surface"))


def _graph_metallic_paint(tree, gin, gout) -> None:
    shader = _principled(tree)
    _link(tree, gin.outputs["Base colour"], _input(shader, "Base Color"))
    _link(
        tree,
        _percent_to_unit(tree, gin.outputs["Metallic"]),
        _input(shader, "Metallic"),
    )
    _link(
        tree,
        _map_range(tree, gin.outputs["Flake roughness"], 0.0, 100.0, 0.45, 0.05),
        _input(shader, "Roughness"),
    )
    _link(
        tree,
        _percent_to_unit(tree, gin.outputs["Clearcoat gloss"]),
        _input(shader, "Coat Weight"),
    )
    _link(
        tree,
        _map_range(tree, gin.outputs["Clearcoat gloss"], 0.0, 100.0, 0.45, 0.0),
        _input(shader, "Coat Roughness"),
    )
    _link(tree, gin.outputs["IOR"], _input(shader, "IOR"))
    # Voronoi flakes: a scaled 3D Voronoi drives both a flake colour mask and the base
    # Normal. The Coat Normal is left unconnected so the clearcoat stays glass-smooth.
    flake_scale = _map_range(tree, gin.outputs["Flake size"], 0.0, 100.0, 900.0, 110.0)
    scale_vector = tree.nodes.new("ShaderNodeCombineXYZ")
    for axis in ("X", "Y", "Z"):
        _link(tree, flake_scale, scale_vector.inputs[axis])
    mapping = tree.nodes.new("ShaderNodeMapping")
    _link(tree, _object_coords(tree), _input(mapping, "Vector"))
    _link(tree, scale_vector.outputs[0], _input(mapping, "Scale"))
    voronoi = tree.nodes.new("ShaderNodeTexVoronoi")
    voronoi.voronoi_dimensions = "3D"
    voronoi.feature = "F1"
    voronoi.distance = "EUCLIDEAN"
    _link(tree, mapping.outputs["Vector"], _input(voronoi, "Vector"))
    _input(voronoi, "Scale").default_value = 1.0
    flake_mask = _map_range(tree, voronoi.outputs["Distance"], 0.0, 0.32, 1.0, 0.0)
    amount = _percent_to_unit(tree, gin.outputs["Flake amount"])
    flake_factor = _math(tree, "MULTIPLY", flake_mask, amount, clamp=True)
    _link(
        tree,
        _mix_colour(tree, flake_factor, gin.outputs["Base colour"], gin.outputs["Flake colour"]),
        _input(shader, "Base Color"),
    )
    flake_normal = _math(tree, "MULTIPLY", flake_factor, 0.8)
    normal = _bump(tree, voronoi.outputs["Distance"], flake_normal, 0.0004)
    _link(tree, normal, _input(shader, "Normal"))
    _link(tree, shader.outputs[0], _input(gout, "Surface"))


def _graph_glass(tree, gin, gout) -> None:
    shader = tree.nodes.new("ShaderNodeBsdfGlass")
    _link(tree, gin.outputs["Tint"], _input(shader, "Color"))
    _link(
        tree,
        _map_range(tree, gin.outputs["Frosted"], 0.0, 100.0, 0.0, 0.6),
        _input(shader, "Roughness"),
    )
    _link(tree, gin.outputs["Refractive index"], _input(shader, "IOR"))
    _link(tree, _percent_to_unit(tree, gin.outputs["Weight"]), _input(shader, "Weight"))
    _link(tree, shader.outputs[0], _input(gout, "Surface"))
    volume = tree.nodes.new("ShaderNodeVolumeAbsorption")
    _link(tree, gin.outputs["Tint"], _input(volume, "Color"))
    _link(tree, gin.outputs["Absorption density"], _input(volume, "Density"))
    _link(tree, volume.outputs[0], _input(gout, "Volume"))


def _graph_emissive(tree, gin, gout) -> None:
    blackbody = tree.nodes.new("ShaderNodeBlackbody")
    _link(tree, gin.outputs["Kelvin"], _input(blackbody, "Temperature"))
    colour = _mix_colour(
        tree, gin.outputs["Colour by Kelvin"], gin.outputs["Colour"], blackbody.outputs["Color"]
    )
    shader = tree.nodes.new("ShaderNodeEmission")
    _link(tree, colour, _input(shader, "Color"))
    brightness = _map_range(tree, gin.outputs["Brightness"], 0.0, 100.0, 0.0, 6.0)
    _link(
        tree,
        _math(tree, "MULTIPLY", brightness, gin.outputs["Strength scale"]),
        _input(shader, "Strength"),
    )
    _link(tree, shader.outputs[0], _input(gout, "Surface"))


GRAPH_BUILDERS = {
    "plastic": _graph_plastic,
    "soft_touch": _graph_soft_touch,
    "clear_plastic": _graph_clear_plastic,
    "translucent": _graph_translucent,
    "rubber": _graph_rubber,
    "metal": _graph_metal,
    "brushed_metal": _graph_brushed_metal,
    "anodised": _graph_anodised,
    "paint": _graph_paint,
    "metallic_paint": _graph_metallic_paint,
    "glass": _graph_glass,
    "emissive": _graph_emissive,
}


def _create_interface_socket(iface, control, panel=None):
    socket_type = core.SOCKET_FOR_KIND[control.kind]
    item = iface.new_socket(control.socket, in_out="INPUT", socket_type=socket_type, parent=panel)
    item.description = control.description or control.label
    try:
        if control.kind == core.KIND_COLOUR:
            item.default_value = tuple(control.default)
            try:
                item.subtype = "COLOR"
            except Exception:  # noqa: BLE001 - colour sockets have no subtype on every build
                pass
        elif control.kind == core.KIND_TOGGLE:
            item.default_value = bool(control.default)
        else:
            item.default_value = float(control.default)
            item.min_value = float(control.minimum)
            item.max_value = float(control.maximum)
            if control.subtype and control.subtype != "NONE":
                item.subtype = control.subtype
    except Exception as exc:  # noqa: BLE001
        raise FinishBuildError(f"{control.socket}: {exc}") from exc
    return item


def build_finish_type_node_group(finish_type, *, replace: bool = False):
    """Create the ``PL_Type_<Name>`` node group for ``finish_type`` in this file."""
    existing = bpy.data.node_groups.get(finish_type.group)
    if existing is not None and not replace:
        if core.finish_type_for_node_tree(existing) is finish_type:
            return existing
        replace = True
    if replace and existing is not None:
        bpy.data.node_groups.remove(existing)
    tree = bpy.data.node_groups.new(finish_type.group, "ShaderNodeTree")
    tree["plinth_type"] = finish_type.name
    tree["plinth_type_version"] = core.FINISH_TYPE_VERSION
    iface = tree.interface
    basic_panel = iface.new_panel("Basic")
    basic_panel.description = f"{finish_type.label}: designer controls"
    advanced_panel = iface.new_panel("Advanced")
    advanced_panel.description = "Expert controls; use Open graph for full access"
    advanced_panel.default_closed = True
    for panel, controls in (
        (basic_panel, finish_type.basic),
        (advanced_panel, finish_type.advanced),
    ):
        for control in controls:
            if control.is_socket:
                _create_interface_socket(iface, control, panel)
    iface.new_socket("Surface", in_out="OUTPUT", socket_type="NodeSocketShader")
    if finish_type.has_volume:
        iface.new_socket("Volume", in_out="OUTPUT", socket_type="NodeSocketShader")
    group_input = tree.nodes.new("NodeGroupInput")
    group_input.location = (-700.0, 0.0)
    group_output = tree.nodes.new("NodeGroupOutput")
    group_output.location = (700.0, 0.0)
    builder = GRAPH_BUILDERS.get(finish_type.name)
    if builder is None:
        raise FinishBuildError(f"no graph builder for finish type {finish_type.name!r}")
    builder(tree, group_input, group_output)
    for index, node in enumerate(tree.nodes):
        if node in (group_input, group_output):
            continue
        node.location = (-350.0 + 220.0 * (index // 5), 180.0 - 180.0 * (index % 5))
    return tree


def build_all_finish_type_node_groups(*, replace: bool = True) -> dict[str, Any]:
    """Create every finish-type node group from the specs; returns them by type name."""
    groups = {}
    for finish_type in core.FINISH_TYPES:
        groups[finish_type.name] = build_finish_type_node_group(finish_type, replace=replace)
    return groups


def _set_socket_default(socket, value: Any) -> None:
    if socket.type == "RGBA":
        values = list(value) if isinstance(value, (list, tuple)) else [float(value)] * 3
        if len(values) == 3:
            values.append(1.0)
        socket.default_value = tuple(float(component) for component in values[:4])
    elif socket.type == "BOOLEAN":
        socket.default_value = bool(value)
    else:
        socket.default_value = float(value)


def _plain_value(socket) -> Any:
    if socket.type == "RGBA":
        return tuple(float(component) for component in socket.default_value[:4])
    if socket.type == "BOOLEAN":
        return bool(socket.default_value)
    return float(socket.default_value)


def _drop_empty_libraries() -> None:
    """Remove the empty Library entry that appending leaves behind (appended data is local)."""
    for library in list(bpy.data.libraries):
        if not library.users_id:
            bpy.data.libraries.remove(library)


def _append_node_groups(path, names: list[str]) -> None:
    with bpy.data.libraries.load(str(path), link=False) as (data_from, data_to):
        available = set(data_from.node_groups)
        data_to.node_groups = [name for name in names if name in available]
    _drop_empty_libraries()


def ensure_finish_type_group(type_name: str):
    """Return the finish-type node group in this file, appending or building it if needed.

    Appending from ``finish_types.blend`` keeps the node group a normal datablock that
    travels with the material's .blend file.
    """
    finish_type = core.finish_type(type_name)
    existing = bpy.data.node_groups.get(finish_type.group)
    if existing is not None and core.finish_type_for_node_tree(existing) is finish_type:
        return existing
    path = finish_types_path()
    if path.is_file():
        _append_node_groups(path, [finish_type.group])
        existing = bpy.data.node_groups.get(finish_type.group)
        if existing is not None and core.finish_type_for_node_tree(existing) is finish_type:
            return existing
    return build_finish_type_node_group(finish_type, replace=True)


def load_texture_image(filename: str):
    """Load and pack a bundled CC0 texture so the .blend never needs an external file."""
    from pathlib import Path

    name = Path(filename).stem
    existing = bpy.data.images.get(name)
    if existing is not None:
        return existing
    path = texture_path(filename)
    if not path.is_file():
        raise FinishBuildError(f"bundled texture is missing: {path}")
    image = bpy.data.images.load(str(path), check_existing=True)
    image.name = name
    image.colorspace_settings.name = "sRGB"
    if image.packed_file is None:
        image.pack()
    return image


def _texture_colour_socket(group_node):
    """Return the group input socket a texture drives (Colour, Base colour or Tint)."""
    for name in ("Colour", "Base colour", "Tint"):
        socket = group_node.inputs.get(name)
        if socket is not None and socket.type in {"RGBA", "VECTOR"}:
            return socket
    return None


def _rebuild_material_tree(material, spec, *, node_group=None, image=None):
    node_group = node_group or ensure_finish_type_group(spec.type)
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    output.location = (620.0, 0.0)
    group = tree.nodes.new("ShaderNodeGroup")
    group.node_tree = node_group
    group.label = spec.finish_type.label
    group.location = (140.0, 0.0)
    for socket_name, value in spec.socket_defaults().items():
        socket = group.inputs.get(socket_name)
        if socket is not None:
            _set_socket_default(socket, value)
    tree.links.new(group.outputs["Surface"], _input(output, "Surface"))
    volume = _output_or_none(group, "Volume")
    if volume is not None:
        tree.links.new(volume, _input(output, "Volume"))
    if spec.texture:
        loaded = image or load_texture_image(spec.texture)
        texture = tree.nodes.new("ShaderNodeTexImage")
        texture.image = loaded
        texture.label = "Texture"
        texture.location = (-220.0, 0.0)
        target = _texture_colour_socket(group)
        if target is not None:
            tree.links.new(texture.outputs["Color"], target)
    return tree


def write_finish_metadata(material, spec) -> None:
    """Write the optional ``plinth_*`` Finish metadata (never needed to render)."""
    material[core.KEY_FINISH_ID] = spec.id
    material[core.KEY_FINISH_NAME] = spec.name
    material[core.KEY_CATEGORY] = spec.category
    material[core.KEY_TYPE] = spec.type
    material[core.KEY_CODES] = list(spec.codes)
    if spec.texture:
        material[core.KEY_TEXTURE] = spec.texture
    elif core.KEY_TEXTURE in material:
        del material[core.KEY_TEXTURE]


def mark_finish_asset(material, spec) -> None:
    """Mark a Finish material as an asset in its catalogue (standard Asset Browser data)."""
    material.asset_mark()
    data = material.asset_data
    data.description = spec.description()
    data.author = "Plinth contributors"
    data.catalog_id = core.catalog_uuid(spec.category)
    for tag in ("plinth", "finish", spec.category.lower()):
        try:
            data.tags.new(tag, skip_if_exists=True)
        except TypeError:
            try:
                if tag not in [item.name for item in data.tags]:
                    data.tags.new(tag)
            except Exception:  # noqa: BLE001
                pass
        except Exception:  # noqa: BLE001
            pass


def create_finish_material(spec, *, material=None, node_group=None, image=None, asset=False):
    """Create (or rebuild) an ordinary Blender material for a library Finish spec."""
    target = material or bpy.data.materials.new(spec.name)
    _rebuild_material_tree(target, spec, node_group=node_group, image=image)
    write_finish_metadata(target, spec)
    if asset:
        mark_finish_asset(target, spec)
    return target


def finish_group_node(material):
    """Return the group node implementing a Plinth finish type, or ``None``."""
    if material is None:
        return None
    tree = getattr(material, "node_tree", None)
    if tree is None:
        return None
    for node in tree.nodes:
        if node.type == "GROUP" and node.node_tree is not None:
            if core.finish_type_for_node_tree(node.node_tree) is not None:
                return node
    return None


def finish_type_of_material(material):
    """Return the :class:`FinishType` a material is built on, or ``None``."""
    node = finish_group_node(material)
    if node is None:
        return None
    return core.finish_type_for_node_tree(node.node_tree)


def socket_values(group_node) -> dict[str, Any]:
    """Return ``{socket name: default}`` for every unlinked input of a group node."""
    values: dict[str, Any] = {}
    if group_node is None:
        return values
    for socket in group_node.inputs:
        if socket.is_linked or not hasattr(socket, "default_value"):
            continue
        values[socket.name] = _plain_value(socket)
    return values


def set_group_socket_defaults(group_node, defaults: dict[str, Any]) -> list[str]:
    """Write socket default values only (never relinks); returns the sockets changed."""
    changed: list[str] = []
    if group_node is None:
        return changed
    for socket_name, value in defaults.items():
        socket = group_node.inputs.get(socket_name)
        if socket is None or socket.is_linked:
            continue
        _set_socket_default(socket, value)
        changed.append(socket_name)
    return changed


def rebuild_material_type(material, type_name: str, *, node_group=None):
    """Switch a Finish to another finish type, keeping compatible control values."""
    finish = core.finish_type(type_name)
    old_node = finish_group_node(material)
    old_type = core.finish_type_for_node_tree(old_node.node_tree) if old_node else None
    carried: dict[str, Any] = {}
    image = None
    if old_type is not None:
        old_values = socket_values(old_node)
        for control in (*old_type.basic_sockets, *old_type.advanced_sockets):
            if control.socket in old_values and finish.control(control.key) is not None:
                carried[control.key] = old_values[control.socket]
        tree = material.node_tree
        if tree is not None:
            for node in tree.nodes:
                if node.type == "TEX_IMAGE" and node.image is not None:
                    image = node.image
                    break
    spec = core.FinishSpec(
        id=str(material.get(core.KEY_FINISH_ID, "") or ""),
        name=str(material.get(core.KEY_FINISH_NAME, "") or material.name),
        category=str(material.get(core.KEY_CATEGORY, "") or ""),
        type=type_name,
        params=carried,
        texture=str(material.get(core.KEY_TEXTURE, "") or ""),
    )
    _rebuild_material_tree(material, spec, node_group=node_group, image=image)
    material[core.KEY_TYPE] = type_name
    if core.KEY_FINISH_ID in material:
        del material[core.KEY_FINISH_ID]
    if core.KEY_TEXTURE in material and not material.get(core.KEY_TEXTURE):
        del material[core.KEY_TEXTURE]
    return finish_group_node(material)
