# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Screenshot script for the Image tab Region render panel prototype (GUI Blender)."""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGING = HERE.parent
for _path in (str(HERE), str(STAGING)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import bpy  # noqa: E402

import region_render  # noqa: E402
import render_shot  # noqa: E402


def setup_examples() -> None:
    """Fill a 1920 x 1080 frame and draw a centred half-size render region."""
    scene = bpy.context.scene
    render = scene.render
    render.resolution_x = 1920
    render.resolution_y = 1080
    render.resolution_percentage = 100
    render.border_min_x = 0.25
    render.border_max_x = 0.75
    render.border_min_y = 0.25
    render.border_max_y = 0.75
    render.use_border = True
    render.use_crop_to_border = True


def main() -> None:
    render_shot.configure()
    region_render.register()
    render_shot.run(
        render_shot.TAB_IMAGE,
        setup=setup_examples,
        output=HERE / "screenshot.png",
    )


main()
