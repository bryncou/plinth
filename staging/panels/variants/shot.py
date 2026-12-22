# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Screenshot script for the staging Variants panel (GUI Blender, factory startup).

Run with::

    /Applications/Blender.app/Contents/MacOS/Blender --factory-startup \
        --python staging/panels/variants/shot.py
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

# Example finish swatch colours (asset data, not UI theme colours).
_SWATCHES = {
    "anodised_black": (0.07, 0.07, 0.08),
    "sand": (0.74, 0.68, 0.58),
    "sage": (0.55, 0.62, 0.52),
    "safety_orange": (0.85, 0.38, 0.10),
    "grey": (0.45, 0.46, 0.48),
}

_EXAMPLES = (
    (
        "Black / Sand",
        (
            ("speaker/body", "anodised_black", False),
            ("speaker/accent", "sand", False),
            ("speaker/grille", "anodised_black", True),
        ),
    ),
    (
        "Sage / Orange",
        (
            ("speaker/body", "sage", False),
            ("speaker/accent", "safety_orange", False),
        ),
    ),
    (
        "Black / Grey",
        (
            ("speaker/body", "anodised_black", False),
            ("speaker/accent", "grey", False),
            ("speaker/grille", "grey", False),
        ),
    ),
)


def configure(scene: Any, module: Any) -> None:
    """Fill the placeholder Variant list with three example colourways."""
    group = scene.plinth_staging_variants
    group.plinth_variants.clear()
    for name, assignments in _EXAMPLES:
        variant = group.plinth_variants.add()
        variant.plinth_name = name
        for part_key, finish_ref, hidden in assignments:
            item = variant.plinth_assignments.add()
            item.plinth_part_key = part_key
            item.plinth_finish_ref = finish_ref
            item.plinth_hidden = hidden
        variant.plinth_active_assignment_index = 0
    group.plinth_active_index = 0

    directory = os.path.join(tempfile.gettempdir(), "plinth_staging_previews", "variants")
    paths = {}
    for index, (finish_ref, base) in enumerate(_SWATCHES.items()):
        path = os.path.join(directory, f"swatch_{index}.png")
        render_shot_0608.write_example_png(path, 64, base)
        paths[finish_ref] = path
    icons = render_shot_0608.load_preview_icons(paths)
    _PREVIEWS.append(icons)
    module.set_staging_swatch_icons(icons)


render_shot_0608.run(
    panel_module_path=str(HERE / "variants.py"),
    tab_context="MATERIAL",
    configure=configure,
    active="mesh",
    output_path=str(HERE / "screenshot.png"),
    module_name="plinth_staging_variants",
)
