# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Screenshot script for the Environment panel prototype (GUI Blender)."""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGING = HERE.parent
for _path in (str(HERE), str(STAGING)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import bpy  # noqa: E402

import environment  # noqa: E402
import render_shot  # noqa: E402


def _example_image(name: str, width: int, height: int) -> bpy.types.Image:
    image = bpy.data.images.get(name)
    if image is None:
        image = bpy.data.images.new(name, width=width, height=height)
    return image


def setup_examples() -> None:
    """Create a few environments and set representative control values."""
    scene = bpy.context.scene
    worlds = [scene.world] if scene.world is not None else []
    for name in ("Studio Soft", "Courtyard", "Sunset"):
        world = bpy.data.worlds.get(name)
        if world is None:
            world = bpy.data.worlds.new(name)
        worlds.append(world)
    active = bpy.data.worlds.get("Studio Soft") or worlds[-1]
    scene.world = active

    env = scene.plinth_staging_environment
    env.plinth_active_index = list(bpy.data.worlds).index(active)
    env.plinth_hdri_image = _example_image("Soft.exr", 1024, 512)
    env.plinth_backplate_image = _example_image("Warm.png", 1024, 1024)

    env.plinth_brightness_ev = 1.5
    env.plinth_contrast = 60.0
    env.plinth_size_mm = 3000.0
    env.plinth_height_mm = -120.0
    env.plinth_rotation_deg = 120.0
    env.plinth_background_mode = environment.BACKGROUND_BACKPLATE
    env.plinth_shadows = True
    env.plinth_occlusion = 60.0
    env.plinth_reflections = 40.0
    env.plinth_flatten_ground = True
    env.plinth_ground_size = 125.0


def main() -> None:
    render_shot.configure()
    environment.register()
    render_shot.run(
        render_shot.TAB_ENVIRONMENT,
        setup=setup_examples,
        pin="world",
        output=HERE / "screenshot.png",
    )


main()
