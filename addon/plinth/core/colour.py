# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure colour conversions for the Inspector's colour input (Stage 03).

Blender's own colour popup (Hex, RGB, HSV and the eyedropper) is what designers use in
the Inspector; these helpers exist so hex/RGB/HSV conversion is also available to
Plinth's own code and is unit-tested without Blender. Hex values are sRGB display
values; RGB tuples here are sRGB 0..1 unless a function name says ``linear``.
"""

from __future__ import annotations

import math
from typing import Any


def clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def srgb_to_linear(channel: float) -> float:
    """Convert one sRGB channel (0..1) to linear light."""
    value = clamp01(channel)
    if value <= 0.04045:
        return value / 12.92
    return ((value + 0.055) / 1.055) ** 2.4


def linear_to_srgb(channel: float) -> float:
    """Convert one linear-light channel (0..1) to sRGB."""
    value = clamp01(channel)
    if value <= 0.0031308:
        return value * 12.92
    return 1.055 * (value ** (1.0 / 2.4)) - 0.055


def hex_to_rgb(text: str) -> tuple[float, float, float]:
    """Parse ``#RRGGBB`` or ``RRGGBB`` (sRGB) into an sRGB 0..1 triple."""
    value = (text or "").strip().lstrip("#")
    if len(value) == 3:
        value = "".join(character * 2 for character in value)
    if len(value) != 6:
        raise ValueError(f"not a hex colour: {text!r}")
    try:
        number = int(value, 16)
    except ValueError as exc:
        raise ValueError(f"not a hex colour: {text!r}") from exc
    return (
        ((number >> 16) & 0xFF) / 255.0,
        ((number >> 8) & 0xFF) / 255.0,
        (number & 0xFF) / 255.0,
    )


def rgb_to_hex(rgb: tuple[float, float, float] | list[float]) -> str:
    """Format an sRGB 0..1 triple as ``#RRGGBB``."""
    channels = [int(round(clamp01(component) * 255.0)) for component in list(rgb)[:3]]
    return "#{:02X}{:02X}{:02X}".format(*channels)


def rgb_to_hsv(rgb: tuple[float, float, float] | list[float]) -> tuple[float, float, float]:
    """Convert sRGB 0..1 RGB to HSV (hue 0..1, saturation 0..1, value 0..1)."""
    red, green, blue = (clamp01(component) for component in list(rgb)[:3])
    maximum = max(red, green, blue)
    minimum = min(red, green, blue)
    delta = maximum - minimum
    if delta <= 1e-12:
        hue = 0.0
    elif maximum == red:
        hue = ((green - blue) / delta) % 6.0 / 6.0
    elif maximum == green:
        hue = ((blue - red) / delta + 2.0) / 6.0
    else:
        hue = ((red - green) / delta + 4.0) / 6.0
    saturation = 0.0 if maximum <= 1e-12 else delta / maximum
    return (hue, saturation, maximum)


def hsv_to_rgb(hsv: tuple[float, float, float] | list[float]) -> tuple[float, float, float]:
    """Convert HSV (hue 0..1, saturation 0..1, value 0..1) to sRGB 0..1 RGB."""
    hue, saturation, value = (float(component) for component in list(hsv)[:3])
    hue = hue % 1.0
    saturation = clamp01(saturation)
    value = clamp01(value)
    sector = hue * 6.0
    index = int(math.floor(sector)) % 6
    fraction = sector - math.floor(sector)
    p = value * (1.0 - saturation)
    q = value * (1.0 - saturation * fraction)
    t = value * (1.0 - saturation * (1.0 - fraction))
    table = (
        (value, t, p),
        (q, value, p),
        (p, value, t),
        (p, q, value),
        (t, p, value),
        (value, p, q),
    )
    return table[index]


def hex_to_linear_rgba(text: str) -> tuple[float, float, float, float]:
    """Return a Blender-ready linear RGBA tuple for a hex colour."""
    red, green, blue = hex_to_rgb(text)
    return (
        srgb_to_linear(red),
        srgb_to_linear(green),
        srgb_to_linear(blue),
        1.0,
    )


def linear_rgba_to_hex(rgba: Any) -> str:
    """Format a linear RGBA socket value as a display (sRGB) hex colour."""
    values = list(rgba)[:3]
    return rgb_to_hex([linear_to_srgb(component) for component in values])


def describe_rgb(rgb: tuple[float, float, float] | list[float]) -> dict[str, Any]:
    """Return hex, RGB and HSV representations of one sRGB colour for display."""
    values = [clamp01(component) for component in list(rgb)[:3]]
    hue, saturation, value = rgb_to_hsv(values)
    return {
        "hex": rgb_to_hex(values),
        "rgb": [round(component, 4) for component in values],
        "hsv": [round(hue * 360.0, 1), round(saturation * 100.0, 1), round(value * 100.0, 1)],
    }
