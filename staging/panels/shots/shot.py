# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Screenshot script for the staging Shots panel (GUI Blender, factory startup).

Run with::

    /Applications/Blender.app/Contents/MacOS/Blender --factory-startup \
        --python staging/panels/shots/shot.py
"""

from __future__ import annotations

import math
import os
import pathlib
import sys
import tempfile
from typing import Any

import bpy

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import render_shot_0608  # noqa: E402

_PREVIEWS: list[Any] = []

# Example thumbnail tints for the staging shots list (thumbnail data, not UI theme).
_THUMBNAILS = {
    "Shot 1": (0.36, 0.42, 0.48),
    "Detail": (0.52, 0.44, 0.34),
    "Hero": (0.32, 0.44, 0.38),
}


def _make_shots_collection(scene: Any) -> list[Any]:
    collection = bpy.data.collections.get("Plinth Shots")
    if collection is None:
        collection = bpy.data.collections.new("Plinth Shots")
        scene.collection.children.link(collection)
    camera = scene.camera
    cameras = []
    if camera is not None:
        for coll in list(camera.users_collection):
            if coll is not collection:
                coll.objects.unlink(camera)
        if collection not in camera.users_collection:
            collection.objects.link(camera)
        cameras.append(camera)
    for name in ("Detail Camera", "Hero Camera"):
        existing = bpy.data.objects.get(name)
        if existing is None:
            data = camera.data.copy() if camera is not None else bpy.data.cameras.new(name)
            data.name = name
            existing = bpy.data.objects.new(name, data)
            existing.location = camera.location if camera is not None else (0.0, 0.0, 0.0)
            collection.objects.link(existing)
        cameras.append(existing)
    return cameras


def configure(scene: Any, module: Any) -> None:
    """Fill the placeholder Shot list with three example shots."""
    cameras = _make_shots_collection(scene)
    group = scene.plinth_staging_shots
    group.plinth_shots.clear()

    examples = (
        {
            "plinth_name": "Shot 1",
            "plinth_camera": cameras[0] if cameras else None,
            "plinth_variant": "Current",
            "plinth_distance": 1.2,
            "plinth_azimuth": math.radians(30.0),
            "plinth_inclination": math.radians(12.0),
            "plinth_twist": 0.0,
            "plinth_lens": 55.0,
            "plinth_shift_x": 0.0,
            "plinth_shift_y": 0.0,
            "plinth_use_dof": True,
            "plinth_fstop": 2.8,
            "plinth_focus_distance": 0.9,
            "plinth_aspect": "16_9",
            "plinth_resolution_x": 1920,
            "plinth_resolution_y": 1080,
            "plinth_resolution_percentage": 100,
            "plinth_lighting_preset": "Studio Softbox",
            "plinth_backdrop_rotation": math.radians(20.0),
            "plinth_exposure": 0.0,
            "plinth_white_balance_temperature": 6500.0,
            "plinth_view_transform": "KHRONOS_PBR_NEUTRAL",
            "plinth_image_style": "None",
        },
        {
            "plinth_name": "Detail",
            "plinth_camera": cameras[1] if len(cameras) > 1 else None,
            "plinth_variant": "Black / Sand",
            "plinth_distance": 0.55,
            "plinth_azimuth": math.radians(-25.0),
            "plinth_inclination": math.radians(22.0),
            "plinth_twist": 0.0,
            "plinth_lens": 85.0,
            "plinth_shift_x": 0.08,
            "plinth_shift_y": 0.0,
            "plinth_use_dof": True,
            "plinth_fstop": 4.0,
            "plinth_focus_distance": 0.45,
            "plinth_aspect": "1_1",
            "plinth_resolution_x": 1400,
            "plinth_resolution_y": 1400,
            "plinth_resolution_percentage": 100,
            "plinth_lighting_preset": "Studio Key",
            "plinth_backdrop_rotation": math.radians(135.0),
            "plinth_exposure": 0.3,
            "plinth_white_balance_temperature": 5600.0,
            "plinth_view_transform": "AGX",
            "plinth_image_style": "Print Soft",
        },
        {
            "plinth_name": "Hero",
            "plinth_camera": cameras[2] if len(cameras) > 2 else None,
            "plinth_variant": "Sage / Orange",
            "plinth_distance": 2.1,
            "plinth_azimuth": math.radians(55.0),
            "plinth_inclination": math.radians(8.0),
            "plinth_twist": 0.0,
            "plinth_lens": 35.0,
            "plinth_shift_x": 0.0,
            "plinth_shift_y": -0.04,
            "plinth_use_dof": False,
            "plinth_fstop": 8.0,
            "plinth_focus_distance": 1.8,
            "plinth_aspect": "16_9",
            "plinth_resolution_x": 2560,
            "plinth_resolution_y": 1440,
            "plinth_resolution_percentage": 100,
            "plinth_lighting_preset": "Studio Overhead",
            "plinth_backdrop_rotation": math.radians(250.0),
            "plinth_exposure": -0.2,
            "plinth_white_balance_temperature": 7000.0,
            "plinth_view_transform": "KHRONOS_PBR_NEUTRAL",
            "plinth_image_style": "None",
        },
    )
    for values in examples:
        shot = group.plinth_shots.add()
        for key, value in values.items():
            setattr(shot, key, value)
    group.plinth_active_index = 0

    # Generate example thumbnails and hand their preview icon ids to the UIList.
    directory = os.path.join(tempfile.gettempdir(), "plinth_staging_previews", "shots")
    paths = {}
    for name, base in _THUMBNAILS.items():
        path = os.path.join(directory, f"{name.lower().replace(' ', '_')}.png")
        render_shot_0608.write_example_png(path, 64, base)
        paths[name] = path
    icons = render_shot_0608.load_preview_icons(paths)
    _PREVIEWS.append(icons)
    module.set_staging_preview_icons(icons)


render_shot_0608.run(
    panel_module_path=str(HERE / "shots.py"),
    tab_context="DATA",
    configure=configure,
    active="camera",
    output_path=str(HERE / "screenshot.png"),
    module_name="plinth_staging_shots",
)
