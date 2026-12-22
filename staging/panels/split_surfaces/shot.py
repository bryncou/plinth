# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Screenshot script for the Split Surfaces part menu and split-mode panel.

Run with::

    /Applications/Blender.app/Contents/MacOS/Blender --factory-startup \
        --python staging/panels/split_surfaces/shot.py

Saves ``screenshot_split_mode.png`` (Object tab split-mode panel) and ``screenshot.png``
(the ``PLINTH_MT_part_context`` menu opened over the 3D Viewport via ``wm.call_menu``).
"""

from __future__ import annotations

import pathlib
import sys
from typing import Any

import bpy

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import render_shot_0608  # noqa: E402


def configure(scene: Any, _module: Any) -> None:
    """Name the example part and switch split mode on so the panel is visible."""
    part = next((obj for obj in scene.objects if obj.type == "MESH"), None)
    if part is not None:
        part.name = "Speaker Body"
        part.data.name = "Speaker Body"
        part["plinth_part_key"] = "speaker/body"
        part["plinth_brep_path"] = "//cad/speaker_body.step"
    group = scene.plinth_staging_split
    group.plinth_target_part = "Speaker Body"
    group.plinth_split_active = True
    group.plinth_selected_faces = 3
    group.plinth_retessellate_quality = "STANDARD"


render_shot_0608.run(
    panel_module_path=str(HERE / "split_surfaces.py"),
    tab_context="OBJECT",
    configure=configure,
    active="mesh",
    output_path=str(HERE / "screenshot_split_mode.png"),
    module_name="plinth_staging_split",
    menu_shot=("PLINTH_MT_part_context", str(HERE / "screenshot.png")),
)
