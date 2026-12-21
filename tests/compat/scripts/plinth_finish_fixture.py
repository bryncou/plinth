# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Plinth side: build a scene with all 12 finish types assigned and save it.

Run as: blender -b --factory-startup --python plinth_finish_fixture.py -- <out.blend>
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _finishes  # noqa: E402
from _common import cli_args, emit, enable_plinth_from_env, ensure_cycles, plinth_module  # noqa: E402


def _clear_scene(bpy) -> None:
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for mesh in list(bpy.data.meshes):
        bpy.data.meshes.remove(mesh)
    for material in list(bpy.data.materials):
        bpy.data.materials.remove(material)


def _spec_for_type(core, finish_type):
    for spec in core.FINISH_LIBRARY:
        if spec.type == finish_type.name:
            return spec
    return None


def _sphere(bpy, bmesh, name: str, radius: float):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=12, radius=radius)
    bm.to_mesh(mesh)
    bm.free()
    for polygon in mesh.polygons:
        polygon.use_smooth = True
    return mesh


def main() -> int:
    args = cli_args()
    if not args:
        raise SystemExit("usage: plinth_finish_fixture.py -- <out.blend>")
    out_path = Path(args[0])

    import bmesh
    import bpy
    from mathutils import Vector

    enable_plinth_from_env()
    ensure_cycles()
    core = plinth_module("core.finishes")
    builder = plinth_module("ui.finish_builder")
    _clear_scene(bpy)
    scene = bpy.context.scene

    # One material per finish type from the starter library spec of that type. Textured
    # finishes pack their CC0 image into the file, so the stock open checks packed images.
    assigned: dict[str, str] = {}
    for index, finish_type in enumerate(core.FINISH_TYPES):
        spec = _spec_for_type(core, finish_type)
        material_name = f"RT {finish_type.label}"
        material = bpy.data.materials.new(material_name)
        builder.create_finish_material(
            core.FinishSpec(
                id=spec.id,
                name=material_name,
                category=spec.category,
                type=spec.type,
                params=dict(spec.params),
                texture=spec.texture,
            ),
            material=material,
        )
        mesh = _sphere(bpy, bmesh, f"RT Ball {index}", 0.05)
        mesh.materials.append(material)
        obj = bpy.data.objects.new(f"RT Part {index:02d}", mesh)
        obj.location = ((index % 4) * 0.14 - 0.21, (index // 4) * 0.14 - 0.14, 0.05)
        scene.collection.objects.link(obj)
        assigned[obj.name] = material_name

    floor_mesh = bpy.data.meshes.new("RT Floor")
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=1.5)
    bm.to_mesh(floor_mesh)
    bm.free()
    floor = bpy.data.objects.new("RT Floor", floor_mesh)
    scene.collection.objects.link(floor)

    target = Vector((0.0, 0.0, 0.05))
    camera_data = bpy.data.cameras.new("RT Camera")
    camera_data.lens = 50.0
    camera = bpy.data.objects.new("RT Camera", camera_data)
    camera.location = (0.0, -0.95, 0.55)
    camera.rotation_euler = (target - camera.location).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(camera)
    scene.camera = camera

    light_data = bpy.data.lights.new("RT Key", "AREA")
    light_data.energy = 60.0
    light_data.size = 0.8
    light = bpy.data.objects.new("RT Key", light_data)
    light.location = (-0.5, -0.7, 0.8)
    light.rotation_euler = (target - light.location).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(light)

    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 8
    scene.cycles.use_denoising = False
    scene.view_settings.view_transform = "Khronos PBR Neutral"
    scene.render.resolution_x = 64
    scene.render.resolution_y = 64
    scene.render.resolution_percentage = 100

    bpy.context.preferences.filepaths.save_version = 0
    result = bpy.ops.wm.save_as_mainfile(filepath=str(out_path), check_existing=False)
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not save {out_path}: {result}")
    snapshot = _finishes.materials_snapshot()
    emit(
        {
            "file": str(out_path),
            "materials": snapshot["materials"],
            "node_groups": snapshot["node_groups"],
            "assigned": assigned,
            "dependencies": _finishes.missing_dependencies(),
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
