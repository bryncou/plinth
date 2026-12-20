# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stock-Blender helper: save a scene with a custom HDRI world, 64 samples and AgX."""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, emit, render_world_snapshot


def main() -> int:
    args = cli_args()
    if len(args) < 2:
        raise SystemExit("usage: stock_hdri_fixture.py -- <in.blend> <out.blend>")
    source, target = args[0], args[1]

    import bpy

    if bpy.ops.wm.open_mainfile(filepath=source, load_ui=True) != {"FINISHED"}:
        raise RuntimeError(f"could not open {source}")
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 64
    scene.view_settings.view_transform = "AgX"
    scene.render.resolution_x = 320
    scene.render.resolution_y = 240

    world = bpy.data.worlds.new("Custom HDRI World")
    scene.world = world
    world["custom_hdri_world"] = "keep-me"
    world.use_nodes = True
    tree = world.node_tree
    tree.nodes.clear()
    coords = tree.nodes.new("ShaderNodeTexCoord")
    coords.location = (-820.0, 0.0)
    mapping = tree.nodes.new("ShaderNodeMapping")
    mapping.location = (-600.0, 0.0)
    environment = tree.nodes.new("ShaderNodeTexEnvironment")
    environment.location = (-340.0, 0.0)
    datadir = bpy.utils.system_resource("DATAFILES")
    hdri_path = os.path.join(str(datadir), "studiolights", "world", "studio.exr")
    if os.path.isfile(hdri_path):
        image = bpy.data.images.load(hdri_path, check_existing=True)
        try:
            image.pack()
        except Exception:  # noqa: BLE001
            pass
        environment.image = image
    background = tree.nodes.new("ShaderNodeBackground")
    background.location = (-60.0, 0.0)
    output = tree.nodes.new("ShaderNodeOutputWorld")
    output.location = (220.0, 0.0)
    tree.links.new(coords.outputs["Generated"], mapping.inputs["Vector"])
    tree.links.new(mapping.outputs["Vector"], environment.inputs["Vector"])
    tree.links.new(environment.outputs["Color"], background.inputs["Color"])
    tree.links.new(background.outputs["Background"], output.inputs["Surface"])

    bpy.context.preferences.filepaths.save_version = 0
    result = bpy.ops.wm.save_as_mainfile(
        filepath=target, copy=False, relative_remap=False
    )
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not save {target}")
    emit({"source": source, "target": target, "snapshot": render_world_snapshot()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
