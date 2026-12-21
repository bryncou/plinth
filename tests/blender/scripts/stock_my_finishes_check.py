# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stock Blender (no Plinth) check: add My Finishes as an asset library, append by name, render.

Run as: blender -b --factory-startup --python stock_my_finishes_check.py -- \\
    <my_finishes_folder> <material name> <expected signature json> <render png>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import bpy


def _args() -> list[str]:
    raw = sys.argv
    return raw[raw.index("--") + 1 :] if "--" in raw else []


def _signature(material) -> list[list[str]]:
    tree = material.node_tree
    return sorted(
        [
            link.from_node.name,
            link.from_socket.identifier,
            link.to_node.name,
            link.to_socket.identifier,
        ]
        for link in tree.links
    )


def main() -> int:
    values = _args()
    if len(values) < 4:
        raise SystemExit("usage: ... -- <folder> <material name> <signature.json> <render.png>")
    folder, material_name, signature_path, render_path = values[:4]
    libraries = bpy.context.preferences.filepaths.asset_libraries
    entry = libraries.new(name="My Finishes", directory=folder)
    assert Path(entry.path) == Path(folder), (entry.path, folder)
    target = None
    for path in sorted(Path(folder).glob("*.blend")):
        with bpy.data.libraries.load(str(path), link=False) as (data_from, data_to):
            available = [str(name) for name in data_from.materials]
            if material_name not in available:
                continue
            target = path
            data_to.materials = [material_name]
    assert target is not None, f"no .blend in {folder} holds {material_name}"
    material = bpy.data.materials.get(material_name)
    assert material is not None, sorted(m.name for m in bpy.data.materials)
    signature = _signature(material)
    expected = json.loads(Path(signature_path).read_text(encoding="utf-8"))
    preview = material.preview
    info = {
        "plinth_addons": sorted(
            name for name in bpy.context.preferences.addons.keys() if "plinth" in name
        ),
        "file": target.name,
        "asset": material.asset_data is not None,
        "catalog": str(material.asset_data.catalog_id) if material.asset_data else "",
        "description": str(material.asset_data.description) if material.asset_data else "",
        "preview": list(preview.image_size) if preview is not None else [0, 0],
        "nodes": len(material.node_tree.nodes),
        "links": len(material.node_tree.links),
        "signature": signature,
        "signature_matches": signature == expected,
        "node_groups": sorted(group.name for group in bpy.data.node_groups),
        "images": sorted(image.name for image in bpy.data.images),
        "packed_images": sorted(
            image.name for image in bpy.data.images if image.packed_file is not None
        ),
    }
    # Render the appended material on a sphere with Cycles (CPU) to prove it renders.
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1.0, location=(0.0, 0.0, 0.0))
    sphere = bpy.context.active_object
    sphere.data.materials.append(material)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 1
    scene.render.resolution_x = 64
    scene.render.resolution_y = 64
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = render_path
    bpy.ops.object.light_add(type="SUN", location=(3.0, -3.0, 5.0))
    bpy.ops.object.camera_add(location=(0.0, -4.0, 1.0), rotation=(1.3, 0.0, 0.0))
    scene.camera = bpy.context.active_object
    bpy.ops.render.render(write_still=True)
    info["render_exists"] = Path(render_path).is_file() and Path(render_path).stat().st_size > 0
    print("STOCK_MY_FINISHES_JSON " + json.dumps(info))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
