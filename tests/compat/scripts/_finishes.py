# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared helpers for the Stage 03 Finish round-trip scripts (stock and Plinth side)."""

from __future__ import annotations

from pathlib import Path
from typing import Any


def tree_snapshot(tree) -> dict[str, Any] | None:
    """Return node types/names, links and interface sockets of one node tree."""
    if tree is None:
        return None
    nodes = []
    for node in tree.nodes:
        group = getattr(node, "node_tree", None)
        item: dict[str, Any] = {
            "idname": str(node.bl_idname),
            "name": str(node.name),
            "label": str(getattr(node, "label", "") or ""),
            "group": str(getattr(group, "name", "") or ""),
        }
        if node.bl_idname == "ShaderNodeTexImage":
            image = getattr(node, "image", None)
            item["image"] = str(getattr(image, "name", "") or "")
            item["image_packed"] = bool(image is not None and image.packed_file is not None)
        nodes.append(item)
    links = []
    for link in tree.links:
        links.append(
            [
                str(link.from_node.name),
                str(link.from_socket.identifier),
                str(link.to_node.name),
                str(link.to_socket.identifier),
            ]
        )
    interface = []
    try:
        for item in tree.interface.items_tree:
            parent = getattr(item, "parent", None)
            interface.append(
                [
                    str(getattr(item, "item_type", "")),
                    str(getattr(item, "name", "")),
                    str(getattr(item, "in_out", "")),
                    str(getattr(parent, "name", "") or "") if parent is not None else "",
                ]
            )
    except Exception:  # noqa: BLE001
        interface = []
    return {
        "nodes": sorted(nodes, key=lambda item: item["name"]),
        "links": sorted(links),
        "interface": sorted(interface),
    }


def materials_snapshot() -> dict[str, Any]:
    """Snapshot every material's node tree and every node group in the file."""
    import bpy

    materials: dict[str, Any] = {}
    for material in sorted(bpy.data.materials, key=lambda item: item.name):
        tree = material.node_tree if material.use_nodes else None
        materials[str(material.name)] = {
            "tree": tree_snapshot(tree),
            "custom_properties": {
                str(key): str(material[key])
                for key in sorted(material.keys())
                if str(key).startswith("plinth")
            },
        }
    groups: dict[str, Any] = {}
    for group in sorted(bpy.data.node_groups, key=lambda item: item.name):
        groups[str(group.name)] = tree_snapshot(group)
    return {"materials": materials, "node_groups": groups}


def missing_dependencies() -> dict[str, list[str]]:
    """Return missing node groups, missing/unpacked images and missing libraries."""
    import bpy

    missing_groups: list[str] = []
    for material in bpy.data.materials:
        tree = material.node_tree if material.use_nodes else None
        if tree is None:
            continue
        for node in tree.nodes:
            if node.bl_idname == "ShaderNodeGroup" and node.node_tree is None:
                missing_groups.append(f"{material.name}:{node.name}")
    missing_images: list[str] = []
    for image in bpy.data.images:
        if image.source != "FILE":
            continue
        if image.packed_file is not None:
            continue
        path = bpy.path.abspath(image.filepath, library=image.library)
        if not path or not Path(path).is_file():
            missing_images.append(str(image.name))
    libraries = [str(lib.filepath) for lib in bpy.data.libraries]
    return {
        "missing_groups": sorted(missing_groups),
        "missing_images": sorted(missing_images),
        "libraries": sorted(libraries),
    }


def render_small(out_path: str, *, size: int = 64, samples: int = 8) -> dict[str, Any]:
    """Render the current scene small (64x64, CPU, fixed seed) and write a PNG."""
    import bpy

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = int(samples)
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.cycles.seed = 0
    scene.cycles.use_animated_seed = False
    scene.render.resolution_x = int(size)
    scene.render.resolution_y = int(size)
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.film_transparent = False
    scene.render.filepath = str(Path(out_path).resolve())
    result = bpy.ops.render.render(write_still=True)
    if result != {"FINISHED"}:
        raise RuntimeError(f"render failed: {result}")
    output = Path(out_path)
    if not output.is_file():
        raise RuntimeError(f"render did not write {output}")
    return {
        "render": str(output),
        "size": int(size),
        "samples": int(samples),
        "view_transform": str(scene.view_settings.view_transform),
    }
