# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure maths for the Plinth camera: spherical coordinates, aim, lens and shift.

The Studio camera is an ordinary Blender camera object. Its target is *derived*:
``target = matrix_world @ (0, 0, -d)`` where ``d`` is the camera's
``plinth_target_distance`` custom property. Everything here works on plain
4x4 row-major matrices (nested lists, like ``mathutils.Matrix`` iteration) and
plain tuples, so unit tests run without Blender.

Conventions (Z up, millimetres are converted by the UI, metres internally):

* the camera looks down its local -Z; local +Z is the direction from the target
  to the camera (``u``);
* azimuth is the angle of ``u`` around world Z, measured from +X;
* inclination is the elevation of ``u`` (0 = level, 90 = straight above);
* twist rolls the camera about its view axis, positive counter-clockwise when
  looking along the view direction;
* a positive ``shift_y`` moves the rendered frame up, so scene points move down
  in normalised device coordinates (NDC ``y`` where 0 is the bottom, 1 the top).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from . import lighting as lighting_core

KEY_TARGET_DISTANCE = "plinth_target_distance"
KEY_LOCKED = "plinth_locked"
KEY_SAVED = "plinth_saved"
KEY_NAMED = "plinth_named_camera"
KEY_MODE = "plinth_cam_mode"
KEY_STAY_ABOVE_GROUND = "plinth_stay_above_ground"
KEY_KEEP_VIEW_DIRECTION = "plinth_keep_view_direction"

FREE_CAMERA_NAME = "Free Camera"
CAMERAS_COLLECTION = "Cameras"
CAMERA_NAME_PREFIX = "Camera"

MODE_SPHERICAL = "SPHERICAL"
MODE_ABSOLUTE = "ABSOLUTE"
MODE_CHOICES: tuple[tuple[str, str], ...] = (
    (MODE_SPHERICAL, "Spherical"),
    (MODE_ABSOLUTE, "Absolute"),
)

LENS_PERSPECTIVE = "PERSP"
LENS_ORTHO = "ORTHO"
LENS_PANO = "PANO"
LENS_TYPE_CHOICES: tuple[tuple[str, str], ...] = (
    (LENS_PERSPECTIVE, "Perspective"),
    (LENS_ORTHO, "Orthographic"),
    (LENS_PANO, "Panoramic"),
)

LENS_UNIT_MM = "MILLIMETERS"
LENS_UNIT_FOV = "FOV"
LENS_UNIT_CHOICES: tuple[tuple[str, str], ...] = (
    (LENS_UNIT_MM, "Focal length"),
    (LENS_UNIT_FOV, "Field of view"),
)

# Standard views: (view key, label, azimuth deg, inclination deg).
VIEW_FRONT = "front"
VIEW_BACK = "back"
VIEW_LEFT = "left"
VIEW_RIGHT = "right"
VIEW_TOP = "top"
VIEW_BOTTOM = "bottom"
VIEW_ISO = "iso"
ISO_INCLINATION_DEG = math.degrees(math.atan(1.0 / math.sqrt(2.0)))
VIEWS: tuple[tuple[str, str, float, float], ...] = (
    (VIEW_FRONT, "Front", -90.0, 0.0),
    (VIEW_BACK, "Back", 90.0, 0.0),
    (VIEW_RIGHT, "Right", 0.0, 0.0),
    (VIEW_LEFT, "Left", 180.0, 0.0),
    (VIEW_TOP, "Top", 0.0, 90.0),
    (VIEW_BOTTOM, "Bottom", 0.0, -90.0),
    (VIEW_ISO, "Iso", -45.0, ISO_INCLINATION_DEG),
)
VIEW_CHOICES: tuple[tuple[str, str], ...] = tuple(
    (key, label) for key, label, _az, _inc in VIEWS
)
VIEW_NUMBER_KEYS: dict[str, str] = {
    "ONE": VIEW_FRONT,
    "NUMPAD_1": VIEW_FRONT,
    "TWO": VIEW_BACK,
    "NUMPAD_2": VIEW_BACK,
    "THREE": VIEW_LEFT,
    "NUMPAD_3": VIEW_LEFT,
    "FOUR": VIEW_RIGHT,
    "NUMPAD_4": VIEW_RIGHT,
    "FIVE": VIEW_TOP,
    "NUMPAD_5": VIEW_TOP,
    "SIX": VIEW_BOTTOM,
    "NUMPAD_6": VIEW_BOTTOM,
    "SEVEN": VIEW_ISO,
    "NUMPAD_7": VIEW_ISO,
}

# Gesture sensitivity (documented in the camera panel/handback).
TUMBLE_DEG_PER_PIXEL = 0.4
DOLLY_FACTOR_PER_STEP = 0.9
FOV_FACTOR_PER_STEP = 1.05
TWIST_DEG_PER_STEP = 5.0
PAN_VIEW_PIXELS = 1080.0

LENS_MM_MIN = 8.0
LENS_MM_MAX = 300.0
LENS_MM_DEFAULT = 50.0
SENSOR_WIDTH_DEFAULT = 36.0
SENSOR_HEIGHT_DEFAULT = 24.0
SHIFT_MIN = -2.0
SHIFT_MAX = 2.0
ORTHO_SCALE_MIN = 1.0e-5
MIN_DISTANCE_FRACTION = 0.01
ORTHO_FRAME_FILL = 0.63


def identity_matrix() -> list[list[float]]:
    return [
        [1.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
        [0.0, 0.0, 1.0, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]


def _vec(value: Sequence[float]) -> tuple[float, float, float]:
    return (float(value[0]), float(value[1]), float(value[2]))


def _add(a, b) -> tuple[float, float, float]:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _sub(a, b) -> tuple[float, float, float]:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _scale(a, factor: float) -> tuple[float, float, float]:
    return (a[0] * factor, a[1] * factor, a[2] * factor)


def _dot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b) -> tuple[float, float, float]:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _length(a) -> float:
    return math.sqrt(_dot(a, a))


def _normalize(a, fallback=(0.0, 0.0, -1.0)) -> tuple[float, float, float]:
    length = _length(a)
    if length <= 1.0e-12:
        return fallback
    return (a[0] / length, a[1] / length, a[2] / length)


def rotate_about_axis(
    vector: Sequence[float], axis: Sequence[float], angle_rad: float
) -> tuple[float, float, float]:
    """Rodrigues rotation of ``vector`` about the unit ``axis`` by ``angle_rad``."""
    v = _vec(vector)
    k = _normalize(_vec(axis))
    cos_a = math.cos(angle_rad)
    sin_a = math.sin(angle_rad)
    term1 = _scale(v, cos_a)
    term2 = _scale(_cross(k, v), sin_a)
    term3 = _scale(k, _dot(k, v) * (1.0 - cos_a))
    return _add(_add(term1, term2), term3)


def clamp(value: float, minimum: float, maximum: float) -> float:
    return max(float(minimum), min(float(maximum), float(value)))


def wrap_angle(degrees: float) -> float:
    """Wrap an angle to ``(-180, 180]``."""
    wrapped = (float(degrees) + 180.0) % 360.0 - 180.0
    if wrapped <= -180.0:
        wrapped += 360.0
    return wrapped


def matrix_from_axes(
    origin: Sequence[float], right: Sequence[float], up: Sequence[float], back: Sequence[float]
) -> list[list[float]]:
    """Build a 4x4 row-major matrix from the camera basis vectors and origin."""
    o = _vec(origin)
    r = _vec(right)
    u = _vec(up)
    b = _vec(back)
    return [
        [r[0], u[0], b[0], o[0]],
        [r[1], u[1], b[1], o[1]],
        [r[2], u[2], b[2], o[2]],
        [0.0, 0.0, 0.0, 1.0],
    ]


def position_from_matrix(matrix: Sequence[Sequence[float]]) -> tuple[float, float, float]:
    return (float(matrix[0][3]), float(matrix[1][3]), float(matrix[2][3]))


def axes_from_matrix(
    matrix: Sequence[Sequence[float]],
) -> tuple[
    tuple[float, float, float],
    tuple[float, float, float],
    tuple[float, float, float],
]:
    """Return ``(right, up, back)`` columns of the rotation part of ``matrix``."""
    right = (float(matrix[0][0]), float(matrix[1][0]), float(matrix[2][0]))
    up = (float(matrix[0][1]), float(matrix[1][1]), float(matrix[2][1]))
    back = (float(matrix[0][2]), float(matrix[1][2]), float(matrix[2][2]))
    return right, up, back


def forward_from_matrix(matrix: Sequence[Sequence[float]]) -> tuple[float, float, float]:
    _right, _up, back = axes_from_matrix(matrix)
    return (-back[0], -back[1], -back[2])


def target_from_matrix(
    matrix: Sequence[Sequence[float]], distance: float
) -> tuple[float, float, float]:
    """The derived camera target: ``matrix @ (0, 0, -d)``."""
    forward = forward_from_matrix(matrix)
    return _add(position_from_matrix(matrix), _scale(forward, float(distance)))


def look_at_matrix(
    position: Sequence[float],
    target: Sequence[float],
    twist_deg: float = 0.0,
) -> list[list[float]]:
    """Return a camera matrix at ``position`` looking at ``target`` with roll ``twist_deg``."""
    pos = _vec(position)
    forward = _normalize(_sub(_vec(target), pos))
    world_up = (0.0, 0.0, 1.0)
    if abs(_dot(forward, world_up)) > 1.0 - 1.0e-9:
        # Looking straight up or down: pick a fixed screen-up so the matrix stays defined.
        right = (1.0, 0.0, 0.0)
        up = (0.0, 1.0, 0.0) if forward[2] < 0.0 else (0.0, -1.0, 0.0)
    else:
        right = _normalize(_cross(forward, world_up))
        up = _cross(right, forward)
    back = (-forward[0], -forward[1], -forward[2])
    if twist_deg:
        angle = math.radians(float(twist_deg))
        right = rotate_about_axis(right, back, angle)
        up = rotate_about_axis(up, back, angle)
    return matrix_from_axes(pos, right, up, back)


def matrix_from_spherical(
    target: Sequence[float],
    distance: float,
    azimuth_deg: float,
    inclination_deg: float,
    twist_deg: float = 0.0,
) -> list[list[float]]:
    """Build the camera matrix for spherical values around ``target``."""
    az = math.radians(float(azimuth_deg))
    inc = math.radians(float(inclination_deg))
    u = (
        math.cos(inc) * math.cos(az),
        math.cos(inc) * math.sin(az),
        math.sin(inc),
    )
    tgt = _vec(target)
    position = _add(tgt, _scale(u, float(distance)))
    return look_at_matrix(position, tgt, twist_deg=twist_deg)


def spherical_from_matrix(
    matrix: Sequence[Sequence[float]],
    distance: float,
) -> dict[str, float]:
    """Compute distance, azimuth, inclination and twist from a camera matrix."""
    d = float(distance)
    pos = position_from_matrix(matrix)
    right, _up, back = axes_from_matrix(matrix)
    u = _normalize(back, fallback=(0.0, 0.0, 1.0))
    inclination = math.degrees(math.asin(clamp(u[2], -1.0, 1.0)))
    if abs(math.cos(math.radians(inclination))) > 1.0e-9:
        azimuth = math.degrees(math.atan2(u[1], u[0]))
    else:
        azimuth = 0.0
    forward = (-back[0], -back[1], -back[2])
    target = _add(pos, _scale(forward, d))
    base = look_at_matrix(pos, target, twist_deg=0.0)
    base_right, _base_up, _base_back = axes_from_matrix(base)
    cos_t = clamp(_dot(base_right, right), -1.0, 1.0)
    sin_t = _dot(_cross(base_right, right), back)
    twist_deg = math.degrees(math.atan2(sin_t, cos_t))
    return {
        "distance": d,
        "azimuth": wrap_angle(azimuth),
        "inclination": inclination,
        "twist": wrap_angle(twist_deg),
    }


def tumble(
    matrix: Sequence[Sequence[float]],
    distance: float,
    delta_azimuth_deg: float,
    delta_inclination_deg: float,
    *,
    stay_above_ground: bool = False,
) -> tuple[list[list[float]], float]:
    """Orbit around the fixed target; inclination is clamped to [-90, 90] (or >= 0)."""
    d = float(distance)
    values = spherical_from_matrix(matrix, d)
    target = target_from_matrix(matrix, d)
    azimuth = wrap_angle(values["azimuth"] + float(delta_azimuth_deg))
    inclination = clamp(values["inclination"] + float(delta_inclination_deg), -90.0, 90.0)
    if stay_above_ground:
        inclination = max(0.0, inclination)
    new_matrix = matrix_from_spherical(target, d, azimuth, inclination, values["twist"])
    return new_matrix, d


def pan(
    matrix: Sequence[Sequence[float]],
    offset_right: float,
    offset_up: float,
) -> list[list[float]]:
    """Translate the camera (and its derived target) in the view plane."""
    right, up, back = axes_from_matrix(matrix)
    delta = _add(_scale(right, float(offset_right)), _scale(up, float(offset_up)))
    origin = _add(position_from_matrix(matrix), delta)
    return matrix_from_axes(origin, right, up, back)


def dolly(
    matrix: Sequence[Sequence[float]],
    distance: float,
    factor: float,
    *,
    min_distance: float = 1.0e-5,
) -> tuple[list[list[float]], float]:
    """Move along the view axis keeping the target and the view direction fixed."""
    d = float(distance)
    new_d = max(float(min_distance), d * float(factor))
    forward = forward_from_matrix(matrix)
    target = target_from_matrix(matrix, d)
    position = _sub(target, _scale(forward, new_d))
    right, up, back = axes_from_matrix(matrix)
    return matrix_from_axes(position, right, up, back), new_d


def zoom_ortho(
    ortho_scale: float, factor: float, *, min_scale: float = ORTHO_SCALE_MIN
) -> float:
    return max(float(min_scale), float(ortho_scale) * float(factor))


def fov_step(lens_mm: float, steps: float) -> float:
    """Scale focal length per step and clamp to 8-300 mm."""
    return clamp(
        float(lens_mm) * (FOV_FACTOR_PER_STEP ** float(steps)),
        LENS_MM_MIN,
        LENS_MM_MAX,
    )


def twist(
    matrix: Sequence[Sequence[float]],
    distance: float,
    delta_deg: float,
) -> list[list[float]]:
    """Roll the camera about its view axis, keeping its position and view direction."""
    _ = distance
    pos = position_from_matrix(matrix)
    right, up, back = axes_from_matrix(matrix)
    angle = math.radians(float(delta_deg))
    new_right = rotate_about_axis(right, back, angle)
    new_up = rotate_about_axis(up, back, angle)
    return matrix_from_axes(pos, new_right, new_up, back)


def set_target(
    matrix: Sequence[Sequence[float]],
    distance: float,
    target: Sequence[float],
    *,
    twist_deg: float | None = None,
) -> tuple[list[list[float]], float]:
    """Re-aim the camera at ``target`` keeping its position; returns (matrix, new d)."""
    d = float(distance)
    pos = position_from_matrix(matrix)
    tgt = _vec(target)
    new_d = _length(_sub(tgt, pos))
    if new_d <= 1.0e-9:
        return [list(row) for row in matrix], d
    if twist_deg is None:
        twist_deg = spherical_from_matrix(matrix, d)["twist"]
    return look_at_matrix(pos, tgt, twist_deg=twist_deg), new_d


def set_position(
    matrix: Sequence[Sequence[float]],
    distance: float,
    position: Sequence[float],
    *,
    keep_view_direction: bool = False,
) -> tuple[list[list[float]], float]:
    """Move the camera to ``position``.

    Normally the camera keeps its target and re-aims (new distance = |target - position|).
    With ``keep_view_direction`` the orientation is kept and the target moves with the camera.
    """
    d = float(distance)
    new_pos = _vec(position)
    if keep_view_direction:
        right, up, back = axes_from_matrix(matrix)
        return matrix_from_axes(new_pos, right, up, back), d
    target = target_from_matrix(matrix, d)
    new_d = _length(_sub(target, new_pos))
    if new_d <= 1.0e-9:
        right, up, back = axes_from_matrix(matrix)
        return matrix_from_axes(new_pos, right, up, back), d
    twist_deg = spherical_from_matrix(matrix, d)["twist"]
    return look_at_matrix(new_pos, target, twist_deg=twist_deg), new_d


def standard_view(
    matrix: Sequence[Sequence[float]],
    distance: float,
    view_key: str,
) -> list[list[float]]:
    """Set azimuth/inclination for a standard view around the current target (twist 0)."""
    angles = {key: (az, inc) for key, _label, az, inc in VIEWS}
    if view_key not in angles:
        raise KeyError(f"Unknown standard view: {view_key!r}")
    d = float(distance)
    target = target_from_matrix(matrix, d)
    azimuth, inclination = angles[view_key]
    return matrix_from_spherical(target, d, azimuth, inclination, 0.0)


def level_rotation(matrix: Sequence[Sequence[float]]) -> list[list[float]] | None:
    """Keep the camera position and azimuth, but make the view direction horizontal.

    Returns ``None`` when the camera looks straight up or down (no azimuth).
    """
    pos = position_from_matrix(matrix)
    forward = forward_from_matrix(matrix)
    horizontal = (forward[0], forward[1], 0.0)
    if _length(horizontal) <= 1.0e-9:
        return None
    direction = _normalize(horizontal)
    return look_at_matrix(pos, _add(pos, direction), twist_deg=0.0)


def frame_y_half(sensor_fit: str, aspect: float) -> float:
    """Half of the rendered frame height expressed in units of frame width."""
    fit = str(sensor_fit or "AUTO").upper()
    aspect = max(float(aspect), 1.0e-9)
    if fit == "VERTICAL":
        return 0.5
    if fit == "HORIZONTAL":
        return 0.5 / aspect
    # AUTO: sensor width follows the longer image side.
    return 0.5 if aspect < 1.0 else 0.5 / aspect


def sensor_effective(sensor_width: float, sensor_height: float, sensor_fit: str) -> float:
    fit = str(sensor_fit or "AUTO").upper()
    if fit == "VERTICAL":
        return float(sensor_height)
    return float(sensor_width)


def fov_from_lens(lens_mm: float, sensor_mm: float = SENSOR_WIDTH_DEFAULT) -> float:
    """Horizontal field of view in degrees for a focal length and sensor size."""
    lens_mm = max(float(lens_mm), 1.0e-6)
    sensor_mm = max(float(sensor_mm), 1.0e-6)
    return math.degrees(2.0 * math.atan(sensor_mm / (2.0 * lens_mm)))


def lens_from_fov(fov_deg: float, sensor_mm: float = SENSOR_WIDTH_DEFAULT) -> float:
    """Focal length in mm for a horizontal field of view and sensor size."""
    fov = clamp(float(fov_deg), 0.01, 179.0)
    return float(sensor_mm) / (2.0 * math.tan(math.radians(fov) * 0.5))


def clamp_lens(lens_mm: float) -> float:
    return clamp(float(lens_mm), LENS_MM_MIN, LENS_MM_MAX)


def clamp_shift(shift: float) -> float:
    return clamp(float(shift), SHIFT_MIN, SHIFT_MAX)


def ndc_y(
    matrix: Sequence[Sequence[float]],
    point: Sequence[float],
    *,
    lens_mm: float = LENS_MM_DEFAULT,
    sensor_width: float = SENSOR_WIDTH_DEFAULT,
    sensor_height: float = SENSOR_HEIGHT_DEFAULT,
    sensor_fit: str = "AUTO",
    aspect: float = 16.0 / 9.0,
    shift_y: float = 0.0,
    ortho_scale: float | None = None,
) -> float | None:
    """Vertical normalised device coordinate (0 bottom, 1 top) of a world point.

    Returns ``None`` when the point is behind the camera (perspective only).
    """
    pos = position_from_matrix(matrix)
    _right, up, back = axes_from_matrix(matrix)
    offset = _sub(_vec(point), pos)
    local_y = _dot(offset, up)
    local_depth = -_dot(offset, back)
    half_y = frame_y_half(sensor_fit, aspect)
    if ortho_scale is not None:
        half_height = float(ortho_scale) * half_y
        if half_height <= 1.0e-9:
            return None
        base = 0.5 + local_y / (2.0 * half_height)
    else:
        if local_depth <= 1.0e-9:
            return None
        sensor = sensor_effective(sensor_width, sensor_height, sensor_fit)
        tan_half = sensor / (2.0 * max(float(lens_mm), 1.0e-6))
        # Blender's view frame is one unit wide at depth 0.5 / tan_half; the vertical
        # half-extent in frame-width units is 2 * half_y * tan_half, so the NDC divisor
        # is twice that: 4 * half_y * tan_half (e.g. 0.368 for 55 mm, 36 mm sensor, 16:9).
        base = 0.5 + (local_y / local_depth) / (4.0 * half_y * tan_half)
    if half_y <= 1.0e-9:
        return base
    # A positive shift_y moves the frame up, so scene points move down.
    return base - float(shift_y) / (2.0 * half_y)


def estimate_vertical_shift(
    leveled_matrix: Sequence[Sequence[float]],
    point: Sequence[float],
    *,
    lens_mm: float = LENS_MM_DEFAULT,
    sensor_width: float = SENSOR_WIDTH_DEFAULT,
    sensor_height: float = SENSOR_HEIGHT_DEFAULT,
    sensor_fit: str = "AUTO",
    aspect: float = 16.0 / 9.0,
    ortho_scale: float | None = None,
    target_ndc_y: float = 0.5,
) -> float | None:
    """Return shift_y that puts ``point`` at ``target_ndc_y`` (default: frame centre)."""
    base = ndc_y(
        leveled_matrix,
        point,
        lens_mm=lens_mm,
        sensor_width=sensor_width,
        sensor_height=sensor_height,
        sensor_fit=sensor_fit,
        aspect=aspect,
        shift_y=0.0,
        ortho_scale=ortho_scale,
    )
    if base is None:
        return None
    half_y = frame_y_half(sensor_fit, aspect)
    if half_y <= 1.0e-9:
        return None
    return clamp_shift((base - float(target_ndc_y)) * 2.0 * half_y)


def frame_distance(dims: Sequence[float], lens_mm: float = LENS_MM_DEFAULT) -> float:
    """Camera distance that frames ``dims``, reusing Stage 05's framing maths.

    Stage 05 frames at 50 mm with ``lighting.frame_view_distance``; longer lenses need more
    distance and wider lenses need less, proportional to focal length.
    """
    sizes = [float(value) for value in dims]
    base = lighting_core.frame_view_distance((sizes[0], sizes[1], sizes[2]))
    return base * (max(float(lens_mm), 1.0e-6) / LENS_MM_DEFAULT)


# Fraction of the rendered frame height/width the product bounding box fills when a
# camera (or Frame) is placed around it. 65 % leaves a visible margin all round.
FRAME_FILL = 0.65


def frame_fit_distance(
    dims: Sequence[float],
    right: Sequence[float],
    up: Sequence[float],
    forward: Sequence[float],
    *,
    lens_mm: float = LENS_MM_DEFAULT,
    sensor_width: float = SENSOR_WIDTH_DEFAULT,
    sensor_height: float = SENSOR_HEIGHT_DEFAULT,
    sensor_fit: str = "AUTO",
    aspect: float = 16.0 / 9.0,
    fill: float = FRAME_FILL,
) -> float:
    """Distance that fits the world-axis bounding box ``dims`` in the camera frame.

    Unlike :func:`frame_distance` (Stage 05's viewport helper, which assumes a 39.6 deg
    vertical field of view), this uses the lens, sensor and rendered frame aspect so the
    product fills ``fill`` of the frame without being cut off at any view angle.
    ``right``, ``up`` and ``forward`` are the camera basis vectors; the target is the
    bounding-box centre. At least :func:`frame_distance` is always returned, so Stage 05's
    framing stays the lower bound.
    """
    sizes = [abs(float(value)) for value in dims]
    lens = max(float(lens_mm), 1.0e-6)
    width = max(float(sensor_width), 1.0e-6)
    height = max(float(sensor_height), 1.0e-6)
    frame_aspect = max(float(aspect), 1.0e-9)
    sensor = sensor_effective(width, height, sensor_fit)
    tan_half = sensor / (2.0 * lens)
    vertical_half_tan = 2.0 * frame_y_half(sensor_fit, frame_aspect) * tan_half
    horizontal_half_tan = vertical_half_tan * frame_aspect
    if vertical_half_tan <= 1.0e-12 or horizontal_half_tan <= 1.0e-12:
        return frame_distance(sizes, lens)
    fraction = clamp(fill, 0.05, 1.0)
    forward_v = _vec(forward)
    right_v = _vec(right)
    up_v = _vec(up)
    needed = 1.0e-4
    for sign_x in (-1.0, 1.0):
        for sign_y in (-1.0, 1.0):
            for sign_z in (-1.0, 1.0):
                corner = (
                    sign_x * sizes[0] * 0.5,
                    sign_y * sizes[1] * 0.5,
                    sign_z * sizes[2] * 0.5,
                )
                depth_offset = _dot(corner, forward_v)
                vertical = abs(_dot(corner, up_v)) / (fraction * vertical_half_tan)
                horizontal = abs(_dot(corner, right_v)) / (
                    fraction * horizontal_half_tan
                )
                needed = max(needed, vertical - depth_offset, horizontal - depth_offset)
    return max(needed, frame_distance(sizes, lens))


def ortho_scale_for(dims: Sequence[float]) -> float:
    """Orthographic scale that fits the largest bounding-box dimension with margin."""
    return max(max(float(value) for value in dims) / ORTHO_FRAME_FILL, ORTHO_SCALE_MIN)


def next_camera_name(existing: Sequence[str]) -> str:
    """Return the next free ``Camera N`` name (starting at 1)."""
    names = set(existing)
    index = 1
    while f"{CAMERA_NAME_PREFIX} {index}" in names:
        index += 1
    return f"{CAMERA_NAME_PREFIX} {index}"


def camera_row_label(name: str, *, locked: bool = False, unsaved: bool = False) -> str:
    """Plain-text row label for the camera list (icons are drawn by the native UI)."""
    label = name + (" (unsaved)" if unsaved else "")
    if locked and name != FREE_CAMERA_NAME:
        label += " [locked]"
    return label


@dataclass(frozen=True)
class CameraEntry:
    """One row of the Camera list."""

    name: str
    locked: bool = False
    unsaved: bool = False
    is_free: bool = False

    @property
    def label(self) -> str:
        return camera_row_label(self.name, locked=self.locked, unsaved=self.unsaved)


def ordered_entries(entries: Sequence[CameraEntry]) -> tuple[CameraEntry, ...]:
    """Free camera first, then the remaining cameras alphabetically."""
    free = [entry for entry in entries if entry.name == FREE_CAMERA_NAME]
    rest = sorted(
        (entry for entry in entries if entry.name != FREE_CAMERA_NAME),
        key=lambda entry: entry.name,
    )
    return tuple(free + rest)


def snapshot_matches(
    live: Any,
    saved: Any,
    *,
    tolerance: float = 1.0e-5,
) -> bool:
    """Recursively compare two JSON-like snapshots with a numeric tolerance."""
    if isinstance(live, dict) and isinstance(saved, dict):
        if set(live.keys()) != set(saved.keys()):
            return False
        return all(
            snapshot_matches(live[key], saved[key], tolerance=tolerance) for key in live
        )
    if isinstance(live, (list, tuple)) and isinstance(saved, (list, tuple)):
        if len(live) != len(saved):
            return False
        return all(
            snapshot_matches(a, b, tolerance=tolerance)
            for a, b in zip(live, saved, strict=True)
        )
    if isinstance(live, bool) or isinstance(saved, bool):
        return bool(live) is bool(saved)
    if isinstance(live, (int, float)) and isinstance(saved, (int, float)):
        return abs(float(live) - float(saved)) <= tolerance
    return live == saved
