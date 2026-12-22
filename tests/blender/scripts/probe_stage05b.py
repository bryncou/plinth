# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless probe for the Stage 05b Image backend and rounded edges.

Run as: blender -b --factory-startup --python probe_stage05b.py -- <extension module> <repo root>

Prints STAGE05B_PROBE_OK and a STAGE05B_METRICS json line on success; any failed assertion
exits non-zero. Screenshots for the handback are written to handback/img/STAGE-05b/.
"""

from __future__ import annotations

import importlib
import json
import math
import sys
import tempfile
from pathlib import Path

import bpy
from mathutils import Vector

METRICS: dict = {}
MODULE = ""
REPO_ROOT = Path(".")


def _args() -> list[str]:
    raw = sys.argv
    return raw[raw.index("--") + 1 :] if "--" in raw else []


def _reset() -> object:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    assert bpy.ops.preferences.addon_enable(module=MODULE) == {"FINISHED"}
    return bpy.context.scene


def _modules() -> dict:
    return {
        "image_core": importlib.import_module(f"{MODULE}.core.image_rig"),
        "round_core": importlib.import_module(f"{MODULE}.core.rounded_edges"),
        "image": importlib.import_module(f"{MODULE}.ui.image_rig"),
        "round": importlib.import_module(f"{MODULE}.ui.rounded_edges"),
        "builder": importlib.import_module(f"{MODULE}.ui.lighting_builder"),
        "finish": importlib.import_module(f"{MODULE}.ui.finish_builder"),
    }


# ---------------------------------------------------------------------------
# Pixel and render helpers


def _render_settings(
    scene,
    *,
    size: int = 64,
    samples: int = 8,
    compositing: bool = False,
    denoise: bool = False,
) -> None:
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = int(samples)
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_animated_seed = False
    scene.cycles.seed = 0
    scene.cycles.use_denoising = bool(denoise)
    if denoise:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.render.use_compositing = bool(compositing)
    scene.render.resolution_x = int(size)
    scene.render.resolution_y = int(size)
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    scene.render.use_persistent_data = False
    scene.render.image_settings.media_type = "IMAGE"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"
    scene.render.compositor_device = "CPU"


def _render(
    scene,
    path: Path,
    *,
    size: int = 64,
    samples: int = 8,
    compositing: bool = False,
    denoise: bool = False,
) -> list[float]:
    _render_settings(
        scene, size=size, samples=samples, compositing=compositing, denoise=denoise
    )
    scene.render.filepath = str(path)
    result = bpy.ops.render.render("EXEC_DEFAULT", write_still=True)
    assert result == {"FINISHED"} and path.is_file(), f"render failed: {path}"
    image = bpy.data.images.load(str(path), check_existing=False)
    try:
        return list(image.pixels)
    finally:
        bpy.data.images.remove(image)


def _rgb_at(pixels: list[float], index: int) -> tuple[float, float, float]:
    offset = index * 4
    return pixels[offset], pixels[offset + 1], pixels[offset + 2]


def _lum(rgb) -> float:
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def _chroma(rgb) -> float:
    return max(rgb) - min(rgb)


def _mean(values: list[float]) -> float:
    return sum(values) / max(len(values), 1)


def _std(values: list[float]) -> float:
    mean = _mean(values)
    return (_mean([(value - mean) ** 2 for value in values])) ** 0.5


def _lumas(pixels: list[float]) -> list[float]:
    return [
        _lum((pixels[i], pixels[i + 1], pixels[i + 2])) for i in range(0, len(pixels), 4)
    ]


def _mean_luma(pixels: list[float]) -> float:
    return _mean(_lumas(pixels))


def _mean_chroma(pixels: list[float]) -> float:
    return _mean([_chroma(_rgb_at(pixels, index)) for index in range(len(pixels) // 4)])


def _chromas(pixels: list[float], *, left_half: bool | None = None, width: int = 64) -> list[float]:
    values = []
    for index in range(len(pixels) // 4):
        x = index % width
        if left_half is True and x >= width // 2:
            continue
        if left_half is False and x < width // 2:
            continue
        values.append(_chroma(_rgb_at(pixels, index)))
    return values


def _diff_stats(first: list[float], second: list[float]) -> dict:
    total = 0.0
    count = 0
    maximum = 0.0
    over_2 = 0
    changed = 0
    step = 1.0 / 255.0
    for index in range(0, min(len(first), len(second)), 4):
        diffs = [abs(first[index + c] - second[index + c]) for c in range(3)]
        total += sum(diffs)
        count += 3
        peak = max(diffs)
        maximum = max(maximum, peak)
        if peak > 2.0 * step:
            over_2 += 1
        if peak > 0.5 * step:
            changed += 1
    return {
        "mae": total / max(count, 1),
        "max": maximum,
        "over2": over_2,
        "changed": changed,
    }


def _count_drivers() -> int:
    datablocks = []
    for collection in (
        bpy.data.objects,
        bpy.data.materials,
        bpy.data.node_groups,
        bpy.data.worlds,
        bpy.data.cameras,
        bpy.data.lights,
        bpy.data.meshes,
        bpy.data.scenes,
        bpy.data.collections,
    ):
        datablocks.extend(list(collection))
    count = 0
    for block in datablocks:
        animation = getattr(block, "animation_data", None)
        if animation is not None:
            count += len(animation.drivers)
        shape_keys = getattr(block, "shape_keys", None)
        if shape_keys is not None and getattr(shape_keys, "animation_data", None) is not None:
            count += len(shape_keys.animation_data.drivers)
    return count


# ---------------------------------------------------------------------------
# Scene builders


def _world(scene, colour=(0.0, 0.0, 0.0)) -> None:
    world = bpy.data.worlds.new("Probe World")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (*colour, 1.0)
    scene.world = world


def _ortho_camera(scene, location=(0.0, 0.0, 2.0), ortho_scale: float = 1.0):
    data = bpy.data.cameras.new("Probe Camera")
    data.type = "ORTHO"
    data.ortho_scale = ortho_scale
    camera = bpy.data.objects.new("Probe Camera", data)
    scene.collection.objects.link(camera)
    camera.location = location
    scene.camera = camera
    bpy.context.view_layer.update()
    return camera


def _plane_material(name: str):
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    emission = tree.nodes.new("ShaderNodeEmission")
    tree.links.new(emission.outputs[0], output.inputs["Surface"])
    return material, tree, emission


def _plane(scene, name: str, *, size: float = 1.0, location=(0.0, 0.0, 0.0)):
    bpy.ops.mesh.primitive_plane_add(size=size, location=location)
    plane = bpy.context.active_object
    plane.name = name
    return plane


def _gradient_scene(scene, low: float = 0.02, high: float = 0.85):
    """An orthographic grey ramp from ``low`` (left) to ``high`` (right)."""
    _world(scene)
    _ortho_camera(scene, ortho_scale=1.0)
    plane = _plane(scene, "Gradient")
    material, tree, emission = _plane_material("Gradient Material")
    coords = tree.nodes.new("ShaderNodeTexCoord")
    separate = tree.nodes.new("ShaderNodeSeparateXYZ")
    tree.links.new(coords.outputs["Generated"], separate.inputs[0])
    mix = tree.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    for socket in mix.inputs:
        if socket.name == "Factor" and socket.type == "VALUE":
            tree.links.new(separate.outputs["X"], socket)
        elif socket.name == "A" and socket.type == "RGBA":
            socket.default_value = (low, low, low, 1.0)
        elif socket.name == "B" and socket.type == "RGBA":
            socket.default_value = (high, high, high, 1.0)
    result = next(o for o in mix.outputs if o.name == "Result" and o.type == "RGBA")
    tree.links.new(result, emission.inputs["Color"])
    emission.inputs["Strength"].default_value = 1.0
    plane.data.materials.append(material)
    return plane


def _uniform_scene(scene, colour, strength: float = 1.0):
    _world(scene)
    _ortho_camera(scene, ortho_scale=1.0)
    plane = _plane(scene, "Colour")
    material, _tree, emission = _plane_material("Colour Material")
    emission.inputs["Color"].default_value = (*colour, 1.0)
    emission.inputs["Strength"].default_value = strength
    plane.data.materials.append(material)
    return plane


def _vibrance_scene(scene):
    """Left half a vivid red, right half a pale red, both in one flat emission plane."""
    _world(scene)
    _ortho_camera(scene, ortho_scale=1.0)
    plane = _plane(scene, "Vibrance")
    material, tree, emission = _plane_material("Vibrance Material")
    coords = tree.nodes.new("ShaderNodeTexCoord")
    separate = tree.nodes.new("ShaderNodeSeparateXYZ")
    tree.links.new(coords.outputs["Generated"], separate.inputs[0])
    compare = tree.nodes.new("ShaderNodeMath")
    compare.operation = "GREATER_THAN"
    tree.links.new(separate.outputs["X"], compare.inputs[0])
    compare.inputs[1].default_value = 0.5
    mix = tree.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    for socket in mix.inputs:
        if socket.name == "Factor" and socket.type == "VALUE":
            tree.links.new(compare.outputs[0], socket)
        elif socket.name == "A" and socket.type == "RGBA":
            socket.default_value = (0.70, 0.08, 0.08, 1.0)
        elif socket.name == "B" and socket.type == "RGBA":
            socket.default_value = (0.45, 0.30, 0.30, 1.0)
    result = next(o for o in mix.outputs if o.name == "Result" and o.type == "RGBA")
    tree.links.new(result, emission.inputs["Color"])
    emission.inputs["Strength"].default_value = 1.0
    plane.data.materials.append(material)
    return plane


def _bloom_scene(scene):
    """A small very bright square over a dark uniform field."""
    _world(scene)
    _ortho_camera(scene, ortho_scale=1.0)
    background = _plane(scene, "Dark Field")
    material, _tree, emission = _plane_material("Dark Field Material")
    emission.inputs["Color"].default_value = (0.02, 0.02, 0.02, 1.0)
    emission.inputs["Strength"].default_value = 1.0
    background.data.materials.append(material)
    bright = _plane(scene, "Bright Square", size=0.06, location=(0.0, 0.0, 0.01))
    bright_material, _btree, bright_emission = _plane_material("Bright Square Material")
    bright_emission.inputs["Color"].default_value = (8.0, 8.0, 8.0, 1.0)
    bright_emission.inputs["Strength"].default_value = 1.0
    bright.data.materials.append(bright_material)
    return background, bright


def _area_light(scene, location, target, *, energy: float, size: float):
    data = bpy.data.lights.new("Probe Key", "AREA")
    data.energy = energy
    data.size = size
    light = bpy.data.objects.new("Probe Key", data)
    scene.collection.objects.link(light)
    light.location = location
    light.rotation_euler = (
        Vector(target) - Vector(location)
    ).to_track_quat("-Z", "Y").to_euler()
    return light


def _look_camera(scene, location, target, *, lens: float = 70.0):
    data = bpy.data.cameras.new("Probe Look Camera")
    data.lens = lens
    data.clip_start = 0.001
    data.clip_end = 50.0
    camera = bpy.data.objects.new("Probe Look Camera", data)
    scene.collection.objects.link(camera)
    camera.location = location
    camera.rotation_euler = (
        Vector(target) - Vector(location)
    ).to_track_quat("-Z", "Y").to_euler()
    scene.camera = camera
    bpy.context.view_layer.update()
    return camera


def _denoise_scene(scene):
    import bmesh

    _world(scene, (0.03, 0.03, 0.03))
    mesh = bpy.data.meshes.new("Probe Sphere")
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=12, radius=0.03)
    bm.to_mesh(mesh)
    bm.free()
    for polygon in mesh.polygons:
        polygon.use_smooth = True
    mesh.update()
    sphere = bpy.data.objects.new("Probe Sphere", mesh)
    scene.collection.objects.link(sphere)
    sphere.location = (0.0, 0.0, 0.03)
    material = bpy.data.materials.new("Probe Sphere Material")
    material.use_nodes = True
    bsdf = material.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.55, 0.55, 0.58, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.35
    sphere.data.materials.append(material)
    ground = _plane(scene, "Probe Ground", size=0.5)
    ground_material = bpy.data.materials.new("Probe Ground Material")
    ground_material.use_nodes = True
    ground_bsdf = ground_material.node_tree.nodes.get("Principled BSDF")
    ground_bsdf.inputs["Base Color"].default_value = (0.45, 0.45, 0.45, 1.0)
    ground_bsdf.inputs["Roughness"].default_value = 0.6
    ground.data.materials.append(ground_material)
    _area_light(scene, (-0.06, -0.08, 0.12), (0.0, 0.0, 0.02), energy=1.5, size=0.05)
    _look_camera(scene, (0.07, -0.1, 0.055), (0.0, 0.0, 0.02), lens=55.0)


# ---------------------------------------------------------------------------
# Operators


def check_operators(mods) -> None:
    _reset()
    expected = [
        ("PLINTH_OT_curve_shortcut_set", "curve_shortcut_set"),
        ("PLINTH_OT_curve_shortcut_reset", "curve_shortcut_reset"),
        ("PLINTH_OT_response_curve_set", "response_curve_set"),
        ("PLINTH_OT_image_set_control", "image_set_control"),
        ("PLINTH_OT_image_reset", "image_reset"),
        ("PLINTH_OT_round_set", "round_set"),
        ("PLINTH_OT_round_quality", "round_quality"),
        ("PLINTH_OT_round_toggle", "round_toggle"),
    ]
    registered = []
    for class_name, op_name in expected:
        cls = getattr(bpy.types, class_name, None)
        assert cls is not None, f"operator class missing: {class_name}"
        assert "UNDO" in cls.bl_options, class_name
        assert hasattr(bpy.ops.plinth, op_name), op_name
        registered.append(op_name)
    assert hasattr(mods["image"], "image_operator_classes")
    assert hasattr(mods["round"], "rounded_edges_operator_classes")
    METRICS["operators"] = registered


# ---------------------------------------------------------------------------
# Curve shortcuts and response curve


def check_curves(temp: Path, mods) -> None:
    core = mods["image_core"]
    image = mods["image"]
    scene = _reset()
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    _gradient_scene(scene)
    base = _render(scene, temp / "curve_base.png")
    base_luma = _mean_luma(base)

    values = image.set_curve_shortcut(scene, "midtones", 1.0)
    assert abs(values["midtones"] - 1.0) < 1e-6, values
    view = scene.view_settings
    assert view.use_curve_mapping is True
    curves = list(view.curve_mapping.curves)
    assert len(curves) == 4, len(curves)
    points = [(p.location.x, p.location.y) for p in curves[3].points]
    expected = core.shortcut_points({"midtones": 1.0})
    assert core.points_close(points, expected, tolerance=1.0e-4), (points, expected)
    xs = sorted(round(x, 4) for x, _y in points)
    assert xs == [0.0, 0.1, 0.3, 0.5, 0.75, 0.9, 1.0], xs
    readback = image.curve_shortcut_values(scene)
    assert abs(readback["midtones"] - 1.0) < 0.02, readback
    assert all(abs(readback[k]) < 0.02 for k in core.CURVE_SHORTCUT_KEYS if k != "midtones")

    plus = _render(scene, temp / "curve_midtones_plus.png")
    plus_luma = _mean_luma(plus)
    assert plus_luma > base_luma + 0.005, (plus_luma, base_luma)

    image.set_curve_shortcut(scene, "midtones", -1.0)
    minus = _render(scene, temp / "curve_midtones_minus.png")
    minus_luma = _mean_luma(minus)
    assert minus_luma < base_luma - 0.005, (minus_luma, base_luma)

    image.reset_curve_shortcuts(scene)
    view = scene.view_settings
    assert view.use_curve_mapping is False
    points = [(p.location.x, p.location.y) for p in view.curve_mapping.curves[3].points]
    assert core.points_close(points, core.CURVE_DEFAULT_POINTS), points
    reset = _render(scene, temp / "curve_reset.png")
    reset_diff = _diff_stats(base, reset)
    assert reset_diff["max"] <= 2.0 / 255.0, reset_diff

    # Curve shortcut operator round trip.
    assert bpy.ops.plinth.curve_shortcut_set(key="shadows", value=0.5) == {"FINISHED"}
    assert abs(image.curve_shortcut_values(scene)["shadows"] - 0.5) < 0.02
    assert bpy.ops.plinth.curve_shortcut_reset() == {"FINISHED"}
    assert scene.view_settings.use_curve_mapping is False
    METRICS["curves"] = {
        "base_luma": round(base_luma, 5),
        "midtones_plus_luma": round(plus_luma, 5),
        "midtones_minus_luma": round(minus_luma, 5),
        "reset_max_diff": round(reset_diff["max"] * 255.0, 4),
    }


def check_response_curve(temp: Path, mods) -> None:
    core = mods["image_core"]
    image = mods["image"]
    scene = _reset()
    _gradient_scene(scene)
    looks = {}
    for transform, expected_low in (
        ("AgX", "AgX - Low Contrast"),
        ("Standard", "Low Contrast"),
        ("Khronos PBR Neutral", "Low Contrast"),
    ):
        scene.view_settings.view_transform = transform
        low = image.set_response_curve(scene, "low_contrast")
        assert low["mode"] == "look", (transform, low)
        assert scene.view_settings.look == expected_low, (transform, scene.view_settings.look)
        assert scene["plinth_response_curve"] == "low_contrast"
        high = image.set_response_curve(scene, "high_contrast")
        assert high["mode"] == "look", (transform, high)
        assert scene.view_settings.look == expected_low.replace("Low", "High"), (
            transform,
            scene.view_settings.look,
        )
        linear = image.set_response_curve(scene, "linear")
        assert linear["mode"] == "look" and scene.view_settings.look == "None", (transform, linear)
        looks[transform] = low["look"]

    # AgX contrast looks change the rendered contrast.
    scene.view_settings.view_transform = "AgX"
    image.set_response_curve(scene, "low_contrast")
    low_render = _render(scene, temp / "response_agx_low.png")
    image.set_response_curve(scene, "high_contrast")
    high_render = _render(scene, temp / "response_agx_high.png")
    look_low_std = _std(_lumas(low_render))
    look_high_std = _std(_lumas(high_render))
    assert look_high_std > look_low_std * 1.05, (look_high_std, look_low_std)

    # Curve fallback on a view transform with no contrast looks (ACES 1.3).
    scene = _reset()
    _gradient_scene(scene)
    scene.view_settings.view_transform = "ACES 1.3"
    scene.view_settings.look = "None"
    high = image.set_response_curve(scene, "high_contrast")
    assert high["mode"] == "curve", high
    view = scene.view_settings
    assert view.use_curve_mapping is True
    points = [(p.location.x, p.location.y) for p in view.curve_mapping.curves[3].points]
    assert core.points_close(points, core.response_curve_points("high_contrast"), tolerance=1e-4), (
        points,
    )
    assert view.look == "None", view.look
    high_render = _render(scene, temp / "response_curve_high.png")
    curve_high_std = _std(_lumas(high_render))
    low = image.set_response_curve(scene, "low_contrast")
    assert low["mode"] == "curve", low
    points = [(p.location.x, p.location.y) for p in view.curve_mapping.curves[3].points]
    assert core.points_close(points, core.response_curve_points("low_contrast"), tolerance=1e-4), (
        points,
    )
    low_render = _render(scene, temp / "response_curve_low.png")
    curve_low_std = _std(_lumas(low_render))
    assert curve_high_std > curve_low_std * 1.2, (curve_high_std, curve_low_std)
    linear = image.set_response_curve(scene, "linear")
    assert linear["look"] == "None", linear
    assert scene.view_settings.look == "None"
    assert scene.view_settings.use_curve_mapping is False
    points = [
        (p.location.x, p.location.y) for p in scene.view_settings.curve_mapping.curves[3].points
    ]
    assert core.points_close(points, core.CURVE_DEFAULT_POINTS), points

    assert bpy.ops.plinth.response_curve_set(choice="high_contrast") == {"FINISHED"}
    assert scene["plinth_response_curve"] == "high_contrast"
    assert _count_drivers() == 0, _count_drivers()
    METRICS["response_curve"] = {
        "looks": looks,
        "look_low_std": round(look_low_std, 5),
        "look_high_std": round(look_high_std, 5),
        "curve_low_std": round(curve_low_std, 5),
        "curve_high_std": round(curve_high_std, 5),
    }


# ---------------------------------------------------------------------------
# Plinth Image group: wiring, chaining and control renders


def check_plinth_image_wiring(mods) -> None:
    core = mods["image_core"]
    image = mods["image"]
    scene = _reset()
    scene.render.engine = "CYCLES"
    bpy.ops.mesh.primitive_cube_add(size=0.06, location=(0.0, 0.0, 0.03))
    cube = bpy.context.active_object
    cube.name = "Product"
    material = bpy.data.materials.new("Product Material")
    material.use_nodes = True
    material.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (
        0.7, 0.25, 0.1, 1.0
    )
    cube.data.materials.append(material)
    _look_camera(scene, (0.09, -0.12, 0.075), (0.0, 0.0, 0.03), lens=55.0)
    _area_light(scene, (-0.1, -0.1, 0.15), (0.0, 0.0, 0.03), energy=2.0, size=0.08)
    for obj in scene.objects:
        obj.select_set(False)
    cube.select_set(True)
    bpy.context.view_layer.objects.active = cube
    assert bpy.ops.plinth.apply_studio_preset(preset_id="clean_white") == {"FINISHED"}
    tree = scene.compositing_node_group
    assert tree is not None and tree.name == "PLINTH LightMix"
    node = image.ensure_plinth_image(scene)
    assert node.bl_idname == "CompositorNodeGroup", node.bl_idname
    assert node.node_tree.name == core.IMAGE_GROUP_NAME, node.node_tree.name
    assert node.node_tree.bl_idname == "CompositorNodeTree"
    output = next(n for n in tree.nodes if n.bl_idname == "NodeGroupOutput")
    assert [link.from_node.name for link in output.inputs[0].links] == [core.IMAGE_NODE_NAME]
    image_input = node.inputs[core.GROUP_INPUT_IMAGE]
    assert image_input.is_linked and image_input.links[0].from_node.name == "Keep alpha"
    noisy_input = node.inputs[core.GROUP_INPUT_NOISY]
    assert noisy_input.is_linked
    assert noisy_input.links[0].from_node.bl_idname == "CompositorNodeRLayers", (
        noisy_input.links[0].from_node.bl_idname
    )
    assert noisy_input.links[0].from_socket.name == "Noisy Image", (
        noisy_input.links[0].from_socket.name
    )
    for name in (
        "Render Layers",
        "Add Fill",
        "Add Top",
        "Add Backdrop",
        "Keep alpha",
        "LightMix passes",
    ):
        assert name in tree.nodes, name

    links_before = len(tree.links)
    again = image.ensure_plinth_image(scene)
    assert again.name == node.name
    assert sum(1 for n in tree.nodes if n.bl_idname == "CompositorNodeGroup") == 1
    assert len(tree.links) == links_before, (len(tree.links), links_before)

    group = node.node_tree
    inputs = [
        item
        for item in group.interface.items_tree
        if item.item_type == "SOCKET" and item.in_out == "INPUT"
    ]
    names = [item.name for item in inputs]
    expected = [core.GROUP_INPUT_IMAGE, core.GROUP_INPUT_NOISY] + [
        control.label for control in core.IMAGE_CONTROLS
    ]
    assert names == expected, names
    outputs = [
        item.name
        for item in group.interface.items_tree
        if item.item_type == "SOCKET" and item.in_out == "OUTPUT"
    ]
    assert outputs == [core.GROUP_OUTPUT_IMAGE], outputs
    allowed = ("CompositorNode", "ShaderNode", "NodeGroupInput", "NodeGroupOutput")
    foreign = [n.bl_idname for n in group.nodes if not n.bl_idname.startswith(allowed)]
    assert not foreign, foreign
    for control in core.IMAGE_CONTROLS:
        socket = node.inputs[control.label]
        assert abs(float(socket.default_value) - control.default) < 1e-6, control.key
    assert scene.view_layers[0].cycles.denoising_store_passes is True
    assert scene.render.use_compositing is True
    assert _count_drivers() == 0, _count_drivers()
    wiring = {
        "lightmix_nodes": sorted(str(n.name) for n in tree.nodes),
        "group_inputs": names,
        "group_nodes": len(group.nodes),
        "group_links": len(group.links),
    }

    # Fallback tree when the scene has no compositor tree yet.
    scene = _reset()
    scene.render.engine = "CYCLES"
    _uniform_scene(scene, (0.2, 0.2, 0.2))
    node = image.ensure_plinth_image(scene)
    fallback = scene.compositing_node_group
    assert fallback is not None and fallback.name == core.IMAGE_TREE_NAME, fallback
    assert sorted(n.bl_idname for n in fallback.nodes) == [
        "CompositorNodeGroup",
        "CompositorNodeRLayers",
        "NodeGroupOutput",
    ], sorted(n.bl_idname for n in fallback.nodes)
    noisy_input = node.inputs[core.GROUP_INPUT_NOISY]
    assert noisy_input.is_linked
    assert noisy_input.links[0].from_socket.name == "Noisy Image"
    assert _count_drivers() == 0, _count_drivers()
    METRICS["wiring"] = wiring


def _same(first: list[float], second: list[float], label: str) -> dict:
    diff = _diff_stats(first, second)
    assert diff["max"] <= 2.0 / 255.0, (label, diff)
    return diff


def check_plinth_image_renders(temp: Path, mods) -> None:
    core = mods["image_core"]
    image = mods["image"]
    measured: dict = {}

    # --- Contrast on a grey ramp -------------------------------------------
    scene = _reset()
    scene.render.engine = "CYCLES"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    _gradient_scene(scene)
    base_off = _render(scene, temp / "contrast_off.png", compositing=False)
    image.ensure_plinth_image(scene)
    base = _render(scene, temp / "contrast_base.png", compositing=True)
    measured["identity_max_diff"] = round(_same(base_off, base, "identity")["max"], 6)
    base_std = _std(_lumas(base))
    image.set_image_control(scene, "contrast", value=0.8)
    image.set_image_control(scene, "contrast_on", choice="on")
    plus = _render(scene, temp / "contrast_plus.png", compositing=True)
    plus_std = _std(_lumas(plus))
    assert plus_std > base_std * 1.15, (plus_std, base_std)
    image.set_image_control(scene, "contrast", value=-0.8)
    minus = _render(scene, temp / "contrast_minus.png", compositing=True)
    minus_std = _std(_lumas(minus))
    assert minus_std < base_std * 0.9, (minus_std, base_std)
    image.set_image_control(scene, "contrast", value=0.8)
    image.set_image_control(scene, "contrast_on", choice="off")
    bypass = _render(scene, temp / "contrast_bypass.png", compositing=True)
    _same(base, bypass, "contrast bypass")
    measured["contrast"] = {
        "base_std": round(base_std, 5),
        "plus_std": round(plus_std, 5),
        "minus_std": round(minus_std, 5),
    }
    image.reset_image_controls(scene)
    reset = _render(scene, temp / "contrast_reset.png", compositing=True)
    _same(base, reset, "contrast reset")

    # --- Saturation on a flat colour ---------------------------------------
    scene = _reset()
    scene.render.engine = "CYCLES"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    _uniform_scene(scene, (0.6, 0.15, 0.1))
    base_off = _render(scene, temp / "sat_off.png", compositing=False)
    image.ensure_plinth_image(scene)
    base = _render(scene, temp / "sat_base.png", compositing=True)
    _same(base_off, base, "saturation identity")
    base_chroma = _mean_chroma(base)
    image.set_image_control(scene, "saturation", value=0.8)
    image.set_image_control(scene, "saturation_on", choice="on")
    plus = _render(scene, temp / "sat_plus.png", compositing=True)
    plus_chroma = _mean_chroma(plus)
    assert plus_chroma > base_chroma * 1.2, (plus_chroma, base_chroma)
    image.set_image_control(scene, "saturation", value=-0.8)
    minus = _render(scene, temp / "sat_minus.png", compositing=True)
    minus_chroma = _mean_chroma(minus)
    assert minus_chroma < base_chroma * 0.5, (minus_chroma, base_chroma)
    image.set_image_control(scene, "saturation", value=0.8)
    image.set_image_control(scene, "saturation_on", choice="off")
    bypass = _render(scene, temp / "sat_bypass.png", compositing=True)
    _same(base, bypass, "saturation bypass")
    measured["saturation"] = {
        "base_chroma": round(base_chroma, 5),
        "plus_chroma": round(plus_chroma, 5),
        "minus_chroma": round(minus_chroma, 5),
    }
    image.reset_image_controls(scene)

    # --- Vibrance: pale colours move more than already vivid ones ----------
    scene = _reset()
    scene.render.engine = "CYCLES"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    _vibrance_scene(scene)
    image.ensure_plinth_image(scene)
    base = _render(scene, temp / "vibrance_base.png", compositing=True)
    left_base = _mean(_chromas(base, left_half=True))
    right_base = _mean(_chromas(base, left_half=False))
    image.set_image_control(scene, "vibrance", value=0.8)
    image.set_image_control(scene, "vibrance_on", choice="on")
    plus = _render(scene, temp / "vibrance_plus.png", compositing=True)
    left_plus = _mean(_chromas(plus, left_half=True))
    right_plus = _mean(_chromas(plus, left_half=False))
    left_gain = (left_plus - left_base) / max(left_base, 1e-6)
    right_gain = (right_plus - right_base) / max(right_base, 1e-6)
    assert right_gain > 0.15, right_gain
    assert left_gain > 0.0, left_gain
    assert right_gain > left_gain * 2.0, (right_gain, left_gain)
    image.set_image_control(scene, "vibrance", value=-0.8)
    minus = _render(scene, temp / "vibrance_minus.png", compositing=True)
    assert _mean(_chromas(minus, left_half=False)) < right_base * 0.9
    image.set_image_control(scene, "vibrance", value=0.8)
    image.set_image_control(scene, "vibrance_on", choice="off")
    bypass = _render(scene, temp / "vibrance_bypass.png", compositing=True)
    _same(base, bypass, "vibrance bypass")
    measured["vibrance"] = {
        "left_base_chroma": round(left_base, 5),
        "right_base_chroma": round(right_base, 5),
        "left_gain": round(left_gain, 4),
        "right_gain": round(right_gain, 4),
    }
    image.reset_image_controls(scene)

    # --- Denoise blend: denoised Image pass vs raw Noisy Image pass ---------
    scene = _reset()
    _denoise_scene(scene)
    scene.render.engine = "CYCLES"
    scene.cycles.use_denoising = True
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    node = image.ensure_plinth_image(scene)
    noisy_input = node.inputs[core.GROUP_INPUT_NOISY]
    assert noisy_input.links[0].from_socket.name == "Noisy Image", (
        noisy_input.links[0].from_socket.name
    )
    image.set_image_control(scene, "denoise_on", choice="on")
    image.set_image_control(scene, "denoise_blend", value=0.0)
    denoised = _render(
        scene, temp / "denoise_0.png", compositing=True, denoise=True, samples=16
    )
    image.set_image_control(scene, "denoise_blend", value=0.5)
    halfway = _render(
        scene, temp / "denoise_50.png", compositing=True, denoise=True, samples=16
    )
    image.set_image_control(scene, "denoise_blend", value=1.0)
    raw_noisy = _render(
        scene, temp / "denoise_100.png", compositing=True, denoise=True, samples=16
    )
    diff_raw = _diff_stats(denoised, raw_noisy)
    diff_half = _diff_stats(denoised, halfway)
    assert diff_raw["mae"] > 0.005, diff_raw
    assert diff_half["mae"] > 0.0005, diff_half
    assert diff_half["mae"] < diff_raw["mae"], (diff_half, diff_raw)
    image.set_image_control(scene, "denoise_blend", value=1.0)
    image.set_image_control(scene, "denoise_on", choice="off")
    bypass = _render(
        scene, temp / "denoise_bypass.png", compositing=True, denoise=True, samples=16
    )
    _same(denoised, bypass, "denoise bypass")
    measured["denoise"] = {
        "raw_vs_denoised_mae": round(diff_raw["mae"], 5),
        "half_vs_denoised_mae": round(diff_half["mae"], 5),
        "raw_vs_denoised_changed": diff_raw["changed"],
    }
    image.reset_image_controls(scene)

    # --- Bloom: glare energy spreads into the dark field --------------------
    scene = _reset()
    scene.render.engine = "CYCLES"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    _bloom_scene(scene)
    base_off = _render(scene, temp / "bloom_off.png", compositing=False)
    image.ensure_plinth_image(scene)
    base = _render(scene, temp / "bloom_base.png", compositing=True)
    _same(base_off, base, "bloom identity")
    base_lumas = _lumas(base)
    dark_mask = [i for i, value in enumerate(base_lumas) if value < 0.35]
    assert len(dark_mask) > 2000, len(dark_mask)
    base_dark = _mean([base_lumas[i] for i in dark_mask])
    image.set_image_control(scene, "bloom_on", choice="on")
    image.set_image_control(scene, "bloom_intensity", value=1.0)
    image.set_image_control(scene, "bloom_radius", value=0.8)
    image.set_image_control(scene, "bloom_threshold", value=0.5)
    bloom = _render(scene, temp / "bloom_on.png", compositing=True)
    bloom_lumas = _lumas(bloom)
    bloom_dark = _mean([bloom_lumas[i] for i in dark_mask])
    energy_gain = _mean([max(0.0, bloom_lumas[i] - base_lumas[i]) for i in dark_mask])
    assert bloom_dark > base_dark + 0.01, (bloom_dark, base_dark)
    assert energy_gain > 0.01, energy_gain
    bloom_diff = _diff_stats(base, bloom)
    assert bloom_diff["changed"] > 200, bloom_diff
    image.set_image_control(scene, "bloom_on", choice="off")
    bypass = _render(scene, temp / "bloom_bypass.png", compositing=True)
    _same(base, bypass, "bloom bypass")
    measured["bloom"] = {
        "dark_mean_base": round(base_dark, 5),
        "dark_mean_bloom": round(bloom_dark, 5),
        "energy_gain": round(energy_gain, 5),
        "changed_pixels": bloom_diff["changed"],
    }
    image.reset_image_controls(scene)

    # --- Operators write the same controls ----------------------------------
    scene = _reset()
    scene.render.engine = "CYCLES"
    _uniform_scene(scene, (0.2, 0.2, 0.2))
    image.ensure_plinth_image(scene)
    assert bpy.ops.plinth.image_set_control(key="contrast", value=0.5) == {"FINISHED"}
    assert bpy.ops.plinth.image_set_control(key="contrast_on", choice="on") == {"FINISHED"}
    controls = image.image_controls(scene)
    assert abs(controls["contrast"] - 0.5) < 1e-6 and controls["contrast_on"] == 1.0, controls
    assert bpy.ops.plinth.image_set_control(key="bloom_on", choice="on") == {"FINISHED"}
    assert image.image_controls(scene)["bloom_on"] == 1.0
    assert bpy.ops.plinth.image_reset() == {"FINISHED"}
    controls = image.image_controls(scene)
    assert controls == core.default_image_controls(), controls
    assert _count_drivers() == 0, _count_drivers()
    METRICS["image_renders"] = measured


# ---------------------------------------------------------------------------
# Rounded edges


def _mesh_counts(obj) -> tuple[int, int, int]:
    vertices = len(obj.data.vertices)
    polygons = len(obj.data.polygons)
    triangles = sum(len(polygon.vertices) - 2 for polygon in obj.data.polygons)
    return vertices, polygons, triangles


def _rounded_material():
    material = bpy.data.materials.new("Shared Rounded")
    material.use_nodes = True
    tree = material.node_tree
    bsdf = tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.58, 0.58, 0.6, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.3
    noise = tree.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 40.0
    noise.inputs["Detail"].default_value = 2.0
    bump = tree.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.18
    bump.inputs["Distance"].default_value = 0.00015
    tree.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    tree.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return material, tree, noise, bump, bsdf


def _rounded_cube(name: str, location, material):
    bpy.ops.mesh.primitive_cube_add(size=0.02, location=location)
    cube = bpy.context.active_object
    cube.name = name
    cube.data.materials.append(material)
    bpy.context.view_layer.update()
    return cube


def _edge_points(cube, samples_per_edge: int = 40) -> list:
    half = 0.01
    corners = [
        (sx * half, sy * half, sz * half)
        for sx in (-1, 1)
        for sy in (-1, 1)
        for sz in (-1, 1)
    ]
    matrix = cube.matrix_world
    points = []
    for first in range(len(corners)):
        for second in range(first + 1, len(corners)):
            a = corners[first]
            b = corners[second]
            differing = sum(1 for i in range(3) if a[i] != b[i])
            if differing != 1:
                continue
            for step in range(samples_per_edge + 1):
                t = step / samples_per_edge
                local = Vector(
                    (
                        a[0] + (b[0] - a[0]) * t,
                        a[1] + (b[1] - a[1]) * t,
                        a[2] + (b[2] - a[2]) * t,
                    )
                )
                points.append(matrix @ local)
    return points


def _band_mask(scene, camera, cube, width: int, height: int, radius_px: float = 4.0) -> list[bool]:
    from bpy_extras.object_utils import world_to_camera_view

    centres = []
    for point in _edge_points(cube):
        projected = world_to_camera_view(scene, camera, point)
        if projected.z <= 0.0:
            continue
        centres.append((projected.x * width, projected.y * height))
    radius_sq = radius_px * radius_px
    mask = [False] * (width * height)
    for y in range(height):
        for x in range(width):
            px = x + 0.5
            py = y + 0.5
            for cx, cy in centres:
                if (px - cx) ** 2 + (py - cy) ** 2 <= radius_sq:
                    mask[y * width + x] = True
                    break
    return mask


def _region_stats(
    first: list[float], second: list[float], mask: list[bool], *, invert: bool = False
) -> dict:
    total = 0.0
    count = 0
    maximum = 0.0
    changed = 0
    step = 1.0 / 255.0
    for index, inside in enumerate(mask):
        if inside == invert:
            continue
        offset = index * 4
        diffs = [abs(first[offset + c] - second[offset + c]) for c in range(3)]
        total += sum(diffs)
        count += 3
        peak = max(diffs)
        maximum = max(maximum, peak)
        if peak > 0.5 * step:
            changed += 1
    return {
        "mae": total / max(count, 1),
        "max": maximum,
        "changed": changed,
        "pixels": count // 3,
    }


def _face_lumas(scene, camera, cube, pixels, width: int, height: int) -> list[float]:
    """Luminance at the centre of each cube face the camera can see."""
    from bpy_extras.object_utils import world_to_camera_view

    towards = camera.matrix_world.to_quaternion() @ Vector((0.0, 0.0, 1.0))
    lumas = []
    for polygon in cube.data.polygons:
        if (cube.matrix_world.to_quaternion() @ polygon.normal).dot(towards) <= 0.0:
            continue
        point = world_to_camera_view(scene, camera, cube.matrix_world @ polygon.center)
        index = int(point.y * height) * width + int(point.x * width)
        lumas.append(_lum(_rgb_at(pixels, index)))
    return lumas


def _rounded_scene(scene, width: int = 192):
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.cycles.use_animated_seed = False
    scene.cycles.seed = 0
    scene.render.use_compositing = False
    scene.render.resolution_x = width
    scene.render.resolution_y = width
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    scene.render.image_settings.media_type = "IMAGE"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    _world(scene, (0.025, 0.025, 0.028))
    material, tree, noise, bump, bsdf = _rounded_material()
    cube_a = _rounded_cube("Cube A", (-0.014, 0.0, 0.01), material)
    cube_b = _rounded_cube("Cube B", (0.014, 0.0, 0.01), material)
    camera = _look_camera(scene, (0.062, -0.14, 0.078), (0.0, 0.0, 0.01), lens=120.0)
    data = camera.data
    data.type = "ORTHO"
    data.ortho_scale = 0.062
    _area_light(scene, (-0.055, -0.075, 0.1), (0.0, 0.0, 0.01), energy=0.05, size=0.06)
    _area_light(scene, (0.08, -0.03, 0.06), (0.0, 0.0, 0.01), energy=0.02, size=0.07)
    bpy.context.view_layer.update()
    return {
        "material": material,
        "tree": tree,
        "noise": noise,
        "bump": bump,
        "bsdf": bsdf,
        "cube_a": cube_a,
        "cube_b": cube_b,
        "camera": camera,
    }


def _node_names(tree) -> list[str]:
    return sorted(str(node.name) for node in tree.nodes)


def _tree_links(tree) -> list[tuple[str, str, str, str]]:
    return sorted(
        (link.from_node.name, link.from_socket.name, link.to_node.name, link.to_socket.name)
        for link in tree.links
    )


def check_rounded_edges(temp: Path, mods) -> None:
    core = mods["round_core"]
    rounded = mods["round"]
    finish = mods["finish"]
    shots = REPO_ROOT / "handback" / "img" / "STAGE-05b"
    shots.mkdir(parents=True, exist_ok=True)
    scene = _reset()
    ctx = _rounded_scene(scene)
    material = ctx["material"]
    tree = ctx["tree"]
    bump = ctx["bump"]
    bsdf = ctx["bsdf"]
    cube_a = ctx["cube_a"]
    cube_b = ctx["cube_b"]
    camera = ctx["camera"]
    width = height = 192
    counts_before = {"a": _mesh_counts(cube_a), "b": _mesh_counts(cube_b)}
    assert counts_before["a"] == (8, 6, 12), counts_before
    original_links = _tree_links(tree)

    # --- 20 mm cube at 0 vs 1 mm: screenshots and band measurement ----------
    cube_b.hide_render = True
    off_pixels = _render(
        scene, shots / "rounded_edges_0mm.png", size=width, samples=24, compositing=False
    )
    info = rounded.set_part_rounding(cube_a, radius_mm=1.0)
    assert info == {
        "radius_mm": 1.0,
        "radius_m": 0.001,
        "quality": "standard",
        "on": True,
    }, info
    assert abs(float(cube_a[core.KEY_ROUND_MM]) - 1.0) < 1e-9
    assert abs(float(cube_a[core.KEY_ROUND_M]) - 0.001) < 1e-12
    assert abs(float(cube_a[core.KEY_ROUND_LAST_MM]) - 1.0) < 1e-9
    on_pixels = _render(
        scene, shots / "rounded_edges_1mm.png", size=width, samples=24, compositing=False
    )
    # A blown-out cube hides its edges: the faces must be exposed and differ from each other.
    centres = _face_lumas(scene, camera, cube_a, off_pixels, width, height)
    assert len(centres) == 3, centres
    assert all(0.05 < luma < 0.92 for luma in centres), centres
    assert max(centres) - min(centres) > 0.05, centres
    counts_after = {"a": _mesh_counts(cube_a), "b": _mesh_counts(cube_b)}
    assert counts_after == counts_before, (counts_before, counts_after)

    assert core.NODE_NAME in tree.nodes and core.ATTRIBUTE_NODE_NAME in tree.nodes
    bevel = tree.nodes[core.NODE_NAME]
    attribute = tree.nodes[core.ATTRIBUTE_NODE_NAME]
    assert bevel.bl_idname == "ShaderNodeBevel", bevel.bl_idname
    assert attribute.bl_idname == "ShaderNodeAttribute", attribute.bl_idname
    assert attribute.attribute_type == "OBJECT", attribute.attribute_type
    assert attribute.attribute_name == core.ATTRIBUTE_NAME == "plinth_round_m"
    assert bevel.samples == 8, bevel.samples
    radius_links = [
        (link.from_node.name, link.from_socket.name) for link in bevel.inputs["Radius"].links
    ]
    assert radius_links == [(core.ATTRIBUTE_NODE_NAME, "Factor")], radius_links
    normal_links = [
        (link.from_node.name, link.from_socket.name) for link in bevel.inputs["Normal"].links
    ]
    assert normal_links == [(bump.name, "Normal")], normal_links
    bsdf_links = [
        (link.from_node.name, link.from_socket.name) for link in bsdf.inputs["Normal"].links
    ]
    assert bsdf_links == [(core.MIX_NODE_NAME, "Result")], bsdf_links

    links_after_first = _tree_links(tree)
    rounded.sync_all_rounded_edges(scene)
    rounded.sync_all_rounded_edges(scene)
    assert sum(1 for n in tree.nodes if n.name == core.NODE_NAME) == 1
    assert sum(1 for n in tree.nodes if n.name == core.ATTRIBUTE_NODE_NAME) == 1
    assert _tree_links(tree) == links_after_first

    mask_a = _band_mask(scene, camera, cube_a, width, height, radius_px=4.0)
    mask_b = _band_mask(scene, camera, cube_b, width, height, radius_px=4.0)
    band_a = _region_stats(off_pixels, on_pixels, mask_a)
    outside_a = _region_stats(off_pixels, on_pixels, mask_a, invert=True)
    band_a_pixels = band_a["mae"] * 255.0
    assert band_a["pixels"] > 150, band_a
    assert band_a_pixels >= 1.5, band_a
    assert band_a["max"] * 255.0 >= 8.0, band_a
    assert band_a["changed"] >= 600, band_a
    assert outside_a["mae"] <= band_a["mae"] * 0.25 + 1e-4, (outside_a, band_a)

    # --- Two parts sharing one material, different radii --------------------
    assert cube_a.material_slots[0].material == cube_b.material_slots[0].material == material
    cube_b.hide_render = False
    rounded.set_part_rounding(cube_a, radius_mm=0.0)
    rounded.set_part_rounding(cube_b, radius_mm=0.0)
    assert core.NODE_NAME not in tree.nodes, "node should be removed when both parts are off"
    both_off = _render(scene, temp / "rounded_both_off.png", size=width, samples=24)
    rounded.set_part_rounding(cube_a, radius_mm=1.0)
    a_on = _render(scene, temp / "rounded_a_on.png", size=width, samples=24)
    a_band = _region_stats(both_off, a_on, mask_a)
    b_untouched = _region_stats(both_off, a_on, mask_b)
    assert a_band["mae"] * 255.0 >= 2.0, a_band
    assert b_untouched["mae"] <= a_band["mae"] * 0.3 + 1e-4, (b_untouched, a_band)
    rounded.set_part_rounding(cube_b, radius_mm=4.0)
    assert sum(1 for n in tree.nodes if n.name == core.NODE_NAME) == 1
    b_on = _render(scene, temp / "rounded_b_4mm.png", size=width, samples=24)
    b_band = _region_stats(a_on, b_on, mask_b)
    a_again = _region_stats(a_on, b_on, mask_a)
    assert b_band["mae"] * 255.0 >= 2.0, b_band
    assert b_band["changed"] > a_again["changed"] * 2 + 20, (b_band, a_again)
    assert a_again["mae"] <= b_band["mae"] * 0.3 + 1e-4, (a_again, b_band)
    assert b_band["changed"] > band_a["changed"] * 1.3, (b_band, band_a)
    METRICS["rounded_edges"] = {
        "mesh_counts": {"before": counts_before, "after": counts_after},
        "band_pixels": band_a["pixels"],
        "band_mae_0_vs_1mm_255": round(band_a_pixels, 3),
        "band_max_0_vs_1mm_255": round(band_a["max"] * 255.0, 3),
        "band_changed_0_vs_1mm": band_a["changed"],
        "outside_band_mae_255": round(outside_a["mae"] * 255.0, 4),
        "shared_a_band_mae_255": round(a_band["mae"] * 255.0, 3),
        "shared_a_untouched_b_band_mae_255": round(b_untouched["mae"] * 255.0, 4),
        "shared_b_band_changed_4mm": b_band["changed"],
        "shared_b_vs_a_change": round(b_band["mae"] / max(a_again["mae"], 1e-9), 2),
    }

    # --- Quality: highest quality among the parts using the material --------
    rounded.set_part_rounding(cube_a, quality="high")
    rounded.set_part_rounding(cube_b, quality="draft")
    bevel = tree.nodes[core.NODE_NAME]
    assert bevel.samples == 16, bevel.samples
    rounded.set_part_rounding(cube_a, quality="draft")
    bevel = tree.nodes[core.NODE_NAME]
    assert bevel.samples == 4, bevel.samples
    rounded.set_part_rounding(cube_a, quality="standard")
    bevel = tree.nodes[core.NODE_NAME]
    assert bevel.samples == 8, bevel.samples
    rounded.set_part_rounding(cube_b, quality="high")
    bevel = tree.nodes[core.NODE_NAME]
    assert bevel.samples == 16, bevel.samples
    rounded.set_part_rounding(cube_b, quality="standard")
    bevel = tree.nodes[core.NODE_NAME]
    assert bevel.samples == 8, bevel.samples
    qualities = {
        quality: core.quality_samples(quality) for quality in core.QUALITIES
    }
    assert qualities == {"draft": 4, "standard": 8, "high": 16}, qualities

    # --- Turning off every user removes the node and restores the bump ------
    rounded.set_part_rounding(cube_a, radius_mm=0.0)
    assert core.NODE_NAME in tree.nodes, "B still uses the shared material"
    rounded.set_part_rounding(cube_b, radius_mm=0.0)
    assert core.NODE_NAME not in tree.nodes, _node_names(tree)
    assert core.ATTRIBUTE_NODE_NAME not in tree.nodes, _node_names(tree)
    restored = _tree_links(tree)
    assert restored == original_links, (restored, original_links)
    assert core.NODE_NAME not in tree.nodes

    # --- Operators: round_set, round_quality, round_toggle -------------------
    for obj in scene.objects:
        obj.select_set(False)
    cube_a.select_set(True)
    bpy.context.view_layer.objects.active = cube_a
    assert bpy.ops.plinth.round_toggle() == {"FINISHED"}
    assert rounded.part_info(cube_a)["on"] is True
    assert abs(rounded.part_info(cube_a)["radius_mm"] - 1.0) < 1e-9
    assert core.NODE_NAME in tree.nodes
    assert bpy.ops.plinth.round_set(radius_mm=1.5, quality="high") == {"FINISHED"}
    info = rounded.part_info(cube_a)
    assert abs(info["radius_mm"] - 1.5) < 1e-9 and info["quality"] == "high", info
    assert abs(float(cube_a[core.KEY_ROUND_M]) - 0.0015) < 1e-12
    assert tree.nodes[core.NODE_NAME].samples == 16
    assert bpy.ops.plinth.round_quality(quality="draft") == {"FINISHED"}
    assert rounded.part_info(cube_a)["quality"] == "draft"
    assert tree.nodes[core.NODE_NAME].samples == 4
    assert bpy.ops.plinth.round_toggle() == {"FINISHED"}
    assert rounded.part_info(cube_a)["on"] is False
    assert core.NODE_NAME not in tree.nodes
    assert bpy.ops.plinth.round_toggle() == {"FINISHED"}
    assert rounded.part_info(cube_a)["on"] is True
    assert abs(rounded.part_info(cube_a)["radius_mm"] - 1.5) < 1e-9
    assert core.NODE_NAME in tree.nodes
    assert bpy.ops.plinth.round_set(radius_mm=0.0) == {"FINISHED"}
    assert core.NODE_NAME not in tree.nodes

    # --- Plinth Finish material: node lives in the shared finish-type group --
    finish_group = finish.ensure_finish_type_group("plastic")
    assert finish_group is not None and finish_group.name.startswith("PL_Type_"), finish_group
    finish_material = bpy.data.materials.new("Finish Mat")
    finish_material.use_nodes = True
    finish_tree = finish_material.node_tree
    finish_tree.nodes.clear()
    finish_output = finish_tree.nodes.new("ShaderNodeOutputMaterial")
    finish_node = finish_tree.nodes.new("ShaderNodeGroup")
    finish_node.node_tree = finish_group
    finish_tree.links.new(finish_node.outputs["Surface"], finish_output.inputs["Surface"])
    cube_c = _rounded_cube("Cube C", (0.0, 0.045, 0.01), finish_material)
    finish_bsdf = next(
        node for node in finish_group.nodes if node.bl_idname == "ShaderNodeBsdfPrincipled"
    )
    rounded.set_part_rounding(cube_c, radius_mm=2.0, quality="high")
    assert core.NODE_NAME in finish_group.nodes, _node_names(finish_group)
    assert finish_group.nodes[core.NODE_NAME].samples == 16
    assert [link.from_node.name for link in finish_bsdf.inputs["Normal"].links] == [
        core.MIX_NODE_NAME
    ]
    rounded.set_part_rounding(cube_c, radius_mm=0.0)
    assert core.NODE_NAME not in finish_group.nodes, _node_names(finish_group)
    assert core.ATTRIBUTE_NODE_NAME not in finish_group.nodes
    assert not any(
        link.from_node.name.startswith(core.NODE_NAME)
        for link in finish_bsdf.inputs["Normal"].links
    )

    # --- Clearcoat over flakes: the coat is rounded by its own smooth Bevel --
    paint_group = finish.ensure_finish_type_group("metallic_paint")
    paint_links = _tree_links(paint_group)
    finish_node.node_tree = paint_group
    paint_bsdf = next(
        node for node in paint_group.nodes if node.bl_idname == "ShaderNodeBsdfPrincipled"
    )
    rounded.set_part_rounding(cube_c, radius_mm=1.0)
    rounded.sync_all_rounded_edges(scene)
    base_bevel, coat_bevel = (
        next(
            socket.links[0].from_node
            for socket in paint_bsdf.inputs[name].links[0].from_node.inputs
            if socket.identifier == "B_Vector"
        )
        for name in ("Normal", "Coat Normal")
    )
    assert base_bevel.name == core.NODE_NAME, base_bevel.name
    assert coat_bevel.name == core.bevel_node_name(1), coat_bevel.name
    assert base_bevel.inputs["Normal"].is_linked and not coat_bevel.inputs["Normal"].is_linked
    assert coat_bevel.inputs["Radius"].links[0].from_node.name == core.ATTRIBUTE_NODE_NAME
    assert sum(1 for n in paint_group.nodes if n.bl_idname == "ShaderNodeBevel") == 2
    rounded.set_part_rounding(cube_c, radius_mm=0.0)
    assert _tree_links(paint_group) == paint_links

    # --- A material with no BSDF Normal (Emission only) is left alone --------
    emission_material, _etree, _emission = _plane_material("Emission Only")
    cube_d = _rounded_cube("Cube D", (-0.045, 0.045, 0.01), emission_material)
    rounded.set_part_rounding(cube_d, radius_mm=1.0)
    assert core.NODE_NAME not in emission_material.node_tree.nodes
    rounded.set_part_rounding(cube_d, radius_mm=0.0)
    assert "plinth_round_mm" in cube_d and abs(float(cube_d["plinth_round_mm"])) < 1e-9

    # --- Panel values: read and write every selected part ---------------------
    bpy.ops.object.select_all(action="DESELECT")
    cube_a.select_set(True)
    cube_b.select_set(True)
    props = cube_a.plinth_rounded_edges
    props.on = True
    props.radius_mm = 2.5
    props.quality = "high"
    assert abs(props.min_angle - core.DEFAULT_MIN_ANGLE) < 1e-6, "new parts start at 30 degrees"
    props.min_angle = 0.75
    for cube in (cube_a, cube_b):
        info = rounded.part_info(cube)
        assert info["on"] and abs(info["radius_mm"] - 2.5) < 1e-6, info
        assert info["quality"] == "high", info
        assert abs(cube[core.KEY_ROUND_MIN_ANGLE] - 0.75) < 1e-6
    assert tree.nodes[core.NODE_NAME].samples == 16
    props.on = False
    assert core.NODE_NAME not in tree.nodes
    assert abs(props.radius_mm - 2.5) < 1e-6, "the panel keeps the radius while off"

    assert _count_drivers() == 0, _count_drivers()
    METRICS["rounded_edges"].update(
        {
            "quality_samples": qualities,
            "removed_restores_links": restored == original_links,
            "finish_group": finish_group.name,
            "finish_group_node_removed": core.NODE_NAME not in finish_group.nodes,
            "nodes_after": _node_names(tree),
        }
    )
    assert (shots / "rounded_edges_0mm.png").is_file()
    assert (shots / "rounded_edges_1mm.png").is_file()


# ---------------------------------------------------------------------------


def check_minimum_edge_angle(temp: Path, mods) -> None:
    """Folds of 20 and 60 degrees, up and down: only those past the minimum angle change."""
    rounded = mods["round"]
    scene = _reset()
    folds = (20, -20, 60, -60)
    segment = 0.006
    profile = [(0.0, 0.0), (segment, 0.0)]
    heading = 0.0
    for fold in folds:
        heading += math.radians(fold)
        x, z = profile[-1]
        profile.append((x + segment * math.cos(heading), z - segment * math.sin(heading)))
    vertices = [(x, y, z) for x, z in profile for y in (-0.01, 0.01)]
    faces = [(2 * i, 2 * i + 2, 2 * i + 3, 2 * i + 1) for i in range(len(profile) - 1)]
    mesh = bpy.data.meshes.new("Folds")
    mesh.from_pydata(vertices, [], faces)
    if mesh.polygons[0].normal.z < 0.0:
        mesh.flip_normals()
    part = bpy.data.objects.new("Folds", mesh)
    scene.collection.objects.link(part)
    material = bpy.data.materials.new("Folds")
    material.use_nodes = True
    mesh.materials.append(material)
    length = profile[-1][0]
    camera = _ortho_camera(scene, location=(length / 2.0, 0.0, 0.1), ortho_scale=length)
    camera.data.clip_start = 0.001
    _world(scene, (0.05, 0.05, 0.05))
    _area_light(scene, (-0.05, -0.02, 0.08), (length / 2.0, 0.0, 0.0), energy=0.03, size=0.02)
    width = 192

    def changes(off, on) -> list[float]:
        """Mean change around each fold, in 1/255."""
        values = []
        for x, _z in profile[1:-1]:
            centre = int(x / length * width)
            total = [
                abs(_lum(_rgb_at(off, y * width + px)) - _lum(_rgb_at(on, y * width + px)))
                for y in range(80, 112)
                for px in range(centre - 6, centre + 6)
            ]
            values.append(round(_mean(total) * 255.0, 3))
        return values

    def shot(name: str) -> list[float]:
        return _render(scene, temp / f"{name}.png", size=width, samples=16)

    off = shot("angle_off")
    result = {}
    for degrees in (0, 30, 80):
        rounded.set_part_rounding(part, radius_mm=1.0, min_angle=math.radians(degrees))
        result[str(degrees)] = changes(off, shot(f"angle_{degrees}"))
    assert all(value > 0.3 for value in result["0"]), result
    assert max(result["30"][:2]) < 0.02, result
    assert all(
        abs(kept - full) < 0.05 * full
        for kept, full in zip(result["30"][2:], result["0"][2:], strict=True)
    ), result
    assert max(result["80"]) < 0.02, result
    METRICS["rounded_edges"]["minimum_angle_change_255"] = result


def check_rounded_edges_in_studio(mods) -> None:
    """The Scene tab panel shows for a part, and rounding survives a finish change."""
    core = mods["round_core"]
    rounded = mods["round"]
    _reset()
    assert rounded.PLINTH_PT_rounded_edges.poll(bpy.context) is False
    assert bpy.ops.plinth.open_studio() == {"FINISHED"}
    original = bpy.data.materials.new("Original")
    original.use_nodes = True
    part = _rounded_cube("Refinished", (0.0, 0.0, 0.01), original)
    assert rounded.PLINTH_PT_rounded_edges.poll(bpy.context) is True
    part.plinth_rounded_edges.on = True
    assert core.NODE_NAME in original.node_tree.nodes
    replacement = bpy.data.materials.new("Replacement")
    replacement.use_nodes = True
    bpy.context.view_layer.update()
    assert core.NODE_NAME not in replacement.node_tree.nodes
    part.material_slots[0].material = replacement
    bpy.context.view_layer.update()
    assert core.NODE_NAME in replacement.node_tree.nodes


def main() -> int:
    global MODULE, REPO_ROOT
    args = _args()
    assert len(args) >= 2, "usage: probe_stage05b.py -- <extension module> <repo root>"
    MODULE = args[0]
    REPO_ROOT = Path(args[1]).resolve()
    mods = _modules()
    with tempfile.TemporaryDirectory(prefix="plinth-stage05b-") as tmp:
        temp = Path(tmp)
        check_operators(mods)
        check_curves(temp, mods)
        check_response_curve(temp, mods)
        check_plinth_image_wiring(mods)
        check_plinth_image_renders(temp, mods)
        check_rounded_edges(temp, mods)
        check_minimum_edge_angle(temp, mods)
        check_rounded_edges_in_studio(mods)
        assert _count_drivers() == 0, _count_drivers()
    print("STAGE05B_METRICS " + json.dumps(METRICS, sort_keys=True), flush=True)
    print("STAGE05B_PROBE_OK", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
