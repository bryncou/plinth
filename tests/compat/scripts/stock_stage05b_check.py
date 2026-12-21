# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stock Blender (no Plinth installed): open a Stage 05b scene and snapshot it.

Run as: blender -b --factory-startup --python stock_stage05b_check.py -- <file.blend>

Everything that affects the image must be ordinary Blender data: native compositor nodes
(Color Balance, Hue/Saturation, Glare, Mix, Math, Group Input/Output), a native composite
curve mapping and look, and built-in shader nodes (Attribute, Bevel) in the material.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, drivers_snapshot, emit, ensure_cycles  # noqa: E402

GROUP_NAME = "Plinth Image"
BEVEL_NAME = "Plinth Rounded Edges"
ATTRIBUTE_NAME = "Plinth Rounded Edges Radius"


def _missing() -> dict:
    import bpy

    missing_libraries = [
        lib.filepath
        for lib in bpy.data.libraries
        if not Path(bpy.path.abspath(lib.filepath)).is_file()
    ]
    missing_images = []
    for image in bpy.data.images:
        if image.source not in {"FILE", "SEQUENCE", "MOVIE"}:
            continue
        if image.packed_file is not None:
            continue
        raw = image.filepath or ""
        if raw.startswith("<"):
            continue
        if not Path(bpy.path.abspath(raw)).is_file():
            missing_images.append(raw)
    unresolved_nodes: list[str] = []
    for material in bpy.data.materials:
        tree = getattr(material, "node_tree", None)
        if tree is None:
            continue
        for node in tree.nodes:
            if node.bl_idname == "ShaderNodeGroup" and node.node_tree is None:
                unresolved_nodes.append(f"{material.name}:{node.name}")
    for tree in bpy.data.node_groups:
        for node in tree.nodes:
            if node.bl_idname in {"ShaderNodeGroup", "CompositorNodeGroup"}:
                if node.node_tree is None:
                    unresolved_nodes.append(f"{tree.name}:{node.name}")
    return {
        "libraries": missing_libraries,
        "images": missing_images,
        "node_groups": sorted(unresolved_nodes),
    }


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


def _material_summary(material) -> dict:
    tree = material.node_tree
    bevel = tree.nodes.get(BEVEL_NAME)
    attribute = tree.nodes.get(ATTRIBUTE_NAME)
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


def _compositor_summary(scene) -> dict:
    tree = scene.compositing_node_group
    if tree is None:
        return {"tree": None}
    group_node = next(
        (
            node
            for node in tree.nodes
            if node.bl_idname == "CompositorNodeGroup"
            and node.node_tree is not None
            and node.node_tree.name == GROUP_NAME
        ),
        None,
    )
    summary = {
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
    }
    if group_node is not None:
        group = group_node.node_tree
        summary.update(
            {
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
        )
    render_layers = [n for n in tree.nodes if n.bl_idname == "CompositorNodeRLayers"]
    summary["render_layers_has_noisy"] = all(
        "Noisy Image" in [output.name for output in node.outputs] for node in render_layers
    )
    return summary


def main() -> int:
    args = cli_args()
    if len(args) < 1:
        raise SystemExit("usage: stock_stage05b_check.py -- <file.blend>")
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
    material = bpy.data.materials.get("Compat Shared")
    view = scene.view_settings
    curve_points = [
        [round(float(point.location.x), 6), round(float(point.location.y), 6)]
        for point in view.curve_mapping.curves[3].points
    ]
    cubes = {}
    for name in ("Compat Cube A", "Compat Cube B"):
        obj = bpy.data.objects.get(name)
        if obj is None:
            continue
        cubes[name] = {
            "properties": {
                key: obj[key] for key in obj.keys() if key.startswith("plinth_round")
            },
            "mesh_counts": {
                "vertices": len(obj.data.vertices),
                "polygons": len(obj.data.polygons),
            },
            "shares_material": bool(
                obj.material_slots
                and material is not None
                and obj.material_slots[0].material == material
            ),
        }
    emit(
        {
            "file": filepath,
            "plinth_loaded": bool(plinth_loaded),
            "missing": _missing(),
            "drivers": drivers_snapshot(),
            "compositor": _compositor_summary(scene),
            "material": {"name": material.name, **_material_summary(material)}
            if material is not None
            else None,
            "objects": cubes,
            "view": {
                "transform": str(view.view_transform),
                "look": str(view.look),
                "use_curve_mapping": bool(view.use_curve_mapping),
                "curve_points": curve_points,
            },
            "render": {
                "engine": str(scene.render.engine),
                "use_compositing": bool(scene.render.use_compositing),
                "compositor_device": str(scene.render.compositor_device),
            },
            "denoising_store_passes": bool(
                scene.view_layers[0].cycles.denoising_store_passes
            ),
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())