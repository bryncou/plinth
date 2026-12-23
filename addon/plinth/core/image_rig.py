# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Image controls backend rules: curve shortcuts, response curves, Plinth Image (Stage 05b).

Every control here is a front end for ordinary Blender data:

* **Curve shortcuts** (Shadows, Midtones, Lights, Whites, Highlights) move five fixed-x
  points on the composite curve (``view_settings.curve_mapping.curves[3]``). The stored
  state is the curve itself; the slider values are derived from the points.
* **Response curve** (Linear, Low contrast, High contrast) maps to ``view_settings.look``
  when the view transform exposes a matching contrast look, and to a curve preset on the
  same composite curve otherwise.
* **Plinth Image** is a compositor node group chained after the LightMix tree with Contrast,
  Saturation, Vibrance, Denoise blend, Bloom, Chromatic aberration and Vignette sections,
  each with an on/off input.

Pure Python only (no ``bpy``): the maths and specs are unit-tested without Blender.
``addon/plinth/ui/image_rig.py`` writes the Blender data.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

# ---------------------------------------------------------------------------
# Curve shortcuts

CURVE_SHORTCUT_KEYS: tuple[str, ...] = (
    "shadows",
    "midtones",
    "lights",
    "whites",
    "highlights",
)
CURVE_SHORTCUT_LABELS: dict[str, str] = {
    "shadows": "Shadows",
    "midtones": "Midtones",
    "lights": "Lights",
    "whites": "Whites",
    "highlights": "Highlights",
}
# Fixed x positions (ascending, display-referred 0..1) of the five shortcut points.
CURVE_SHORTCUT_X: dict[str, float] = {
    "shadows": 0.10,
    "midtones": 0.30,
    "lights": 0.50,
    "whites": 0.75,
    "highlights": 0.90,
}
CURVE_SHORTCUT_MIN = -1.0
CURVE_SHORTCUT_MAX = 1.0
CURVE_SHORTCUT_STEP = 0.01
# Vertical movement (in curve units) at a slider value of +1 or -1.
CURVE_SHORTCUT_AMPLITUDE = 0.25
CURVE_Y_MIN = 0.002
CURVE_Y_MAX = 0.998
CURVE_POINT_TOLERANCE = 1.0e-3

CURVE_DEFAULT_POINTS: tuple[tuple[float, float], ...] = ((0.0, 0.0), (1.0, 1.0))


def clamp_curve_shortcut(value: float) -> float:
    """Clamp one curve-shortcut slider value to -1..1."""
    return max(CURVE_SHORTCUT_MIN, min(CURVE_SHORTCUT_MAX, float(value)))


def shortcut_amplitude(key: str) -> float:
    """Vertical travel of one shortcut point at slider +1/-1, kept inside the curve."""
    x = CURVE_SHORTCUT_X[str(key)]
    return max(0.0, min(CURVE_SHORTCUT_AMPLITUDE, x - CURVE_Y_MIN, CURVE_Y_MAX - x))


def shortcut_points(values: Mapping[str, float] | None = None) -> list[tuple[float, float]]:
    """Return the composite-curve points for five curve-shortcut slider values.

    The two endpoints stay at (0, 0) and (1, 1); each shortcut moves its fixed-x point
    vertically by ``value * shortcut_amplitude(key)`` so every value stays inside 0..1.
    """
    slider = dict(values or {})
    points: list[tuple[float, float]] = [(0.0, 0.0)]
    for key in CURVE_SHORTCUT_KEYS:
        x = CURVE_SHORTCUT_X[key]
        value = clamp_curve_shortcut(float(slider.get(key, 0.0)))
        y = x + value * shortcut_amplitude(key)
        points.append((x, max(CURVE_Y_MIN, min(CURVE_Y_MAX, y))))
    points.append((1.0, 1.0))
    return points


def shortcut_values(points: Sequence[tuple[float, float]]) -> dict[str, float]:
    """Derive the five curve-shortcut slider values from composite-curve points."""
    values: dict[str, float] = {}
    for key in CURVE_SHORTCUT_KEYS:
        x = CURVE_SHORTCUT_X[key]
        found: tuple[float, float] | None = None
        for px, py in points:
            if abs(float(px) - x) <= CURVE_POINT_TOLERANCE:
                found = (float(px), float(py))
                break
        if found is None:
            values[key] = 0.0
        else:
            amplitude = shortcut_amplitude(key)
            values[key] = (
                0.0
                if amplitude <= 0.0
                else clamp_curve_shortcut((found[1] - x) / amplitude)
            )
    return values


def points_close(
    first: Sequence[tuple[float, float]],
    second: Sequence[tuple[float, float]],
    *,
    tolerance: float = 1.0e-4,
) -> bool:
    """True when two point lists have the same points (order-insensitive tolerance)."""
    if len(first) != len(second):
        return False
    remaining = [(float(x), float(y)) for x, y in second]
    for x, y in first:
        target = (float(x), float(y))
        for index, other in enumerate(remaining):
            if abs(other[0] - target[0]) <= tolerance and abs(other[1] - target[1]) <= tolerance:
                remaining.pop(index)
                break
        else:
            return False
    return not remaining


# ---------------------------------------------------------------------------
# Response curve

RESPONSE_LINEAR = "linear"
RESPONSE_LOW_CONTRAST = "low_contrast"
RESPONSE_HIGH_CONTRAST = "high_contrast"
RESPONSE_CURVES: tuple[str, ...] = (
    RESPONSE_LINEAR,
    RESPONSE_LOW_CONTRAST,
    RESPONSE_HIGH_CONTRAST,
)
RESPONSE_LABELS: dict[str, str] = {
    RESPONSE_LINEAR: "Linear",
    RESPONSE_LOW_CONTRAST: "Low contrast",
    RESPONSE_HIGH_CONTRAST: "High contrast",
}

# Curve presets used when the view transform has no matching contrast look.
RESPONSE_CURVE_POINTS: dict[str, tuple[tuple[float, float], ...]] = {
    RESPONSE_LINEAR: ((0.0, 0.0), (1.0, 1.0)),
    RESPONSE_LOW_CONTRAST: (
        (0.0, 0.0),
        (0.25, 0.31),
        (0.5, 0.5),
        (0.75, 0.69),
        (1.0, 1.0),
    ),
    RESPONSE_HIGH_CONTRAST: (
        (0.0, 0.0),
        (0.25, 0.19),
        (0.5, 0.5),
        (0.75, 0.81),
        (1.0, 1.0),
    ),
}

# Look names to try, in order, for each response choice. AgX prefixes its contrast looks
# with "AgX - "; Standard, Khronos PBR Neutral and Filmic use the bare names.
RESPONSE_LOOK_CANDIDATES: dict[str, tuple[str, ...]] = {
    RESPONSE_LINEAR: ("None",),
    RESPONSE_LOW_CONTRAST: ("AgX - Low Contrast", "Low Contrast"),
    RESPONSE_HIGH_CONTRAST: ("AgX - High Contrast", "High Contrast"),
}


def normalize_response(choice: str) -> str:
    """Return a valid response-curve id or raise ``ValueError``."""
    text = str(choice or "").strip().lower()
    if text not in RESPONSE_CURVES:
        raise ValueError(f"unknown response curve {choice!r}")
    return text


def response_curve_points(choice: str) -> list[tuple[float, float]]:
    """Return the composite-curve points for a response-curve preset."""
    return [
        (float(x), float(y)) for x, y in RESPONSE_CURVE_POINTS[normalize_response(choice)]
    ]


def look_candidates(choice: str) -> tuple[str, ...]:
    """Return the look names to try for a response curve, in preference order."""
    return RESPONSE_LOOK_CANDIDATES[normalize_response(choice)]


def response_curve_preset_of(points: Sequence[tuple[float, float]]) -> str | None:
    """Return the response-curve preset that matches ``points``, or ``None``."""
    for choice in RESPONSE_CURVES:
        if points_close(points, RESPONSE_CURVE_POINTS[choice]):
            return choice
    return None



# ---------------------------------------------------------------------------
# Plinth Image compositor group

IMAGE_GROUP_NAME = "Plinth Image"
IMAGE_NODE_NAME = "Plinth Image"
IMAGE_TREE_NAME = "PLINTH Image"
GROUP_INPUT_IMAGE = "Image"
GROUP_INPUT_NOISY = "Noisy Image"
GROUP_OUTPUT_IMAGE = "Image"
KEY_RESPONSE_CURVE = "plinth_response_curve"
KEY_IMAGE_GROUP = "plinth_image_group"
# Bumped whenever the group's internal wiring changes, so a saved file's older group is
# rebuilt in place the next time a control is written.
KEY_IMAGE_VERSION = "plinth_image_version"
IMAGE_GROUP_VERSION = 2

# Linear contrast pivots around mid-grey (Rec.709 diffuse white is 1.0, mid-grey 0.18).
CONTRAST_PIVOT = 0.18
BLOOM_TYPE = "Bloom"
BLOOM_QUALITY = "High"
# Lens Distortion's Dispersion at a chromatic aberration of 1: strong but still readable.
ABERRATION_DISPERSION = 0.2
# Distance from the image centre (1.0 is a corner) where the vignette starts, at sizes 0 and 1.
VIGNETTE_START_MIN = 0.0
VIGNETTE_START_MAX = 0.9


@dataclass(frozen=True)
class ImageControl:
    """One Plinth Image group input (stored as a native group node input value)."""

    key: str
    label: str
    default: float
    minimum: float
    maximum: float
    step: float
    section: str


IMAGE_CONTROLS: tuple[ImageControl, ...] = (
    ImageControl("contrast", "Contrast", 0.0, -1.0, 1.0, 0.01, "contrast"),
    ImageControl("contrast_on", "Contrast on", 0.0, 0.0, 1.0, 1.0, "contrast"),
    ImageControl("saturation", "Saturation", 0.0, -1.0, 1.0, 0.01, "saturation"),
    ImageControl("saturation_on", "Saturation on", 0.0, 0.0, 1.0, 1.0, "saturation"),
    ImageControl("vibrance", "Vibrance", 0.0, -1.0, 1.0, 0.01, "vibrance"),
    ImageControl("vibrance_on", "Vibrance on", 0.0, 0.0, 1.0, 1.0, "vibrance"),
    ImageControl("denoise_blend", "Denoise blend", 0.0, 0.0, 1.0, 0.01, "denoise"),
    ImageControl("denoise_on", "Denoise on", 0.0, 0.0, 1.0, 1.0, "denoise"),
    ImageControl("bloom_intensity", "Bloom intensity", 1.0, 0.0, 2.0, 0.01, "bloom"),
    ImageControl("bloom_radius", "Bloom radius", 0.5, 0.0, 1.0, 0.01, "bloom"),
    ImageControl("bloom_threshold", "Bloom threshold", 1.0, 0.0, 10.0, 0.01, "bloom"),
    ImageControl("bloom_on", "Bloom on", 0.0, 0.0, 1.0, 1.0, "bloom"),
    ImageControl("vignette_strength", "Vignette strength", 0.5, 0.0, 1.0, 0.01, "vignette"),
    ImageControl("vignette_size", "Vignette size", 0.5, 0.0, 1.0, 0.01, "vignette"),
    ImageControl("vignette_on", "Vignette on", 0.0, 0.0, 1.0, 1.0, "vignette"),
    ImageControl("aberration", "Chromatic aberration", 0.25, 0.0, 1.0, 0.01, "aberration"),
    ImageControl("aberration_on", "Chromatic aberration on", 0.0, 0.0, 1.0, 1.0, "aberration"),
)
IMAGE_CONTROL_BY_KEY: dict[str, ImageControl] = {
    control.key: control for control in IMAGE_CONTROLS
}
IMAGE_SECTIONS: tuple[tuple[str, str, str], ...] = (
    ("contrast", "Contrast", "contrast_on"),
    ("saturation", "Saturation", "saturation_on"),
    ("vibrance", "Vibrance", "vibrance_on"),
    ("denoise", "Denoise blend", "denoise_on"),
    ("bloom", "Bloom", "bloom_on"),
    ("vignette", "Vignette", "vignette_on"),
    ("aberration", "Chromatic aberration", "aberration_on"),
)
IMAGE_SECTION_ON_KEY: dict[str, str] = {name: on_key for name, _label, on_key in IMAGE_SECTIONS}
IMAGE_SECTION_BY_ON_KEY: dict[str, str] = {
    on_key: name for name, _label, on_key in IMAGE_SECTIONS
}


def default_image_controls() -> dict[str, float]:
    """Return every Plinth Image control at its identity default."""
    return {control.key: float(control.default) for control in IMAGE_CONTROLS}


def clamp_image_control(key: str, value: float) -> float:
    """Clamp one Plinth Image control value; raises ``KeyError`` for unknown keys."""
    control = IMAGE_CONTROL_BY_KEY[str(key)]
    return max(control.minimum, min(control.maximum, float(value)))


def section_for_control(key: str) -> str:
    """Return the section name of one control, such as ``contrast``."""
    return IMAGE_CONTROL_BY_KEY[str(key)].section


def contrast_slope(contrast: float) -> float:
    """Linear contrast multiplier around the pivot: 2 ** contrast (0.5..2.0)."""
    value = max(-1.0, min(1.0, float(contrast)))
    return 2.0 ** value


def contrast_offset(contrast: float) -> float:
    """ASC-CDL offset that keeps the pivot fixed: pivot * (1 - slope)."""
    return CONTRAST_PIVOT * (1.0 - contrast_slope(contrast))


def saturation_value(saturation: float) -> float:
    """Hue/Saturation node Saturation value (1.0 is identity, 0..2 range)."""
    value = max(-1.0, min(1.0, float(saturation)))
    return max(0.0, 1.0 + value)


def inv_weight(saturation: float) -> float:
    """Vibrance weight ``1 - current saturation`` (clamped 0..1)."""
    return 1.0 - max(0.0, min(1.0, float(saturation)))


def vibrance_factor(vibrance: float, saturation: float) -> float:
    """Saturation multiplier for one pixel's current saturation.

    Approximates vibrance as a saturation boost weighted by ``1 - current saturation`` so
    pale colours move more than already vivid ones.
    """
    current = max(0.0, min(1.0, float(saturation)))
    amount = max(-1.0, min(1.0, float(vibrance))) * inv_weight(current)
    return max(0.0, 1.0 + amount)


def bloom_parameters(
    intensity: float, radius: float, threshold: float
) -> tuple[float, float, float]:
    """Return clamped ``(strength, size, threshold)`` for the compositor Glare node."""
    return (
        max(0.0, min(2.0, float(intensity))),
        max(0.0, min(1.0, float(radius))),
        max(0.0, min(10.0, float(threshold))),
    )


def vignette_start(size: float) -> float:
    """Distance from the centre where darkening starts; a larger size keeps more clear."""
    amount = max(0.0, min(1.0, float(size)))
    return VIGNETTE_START_MIN + (VIGNETTE_START_MAX - VIGNETTE_START_MIN) * amount


def vignette_factor(distance: float, strength: float, size: float) -> float:
    """Brightness multiplier at ``distance`` from the centre (1.0 is a corner)."""
    start = vignette_start(size)
    ramp = max(0.0, min(1.0, (float(distance) - start) / (1.0 - start)))
    return 1.0 - max(0.0, min(1.0, float(strength))) * ramp * ramp
