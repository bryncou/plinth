# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Place Highlight maths (Stage 05), pure Python and independent of Blender.

Click on the model: the active Softbox is placed so its specular reflection
appears at the clicked point as seen from the current view (or the active
camera when looking through it). With ``v`` the view ray (camera -> point) and
``n`` the interpolated surface normal facing the viewer, the mirror direction is

    r = v - 2 (v . n) n

and the light sits at ``P + d r`` facing ``-r``. Alt+click ("Illuminate here")
places the light along the normal ``n`` instead (diffuse mode).

The interpolation helpers compute the smooth/custom split normal at a raycast
hit: the bvh returns a triangle index, the hit point is converted to barycentric
weights inside that triangle and the three corner normals are blended. Using
the interpolated normal instead of the face normal is what makes the highlight
land under the cursor on a faceted but smooth-shaded mesh.
"""

from __future__ import annotations

from collections.abc import Sequence

Vec3 = tuple[float, float, float]


def _sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _scale(a: Vec3, factor: float) -> Vec3:
    return (a[0] * factor, a[1] * factor, a[2] * factor)


def dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def length(a: Vec3) -> float:
    return dot(a, a) ** 0.5


def normalize(a: Vec3) -> Vec3:
    magnitude = length(a)
    if magnitude <= 1.0e-12:
        return (0.0, 0.0, 1.0)
    return (a[0] / magnitude, a[1] / magnitude, a[2] / magnitude)


def cross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def orient_normal(normal: Vec3, view_origin: Vec3, point: Vec3) -> Vec3:
    """Return the unit surface normal oriented toward the viewer."""
    n = normalize(normal)
    to_viewer = _sub(view_origin, point)
    if dot(n, to_viewer) < 0.0:
        n = _scale(n, -1.0)
    return n


def reflection_direction(
    point: Vec3,
    view_origin: Vec3,
    normal: Vec3,
) -> Vec3:
    """Return ``r = v - 2 (v . n) n`` for the view ray towards ``point``.

    ``v`` is the unit direction the view ray travels (camera -> point); ``n`` is
    oriented to face the viewer. ``r`` points from the surface toward where the
    light belongs so its mirror reflection is seen at ``point``.
    """
    v = normalize(_sub(point, view_origin))
    n = orient_normal(normal, view_origin, point)
    return normalize(_sub(v, _scale(n, 2.0 * dot(v, n))))


def illuminate_direction(
    point: Vec3,
    view_origin: Vec3,
    normal: Vec3,
) -> Vec3:
    """Return the diffuse ("Illuminate here") light direction: the surface normal."""
    return orient_normal(normal, view_origin, point)


def place_light_position(point: Vec3, direction: Vec3, distance: float) -> Vec3:
    """Return the light position ``P + d * direction``."""
    return _add(point, _scale(normalize(direction), float(distance)))


def lift_above(position: Vec3, point: Vec3, height: float) -> Vec3:
    """Raise a light to ``height``, still on the same side of ``point`` and as far from it.

    Seen from above, an upright face mirrors the Ground, so its exact highlight position is
    under the Ground, where the light is lost. This is the nearest position that still lights it.
    """
    offset = _sub(position, point)
    distance = length(offset)
    rise = min(height - point[2], distance)
    reach = max(distance * distance - rise * rise, 0.0) ** 0.5
    side = normalize((offset[0], offset[1], 0.0)) if offset[0] or offset[1] else (0.0, 0.0, 0.0)
    return (point[0] + side[0] * reach, point[1] + side[1] * reach, point[2] + rise)


def default_distance(model_size: float, minimum: float = 0.05) -> float:
    """Return a sensible default light distance for a model of ``model_size`` metres."""
    return max(float(minimum), float(model_size) * 2.5)


def clamp_distance(distance: float, model_size: float) -> float:
    """Keep a light distance sensible for the model size (0.25x to 8x its size)."""
    size = max(float(model_size), 1.0e-4)
    return max(size * 0.25, min(size * 8.0, float(distance)))


def barycentric(point: Vec3, a: Vec3, b: Vec3, c: Vec3) -> tuple[float, float, float]:
    """Return the barycentric weights ``(w0, w1, w2)`` of ``point`` in triangle ``abc``."""
    v0 = _sub(b, a)
    v1 = _sub(c, a)
    v2 = _sub(point, a)
    d00 = dot(v0, v0)
    d01 = dot(v0, v1)
    d11 = dot(v1, v1)
    d20 = dot(v2, v0)
    d21 = dot(v2, v1)
    denominator = d00 * d11 - d01 * d01
    if abs(denominator) <= 1.0e-18:
        return (1.0, 0.0, 0.0)
    v = (d11 * d20 - d01 * d21) / denominator
    w = (d00 * d21 - d01 * d20) / denominator
    u = 1.0 - v - w
    return (u, v, w)


def blend_normals(normals: Sequence[Vec3], weights: Sequence[float]) -> Vec3:
    """Blend the corner normals of a face with the weights of a point in it and normalise."""
    blended = (0.0, 0.0, 0.0)
    for normal, weight in zip(normals, weights, strict=True):
        blended = _add(blended, _scale(normal, weight))
    return normalize(blended)


def face_normal_and_barycentric_fallback(
    point: Vec3,
    a: Vec3,
    b: Vec3,
    c: Vec3,
) -> Vec3:
    """Return the flat triangle normal (the face-normal baseline used for comparison)."""
    return normalize(cross(_sub(b, a), _sub(c, a)))


def direction_angle_degrees(first: Vec3, second: Vec3) -> float:
    """Angle between two direction vectors in degrees."""
    import math

    a = normalize(first)
    b = normalize(second)
    value = max(-1.0, min(1.0, dot(a, b)))
    return math.degrees(math.acos(value))
