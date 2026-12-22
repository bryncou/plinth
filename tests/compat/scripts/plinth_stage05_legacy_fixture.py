# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build a legacy Stage 05 cyclorama .blend (schema 1) for the Stage 05c migration test.

Run as: blender -b --factory-startup --python plinth_stage05_legacy_fixture.py -- \
    <out.blend> [preset_id] [shared]

The file uses the old native data: a >4-vertex ``Cyclorama`` mesh in the rig collection, an old
``Ground`` rig object with ``plinth_ground`` keys and a ``Ground`` material, the preset's Backdrop
world *without* the floor reflection mask, and ``scene.plinth.schema_version = 1``. The save hook
is detached so the schema stamp stays at 1.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, emit, enable_plinth_from_env, plinth_module  # noqa: E402


def _clear_startup_scene() -> None:
    import bpy

    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for collection in list(bpy.data.collections):
        bpy.data.collections.remove(collection)
    for material in list(bpy.data.materials):
        bpy.data.materials.remove(material)
    for mesh in list(bpy.data.meshes):
        if mesh.users == 0:
            bpy.data.meshes.remove(mesh)


def _make_box(scene) -> object:
    import bpy

    mesh = bpy.data.meshes.new("Legacy Box")
    half = 0.1
    verts = [
        (-half, -half, 0.0),
        (half, -half, 0.0),
        (half, half, 0.0),
        (-half, half, 0.0),
        (-half, -half, 0.2),
        (half, -half, 0.2),
        (half, half, 0.2),
        (-half, half, 0.2),
    ]
    faces = [
        (0, 3, 2, 1),
        (4, 5, 6, 7),
        (0, 1, 5, 4),
        (1, 2, 6, 5),
        (2, 3, 7, 6),
        (3, 0, 4, 7),
    ]
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    material = bpy.data.materials.new("Legacy Product")
    material.use_nodes = True
    material.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (
        0.35,
        0.37,
        0.4,
        1.0,
    )
    obj = bpy.data.objects.new("Legacy Box", mesh)
    scene.collection.objects.link(obj)
    obj.data.materials.append(material)
    return obj


def _make_camera(scene) -> object:
    import bpy
    from mathutils import Vector

    data = bpy.data.cameras.new("Legacy Camera")
    data.lens = 55.0
    camera = bpy.data.objects.new("Legacy Camera", data)
    scene.collection.objects.link(camera)
    centre = Vector((0.0, 0.0, 0.1))
    direction = Vector((1.0, -1.25, 0.62)).normalized()
    camera.location = centre + direction * 0.49
    camera.rotation_euler = (centre - camera.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = camera
    return camera


def main() -> int:
    args = cli_args()
    if not args:
        raise SystemExit(
            "usage: plinth_stage05_legacy_fixture.py -- <out.blend> [preset_id] [shared]"
        )
    out_path = Path(args[0])
    preset_id = args[1] if len(args) > 1 else "gradient_sweep"
    shared = len(args) > 2 and args[2] == "shared"

    import bpy

    enable_plinth_from_env()
    core = plinth_module("core.lighting")
    builder = plinth_module("ui.lighting_builder")
    props = plinth_module("ui.plinth_props")
    file_compat = plinth_module("ui.file_compat")

    _clear_startup_scene()
    scene = bpy.context.scene
    _make_box(scene)
    _make_camera(scene)

    preset = core.preset(preset_id)
    world = builder.ensure_preset_world(preset)
    scene.world = world
    tree = world.node_tree
    output = next(node for node in tree.nodes if node.bl_idname == "ShaderNodeOutputWorld")
    mask = tree.nodes.get(builder.FLOOR_REFLECTION_MASK_NODE)
    if mask is not None:
        source = mask.inputs[1].links[0].from_socket
        tree.nodes.remove(mask)
        tree.links.new(source, output.inputs["Surface"])
    for name in (
        "Plinth Floor Reflection Black",
        "Plinth Floor Glossy Depth",
        "Plinth Floor Glossy Mask",
    ):
        node = tree.nodes.get(name)
        if node is not None:
            tree.nodes.remove(node)

    collection = bpy.data.collections.new(preset.collection_name)
    scene.collection.children.link(collection)
    collection["plinth_rig_collection"] = True
    collection[core.KEY_PRESET_ID] = preset.id

    cyclorama_mesh = bpy.data.meshes.new("Cyclorama")
    cyclorama_mesh.from_pydata(
        [
            (-1.2, -1.2, 0.0),
            (1.2, -1.2, 0.0),
            (1.2, 1.2, 0.0),
            (-1.2, 1.2, 0.0),
            (-1.2, 1.6, 0.8),
            (1.2, 1.6, 0.8),
        ],
        [],
        [(0, 1, 2, 3), (3, 2, 5, 4)],
    )
    cyclorama_mesh.update()
    cyclorama = bpy.data.objects.new("Cyclorama", cyclorama_mesh)
    collection.objects.link(cyclorama)
    cyclorama[core.KEY_RIG_OBJECT] = True
    cyclorama[core.KEY_PRESET_ID] = preset.id
    cyclorama[builder.LEGACY_GROUND_CYCLORAMA_KEY] = True

    legacy_material = bpy.data.materials.new("Ground")
    legacy_material.use_nodes = True
    ground_mesh = bpy.data.meshes.new("Ground Mesh")
    half = core.ground_plane_design_size() * 0.5
    ground_mesh.from_pydata(
        [(-half, -half, 0.0), (half, -half, 0.0), (half, half, 0.0), (-half, half, 0.0)],
        [],
        [(0, 1, 2, 3)],
    )
    ground_mesh.update()
    ground = bpy.data.objects.new("Ground", ground_mesh)
    collection.objects.link(ground)
    ground.data.materials.append(legacy_material)
    ground[core.KEY_RIG_OBJECT] = True
    ground[core.KEY_GROUND] = True
    ground[core.KEY_PRESET_ID] = preset.id
    ground[core.KEY_RIG_SCALE] = 1.0
    ground[core.KEY_GROUND_TRANSPARENT] = False
    ground[core.KEY_GROUND_SHADOWS] = True
    ground[core.KEY_GROUND_SHADOW_STRENGTH] = 0.75
    ground[core.KEY_GROUND_ROUGHNESS] = 0.25
    ground[core.KEY_GROUND_REFLECTIONS] = 0.5

    if shared:
        stock_holder = bpy.data.objects.new("Stock Cyc Holder", cyclorama_mesh)
        scene.collection.objects.link(stock_holder)
        stock_holder.location = (3.0, 0.0, 0.0)

    props.set_scene_schema_version(scene, 1)
    if file_compat.on_save_pre in bpy.app.handlers.save_pre:
        bpy.app.handlers.save_pre.remove(file_compat.on_save_pre)
    result = bpy.ops.wm.save_as_mainfile(
        filepath=str(out_path), check_existing=False, compress=False
    )
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not save {out_path}: {result}")

    emit(
        {
            "file": str(out_path),
            "preset_id": preset.id,
            "schema_version": props.scene_schema_version(scene),
            "cyclorama_mesh": bpy.data.meshes.get("Cyclorama") is not None,
            "cyclorama_vertices": len(cyclorama_mesh.vertices),
            "objects": sorted(obj.name for obj in collection.objects),
            "shared": shared,
            "camera_backdrop_colour": list(preset.camera_backdrop_colour),
            "camera_backdrop_top": (
                list(preset.camera_backdrop_top)
                if preset.camera_backdrop_top is not None
                else None
            ),
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
