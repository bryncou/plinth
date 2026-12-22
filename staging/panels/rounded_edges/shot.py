# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Screenshot script for the Rounded edges panel prototype (GUI Blender).

The Scene tab's context is Blender's Object context (``space.context =
"OBJECT"``, unpinned to the active part), so the shot selects three example
parts and opens that context.
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGING = HERE.parent
for _path in (str(HERE), str(STAGING)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import bpy  # noqa: E402

import render_shot  # noqa: E402
import rounded_edges  # noqa: E402


def _make_part(scene: bpy.types.Scene, name: str, location: tuple[float, float, float]) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(
        [
            (-0.5, -0.5, -0.5),
            (0.5, -0.5, -0.5),
            (0.5, 0.5, -0.5),
            (-0.5, 0.5, -0.5),
            (-0.5, -0.5, 0.5),
            (0.5, -0.5, 0.5),
            (0.5, 0.5, 0.5),
            (-0.5, 0.5, 0.5),
        ],
        [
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
        ],
        [
            (0, 1, 2, 3),
            (4, 7, 6, 5),
            (0, 4, 5, 1),
            (1, 5, 6, 2),
            (2, 6, 7, 3),
            (3, 7, 4, 0),
        ],
    )
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    obj.location = location
    return obj


def setup_examples() -> None:
    """Select three example parts and set representative Rounded edges values."""
    scene = bpy.context.scene
    parts = [
        _make_part(scene, "Housing", (-0.03, 0.0, 0.0)),
        _make_part(scene, "Lid", (0.03, 0.0, 0.0)),
        _make_part(scene, "Button", (0.0, 0.045, 0.0)),
    ]
    for obj in scene.objects:
        obj.select_set(False)
    for obj in parts:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]

    props = scene.plinth_staging_rounded_edges
    props.plinth_use_rounded_edges = True
    props.plinth_radius_mm = 1.0
    props.plinth_quality = rounded_edges.QUALITY_HIGH


def main() -> None:
    render_shot.configure()
    rounded_edges.register()
    render_shot.run(
        render_shot.TAB_SCENE,
        setup=setup_examples,
        output=HERE / "screenshot.png",
    )


main()
