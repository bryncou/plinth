# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Small Studio screen helpers (no drawing).

Stage 01b removed the painted panels that used to live here; the Studio columns are real
Blender editors now. Only the geometric helpers that other modules and the Stage 01
compatibility probes still use remain.
"""

from __future__ import annotations

from ..core import studio as studio_core


def viewport_areas(screen) -> list:
    """Return the 3D Viewport areas of ``screen``."""
    if screen is None:
        return []
    return [area for area in screen.areas if area.type == "VIEW_3D"]


def area_role(screen, area) -> str | None:
    """Return the role of a Studio viewport area.

    The Stage 01b Studio screen has exactly one 3D Viewport (the centre image). Legacy
    four-viewport screens keep the old centre/left/right/bottom classification.
    """
    areas = viewport_areas(screen)
    if area is None or area not in areas:
        return None
    if len(areas) == 1:
        return studio_core.ROLE_CENTER
    rects = [(item.x, item.y, item.width, item.height) for item in areas]
    if len(areas) == 4 and any(rect[2] <= 0 or rect[3] <= 0 for rect in rects):
        # Headless/background screens can have zero-sized geometry; the saved legacy order is
        # [centre, bottom, left, right] from the Stage 01 tools/make_startup.py.
        return (
            studio_core.ROLE_CENTER,
            studio_core.ROLE_BOTTOM,
            studio_core.ROLE_LEFT,
            studio_core.ROLE_RIGHT,
        )[areas.index(area)]
    roles = studio_core.assign_viewport_roles(rects)
    return roles[areas.index(area)]


def ui_scale(context) -> float:
    """Approximate UI scale (2 on Retina macOS, 1 on most Windows/Linux displays)."""
    try:
        screen = context.screen
        window = context.window
        width = max((area.width for area in screen.areas), default=0)
        if window is not None and window.width > 0 and width > 0:
            return max(1.0, width / float(window.width))
    except Exception:  # noqa: BLE001
        pass
    return 1.0


def scene_tree_objects(scene) -> list:
    """Return every object in the scene tree, regardless of Blender object type."""
    if scene is None:
        return []
    try:
        return sorted(scene.objects, key=lambda obj: obj.name)
    except Exception:  # noqa: BLE001
        return []