# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise Stage 01c operators: Open .blend, Save as package, Switch to Cycles, menus."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, emit, enable_plinth_from_env, plinth_module


def main() -> int:
    args = cli_args()
    if len(args) < 3:
        raise SystemExit(
            "usage: plinth_ops_probe.py -- <stock_scene.blend> <package.blend> <workdir>"
        )
    stock_scene, package_out, workdir = args[0], args[1], Path(args[2])

    import bpy

    module = enable_plinth_from_env()
    file_ops = plinth_module("ui.file_ops")
    file_compat = plinth_module("ui.file_compat")
    labels = list(file_ops.file_menu_labels())
    menu_registered = bool(file_ops._FILE_MENU_FUNC)  # noqa: SLF001 - probe checks registration
    operators = {
        "open_blend": hasattr(bpy.ops.plinth, "open_blend"),
        "save_as_package": hasattr(bpy.ops.plinth, "save_as_package"),
        "switch_to_cycles": hasattr(bpy.ops.plinth, "switch_to_cycles"),
        "append_native": hasattr(bpy.ops.wm, "append"),
    }
    open_result = bpy.ops.plinth.open_blend(filepath=stock_scene)
    opened_filepath = str(bpy.data.filepath)
    opened_objects = sorted((obj.name, obj.type) for obj in bpy.data.objects)

    # Create a real external image linked to a material so Save as package must pack it.
    workdir.mkdir(parents=True, exist_ok=True)
    external_file = workdir / "external_label.png"
    new_image = bpy.data.images.new("External Label Source", width=8, height=8, alpha=True)
    new_image.filepath_raw = str(external_file)
    new_image.file_format = "PNG"
    new_image.save()
    external = bpy.data.images.load(str(external_file), check_existing=False)
    external.use_fake_user = True
    material = next(
        (mat for mat in bpy.data.materials if mat.use_nodes and mat.node_tree is not None), None
    )
    if material is not None:
        tree = material.node_tree
        bsdf = next((node for node in tree.nodes if node.type == "BSDF_PRINCIPLED"), None)
        texture = tree.nodes.new("ShaderNodeTexImage")
        texture.image = external
        if bsdf is not None:
            for link in list(tree.links):
                if link.to_node == bsdf and link.to_socket.name == "Base Color":
                    tree.links.remove(link)
            tree.links.new(texture.outputs["Color"], bsdf.inputs["Base Color"])
    before_packed = external.packed_file is not None
    package_result = bpy.ops.plinth.save_as_package(filepath=package_out)
    package_exists = Path(package_out).is_file()
    after_packed = external.packed_file is not None
    after_filepath = str(external.filepath)
    missing = file_compat.missing_externals()
    emit(
        {
            "module": module,
            "labels": labels,
            "menu_registered": menu_registered,
            "operators": operators,
            "open_result": sorted(open_result),
            "opened_filepath": opened_filepath,
            "expected_stock_scene": stock_scene,
            "opened_objects": opened_objects,
            "package_result": sorted(package_result),
            "package_exists": package_exists,
            "external_before_packed": before_packed,
            "external_after_packed": after_packed,
            "external_after_filepath": after_filepath,
            "missing": missing,
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
