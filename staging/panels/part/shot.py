# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Screenshot script for the Material tab Part panel prototype (GUI Blender)."""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGING = HERE.parent
for _path in (str(HERE), str(STAGING)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import bpy  # noqa: E402

import part  # noqa: E402
import render_shot  # noqa: E402


def _make_part(scene: bpy.types.Scene, name: str, material: bpy.types.Material) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name)
    verts = [
        (-0.5, -0.5, -0.5),
        (0.5, -0.5, -0.5),
        (0.5, 0.5, -0.5),
        (-0.5, 0.5, -0.5),
        (-0.5, -0.5, 0.5),
        (0.5, -0.5, 0.5),
        (0.5, 0.5, 0.5),
        (-0.5, 0.5, 0.5),
    ]
    edges = [
        (0, 1),
        (1, 2),
        (2, 3),
        (3, 0),
        (4, 5),
        (5, 6),
        (6, 7),
        (7, 4),
        (0, 4),
        (1, 5),
        (2, 6),
        (3, 7),
    ]
    faces = [
        (0, 1, 2, 3),
        (4, 7, 6, 5),
        (0, 4, 5, 1),
        (1, 5, 6, 2),
        (2, 6, 7, 3),
        (3, 7, 4, 0),
    ]
    mesh.from_pydata(verts, edges, faces)
    mesh.update()
    mesh.materials.append(material)
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    return obj


def setup_examples() -> None:
    """Create three parts that share one finish and select all three."""
    scene = bpy.context.scene
    finish = bpy.data.materials.get("ABS") or bpy.data.materials.new("ABS")
    parts = [
        _make_part(scene, "Hub", finish),
        _make_part(scene, "Lid", finish),
        _make_part(scene, "Cap", finish),
    ]
    for obj in scene.objects:
        obj.select_set(False)
    for obj in parts:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]

    scene.plinth_staging_part.plinth_finish_name = "ABS"


def main() -> None:
    render_shot.configure()
    part.register()
    render_shot.run(
        render_shot.TAB_MATERIAL,
        setup=setup_examples,
        output=HERE / "screenshot.png",
    )


main()
