# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Screenshot script for the Update Geometry review prototype (GUI Blender, factory startup).

Run with::

    /Applications/Blender.app/Contents/MacOS/Blender --factory-startup \
        --python staging/panels/update_geometry/shot.py
"""

from __future__ import annotations

import pathlib
import sys
from typing import Any

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import render_shot_0608  # noqa: E402

_EXAMPLES = (
    {
        "plinth_name": "Body",
        "plinth_status": "PROBABLE",
        "plinth_old_key": "speaker/body",
        "plinth_new_key": "speaker/main-body",
        "plinth_detail": "shape 0.84",
        "plinth_locked": True,
    },
    {
        "plinth_name": "Top Cover",
        "plinth_status": "PROBABLE",
        "plinth_old_key": "speaker/top-cover",
        "plinth_new_key": "speaker/cover",
        "plinth_detail": "shape 0.76",
        "plinth_locked": False,
    },
    {
        "plinth_name": "LED Ring",
        "plinth_status": "ADDED",
        "plinth_old_key": "",
        "plinth_new_key": "speaker/led-ring",
        "plinth_detail": "new part",
        "plinth_locked": False,
    },
    {
        "plinth_name": "Grille",
        "plinth_status": "REMOVED",
        "plinth_old_key": "speaker/grille",
        "plinth_new_key": "",
        "plinth_detail": "kept hidden",
        "plinth_locked": False,
    },
)


def configure(scene: Any, _module: Any) -> None:
    """Fill the placeholder dry-run report with example counts and review rows."""
    group = scene.plinth_staging_update
    group.plinth_source_path = "speaker_v2.step"
    group.plinth_count_exact = 14
    group.plinth_count_name = 3
    group.plinth_count_shape = 1
    group.plinth_count_probable = 2
    group.plinth_count_added = 1
    group.plinth_count_removed = 1
    group.plinth_quality = "STANDARD"
    group.plinth_keep_removed = True
    group.plinth_preserve = True
    group.plinth_report.clear()
    for entry in _EXAMPLES:
        part = group.plinth_report.add()
        for key, value in entry.items():
            setattr(part, key, value)
    group.plinth_active_index = 0


render_shot_0608.run(
    panel_module_path=str(HERE / "update_geometry.py"),
    tab_context="SCENE",
    configure=configure,
    active="none",
    output_path=str(HERE / "screenshot.png"),
    module_name="plinth_staging_update",
)
