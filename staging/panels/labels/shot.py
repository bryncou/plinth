# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Screenshot script for the staging Labels panel (GUI Blender, factory startup).

Run with::

    /Applications/Blender.app/Contents/MacOS/Blender --factory-startup \
        --python staging/panels/labels/shot.py
"""

from __future__ import annotations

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

# Example label artwork colours (image data for the thumbnails, not UI theme).
_ARTWORK = {
    "plinth_logo": (0.86, 0.85, 0.80),
    "plinth_serial": (0.42, 0.44, 0.47),
}

_EXAMPLES = (
    {
        "plinth_name": "Brand Mark",
        "plinth_image": "plinth_logo",
        "plinth_projector": "LabelProj.Brand",
        "plinth_placement": "PLANAR",
        "plinth_size_mm": 0.038,
        "plinth_aspect_lock": True,
        "plinth_opacity": 100.0,
        "plinth_gloss": 62.0,
        "plinth_metallic": 35.0,
        "plinth_emboss": 0.12,
        "plinth_tint": (1.0, 1.0, 1.0),
        "plinth_face_mask": "12, 14, 27",
    },
    {
        "plinth_name": "Serial Plate",
        "plinth_image": "plinth_serial",
        "plinth_projector": "LabelProj.Serial",
        "plinth_placement": "CYLINDRICAL",
        "plinth_size_mm": 0.022,
        "plinth_aspect_lock": False,
        "plinth_opacity": 85.0,
        "plinth_gloss": 20.0,
        "plinth_metallic": 0.0,
        "plinth_emboss": 0.05,
        "plinth_tint": (1.0, 1.0, 1.0),
        "plinth_face_mask": "",
    },
    {
        "plinth_name": "Certification",
        "plinth_image": "plinth_logo",
        "plinth_projector": "LabelProj.Cert",
        "plinth_placement": "UV",
        "plinth_size_mm": 0.028,
        "plinth_aspect_lock": True,
        "plinth_opacity": 100.0,
        "plinth_gloss": 45.0,
        "plinth_metallic": 80.0,
        "plinth_emboss": 0.08,
        "plinth_tint": (0.94, 0.82, 0.55),
        "plinth_face_mask": "41",
    },
)


def configure(scene: Any, module: Any) -> None:
    """Fill the placeholder label stack with three example labels and thumbnails."""
    group = scene.plinth_staging_labels
    group.plinth_labels.clear()
    for entry in _EXAMPLES:
        label = group.plinth_labels.add()
        for key, value in entry.items():
            setattr(label, key, value)
    group.plinth_active_index = 0

    directory = os.path.join(tempfile.gettempdir(), "plinth_staging_previews", "labels")
    paths = {}
    for name, base in _ARTWORK.items():
        path = os.path.join(directory, f"{name}.png")
        render_shot_0608.write_example_png(path, 64, base)
        image = bpy.data.images.get(name)
        if image is None:
            image = bpy.data.images.load(path)
            image.name = name
        paths[name] = path
    icons = render_shot_0608.load_preview_icons(paths)
    _PREVIEWS.append(icons)
    module.set_staging_label_icons(icons)


render_shot_0608.run(
    panel_module_path=str(HERE / "labels.py"),
    tab_context="MATERIAL",
    configure=configure,
    active="mesh",
    output_path=str(HERE / "screenshot.png"),
    module_name="plinth_staging_labels",
)
