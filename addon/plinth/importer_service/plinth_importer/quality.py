# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Quality presets for mesh deflection (Stage 02).

Relative deflection is multiplied by the part's largest bounding-box dimension in metres.
The angular deflection is the maximum angle between adjacent mesh facets in degrees.
All worker geometry and sidecar values are in metres; only CLI override options use
millimetres / degrees at the user boundary.
"""

from __future__ import annotations

import math

# preset name -> (relative linear deflection, angular deflection in degrees)
QUALITY_PRESETS: dict[str, tuple[float, float]] = {
    "draft": (0.005, 20.0),
    "standard": (0.001, 10.0),
    "high": (0.0003, 5.0),
    "ultra": (0.0001, 3.0),
}
DEFAULT_QUALITY = "standard"
MAX_ANGULAR_DEG = 90.0
MIN_LINEAR_M = 1e-7


def preset_values(preset: str) -> tuple[float, float]:
    """Return ``(relative_deflection, angular_deg)`` for a preset name."""
    try:
        return QUALITY_PRESETS[preset]
    except KeyError as exc:
        raise ValueError(
            f"unknown quality preset {preset!r}; choose one of {', '.join(QUALITY_PRESETS)}"
        ) from exc


def deflection_for_part(
    bbox_size_m: tuple[float, float, float],
    preset: str = DEFAULT_QUALITY,
    *,
    linear_mm: float | None = None,
    angular_deg: float | None = None,
) -> tuple[float, float]:
    """Return ``(linear_deflection_m, angular_deflection_rad)`` for one part.

    ``linear_mm`` and ``angular_deg`` override the preset when given (the CLI
    ``--linear-mm`` / ``--angular-deg`` advanced options).  A relative preset
    scales by the part's largest bounding-box extent so small and large parts
    get the same visual quality.
    """
    relative, preset_angle = preset_values(preset)
    if linear_mm is not None:
        linear_m = max(float(linear_mm) / 1000.0, MIN_LINEAR_M)
    else:
        size = max((abs(float(value)) for value in bbox_size_m), default=0.0)
        if size <= 0.0:
            size = 1.0
        linear_m = max(size * relative, MIN_LINEAR_M)
    angle_deg = float(preset_angle if angular_deg is None else angular_deg)
    if angle_deg <= 0.0:
        raise ValueError("angular deflection must be positive")
    angle_deg = min(angle_deg, MAX_ANGULAR_DEG)
    return linear_m, math.radians(angle_deg)


def angular_deg_for_part(
    preset: str = DEFAULT_QUALITY, *, angular_deg: float | None = None
) -> float:
    """Return the effective angular deflection in degrees (for sidecar reporting)."""
    _relative, preset_angle = preset_values(preset)
    angle = float(preset_angle if angular_deg is None else angular_deg)
    return min(max(angle, 0.0001), MAX_ANGULAR_DEG)
