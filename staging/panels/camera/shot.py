# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Screenshot script for the Camera panel prototype (GUI Blender)."""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGING = HERE.parent
for _path in (str(HERE), str(STAGING)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import bpy  # noqa: E402

import camera  # noqa: E402
import render_shot  # noqa: E402


def _cameras_collection(scene: bpy.types.Scene) -> bpy.types.Collection:
    collection = bpy.data.collections.get("Cameras")
    if collection is None:
        collection = bpy.data.collections.new("Cameras")
    if collection.name not in scene.collection.children:
        scene.collection.children.link(collection)
    return collection


def _camera_object(
    collection: bpy.types.Collection,
    name: str,
    lens: float,
    location: tuple[float, float, float],
) -> bpy.types.Object:
    data = bpy.data.cameras.get(name) or bpy.data.cameras.new(name)
    data.lens = lens
    obj = bpy.data.objects.get(name)
    if obj is None:
        obj = bpy.data.objects.new(name, data)
    else:
        obj.data = data
    if obj.name not in collection.objects:
        collection.objects.link(obj)
    obj.location = location
    return obj


def setup_examples() -> None:
    """Create Free Camera, Camera 1 (locked, active) and Camera 2."""
    scene = bpy.context.scene
    # Drop the factory camera so the list shows only the example cameras.
    default = bpy.data.objects.get("Camera")
    if default is not None and default.type == "CAMERA":
        bpy.data.objects.remove(default, do_unlink=True)
    default_data = bpy.data.cameras.get("Camera")
    if default_data is not None and default_data.users == 0:
        bpy.data.cameras.remove(default_data)

    collection = _cameras_collection(scene)
    _camera_object(collection, camera.FREE_CAMERA_NAME, 50.0, (0.0, -0.55, 0.28))
    hero = _camera_object(collection, "Camera 1", 65.0, (0.35, -0.52, 0.24))
    _camera_object(collection, "Camera 2", 35.0, (-0.48, -0.36, 0.34))

    props = scene.plinth_staging_camera
    scene.camera = hero
    props.plinth_active_index = list(bpy.data.cameras).index(hero.data)
    props.plinth_camera_locked = True
    props.plinth_distance_mm = 420.0
    props.plinth_azimuth_deg = -30.0
    props.plinth_inclination_deg = 22.0
    props.plinth_twist_deg = 4.0
    props.plinth_stay_above_ground = True


def main() -> None:
    render_shot.configure()
    camera.register()
    render_shot.run(
        render_shot.TAB_CAMERA,
        setup=setup_examples,
        pin="camera",
        output=HERE / "screenshot.png",
    )


main()
