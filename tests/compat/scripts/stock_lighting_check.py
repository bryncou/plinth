# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stock Blender (no Plinth installed): open a Stage 05 studio rig and snapshot it.

Run as: blender -b --factory-startup --python stock_lighting_check.py -- <file.blend>

Everything that affects the image must be ordinary Blender data: area lights, a packed
world, a Shadow Catcher plane, Cycles light groups and a native compositor node group.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, drivers_snapshot, emit, ensure_cycles  # noqa: E402


def _missing() -> dict:
    import bpy

    missing_libraries = [lib.filepath for lib in bpy.data.libraries if not Path(
        bpy.path.abspath(lib.filepath)
    ).is_file()]
    missing_images = []
    for image in bpy.data.images:
        if image.source not in {"FILE", "SEQUENCE", "MOVIE"}:
            continue
        if image.packed_file is not None:
            continue
        raw = image.filepath or ""
        if raw.startswith("<"):
            continue
        path = Path(bpy.path.abspath(raw))
        if not path.is_file():
            missing_images.append(raw)
    unresolved_nodes: list[str] = []
    for material in bpy.data.materials:
        tree = getattr(material, "node_tree", None)
        if tree is None:
            continue
        for node in tree.nodes:
            if node.bl_idname == "ShaderNodeGroup" and node.node_tree is None:
                unresolved_nodes.append(f"{material.name}:{node.name}")
    return {
        "libraries": missing_libraries,
        "images": missing_images,
        "node_groups": unresolved_nodes,
    }


def main() -> int:
    args = cli_args()
    if len(args) < 1:
        raise SystemExit("usage: stock_lighting_check.py -- <file.blend>")
    filepath = args[0]

    import bpy

    ensure_cycles()
    result = bpy.ops.wm.open_mainfile(filepath=filepath, load_ui=False)
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not open {filepath}: {result}")
    try:
        plinth_loaded = any("plinth" in name for name in bpy.context.preferences.addons)
    except Exception:  # noqa: BLE001
        plinth_loaded = False
    scene = bpy.context.scene
    layer = scene.view_layers[0]

    lights = []
    cameras = []
    ground = None
    grounds: list[dict] = []
    for obj in sorted(bpy.data.objects, key=lambda item: item.name):
        if obj.type == "LIGHT":
            data = obj.data
            lights.append(
                {
                    "name": obj.name,
                    "type": data.type,
                    "shape": getattr(data, "shape", ""),
                    "energy": round(float(data.energy), 6),
                    "size": round(float(data.size), 6),
                    "size_y": round(float(getattr(data, "size_y", 0.0)), 6),
                    "kelvin": round(float(getattr(data, "temperature", 0.0)), 2),
                    "spread_deg": round(
                        float(getattr(data, "spread", 0.0)) * 57.29577951308232, 3
                    ),
                    "visible_camera": bool(obj.visible_camera),
                    "visible_glossy": bool(obj.visible_glossy),
                    "lightgroup": str(obj.lightgroup),
                    "hide_render": bool(obj.hide_render),
                    "use_nodes": bool(getattr(data, "use_nodes", False)),
                }
            )
        elif obj.type == "CAMERA":
            cameras.append(obj.name)
        elif obj.get("plinth_ground"):
            role = str(obj.get("plinth_ground_role", ""))
            entry = {
                "name": obj.name,
                "role": role,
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
            grounds.append(entry)
            if role == "shadow":
                ground = {
                    "present": True,
                    "shadow_catcher": bool(obj.is_shadow_catcher),
                    "location_z": round(float(obj.location.z), 6),
                    "materials": [
                        slot.material.name for slot in obj.material_slots if slot.material
                    ],
                    "hide_render": bool(obj.hide_render),
                }
    grounds.sort(key=lambda item: item["role"])
    ground = ground or {"present": False}

    tree = scene.compositing_node_group
    compositor = None
    if tree is not None:
        writer = None
        for node in tree.nodes:
            if node.bl_idname == "CompositorNodeOutputFile":
                writer = node
        compositor = {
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
            "compositor_nodes": len(
                [
                    node
                    for node in tree.nodes
                    if node.bl_idname.startswith("CompositorNode")
                ]
            ),
        }

    world = scene.world
    background = None
    world_nodes = []
    world_images = []
    if world is not None and world.node_tree is not None:
        background = world.node_tree.nodes.get("Backdrop Background")
        world_nodes = sorted(str(node.name) for node in world.node_tree.nodes)
        for node in world.node_tree.nodes:
            if node.bl_idname == "ShaderNodeTexEnvironment" and node.image is not None:
                world_images.append(
                    {
                        "node": node.name,
                        "image": node.image.name,
                        "packed": node.image.packed_file is not None,
                    }
                )
    view = scene.view_settings
    emit(
        {
            "file": filepath,
            "plinth_loaded": bool(plinth_loaded),
            "missing": _missing(),
            "drivers": drivers_snapshot(),
            "lights": lights,
            "cameras": cameras,
            "ground": ground,
            "grounds": grounds,
            "world_mask": bool(
                world is not None
                and world.node_tree is not None
                and world.node_tree.nodes.get("Plinth Floor Reflection Mask") is not None
            ),
            "view_layer_lightgroups": sorted(group.name for group in layer.lightgroups),
            "compositor": compositor,
            "world": {
                "name": world.name if world is not None else "",
                "lightgroup": str(world.lightgroup) if world is not None else "",
                "backdrop": str(world.get("plinth_backdrop_file", "")) if world else "",
                "backdrop_flag": bool(world.get("plinth_backdrop", False)) if world else False,
                "backdrop_ev": float(world.get("plinth_backdrop_ev", 0.0)) if world else 0.0,
                "strength": (
                    float(background.inputs["Strength"].default_value)
                    if background is not None
                    else 0.0
                ),
                "nodes": world_nodes,
                "images": world_images,
            },
            "view": {
                "transform": str(view.view_transform),
                "look": str(view.look),
                "exposure": round(float(view.exposure), 6),
                "white_balance": bool(view.use_white_balance),
                "temperature": round(float(view.white_balance_temperature), 2),
            },
            "render": {
                "engine": str(scene.render.engine),
                "use_compositing": bool(scene.render.use_compositing),
                "film_transparent": bool(scene.render.film_transparent),
            },
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
