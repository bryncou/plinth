# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate ``tests/compat/fixtures/stock_scene.blend`` in stock Blender 5.2.

Run in a clean Blender without Plinth installed::

    blender -b --factory-startup --python tests/compat/make_stock_scene.py

The fixture deliberately contains no Plinth metadata: it has a mesh with a custom node material,
a curve, a text object, a Geometry Nodes object, an area light, a packed environment-texture
world, a Cycles main scene and an EEVEE-configured scene variant.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = Path(__file__).resolve().parent / "fixtures" / "stock_scene.blend"


def script_args(argv: list[str] | None = None) -> list[str]:
    if argv is not None:
        return argv
    raw = sys.argv
    return raw[raw.index("--") + 1 :] if "--" in raw else []


def _build_environment_image(width: int = 32, height: int = 16):
    import bpy

    image = bpy.data.images.new("Stock Environment", width=width, height=height, alpha=False)
    pixels: list[float] = []
    for y in range(height):
        for x in range(width):
            u = x / max(1, width - 1)
            v = y / max(1, height - 1)
            pixels.extend((0.35 + 0.45 * u, 0.40 + 0.25 * v, 0.55 + 0.30 * (1.0 - u), 1.0))
    image.pixels.foreach_set(pixels)
    image.pack()
    return image


def _make_world(image):
    import bpy

    world = bpy.data.worlds.new("Stock HDRI World")
    world.use_nodes = True
    tree = world.node_tree
    tree.nodes.clear()
    texture = tree.nodes.new("ShaderNodeTexEnvironment")
    texture.image = image
    texture.location = (-360.0, 0.0)
    background = tree.nodes.new("ShaderNodeBackground")
    background.inputs["Strength"].default_value = 0.7
    background.location = (-80.0, 0.0)
    output = tree.nodes.new("ShaderNodeOutputWorld")
    output.location = (220.0, 0.0)
    tree.links.new(texture.outputs["Color"], background.inputs["Color"])
    tree.links.new(background.outputs["Background"], output.inputs["Surface"])
    return world


def _make_custom_material():
    import bpy

    material = bpy.data.materials.new("Stock Custom Finish")
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    bsdf = tree.nodes.new("ShaderNodeBsdfPrincipled")
    noise = tree.nodes.new("ShaderNodeTexNoise")
    ramp = tree.nodes.new("ShaderNodeValToRGB")
    noise.inputs["Scale"].default_value = 6.0
    ramp.color_ramp.elements[0].color = (0.12, 0.18, 0.28, 1.0)
    ramp.color_ramp.elements[1].color = (0.62, 0.66, 0.72, 1.0)
    tree.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    tree.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    tree.links.new(bsdf.outputs["BSDF"], output.inputs["Surface"])
    tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.45
    return material


def _make_mesh(name: str, material):
    import bpy

    mesh = bpy.data.meshes.new(name)
    vertices = [
        (-0.5, -0.35, 0.0),
        (0.5, -0.35, 0.0),
        (0.5, 0.35, 0.0),
        (-0.5, 0.35, 0.0),
        (-0.5, -0.35, 0.22),
        (0.5, -0.35, 0.22),
        (0.5, 0.35, 0.22),
        (-0.5, 0.35, 0.22),
    ]
    faces = [
        (0, 1, 2, 3),
        (4, 7, 6, 5),
        (0, 4, 5, 1),
        (1, 5, 6, 2),
        (2, 6, 7, 3),
        (3, 7, 4, 0),
    ]
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    if material is not None:
        mesh.materials.append(material)
    obj = bpy.data.objects.new(name, mesh)
    obj.location = (0.0, 0.0, 0.0)
    return obj


def _make_curve():
    import bpy

    curve = bpy.data.curves.new("Stock Curve", "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth = 0.035
    spline = curve.splines.new("POLY")
    spline.points.add(4)
    for index, point in enumerate(spline.points):
        point.co = (0.7 + 0.16 * index, -0.5 + 0.22 * (index % 2), 0.35, 1.0)
    return bpy.data.objects.new("Stock Curve", curve)


def _make_text():
    import bpy

    curve = bpy.data.curves.new("Stock Text", "FONT")
    curve.body = "STOCK"
    curve.size = 0.24
    obj = bpy.data.objects.new("Stock Text", curve)
    obj.location = (-0.9, 0.55, 0.42)
    obj.rotation_euler = (1.1, 0.0, -0.25)
    return obj


def _make_geometry_nodes_object(material):
    import bpy

    mesh = bpy.data.meshes.new("Stock Geometry Nodes Mesh")
    obj = bpy.data.objects.new("Stock Geometry Nodes", mesh)
    obj.location = (1.25, 0.65, 0.25)
    tree = bpy.data.node_groups.new("Stock Geometry Nodes", "GeometryNodeTree")
    tree.interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    node_out = tree.nodes.new("NodeGroupOutput")
    node_out.location = (220.0, 0.0)
    ico = tree.nodes.new("GeometryNodeMeshIcoSphere")
    ico.inputs["Radius"].default_value = 0.22
    ico.inputs["Subdivisions"].default_value = 2
    ico.location = (-120.0, 0.0)
    tree.links.new(ico.outputs["Mesh"], node_out.inputs["Geometry"])
    if material is not None:
        set_material = tree.nodes.new("GeometryNodeSetMaterial")
        set_material.inputs["Material"].default_value = material
        set_material.location = (40.0, 0.0)
        tree.links.new(ico.outputs["Mesh"], set_material.inputs["Geometry"])
        tree.links.new(set_material.outputs["Geometry"], node_out.inputs["Geometry"])
    modifier = obj.modifiers.new("Geometry Nodes", "NODES")
    modifier.node_group = tree
    return obj


def _make_light():
    import bpy

    data = bpy.data.lights.new("Stock Area Light", "AREA")
    data.energy = 350.0
    data.shape = "DISK"
    data.size = 1.2
    obj = bpy.data.objects.new("Stock Area Light", data)
    obj.location = (1.0, -1.3, 1.7)
    obj.rotation_euler = (0.65, 0.25, 0.2)
    return obj


def _make_camera():
    import bpy

    data = bpy.data.cameras.new("Stock Camera")
    data.lens = 50.0
    obj = bpy.data.objects.new("Stock Camera", data)
    obj.location = (2.6, -3.0, 2.1)
    obj.rotation_euler = (1.05, 0.0, 0.70)
    return obj


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(script_args(argv))

    import bpy

    scene = bpy.context.scene
    scene.name = "Stock Scene"
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)

    material = _make_custom_material()
    mesh_obj = _make_mesh("Stock Plate", material)
    curve_obj = _make_curve()
    text_obj = _make_text()
    gn_obj = _make_geometry_nodes_object(material)
    light_obj = _make_light()
    camera = _make_camera()
    objects = (mesh_obj, curve_obj, text_obj, gn_obj, light_obj, camera)
    for obj in objects:
        scene.collection.objects.link(obj)

    world = _make_world(_build_environment_image())
    scene.world = world
    scene.camera = camera
    scene.render.engine = "CYCLES"
    scene.render.resolution_x = 256
    scene.render.resolution_y = 256
    scene.render.resolution_percentage = 100
    scene.cycles.samples = 64
    scene.cycles.use_denoising = False
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.device = "CPU"

    eevee = bpy.data.scenes.new("EEVEE Scene")
    eevee.world = world
    eevee.camera = camera
    eevee.render.engine = "BLENDER_EEVEE"
    eevee.render.resolution_x = 256
    eevee.render.resolution_y = 256
    for obj in objects:
        eevee.collection.objects.link(obj)

    try:
        for window in bpy.context.window_manager.windows:
            window.scene = scene
            window.workspace = bpy.data.workspaces.get("Layout", window.workspace)
    except Exception:  # noqa: BLE001
        pass

    # Remove orphan datablocks left by the factory cube/light/camera so the fixture has no
    # unused IDs that a later save could drop and confuse ID-list comparisons.
    for attr in (
        "meshes",
        "curves",
        "materials",
        "lights",
        "cameras",
        "images",
        "node_groups",
        "worlds",
    ):
        collection = getattr(bpy.data, attr, None)
        if collection is None:
            continue
        for block in list(collection):
            try:
                if block.users == 0 and not getattr(block, "use_fake_user", False):
                    collection.remove(block)
            except Exception:  # noqa: BLE001
                pass

    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        bpy.context.preferences.filepaths.save_version = 0
    except Exception:  # noqa: BLE001
        pass
    bpy.ops.wm.save_as_mainfile(filepath=str(output))
    print(f"Wrote stock fixture {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

