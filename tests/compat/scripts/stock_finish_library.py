# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stock Blender (no Plinth): build a small material asset library and save it.

Run as: blender -b --factory-startup --python stock_finish_library.py -- <out.blend>
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, emit  # noqa: E402


def _mark_asset(bpy, material, description: str) -> None:
    material.asset_mark()
    material.asset_data.description = description
    material.asset_data.author = "Stock user"


def main() -> int:
    args = cli_args()
    if not args:
        raise SystemExit("usage: stock_finish_library.py -- <out.blend>")
    out_path = Path(args[0])

    import bpy

    # Start from an empty file: no Plinth data, no Plinth add-on loaded.
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for material in list(bpy.data.materials):
        bpy.data.materials.remove(material)

    names: list[str] = []

    red = bpy.data.materials.new("Stock Red Plastic")
    red.use_nodes = True
    node = red.node_tree.nodes["Principled BSDF"]
    node.inputs["Base Color"].default_value = (0.55, 0.03, 0.02, 1.0)
    node.inputs["Roughness"].default_value = 0.25
    node.inputs["Metallic"].default_value = 0.0
    _mark_asset(bpy, red, "Plain Principled plastic")
    names.append(red.name)

    metal = bpy.data.materials.new("Stock Satin Steel")
    metal.use_nodes = True
    node = metal.node_tree.nodes["Principled BSDF"]
    node.inputs["Base Color"].default_value = (0.62, 0.63, 0.65, 1.0)
    node.inputs["Roughness"].default_value = 0.35
    node.inputs["Metallic"].default_value = 1.0
    node.inputs["Coat Weight"].default_value = 0.4
    _mark_asset(bpy, metal, "Plain Principled metal with coat")
    names.append(metal.name)

    textured = bpy.data.materials.new("Stock Textured")
    textured.use_nodes = True
    tree = textured.node_tree
    image = bpy.data.images.new("Stock Checker", width=8, height=8, alpha=False)
    pixels = []
    for y in range(8):
        for x in range(8):
            value = 0.9 if (x // 2 + y // 2) % 2 == 0 else 0.15
            pixels.extend((value, value * 0.8, value * 0.6, 1.0))
    image.pixels = pixels
    image.pack()
    texture_node = tree.nodes.new("ShaderNodeTexImage")
    texture_node.image = image
    principled = tree.nodes["Principled BSDF"]
    principled.inputs["Roughness"].default_value = 0.5
    tree.links.new(texture_node.outputs["Color"], principled.inputs["Base Color"])
    _mark_asset(bpy, textured, "Principled with a packed image texture in Base Color")
    names.append(textured.name)

    glow = bpy.data.materials.new("Stock Emission Shader")
    glow.use_nodes = True
    tree = glow.node_tree
    tree.nodes.clear()
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    emission = tree.nodes.new("ShaderNodeEmission")
    emission.inputs["Color"].default_value = (0.1, 0.6, 1.0, 1.0)
    emission.inputs["Strength"].default_value = 3.0
    tree.links.new(emission.outputs[0], output.inputs["Surface"])
    _mark_asset(bpy, glow, "A material with no Principled BSDF")
    names.append(glow.name)

    bpy.context.preferences.filepaths.save_version = 0
    result = bpy.ops.wm.save_as_mainfile(filepath=str(out_path), check_existing=False)
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not save {out_path}: {result}")
    emit(
        {
            "file": str(out_path),
            "materials": sorted(names),
            "assets": sorted(
                str(material.name)
                for material in bpy.data.materials
                if material.asset_data is not None
            ),
            "plinth_loaded": any(
                "plinth" in name for name in bpy.context.preferences.addons.keys()
            ),
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
