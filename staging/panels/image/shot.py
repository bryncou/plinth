# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Screenshot script for the Image panel prototype (GUI Blender).

The Output tab holds Blender's own format panel, the Curve panel (shortcuts,
Reset, Response curve and Blender's curve widget) and the Plinth Image
sections.  The shot joins the Outliner into the Properties editor
(``join_outliner=True``) so that the whole tab fits at once; the real Studio
column scrolls instead.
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

import image  # noqa: E402
import render_shot  # noqa: E402


def setup_examples() -> None:
    """Set representative Image tab values on the placeholder group."""
    scene = bpy.context.scene
    view = scene.view_settings
    view.view_transform = "AgX"
    try:
        view.look = "None"
    except Exception:  # noqa: BLE001 - the default look is fine if the name differs
        pass
    view.use_curve_mapping = True

    props = scene.plinth_staging_image
    # Curve shortcuts: a gentle S-curve with lifted shadows and held highlights.
    props.plinth_curve_shadows = 15.0
    props.plinth_curve_midtones = 8.0
    props.plinth_curve_lights = -5.0
    props.plinth_curve_whites = -12.0
    props.plinth_curve_highlights = -20.0
    props.plinth_response_curve = image.RESPONSE_LOW_CONTRAST

    # Plinth Image sections.
    props.plinth_use_contrast = True
    props.plinth_contrast = 25.0
    props.plinth_use_saturation = True
    props.plinth_saturation = 120.0
    props.plinth_use_vibrance = True
    props.plinth_vibrance = 30.0
    props.plinth_use_denoise_blend = True
    props.plinth_denoise_blend = 50.0
    props.plinth_use_bloom = True
    props.plinth_bloom_intensity = 60.0
    props.plinth_bloom_radius = 40.0
    props.plinth_bloom_threshold = 85.0


def main() -> None:
    render_shot.configure()
    image.register()
    render_shot.run(
        render_shot.TAB_IMAGE,
        setup=setup_examples,
        output=HERE / "screenshot.png",
        join_outliner=True,
    )


main()
