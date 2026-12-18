# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Create a Plinth fixture whose label image and B-rep cache are missing external files."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, emit, enable_plinth_from_env


def main() -> int:
    args = cli_args()
    if len(args) < 2:
        raise SystemExit("usage: plinth_missing_fixture.py -- <in.blend> <out.blend>")
    source, target = args[0], args[1]

    import bpy

    module = enable_plinth_from_env()
    if bpy.ops.wm.open_mainfile(filepath=source, load_ui=True) != {"FINISHED"}:
        raise RuntimeError(f"could not open {source}")

    image = bpy.data.images.new("Missing Label Image", width=8, height=8, alpha=True)
    image.source = "FILE"
    image.filepath = "//missing_label.png"
    material = None
    for candidate in bpy.data.materials:
        if candidate.use_nodes and candidate.node_tree is not None:
            material = candidate
            break
    if material is None:
        material = bpy.data.materials.new("Stock Custom Finish")
        material.use_nodes = True
    tree = material.node_tree
    bsdf = next((node for node in tree.nodes if node.type == "BSDF_PRINCIPLED"), None)
    texture = tree.nodes.new("ShaderNodeTexImage")
    texture.image = image
    if bsdf is not None:
        for link in list(tree.links):
            if link.to_node == bsdf and link.to_socket.name == "Base Color":
                tree.links.remove(link)
        tree.links.new(texture.outputs["Color"], bsdf.inputs["Base Color"])

    target_obj = None
    for obj in sorted(bpy.data.objects, key=lambda item: item.name):
        if obj.type == "MESH":
            target_obj = obj
            break
    if target_obj is None and bpy.data.objects:
        target_obj = sorted(bpy.data.objects, key=lambda item: item.name)[0]
    if target_obj is not None:
        target_obj.plinth.brep_cache = "//missing_part.brep"

    result = bpy.ops.wm.save_as_mainfile(
        filepath=target, copy=False, relative_remap=False
    )
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not save {target}: {result}")
    emit(
        {
            "module": module,
            "source": source,
            "target": target,
            "missing_image": "//missing_label.png",
            "missing_brep": "//missing_part.brep",
            "material": material.name,
            "object": target_obj.name if target_obj else "",
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
