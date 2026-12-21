# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Plinth enabled: build a Stage 05 studio rig with a product and save it as a .blend.

Run as: blender -b --factory-startup --python plinth_lighting_fixture.py -- <out.blend>

The saved project is ordinary Blender data only: area lights, a packed Backdrop world, a
Shadow Catcher ground plane, Cycles light groups and a native compositor node group. The
script also emits a JSON summary used by the stock-vs-Plinth compatibility test.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, emit, enable_plinth_from_env, ensure_cycles, plinth_module  # noqa: E402


def _clear_startup_scene() -> None:
    import bpy

    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for collection in list(bpy.data.collections):
        bpy.data.collections.remove(collection)
    for material in list(bpy.data.materials):
        bpy.data.materials.remove(material)


def _build_product() -> object:
    import bmesh
    import bpy

    mesh = bpy.data.meshes.new("Product")
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=48, v_segments=24, radius=0.1)
    bm.to_mesh(mesh)
    bm.free()
    for polygon in mesh.polygons:
        polygon.use_smooth = True
    mesh.update()
    material = bpy.data.materials.new("Compat Gloss")
    material.use_nodes = True
    principled = material.node_tree.nodes.get("Principled BSDF")
    if principled is not None:
        principled.inputs["Base Color"].default_value = (0.6, 0.62, 0.65, 1.0)
        principled.inputs["Roughness"].default_value = 0.3
    product = bpy.data.objects.new("Product", mesh)
    bpy.context.scene.collection.objects.link(product)
    product.data.materials.append(material)
    product.location = (0.0, 0.0, 0.1)
    bpy.context.view_layer.update()
    return product


def _build_camera(scene, centre) -> object:
    import bpy
    from mathutils import Vector

    data = bpy.data.cameras.new("Compat Camera")
    data.lens = 55.0
    data.clip_start = 0.001
    data.clip_end = 100.0
    camera = bpy.data.objects.new("Compat Camera", data)
    scene.collection.objects.link(camera)
    direction = Vector((1.0, -1.25, 0.62)).normalized()
    camera.location = Vector(centre) + direction * 0.49
    camera.rotation_euler = (Vector(centre) - camera.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = camera
    bpy.context.view_layer.update()
    return camera


def _place_twice(context, camera, builder) -> list[dict]:
    import bpy
    from mathutils import Vector

    light = builder.softbox_objects(context.scene)[0]
    context.view_layer.objects.active = light
    origin = camera.matrix_world.translation.copy()
    placed = []
    for offset in (-0.03, 0.03):
        target = Vector((0.0, -0.095, 0.1 + offset))
        direction = (target - origin).normalized()
        light.location = origin.copy()
        bpy.context.view_layer.update()
        result = builder.place_highlight_ray(
            context, tuple(origin), tuple(direction), light=light
        )
        if result is None:
            raise RuntimeError("place_highlight_ray found no surface")
        placed.append(
            {
                "light": result["light"],
                "point": [round(float(value), 5) for value in result["point"]],
                "position": [round(float(value), 5) for value in result["position"]],
            }
        )
    return placed


def main() -> int:
    args = cli_args()
    if len(args) < 1:
        raise SystemExit("usage: plinth_lighting_fixture.py -- <out.blend> [preset_id]")
    out_path = Path(args[0])
    preset_id = args[1] if len(args) > 1 else "glossy_product"

    import bpy

    enable_plinth_from_env()
    ensure_cycles()
    core = plinth_module("core.lighting")
    builder = plinth_module("ui.lighting_builder")

    _clear_startup_scene()
    scene = bpy.context.scene
    _build_product()
    camera = _build_camera(scene, (0.0, 0.0, 0.1))

    result = bpy.ops.plinth.apply_studio_preset(preset_id=preset_id)
    if result != {"FINISHED"}:
        raise RuntimeError(f"apply_studio_preset failed: {result}")
    # A full-feature Stage 05c ground: shadows + occlusion + reflections on.
    for key, value in (
        ("shadows", 1.0),
        ("shadow_strength", 1.0),
        ("occlusion", 1.0),
        ("occlusion_strength", 0.5),
        ("reflections", 65.0),
    ):
        builder.set_ground_control(scene, key, value=value)
    placed = _place_twice(bpy.context, camera, builder)

    tree = scene.compositing_node_group
    if tree is None:
        raise RuntimeError("LightMix compositor tree was not built")
    writer = tree.nodes.get("LightMix passes")
    if writer is not None:
        writer.directory = "//lightmix"

    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 64
    scene.cycles.use_denoising = False
    scene.cycles.seed = 0
    scene.render.resolution_x = 256
    scene.render.resolution_y = 256
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.use_compositing = True
    scene.render.filepath = "//render.png"

    bpy.ops.wm.save_as_mainfile(filepath=str(out_path), check_existing=False, compress=False)

    lights = []
    for obj in sorted(builder.softbox_objects(scene), key=lambda item: item.name):
        data = obj.data
        lights.append(
            {
                "name": obj.name,
                "type": data.type,
                "shape": getattr(data, "shape", ""),
                "energy": round(float(data.energy), 6),
                "size": round(float(data.size), 6),
                "size_y": round(float(getattr(data, "size_y", 0.0)), 6),
                "ev": round(float(builder.softbox_ev(obj)), 4),
                "kelvin": round(float(getattr(data, "temperature", 0.0)), 2),
                "spread_deg": round(float(getattr(data, "spread", 0.0)) * 57.29577951308232, 3),
                "visible_camera": bool(obj.visible_camera),
                "lightgroup": str(obj.lightgroup),
                "rig_scale": float(obj.get(core.KEY_RIG_SCALE, 1.0)),
            }
        )
    world = scene.world
    background = None
    if world is not None and world.node_tree is not None:
        background = world.node_tree.nodes.get("Backdrop Background")
    images = [
        {"name": image.name, "source": image.source, "packed": image.packed_file is not None}
        for image in sorted(bpy.data.images, key=lambda item: item.name)
        if image.type not in {"RENDER_RESULT", "COMPOSITING"}
    ]
    ground = bpy.data.objects.get(builder.GROUND_OBJECT_NAME)
    grounds = []
    for obj in sorted(
        (item for item in bpy.data.objects if item.get(core.KEY_GROUND)),
        key=lambda item: str(item.get(core.KEY_GROUND_ROLE, "")),
    ):
        grounds.append(
            {
                "name": obj.name,
                "role": str(obj.get(core.KEY_GROUND_ROLE, "")),
                "location": [round(float(value), 6) for value in obj.location],
                "scale": [round(float(value), 6) for value in obj.scale],
                "shadow_catcher": bool(obj.is_shadow_catcher),
                "hide_render": bool(obj.hide_render),
                "visible_camera": bool(obj.visible_camera),
                "visible_diffuse": bool(obj.visible_diffuse),
                "visible_glossy": bool(obj.visible_glossy),
                "visible_transmission": bool(obj.visible_transmission),
                "visible_volume_scatter": bool(obj.visible_volume_scatter),
                "visible_shadow": bool(obj.visible_shadow),
                "vertices": len(obj.data.vertices),
                "polygons": len(obj.data.polygons),
                "materials": [
                    slot.material.name for slot in obj.material_slots if slot.material
                ],
                "material_nodes": (
                    sorted(node.name for node in obj.material_slots[0].material.node_tree.nodes)
                    if obj.material_slots and obj.material_slots[0].material is not None
                    else []
                ),
            }
        )
    emit(
        {
            "file": str(out_path),
            "preset_id": preset_id,
            "preset_name": core.preset(preset_id).name,
            "rig_scale": float(scene.get(core.KEY_RIG_SCALE, 1.0) or 1.0),
            "lights": lights,
            "placed": placed,
            "view_layer_lightgroups": sorted(
                group.name for group in scene.view_layers[0].lightgroups
            ),
            "compositor": {
                "tree": tree.name,
                "node_group_type": tree.bl_idname,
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
                "writer_items": (
                    sorted(item.name for item in writer.file_output_items)
                    if writer is not None
                    else []
                ),
            },
            "world": {
                "name": world.name if world is not None else "",
                "backdrop": str(world.get(core.KEY_BACKDROP_FILE, "")) if world else "",
                "backdrop_flag": bool(world.get(core.KEY_BACKDROP, False)) if world else False,
                "backdrop_ev": float(world.get(core.KEY_BACKDROP_EV, 0.0)) if world else 0.0,
                "strength": (
                    float(background.inputs["Strength"].default_value)
                    if background is not None
                    else 0.0
                ),
                "lightgroup": str(world.lightgroup) if world is not None else "",
            },
            "ground": {
                "present": ground is not None,
                "shadow_catcher": bool(ground.is_shadow_catcher) if ground is not None else False,
                "location_z": round(float(ground.location.z), 6) if ground is not None else 0.0,
                "materials": (
                    [slot.material.name for slot in ground.material_slots if slot.material]
                    if ground is not None
                    else []
                ),
            },
            "grounds": grounds,
            "world_mask": bool(
                world is not None
                and world.node_tree is not None
                and world.node_tree.nodes.get("Plinth Floor Reflection Mask") is not None
            ),
            "view": {
                "transform": str(scene.view_settings.view_transform),
                "look": str(scene.view_settings.look),
                "exposure": round(float(scene.view_settings.exposure), 6),
                "white_balance": bool(scene.view_settings.use_white_balance),
                "temperature": round(float(scene.view_settings.white_balance_temperature), 2),
            },
            "images": images,
            "render": {
                "engine": str(scene.render.engine),
                "use_compositing": bool(scene.render.use_compositing),
                "resolution": [int(scene.render.resolution_x), int(scene.render.resolution_y)],
            },
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
