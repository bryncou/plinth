# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Temporary Stage 01 UI colours for the GPU-drawn shell and HUD.

Stage 01b replaces this module with ``ui/tokens.py`` and the real Workbench theme. Nothing
else in Stage 01 hard-codes a UI colour: native top-bar controls use Blender's theme, all
GPU/blf drawing and gizmo colours come from here.
"""

from __future__ import annotations

Color = tuple[float, float, float, float]

PANEL_BACKGROUND: Color = (0.095, 0.098, 0.108, 0.98)
PANEL_BORDER: Color = (0.22, 0.23, 0.26, 0.9)
PANEL_HEADING: Color = (0.88, 0.89, 0.92, 1.0)
PANEL_TEXT: Color = (0.72, 0.74, 0.79, 1.0)
PANEL_MUTED: Color = (0.48, 0.50, 0.56, 1.0)
PANEL_TAB_ACTIVE: Color = (0.20, 0.22, 0.27, 1.0)
PANEL_TAB_UNDERLINE: Color = (0.36, 0.40, 0.48, 1.0)
PANEL_ROW_BACKGROUND: Color = (0.14, 0.15, 0.18, 0.9)
DISABLED_TEXT: Color = (0.36, 0.38, 0.42, 1.0)
DISABLED_BORDER: Color = (0.27, 0.29, 0.33, 1.0)

INSPECTOR_ROW_BACKGROUND: Color = (0.13, 0.14, 0.17, 0.95)
INSPECTOR_SLIDER_FILL: Color = (0.23, 0.29, 0.39, 1.0)
INSPECTOR_BUTTON: Color = (0.17, 0.19, 0.23, 1.0)
INSPECTOR_BUTTON_BORDER: Color = (0.32, 0.35, 0.42, 1.0)
INSPECTOR_SWATCH_BORDER: Color = (0.38, 0.41, 0.47, 1.0)

HUD_BACKGROUND: Color = (0.055, 0.060, 0.070, 0.78)
HUD_TEXT: Color = (0.92, 0.93, 0.95, 1.0)

GIZMO_COLOR: Color = (0.78, 0.80, 0.85, 1.0)
GIZMO_ALPHA: float = 0.85
GIZMO_BACKDROP_FILL_ALPHA: float = 0.72
GIZMO_COLOR_HIGHLIGHT: Color = (1.0, 1.0, 1.0, 1.0)
GIZMO_ALPHA_HIGHLIGHT: float = 1.0
GIZMO_LINE_WIDTH: float = 1.2
GIZMO_SCALE_BASIS: float = 14.0
