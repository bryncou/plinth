# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Theme-driven colours, line widths, corner radii and text sizes for overlays.

Stage 01b requirement 3. Everything Plinth draws with ``gpu``/``blf`` (the HUD, the rail and
library card, the Properties panel, part callouts, the Shots and Variants card and gizmo
colours) reads its look from the active theme at draw time, so it matches Blender's own
widgets and still matches when a user picks another Blender theme. This module holds only
theme lookups and derived values: no colour literals live here.
"""

from __future__ import annotations

from typing import Any, cast

Rgba = tuple[float, float, float, float]

# Geometric constants (not colours) shared by the overlay drawing code.
GIZMO_ALPHA = 0.85
GIZMO_ALPHA_HIGHLIGHT = 1.0
GIZMO_BACKDROP_FILL_ALPHA = 0.72
GIZMO_SCALE_BASIS = 14.0
_TRANSPARENT: Rgba = cast(Rgba, tuple(0.0 for _ in range(4)))
BASE_TEXT_SIZE = 11.0
BASE_LINE_WIDTH = 1.0


def _theme() -> Any:
    """Return the active theme, or ``None`` when Blender is unavailable."""
    try:
        import bpy

        return bpy.context.preferences.themes[0]
    except Exception:  # noqa: BLE001
        return None


def _as_rgba(value: Any) -> Rgba:
    """Coerce a Blender colour property to an RGBA tuple (transparent when missing)."""
    try:
        values = [float(component) for component in value]
    except Exception:  # noqa: BLE001
        return _TRANSPARENT
    while len(values) < 3:
        values.append(0.0)
    if len(values) == 3:
        values.append(1.0)
    return (values[0], values[1], values[2], values[3])


def _wcol(name: str, attr: str) -> Rgba:
    """Read ``user_interface.<name>.<attr>`` from the active theme."""
    theme = _theme()
    if theme is None:
        return _TRANSPARENT
    widget = getattr(theme.user_interface, name, None)
    return _as_rgba(getattr(widget, attr, None))


def _space(name: str, attr: str) -> Rgba:
    """Read ``<theme space>.<attr>`` (for example ``view_3d.object_active``)."""
    theme = _theme()
    if theme is None:
        return _TRANSPARENT
    space = getattr(theme, name, None)
    return _as_rgba(getattr(space, attr, None))


def _mix(first: Rgba, second: Rgba, amount: float) -> Rgba:
    """Blend ``first`` toward ``second`` by ``amount`` (0 keeps first, 1 gives second)."""
    amount = max(0.0, min(1.0, amount))
    return (
        first[0] + (second[0] - first[0]) * amount,
        first[1] + (second[1] - first[1]) * amount,
        first[2] + (second[2] - first[2]) * amount,
        first[3] + (second[3] - first[3]) * amount,
    )


def _with_alpha(colour: Rgba, alpha: float) -> Rgba:
    return (colour[0], colour[1], colour[2], max(0.0, min(1.0, alpha)))


# --- Text sizes, line widths and radii (preferences at draw time) ---------------------


def ui_scale() -> float:
    """Blender's UI scale from the user preferences (view and system scales)."""
    try:
        import bpy

        prefs = bpy.context.preferences
        return max(0.5, float(prefs.view.ui_scale) * float(prefs.system.ui_scale))
    except Exception:  # noqa: BLE001
        return 1.0


def text_size(base: float = BASE_TEXT_SIZE) -> float:
    """A blf text size derived from Blender's UI scale."""
    return base * ui_scale()


def line_width(base: float = BASE_LINE_WIDTH) -> float:
    """A line width derived from Blender's UI scale."""
    return base * ui_scale()


def corner_radius() -> float:
    """Widget corner radius from the active theme's widget colours."""
    theme = _theme()
    try:
        radius = float(theme.user_interface.wcol_regular.roundness)
    except Exception:  # noqa: BLE001
        radius = 0.0
    return radius * 6.0 * ui_scale()


def font_id() -> int:
    """Blender's built-in UI font (blf font id 0)."""
    return 0


# --- Panel colours (read from the theme's widget colours) -----------------------------


def panel_background() -> Rgba:
    return _with_alpha(_wcol("wcol_regular", "inner"), 0.98)


def panel_border() -> Rgba:
    return _wcol("wcol_regular", "outline")


def panel_heading() -> Rgba:
    return _wcol("wcol_regular", "text")


def panel_text() -> Rgba:
    return _mix(_wcol("wcol_regular", "text"), _wcol("wcol_regular", "inner"), 0.12)


def panel_muted() -> Rgba:
    return _mix(_wcol("wcol_regular", "text"), _wcol("wcol_regular", "inner"), 0.45)


def panel_tab_active() -> Rgba:
    return _wcol("wcol_tab", "inner")


def panel_tab_underline() -> Rgba:
    return _space("view_3d", "object_active")


def panel_row_background() -> Rgba:
    return _wcol("wcol_menu_item", "inner")


def disabled_text() -> Rgba:
    return _mix(_wcol("wcol_regular", "text"), _wcol("wcol_regular", "inner"), 0.7)


def disabled_border() -> Rgba:
    return _mix(_wcol("wcol_regular", "outline"), _wcol("wcol_regular", "inner"), 0.5)


def inspector_row_background() -> Rgba:
    return _wcol("wcol_box", "inner")


def inspector_slider_fill() -> Rgba:
    return _wcol("wcol_progress", "inner")


def inspector_button() -> Rgba:
    return _wcol("wcol_tool", "inner")


def inspector_button_border() -> Rgba:
    return _wcol("wcol_tool", "outline")


def inspector_swatch_border() -> Rgba:
    return _wcol("wcol_regular", "outline")


def favourite() -> Rgba:
    """Accent colour for toggled-on controls (the theme's progress/selection accent)."""
    return _wcol("wcol_progress", "inner")


def placeholder() -> Rgba:
    """Neutral colour for a missing swatch colour."""
    return _wcol("wcol_regular", "inner")


# --- HUD and overlay colours (Blender's tooltip and viewport overlay look) ------------


def hud_background() -> Rgba:
    """HUD background: the theme's tooltip background, drawn slightly translucent."""
    return _with_alpha(_wcol("wcol_tooltip", "inner"), 0.85)


def hud_text() -> Rgba:
    """HUD text: the theme's tooltip text colour."""
    return _wcol("wcol_tooltip", "text")


def hud_accent() -> Rgba:
    """Accent for the import progress bar and warnings."""
    return _wcol("wcol_progress", "inner")


def callout_background() -> Rgba:
    """Part-callout card background: Blender's own tooltip colours."""
    return _with_alpha(_wcol("wcol_tooltip", "inner"), 0.9)


def callout_text() -> Rgba:
    return _wcol("wcol_tooltip", "text")


def callout_leader() -> Rgba:
    """Thin leader line colour: the theme's selected-object colour."""
    return _space("view_3d", "object_active")


def card_background() -> Rgba:
    """Shots and Variants card background."""
    return _with_alpha(_wcol("wcol_menu_back", "inner"), 0.92)


def card_border() -> Rgba:
    return _wcol("wcol_menu_back", "outline")


# --- Gizmo colours --------------------------------------------------------------------


def gizmo_color() -> Rgba:
    return _wcol("wcol_tool", "text")


def gizmo_color_highlight() -> Rgba:
    return _wcol("wcol_tool", "text_sel")


def gizmo_line_width() -> float:
    return 1.2 * ui_scale()
