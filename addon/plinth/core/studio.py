# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure-Python Studio shell rules: template identity, headings, HUD and layout roles."""

from __future__ import annotations

from collections.abc import Sequence

from .compat import BLENDER_OBJECT_LABEL

TEMPLATE_ID = "plinth_studio"
TEMPLATE_VERSION = "1.0.7"
STUDIO_NAME = "Studio"

LIBRARY_TABS: tuple[str, ...] = ("Finishes", "Lighting", "Backdrops", "Textures")
EMPTY_STATE_TEXT = "Nothing here yet"
SHOTS_TITLE = "Shots"
VARIANTS_TITLE = "Variants"

# Live render defaults (see requirement 4 of Stage 01).
ENGINE = "CYCLES"
DENOISER = "OPENIMAGEDENOISE"
VIEW_TRANSFORM = "Khronos PBR Neutral"
EXPOSURE = 0.0
PREVIEW_SAMPLES = 1024
UNIT_SYSTEM = "METRIC"
UNIT_SCALE = 1.0
LENGTH_UNIT = "MILLIMETERS"
BACKDROP_FILE = "studiolights/world/studio.exr"

# Render/view role labels.
ROLE_CENTER = "center"
ROLE_LEFT = "left"
ROLE_RIGHT = "right"
ROLE_BOTTOM = "bottom"


def inspector_heading(object_name: str | None, object_type: str | None) -> str:
    """Return the Inspector heading for the active selection.

    ``None`` (or an empty name) means nothing is selected. Meshes are product parts and lights
    get their own heading; other object types fall back to a neutral object heading.
    """
    if not object_name or not object_type:
        return "Scene"
    if object_type == "MESH":
        return f"Part: {object_name}"
    if object_type == "LIGHT":
        return f"Light: {object_name}"
    return BLENDER_OBJECT_LABEL


def format_ev(exposure: float) -> str:
    """Format a view exposure in photographic EV notation (e.g. ``EV 0.0``)."""
    return f"EV {exposure:.1f}"


def hud_text(ev: float, sample_current: int, sample_max: int, device: str) -> str:
    """Return the single-line viewport HUD: EV, samples and render device."""
    current = max(0, min(int(sample_current), int(sample_max)))
    return f"{format_ev(ev)}  ·  Sample {current}/{int(sample_max)}  ·  {device}"


def hud_status_text(ev: float, device: str) -> str:
    """Return the GPU-drawn part of the HUD (sample progress is Blender's engine info line)."""
    return f"{format_ev(ev)}  ·  {device}"


def version_tuple(version: str) -> tuple[int, ...]:
    """Parse a dotted numeric version. Non-numeric suffixes are ignored."""
    parts: list[int] = []
    for token in version.strip().split("."):
        digits = ""
        for char in token:
            if char.isdigit():
                digits += char
            else:
                break
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def should_update_template(
    installed_version: str | None,
    bundled_version: str,
    *,
    required_files_present: bool,
) -> bool:
    """True when the installed template is missing, incomplete or older than the bundle."""
    if installed_version is None or not required_files_present:
        return True
    return version_tuple(bundled_version) > version_tuple(installed_version)


def assign_viewport_roles(rects: Sequence[tuple[float, float, float, float]]) -> list[str | None]:
    """Classify Studio screen areas as centre, left, right, bottom from their rectangles.

    ``rects`` is ``(x, y, width, height)`` in any consistent coordinate system. The Studio
    layout has four areas: a short bottom strip and three tall areas (left, centre, right).
    If a user has changed the layout to something else every role is ``None``.
    """
    if len(rects) != 4:
        return [None] * len(rects)
    heights = [rect[3] for rect in rects]
    widths = [rect[2] for rect in rects]
    bottom_index = min(range(4), key=lambda index: heights[index])
    tall = [index for index in range(4) if index != bottom_index]
    tall.sort(key=lambda index: rects[index][0])
    left_index, center_index, right_index = tall
    # Sanity check: the bottom strip should span the width and the centre should be the widest.
    widest = max(widths[left_index], widths[center_index], widths[right_index])
    if widths[bottom_index] + 1.0 < widest:
        return [None] * len(rects)
    if widths[center_index] < max(widths[left_index], widths[right_index]):
        return [None] * len(rects)
    roles: list[str | None] = [None] * 4
    roles[left_index] = ROLE_LEFT
    roles[center_index] = ROLE_CENTER
    roles[right_index] = ROLE_RIGHT
    roles[bottom_index] = ROLE_BOTTOM
    return roles


# KeyShot layout (ui-v3): the Project column's Outliner (Scene tree) sits on top on every
# Project tab at a fixed share of the column height; it never collapses. The six Project
# tabs are the first row of the Properties area directly below it.
PROJECT_OUTLINER_FRACTION = 0.30

# The six tabs always show an icon and a text label. At the Studio 1440x900 Project column
# width they do not fit in one row, so they are drawn as two rows of three (never truncated);
# a wider user-resized column falls back to one row of six.
# Render Queue, the seventh tab, has its own row under them.
PROJECT_TAB_ROWS: tuple[tuple[str, ...], ...] = (
    ("SCENE", "MATERIAL", "CAMERA"),
    ("ENVIRONMENT", "LIGHTING", "IMAGE"),
)
PROJECT_TAB_ONE_ROW_MIN_WIDTH_PT = 560.0


def project_tab_rows(width_pt: float) -> tuple[tuple[str, ...], ...]:
    """Return the Project tab rows that fit ``width_pt`` UI points without truncating labels.

    Returns one tuple of all six tabs when the column is wide enough for one row
    (:data:`PROJECT_TAB_ONE_ROW_MIN_WIDTH_PT`), otherwise two rows of three.
    """
    if float(width_pt) >= PROJECT_TAB_ONE_ROW_MIN_WIDTH_PT:
        return (tuple(tab for row in PROJECT_TAB_ROWS for tab in row),)
    return PROJECT_TAB_ROWS
