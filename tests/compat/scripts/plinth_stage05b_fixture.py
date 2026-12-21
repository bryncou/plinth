# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Plinth enabled: build a Stage 05b Image + rounded-edges scene and save it as a .blend.

Run as: blender -b --factory-startup --python plinth_stage05b_fixture.py -- <out.blend>

The saved project is ordinary Blender data only: two 20 mm cubes sharing one material
(one at 1 mm High, one at 3 mm Standard), a native Plinth Image compositor group chained
after Render Layers, AgX + a response look, and five curve-shortcut points on the composite
curve. The script emits a JSON summary used by the stock-vs-Plinth compatibility test.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (  # noqa: E402
    cli_args,
    drivers_snapshot,
    emit,
    enable_plinth_from_env,
    ensure_cycles,
    plinth_module,
)


def _clear_startup_scene() -> None:
    import bpy

    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for collection in list(bpy.data.collections):
        bpy.data.collections.remove(collection)
    for material in list(bpy.data.materials):
        bpy.data.materials.remove(material)


def _build_world(scene) -> None:
    import bpy

    world = bpy.data.worlds.new("Compat Dark World")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (
        0.025, 0.025, 0.028, 1.0
    )
    scene.world = world


def _build_material():
    import bpy

    material = bpy.data.materials.new("Compat Shared")
    material.use_nodes = True
    tree = material.node_tree
    bsdf = tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.58, 0.58, 0.6, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.3
    noise = tree.nodes.new("ShaderNodeTexNoise")
    noise.name = "Compat Bump Noise"
    noise.inputs["Scale"].default_value = 40.0
    noise.inputs["Detail"].default_value = 2.0
    bump = tree.nodes.new("ShaderNodeBump")
    bump.name = "Compat Bump"
    bump.inputs["Strength"].default_value = 0.18
    bump.inputs["Distance"].default_value = 0.00015
    tree.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    tree.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return material


def _build_cube(name: str, location, material):
    import bpy

    bpy.ops.mesh.primitive_cube_add(size=0.02, location=location)
    cube = bpy.context.active_object
    cube.name = name
    cube.data.materials.append(material)
    bpy.context.view_layer.update()
    return cube


def _build_camera_and_lights(scene) -> None:
    import bpy
    from mathutils import Vector

    data = bpy.data.cameras.new("Compat Camera")
    data.type = "ORTHO"
    data.ortho_scale = 0.062
    data.clip_start = 0.001
    data.clip_end = 50.0
    camera = bpy.data.objects.new("Compat Camera", data)
    scene.collection.objects.link(camera)
    camera.location = (0.062, -0.14, 0.078)
    camera.rotation_euler = (
        Vector((0.0, 0.0, 0.01)) - Vector(camera.location)
    ).to_track_quat("-Z", "Y").to_euler()
    scene.camera = camera

    for name, location, energy, size in (
        ("Compat Key", (-0.055, -0.075, 0.1), 2.2, 0.06),
        ("Compat Fill", (0.08, -0.03, 0.06), 0.8, 0.07),
    ):
        light_data = bpy.data.lights.new(name, "AREA")
        light_data.energy = energy
        light_data.size = size
        light = bpy.data.objects.new(name, light_data)
        scene.collection.objects.link(light)
        light.location = location
        light.rotation_euler = (
            Vector((0.0, 0.0, 0.01)) - Vector(location)
        ).to_track_quat("-Z", "Y").to_euler()
    bpy.context.view_layer.update()


def _group_settings(node) -> dict:
    settings = {}
    for socket in node.inputs:
        if not hasattr(socket, "default_value"):
            continue
        try:
            value = socket.default_value
        except Exception:  # noqa: BLE001
            continue
        if isinstance(value, (bool, int, float)):
            settings[socket.name] = round(float(value), 6)
        elif isinstance(value, str):
            settings[socket.name] = value
        else:
            settings[socket.name] = [round(float(item), 6) for item in value]
    return settings


def _compositor_summary(scene, image_core) -> dict:
    tree = scene.compositing_node_group
    if tree is None:
        raise RuntimeError("compositor tree missing")
    nodes = sorted(str(node.name) for node in tree.nodes)
    links = sorted(
        [
            link.from_node.name,
            link.from_socket.name,
            link.to_node.name,
            link.to_socket.name,
        ]
        for link in tree.links
    )
    group_node = next(
        (
            node
            for node in tree.nodes
            if node.bl_idname == "CompositorNodeGroup"
            and node.node_tree is not None
            and node.node_tree.name == image_core.IMAGE_GROUP_NAME
        ),
        None,
    )
    if group_node is None:
        raise RuntimeError("Plinth Image group node missing")
    group = group_node.node_tree
    return {
        "tree": tree.name,
        "node_group_type": tree.bl_idname,
        "nodes": nodes,
        "links": links,
        "group_node": group_node.name,
        "group_tree": group.name,
        "group_tree_type": group.bl_idname,
        "group_nodes": sorted(str(node.name) for node in group.nodes),
        "group_node_types": sorted(str(node.bl_idname) for node in group.nodes),
        "group_settings": _group_settings(group_node),
        "group_interface": sorted(
            [item.name, item.in_out, item.socket_type]
            for item in group.interface.items_tree
            if item.item_type == "SOCKET"
        ),
    }


def _material_summary(material, round_core) -> dict:
    tree = material.node_tree
    bevel = tree.nodes.get(round_core.NODE_NAME)
    attribute = tree.nodes.get(round_core.ATTRIBUTE_NODE_NAME)
    return {
        "nodes": sorted(str(node.name) for node in tree.nodes),
        "links": sorted(
            [
                link.from_node.name,
                link.from_socket.name,
                link.to_node.name,
                link.to_socket.name,
            ]
            for link in tree.links
        ),
        "bevel": (
            {"samples": int(bevel.samples), "type": bevel.bl_idname}
            if bevel is not None
            else None
        ),
        "attribute": (
            {"type": attribute.attribute_type, "name": attribute.attribute_name}
            if attribute is not None
            else None
        ),
    }


def main() -> int:
    args = cli_args()
    if len(args) < 1:
        raise SystemExit("usage: plinth_stage05b_fixture.py -- <out.blend>")
    out_path = Path(args[0])

    import bpy

    enable_plinth_from_env()
    ensure_cycles()
    round_core = plinth_module("core.rounded_edges")
    image_core = plinth_module("core.image_rig")
    image = plinth_module("ui.image_rig")
    rounded = plinth_module("ui.rounded_edges")

    _clear_startup_scene()
    scene = bpy.context.scene
    _build_world(scene)
    material = _build_material()
    cube_a = _build_cube("Compat Cube A", (-0.014, 0.0, 0.01), material)
    cube_b = _build_cube("Compat Cube B", (0.014, 0.0, 0.01), material)
    _build_camera_and_lights(scene)

    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 64
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.seed = 0
    scene.cycles.use_animated_seed = False
    scene.render.resolution_x = 256
    scene.render.resolution_y = 256
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.use_compositing = True
    scene.render.filepath = "//render.png"

    view = scene.view_settings
    view.view_transform = "AgX"
    view.look = "None"
    response = image.set_response_curve(scene, "high_contrast")
    if response["mode"] != "look":
        raise RuntimeError(f"response curve did not use the AgX look: {response}")
    image.set_curve_shortcut(scene, "shadows", -0.3)
    image.set_curve_shortcut(scene, "highlights", 0.3)

    rounded.set_part_rounding(cube_a, radius_mm=1.0, quality="high")
    rounded.set_part_rounding(cube_b, radius_mm=3.0, quality="standard")

    image.ensure_plinth_image(scene)
    image.set_image_control(scene, "contrast", value=0.6)
    image.set_image_control(scene, "contrast_on", choice="on")
    image.set_image_control(scene, "saturation", value=0.5)
    image.set_image_control(scene, "saturation_on", choice="on")
    image.set_image_control(scene, "vibrance", value=0.4)
    image.set_image_control(scene, "vibrance_on", choice="on")
    image.set_image_control(scene, "denoise_blend", value=0.25)
    image.set_image_control(scene, "denoise_on", choice="on")
    image.set_image_control(scene, "bloom_intensity", value=1.0)
    image.set_image_control(scene, "bloom_radius", value=0.6)
    image.set_image_control(scene, "bloom_threshold", value=0.8)
    image.set_image_control(scene, "bloom_on", choice="on")

    bpy.ops.wm.save_as_mainfile(filepath=str(out_path), check_existing=False, compress=False)

    curve_points = [
        [round(float(point.location.x), 6), round(float(point.location.y), 6)]
        for point in view.curve_mapping.curves[3].points
    ]
    emit(
        {
            "file": str(out_path),
            "drivers": drivers_snapshot(),
            "compositor": _compositor_summary(scene, image_core),
            "material": {
                "name": material.name,
                **_material_summary(material, round_core),
            },
            "objects": {
                obj.name: {
                    "properties": {
                        key: obj[key] for key in obj.keys() if key.startswith("plinth_round")
                    },
                    "mesh_counts": {
                        "vertices": len(obj.data.vertices),
                        "polygons": len(obj.data.polygons),
                    },
                }
                for obj in (cube_a, cube_b)
            },
            "view": {
                "transform": str(view.view_transform),
                "look": str(view.look),
                "response": str(scene.get(image_core.KEY_RESPONSE_CURVE, "")),
                "use_curve_mapping": bool(view.use_curve_mapping),
                "curve_points": curve_points,
            },
            "render": {
                "engine": str(scene.render.engine),
                "use_compositing": bool(scene.render.use_compositing),
                "compositor_device": str(scene.render.compositor_device),
            },
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
