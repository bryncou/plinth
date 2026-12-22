# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build a file with named, saved, locked and unsaved cameras using Plinth (Stage 05c).

Run as: blender -b --factory-startup --python plinth_camera_fixture.py -- <out.blend>
Prints a JSON summary of every camera so the stock check can compare exact values.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (
    cli_args,
    drivers_snapshot,
    emit,
    enable_plinth_from_env,
    ensure_cycles,
    plinth_module,
)


def _clear_startup_scene() -> None:
    import bpy

    scene = bpy.context.scene
    for obj in list(scene.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for collection in list(scene.collection.children):
        bpy.data.collections.remove(collection)
    for material in list(bpy.data.materials):
        bpy.data.materials.remove(material)
    scene.camera = None


def _box() -> object:
    import bmesh
    import bpy

    mesh = bpy.data.meshes.new("Product")
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=0.2)
    bm.to_mesh(mesh)
    bm.free()
    material = bpy.data.materials.new("Compat Red")
    material.use_nodes = True
    principled = material.node_tree.nodes.get("Principled BSDF")
    if principled is not None:
        principled.inputs["Base Color"].default_value = (0.55, 0.12, 0.10, 1.0)
        principled.inputs["Roughness"].default_value = 0.35
    product = bpy.data.objects.new("Product", mesh)
    bpy.context.scene.collection.objects.link(product)
    product.data.materials.append(material)
    product.location = (0.0, 0.0, 0.1)
    bpy.context.view_layer.update()
    return product


def _state(builder, camera, scene) -> dict:
    state = builder.camera_state(camera, scene)
    state["saved_state"] = builder.read_saved(camera)
    state["saved"] = state["saved_state"] is not None
    state["unsaved"] = builder.is_unsaved(camera, scene)
    state["locked"] = builder.is_locked(camera)
    state["lock_location"] = [bool(value) for value in camera.lock_location]
    state["lock_rotation"] = [bool(value) for value in camera.lock_rotation]
    state["parent"] = camera.parent.name if camera.parent is not None else None
    state["constraints"] = len(camera.constraints)
    return state


def main() -> int:
    args = cli_args()
    if len(args) < 1:
        raise SystemExit("usage: plinth_camera_fixture.py -- <out.blend>")
    out_path = Path(args[0])

    import bpy

    enable_plinth_from_env()
    ensure_cycles()
    core = plinth_module("core.camera")
    lighting_builder = plinth_module("ui.lighting_builder")
    builder = plinth_module("ui.camera_builder")

    _clear_startup_scene()
    scene = bpy.context.scene
    _box()
    if bpy.ops.plinth.apply_studio_preset(preset_id="clean_white") != {"FINISHED"}:
        raise RuntimeError("apply_studio_preset failed")
    centre = tuple(float(value) for value in lighting_builder.model_bounds(scene)["centre"])

    free = builder.ensure_free_camera(scene, context=bpy.context)
    if not builder.is_camera(free):
        raise RuntimeError("Free Camera missing")

    camera1 = builder.add_camera(scene, context=bpy.context)
    builder.write_matrix(
        camera1, core.matrix_from_spherical(centre, 0.8, -60.0, 25.0, 8.0)
    )
    builder.set_distance(camera1, 0.8)
    builder.set_lens(camera1, 62.0, context=bpy.context)
    camera1.data.type = "PERSP"
    camera1.data.shift_x = 0.03
    camera1.data.shift_y = -0.04
    camera1.data.sensor_width = 36.0
    camera1.data.sensor_fit = "AUTO"
    camera1.data.dof.use_dof = True
    camera1.data.dof.focus_distance = 0.8
    camera1.data.dof.aperture_fstop = 2.8
    builder.save_camera(camera1, scene)
    builder.lock_camera(camera1, scene, context=bpy.context)

    camera2 = builder.add_camera(scene, context=bpy.context)
    builder.write_matrix(
        camera2, core.matrix_from_spherical(centre, 0.9, -120.0, 15.0, 0.0)
    )
    builder.set_distance(camera2, 0.9)
    builder.set_lens(camera2, 35.0, context=bpy.context)
    camera2.data.type = "ORTHO"
    camera2.data.ortho_scale = 0.35
    camera2.data.shift_x = 0.0
    camera2.data.shift_y = 0.0
    builder.save_camera(camera2, scene)

    camera3 = builder.add_camera(scene, context=bpy.context)
    builder.set_lens(camera3, 50.0, context=bpy.context)
    builder.set_camera_type(camera3, "PANO", context=bpy.context)
    builder.save_camera(camera3, scene)
    builder.tumble_camera(camera3, scene, 12.0, 4.0, context=bpy.context)

    builder.select_camera(scene, camera1.name, context=bpy.context)
    bpy.context.view_layer.update()
    summary = {
        "scene_camera": scene.camera.name if scene.camera else None,
        "cameras": {
            obj.name: _state(builder, obj, scene)
            for obj in sorted(bpy.data.objects, key=lambda item: item.name)
            if builder.is_camera(obj)
        },
        "collection_cameras": sorted(
            obj.name
            for obj in bpy.data.collections[core.CAMERAS_COLLECTION].objects
            if builder.is_camera(obj)
        ),
        "free_camera": free.name,
        "centre": list(centre),
        "drivers": drivers_snapshot(),
    }
    result = bpy.ops.wm.save_as_mainfile(filepath=str(out_path), copy=True)
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not save {out_path}: {result}")
    emit(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
