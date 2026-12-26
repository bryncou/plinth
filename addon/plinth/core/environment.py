# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Environment tab rules: Contrast, Background modes, backplate fit, Flatten ground.

Pure Python only (no ``bpy``). ``addon/plinth/ui/environment_rig.py`` writes the values to
ordinary world nodes, so a file renders the same in Blender without Plinth.
"""

from __future__ import annotations

import math

# A locked environment (custom property on the world) keeps its settings and can't be removed.
KEY_LOCKED = "plinth_locked"
# Set when the user wants the HDRI to keep lighting the product behind a colour or gradient.
KEY_HDRI_LIGHTS = "plinth_hdri_lights"

# ---------------------------------------------------------------------------
# Background modes. Colour and Gradient replace the HDRI, or are only a backdrop for the
# camera while the HDRI keeps lighting the product.

MODE_LIGHTING = "LIGHTING"
MODE_COLOUR = "COLOUR"
MODE_GRADIENT = "GRADIENT"
MODE_BACKPLATE = "BACKPLATE"
BACKGROUND_MODES: tuple[tuple[str, str, str], ...] = (
    (MODE_LIGHTING, "HDRI", "The HDRI surrounds and lights the product"),
    (MODE_COLOUR, "Colour", "One colour surrounds and lights the product, instead of the HDRI"),
    (
        MODE_GRADIENT,
        "Gradient",
        "A bottom-to-top gradient surrounds and lights the product, instead of the HDRI",
    ),
    (
        MODE_BACKPLATE,
        "Backplate image",
        "The camera sees a picture that fills the frame; the HDRI still lights the scene",
    ),
)

# ---------------------------------------------------------------------------
# Contrast: ``gain * colour ** contrast`` per channel

CONTRAST_NEUTRAL = 1.0
CONTRAST_MIN = 0.1
CONTRAST_MAX = 4.0


def clamp_contrast(value: float) -> float:
    return max(CONTRAST_MIN, min(CONTRAST_MAX, float(value)))


def contrast_gain(mean_before: float, mean_after: float) -> float:
    """Gain that brings the HDRI's mean luminance back after the contrast power."""
    if mean_before <= 0.0 or mean_after <= 0.0:
        return 1.0
    return float(mean_before) / float(mean_after)


# ---------------------------------------------------------------------------
# Backplate


def cover_fit(
    image_size: tuple[float, float], frame_size: tuple[float, float]
) -> tuple[tuple[float, float], tuple[float, float]]:
    """Return ``(location, scale)`` mapping frame 0..1 onto a centred crop of the image.

    The picture fills the frame without being stretched, like CSS ``cover``.
    """
    if min(*image_size, *frame_size) <= 0.0:
        return (0.0, 0.0), (1.0, 1.0)
    ratio = (frame_size[0] / frame_size[1]) / (image_size[0] / image_size[1])
    scale = (ratio, 1.0) if ratio <= 1.0 else (1.0, 1.0 / ratio)
    return ((1.0 - scale[0]) * 0.5, (1.0 - scale[1]) * 0.5), scale


# ---------------------------------------------------------------------------
# Flatten ground: the HDRI projected on a flat floor inside a dome

# Default dome radius, as a multiple of the model's largest dimension.
DOME_SIZE_FACTOR = 10.0
DOME_SIZE_MIN = 0.01
DOME_SIZE_MAX = 10000.0
# Height above the floor that the HDRI is projected from when Height is 0, as a
# fraction of Size (a tripod at about 1.5 m in a room of 10 m radius).
DOME_EYE_FRACTION = 0.15
DOME_EYE_MIN = 0.01
DOME_EYE_MAX = 0.95


def clamp_dome_size(value: float) -> float:
    return max(DOME_SIZE_MIN, min(DOME_SIZE_MAX, float(value)))


def default_dome_size(model_size: float) -> float:
    return clamp_dome_size(float(model_size) * DOME_SIZE_FACTOR)


def dome_eye_height(size: float, height: float) -> float:
    """Projection height above the floor; a larger Height raises the horizon."""
    return max(
        DOME_EYE_MIN * size, min(DOME_EYE_MAX * size, DOME_EYE_FRACTION * size + float(height))
    )


def dome_height(size: float, eye_height: float) -> float:
    """The Height value for a stored projection height (inverse of :func:`dome_eye_height`)."""
    return float(eye_height) - DOME_EYE_FRACTION * float(size)


# ---------------------------------------------------------------------------
# Light pins: round lights painted into the HDRI. Angles are radians, measured in the HDRI,
# so pins turn with it. Azimuth 0 / elevation 0 is the middle of the HDRI picture.

PIN_MIN_SIZE = math.radians(2.0)
PIN_MAX_SIZE = math.radians(180.0)
PIN_SIZE = math.radians(30.0)
PIN_SOFTNESS = 0.3
PIN_BRIGHTNESS = 10.0
# How many times longer than wide a pin is: 1 is round, more makes a strip with round ends.
PIN_ROUND = 1.0
PIN_MAX_STRETCH = 20.0
# Pin shapes, as their names show in the menu.
PIN_SHAPE_ROUND = "Round"
PIN_SHAPE_BOX = "Box"
PIN_SHAPE_RING = "Ring"
PIN_SHAPES = (PIN_SHAPE_ROUND, PIN_SHAPE_BOX, PIN_SHAPE_RING)
# The middle of a ring's band and half its width, as parts of the radius.
PIN_RING_MIDDLE = 0.8
PIN_RING_HALF_WIDTH = 0.2
# A hard edge still needs a little width: the smooth step divides by it.
PIN_MIN_SOFTNESS = 0.01


def pin_direction(azimuth: float, elevation: float) -> tuple[float, float, float]:
    """Unit direction of a pin in the HDRI's own space."""
    flat = math.cos(elevation)
    return (flat * math.cos(azimuth), flat * math.sin(azimuth), math.sin(elevation))


def pin_angles(direction: tuple[float, float, float]) -> tuple[float, float]:
    """Azimuth and elevation of a direction (the opposite of ``pin_direction``)."""
    x, y, z = direction
    return math.atan2(y, x), math.atan2(z, math.hypot(x, y))


def pin_half_line(size: float, stretch: float) -> float:
    """Half the length of the line that a stretched pin is drawn around (0 when round)."""
    return min(math.pi, 0.5 * size * max(0.0, stretch - PIN_ROUND))


def pin_axes(
    azimuth: float, elevation: float, angle: float
) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """Unit directions along and across a stretched pin.

    Angle 0 lies flat; a positive angle turns it anticlockwise in the picture.
    """
    right = (math.sin(azimuth), -math.cos(azimuth), 0.0)
    up = (
        -math.sin(elevation) * math.cos(azimuth),
        -math.sin(elevation) * math.sin(azimuth),
        math.cos(elevation),
    )
    cos, sin = math.cos(angle), math.sin(angle)
    along = tuple(cos * r + sin * u for r, u in zip(right, up, strict=True))
    across = tuple(cos * u - sin * r for r, u in zip(right, up, strict=True))
    return along, across  # type: ignore[return-value]


def next_pin_name(names: list[str]) -> str:
    """``Pin 1``, ``Pin 2``... the first number not in use."""
    number = 1
    while f"Pin {number}" in names:
        number += 1
    return f"Pin {number}"


# ---------------------------------------------------------------------------
# Picture: the HDRI as the product sees it, with the world's rotation rolled in.
# A world azimuth ``a`` shows HDRI azimuth ``a + rotation``, so an HDRI angle appears
# in the picture at ``azimuth - rotation``. Pixels are bottom row first.


def wrap_angle(angle: float) -> float:
    """The angle in -pi..pi."""
    return (angle + math.pi) % (2.0 * math.pi) - math.pi


def picture_uv(azimuth: float, elevation: float, rotation: float) -> tuple[float, float]:
    """Picture position (u, v) of an HDRI azimuth and elevation (radians)."""
    u = (0.5 - (azimuth - rotation) / (2.0 * math.pi)) % 1.0
    v = 0.5 + elevation / math.pi
    return u, v


def picture_angles(u: float, v: float, rotation: float) -> tuple[float, float]:
    """HDRI azimuth (-pi..pi) and elevation (-pi/2..pi/2) at picture position (u, v)."""
    azimuth = wrap_angle(2.0 * math.pi * (0.5 - u) + rotation)
    limit = math.pi / 2.0
    elevation = max(-limit, min(limit, (v - 0.5) * math.pi))
    return azimuth, elevation
