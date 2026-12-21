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

# Neutral sRGB grey for material/colour fallbacks when a colour string cannot be parsed.
# This is rendering data, not a UI theme colour.
NEUTRAL_SRGB: tuple[float, float, float] = (0.5, 0.5, 0.5)

# Default RGBA for a plain Principled colour socket that has no finish spec yet.
DEFAULT_SOCKET_RGBA: tuple[float, float, float, float] = (0.8, 0.8, 0.8, 1.0)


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


# ---------------------------------------------------------------------------
# Perceptual colour difference (CIE Lab, D65 white point) for Finish Rules.

_LAB_D65 = (0.95047, 1.0, 1.08883)
_LAB_DELTA = 6.0 / 29.0


def _lab_f(value: float) -> float:
    if value > _LAB_DELTA ** 3:
        return value ** (1.0 / 3.0)
    return value / (3.0 * _LAB_DELTA * _LAB_DELTA) + 4.0 / 29.0


def _lab_inverse_f(value: float) -> float:
    if value > _LAB_DELTA:
        return value ** 3
    return 3.0 * _LAB_DELTA * _LAB_DELTA * (value - 4.0 / 29.0)


def rgb_to_lab(rgb: tuple[float, float, float] | list[float]) -> tuple[float, float, float]:
    """Convert an sRGB 0..1 triple to CIE L*a*b* (D65, 2 degree observer)."""
    red, green, blue = (srgb_to_linear(component) for component in list(rgb)[:3])
    x = 0.4124564 * red + 0.3575761 * green + 0.1804375 * blue
    y = 0.2126729 * red + 0.7151522 * green + 0.0721750 * blue
    z = 0.0193339 * red + 0.1191920 * green + 0.9503041 * blue
    fx = _lab_f(x / _LAB_D65[0])
    fy = _lab_f(y / _LAB_D65[1])
    fz = _lab_f(z / _LAB_D65[2])
    return (116.0 * fy - 16.0, 500.0 * (fx - fy), 200.0 * (fy - fz))


def lab_to_rgb(lab: tuple[float, float, float] | list[float]) -> tuple[float, float, float]:
    """Convert CIE L*a*b* (D65) back to an sRGB 0..1 triple."""
    lightness, a, b = (float(component) for component in list(lab)[:3])
    fy = (lightness + 16.0) / 116.0
    fx = fy + a / 500.0
    fz = fy - b / 200.0
    x = _LAB_D65[0] * _lab_inverse_f(fx)
    y = _LAB_D65[1] * _lab_inverse_f(fy)
    z = _LAB_D65[2] * _lab_inverse_f(fz)
    red = 3.2404542 * x - 1.5371385 * y - 0.4985314 * z
    green = -0.9692660 * x + 1.8760108 * y + 0.0415560 * z
    blue = 0.0556434 * x - 0.2040259 * y + 1.0572252 * z
    return (
        linear_to_srgb(red),
        linear_to_srgb(green),
        linear_to_srgb(blue),
    )


def hex_to_lab(text: str) -> tuple[float, float, float]:
    """Convert a hex colour (sRGB) to CIE L*a*b*."""
    return rgb_to_lab(hex_to_rgb(text))


def delta_e_cie76(lab1: tuple[float, float, float], lab2: tuple[float, float, float]) -> float:
    """CIE76 colour difference: Euclidean distance in L*a*b*."""
    squared = ((float(a) - float(b)) ** 2 for a, b in zip(lab1[:3], lab2[:3], strict=True))
    return math.sqrt(sum(squared))


def _hue_angle_deg(b: float, a: float) -> float:
    if abs(a) < 1e-12 and abs(b) < 1e-12:
        return 0.0
    angle = math.degrees(math.atan2(b, a))
    return angle + 360.0 if angle < 0.0 else angle


def delta_e_ciede2000(lab1: tuple[float, float, float], lab2: tuple[float, float, float]) -> float:
    """CIEDE2000 colour difference (Sharma, Wu and Dalal 2005 formulation)."""
    l1, a1, b1 = (float(value) for value in lab1[:3])
    l2, a2, b2 = (float(value) for value in lab2[:3])
    c1 = math.hypot(a1, b1)
    c2 = math.hypot(a2, b2)
    c_mean = 0.5 * (c1 + c2)
    c_mean7 = c_mean ** 7
    g = 0.5 * (1.0 - math.sqrt(c_mean7 / (c_mean7 + 25.0 ** 7)))
    a1p = (1.0 + g) * a1
    a2p = (1.0 + g) * a2
    c1p = math.hypot(a1p, b1)
    c2p = math.hypot(a2p, b2)
    h1p = _hue_angle_deg(b1, a1p)
    h2p = _hue_angle_deg(b2, a2p)
    delta_lp = l2 - l1
    delta_cp = c2p - c1p
    if c1p * c2p == 0.0:
        delta_hp = 0.0
    elif abs(h2p - h1p) <= 180.0:
        delta_hp = h2p - h1p
    elif h2p - h1p > 180.0:
        delta_hp = h2p - h1p - 360.0
    else:
        delta_hp = h2p - h1p + 360.0
    delta_big_hp = 2.0 * math.sqrt(c1p * c2p) * math.sin(math.radians(delta_hp / 2.0))
    l_mean = 0.5 * (l1 + l2)
    c_mean_p = 0.5 * (c1p + c2p)
    if c1p * c2p == 0.0:
        h_mean = h1p + h2p
    elif abs(h1p - h2p) <= 180.0:
        h_mean = 0.5 * (h1p + h2p)
    elif h1p + h2p < 360.0:
        h_mean = 0.5 * (h1p + h2p + 360.0)
    else:
        h_mean = 0.5 * (h1p + h2p - 360.0)
    t = (
        1.0
        - 0.17 * math.cos(math.radians(h_mean - 30.0))
        + 0.24 * math.cos(math.radians(2.0 * h_mean))
        + 0.32 * math.cos(math.radians(3.0 * h_mean + 6.0))
        - 0.20 * math.cos(math.radians(4.0 * h_mean - 63.0))
    )
    delta_theta = 30.0 * math.exp(-(((h_mean - 275.0) / 25.0) ** 2))
    c_mean_p7 = c_mean_p ** 7
    r_c = 2.0 * math.sqrt(c_mean_p7 / (c_mean_p7 + 25.0 ** 7))
    l_offset = (l_mean - 50.0) ** 2
    s_l = 1.0 + (0.015 * l_offset) / math.sqrt(20.0 + l_offset)
    s_c = 1.0 + 0.045 * c_mean_p
    s_h = 1.0 + 0.015 * c_mean_p * t
    r_t = -math.sin(math.radians(2.0 * delta_theta)) * r_c
    dl_term = delta_lp / s_l
    dc_term = delta_cp / s_c
    dh_term = delta_big_hp / s_h
    return math.sqrt(
        dl_term * dl_term
        + dc_term * dc_term
        + dh_term * dh_term
        + r_t * dc_term * dh_term
    )


DELTA_E_METHODS = {
    "cie76": delta_e_cie76,
    "ciede2000": delta_e_ciede2000,
}
DEFAULT_DELTA_E_METHOD = "ciede2000"


def delta_e(
    rgb1: tuple[float, float, float] | list[float],
    rgb2: tuple[float, float, float] | list[float],
    *,
    method: str = DEFAULT_DELTA_E_METHOD,
) -> float:
    """Return the perceptual difference between two sRGB 0..1 colours (delta E)."""
    function = DELTA_E_METHODS.get(method)
    if function is None:
        raise ValueError(f"unknown delta E method: {method!r}")
    return function(rgb_to_lab(rgb1), rgb_to_lab(rgb2))


def hex_delta_e(
    first: str, second: str, *, method: str = DEFAULT_DELTA_E_METHOD
) -> float:
    """Return the delta E between two hex (sRGB) colours."""
    function = DELTA_E_METHODS.get(method)
    if function is None:
        raise ValueError(f"unknown delta E method: {method!r}")
    return function(hex_to_lab(first), hex_to_lab(second))


def colours_match_hex(
    first: str,
    second: str,
    tolerance: float,
    *,
    method: str = DEFAULT_DELTA_E_METHOD,
) -> bool:
    """Whether two hex colours are within ``tolerance`` delta E of each other."""
    return hex_delta_e(first, second, method=method) <= max(0.0, float(tolerance))
