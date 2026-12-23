# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Image styles and output sizes: naming, snapshots and size maths (no ``bpy``).

An image style is a named copy of the image settings. The active style is the scene itself;
the others are kept as JSON next to it, so stock Blender always renders the active style.
"""

from __future__ import annotations

import json
from collections.abc import Collection, Mapping
from typing import Any

MODE_BASIC = "BASIC"
MODE_PHOTOGRAPHIC = "PHOTOGRAPHIC"

DEFAULT_STYLE_NAME = "Default"
NEW_STYLE_NAME = "Image Style"

# One-click looks. Each adds a new image style; anything not listed stays at its default.
# Control keys are Plinth Image group inputs (see core.image_rig.IMAGE_CONTROLS) and every
# section a look uses also switches its <section>_on control to 1. "exposure" is added to the
# exposure the lighting set.
LOOKS: dict[str, dict[str, Any]] = {
    "crisp_catalogue": {
        "name": "Crisp Catalogue",
        "exposure": 0.0,
        "view": {},
        "controls": {
            "contrast": 0.15,
            "contrast_on": 1.0,
            "vibrance": 0.15,
            "vibrance_on": 1.0,
        },
    },
    "soft_airy": {
        "name": "Soft and Airy",
        "exposure": 0.2,
        "view": {},
        "controls": {
            "contrast": -0.25,
            "contrast_on": 1.0,
            "saturation": -0.1,
            "saturation_on": 1.0,
            "bloom_intensity": 0.35,
            "bloom_radius": 0.7,
            "bloom_threshold": 0.9,
            "bloom_on": 1.0,
        },
    },
    "rich_colour": {
        "name": "Rich Colour",
        "exposure": -0.1,
        "view": {},
        "controls": {
            "contrast": 0.12,
            "contrast_on": 1.0,
            "saturation": 0.12,
            "saturation_on": 1.0,
            "vibrance": 0.3,
            "vibrance_on": 1.0,
        },
    },
    "dramatic": {
        "name": "Dramatic",
        "exposure": -0.35,
        "view": {},
        "controls": {
            "contrast": 0.45,
            "contrast_on": 1.0,
            "vignette_strength": 0.65,
            "vignette_size": 0.35,
            "vignette_on": 1.0,
        },
    },
    "warm_film": {
        "name": "Warm Film",
        "exposure": 0.0,
        "view": {
            "use_white_balance": True,
            "white_balance_temperature": 7400.0,
            "white_balance_tint": 10.0,
        },
        "controls": {
            "contrast": -0.1,
            "contrast_on": 1.0,
            "saturation": -0.15,
            "saturation_on": 1.0,
            "vignette_strength": 0.35,
            "vignette_size": 0.45,
            "vignette_on": 1.0,
            "aberration": 0.12,
            "aberration_on": 1.0,
        },
    },
    "cool_clean": {
        "name": "Cool and Clean",
        "exposure": 0.0,
        "view": {
            "use_white_balance": True,
            "white_balance_temperature": 6200.0,
            "white_balance_tint": 10.0,
        },
        "controls": {
            "contrast": 0.15,
            "contrast_on": 1.0,
            "saturation": -0.1,
            "saturation_on": 1.0,
        },
    },
    "black_white": {
        "name": "Black and White",
        "exposure": -0.3,
        "view": {},
        "controls": {
            "contrast": 0.15,
            "contrast_on": 1.0,
            "saturation": -1.0,
            "saturation_on": 1.0,
        },
    },
}

SIZE_MIN = 4
SIZE_MAX = 65536

# Label, width, height; None is a separator line.
SIZE_PRESETS: tuple[tuple[str, int, int] | None, ...] = (
    ("HD, 16:9", 1920, 1080),
    ("4K, 16:9", 3840, 2160),
    ("Photo, 3:2", 3000, 2000),
    ("Classic, 4:3", 1600, 1200),
    None,
    ("Square", 1080, 1080),
    ("Large square", 2048, 2048),
    ("Portrait, 4:5", 1080, 1350),
    ("Phone, 9:16", 1080, 1920),
    None,
    ("A4 landscape, 300 dpi", 3508, 2480),
    ("A4 portrait, 300 dpi", 2480, 3508),
    ("A3 landscape, 300 dpi", 4961, 3508),
)


def unique_name(wanted: str, taken: Collection[str], fallback: str = NEW_STYLE_NAME) -> str:
    """``wanted``, with the first free number after it when it is taken."""
    base = wanted.strip() or fallback
    if base not in taken:
        return base
    stem, _space, tail = base.rpartition(" ")
    if stem and tail.isdigit():
        base = stem
    number = 2
    while f"{base} {number}" in taken:
        number += 1
    return f"{base} {number}"


def dump_look(look: Mapping[str, Any]) -> str:
    return json.dumps(look, sort_keys=True)


def load_look(text: str) -> dict[str, Any]:
    """The stored settings, or an empty dict when the text isn't one of ours."""
    try:
        look = json.loads(text)
    except (TypeError, ValueError):
        return {}
    return look if isinstance(look, dict) else {}


def clamp_size(value: float) -> int:
    return max(SIZE_MIN, min(SIZE_MAX, int(round(value))))


def aspect_of(width: int, height: int, remembered: float = 0.0) -> float:
    """Width over height, using the remembered ratio while it still gives this size.

    Rounding to whole pixels loses a little of the ratio on every change, so dragging a linked
    size down and up again would otherwise end at another shape.
    """
    if remembered > 0.0 and (
        abs(height * remembered - width) <= max(1.0, remembered)
        and abs(width / remembered - height) <= max(1.0, 1.0 / remembered)
    ):
        return remembered
    return float(width) / float(max(1, height))
