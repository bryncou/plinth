# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Environment tab rules: contrast gain, backplate crop and Flatten ground values."""

from __future__ import annotations

import math

import pytest
from plinth.core import environment as env


def test_contrast_gain_and_clamp() -> None:
    assert env.contrast_gain(2.0, 4.0) == 0.5
    assert env.contrast_gain(0.0, 1.0) == 1.0  # A black HDRI stays black.
    assert env.clamp_contrast(99.0) == env.CONTRAST_MAX
    assert env.clamp_contrast(0.0) == env.CONTRAST_MIN


@pytest.mark.parametrize(
    ("image", "frame", "scale"),
    [
        ((300, 100), (100, 100), (1.0 / 3.0, 1.0)),
        ((100, 300), (100, 100), (1.0, 1.0 / 3.0)),
        ((1920, 1080), (960, 540), (1.0, 1.0)),
        ((0, 0), (100, 100), (1.0, 1.0)),
    ],
)
def test_cover_fit_crops_the_centre(image, frame, scale) -> None:
    location, result = env.cover_fit(image, frame)
    assert result == pytest.approx(scale)
    assert location == pytest.approx(tuple((1.0 - part) / 2.0 for part in scale))


def test_dome_height_round_trip_and_limits() -> None:
    eye = env.dome_eye_height(10.0, 1.0)
    assert eye == pytest.approx(2.5)
    assert env.dome_height(10.0, eye) == pytest.approx(1.0)
    # The projection point stays between the floor and the top of the dome.
    assert 0.0 < env.dome_eye_height(10.0, -100.0) < env.dome_eye_height(10.0, 100.0) < 10.0


def test_pin_angles_and_names() -> None:
    for angles in ((0.0, 0.0), (0.9, 0.5), (-2.0, -1.2), (3.0, 1.5)):
        assert env.pin_angles(env.pin_direction(*angles)) == pytest.approx(angles)
    assert env.pin_angles((0.0, 2.0, 0.0)) == pytest.approx((1.5707963, 0.0))
    assert env.next_pin_name([]) == "Pin 1"
    assert env.next_pin_name(["Pin 1", "Rim", "Pin 3"]) == "Pin 2"


def test_stretched_pin_axes_and_length() -> None:
    # In the middle of the picture: flat runs to the right, a quarter turn stands up.
    along, across = env.pin_axes(0.0, 0.0, 0.0)
    assert along == pytest.approx((0.0, -1.0, 0.0)) and across == pytest.approx((0.0, 0.0, 1.0))
    along, _across = env.pin_axes(0.0, 0.0, math.pi / 2.0)
    assert along == pytest.approx((0.0, 0.0, 1.0))
    for angles in ((0.9, 0.5, 0.3), (-2.0, -1.2, 2.0)):
        axes = (env.pin_direction(*angles[:2]), *env.pin_axes(*angles))
        for i, first in enumerate(axes):
            for j, second in enumerate(axes):
                dot = sum(a * b for a, b in zip(first, second, strict=True))
                assert dot == pytest.approx(float(i == j), abs=1.0e-12)
    # Round pins have no line; the longest strip closes a ring.
    assert env.pin_half_line(0.5, 1.0) == env.pin_half_line(0.5, 0.0) == 0.0
    assert env.pin_half_line(0.5, 5.0) == pytest.approx(1.0)
    assert env.pin_half_line(3.0, 20.0) == pytest.approx(math.pi)


def test_picture_uv_and_angles_are_inverse() -> None:
    for rotation in (0.0, 0.5, math.pi / 2.0, -2.0):
        for azimuth in (0.0, 0.9, -2.0, math.pi - 0.01, -math.pi + 0.01):
            for elevation in (0.0, 0.4, -1.2, math.pi / 2.0):
                u, v = env.picture_uv(azimuth, elevation, rotation)
                assert 0.0 <= u < 1.0 and 0.0 <= v <= 1.0
                got = env.picture_angles(u, v, rotation)
                assert got[0] == pytest.approx(env.wrap_angle(azimuth), abs=1.0e-9)
                assert got[1] == pytest.approx(elevation, abs=1.0e-9)


def test_picture_rotation_moves_content_and_pins() -> None:
    # No rotation: the middle of the HDRI sits in the middle of the picture.
    assert env.picture_uv(0.0, 0.0, 0.0) == pytest.approx((0.5, 0.5))
    assert env.picture_angles(0.5, 0.5, 0.0) == pytest.approx((0.0, 0.0))
    # A quarter turn moves HDRI azimuth 0 a quarter of the width to the right.
    assert env.picture_uv(0.0, 0.0, math.pi / 2.0) == pytest.approx((0.75, 0.5))
    # Pressing the middle of a turned picture sets the pin where that pixel shows.
    assert env.picture_angles(0.5, 0.5, math.pi / 2.0) == pytest.approx((math.pi / 2.0, 0.0))
    # Horizontal wraps, vertical is limited to -90..90 degrees.
    assert env.picture_angles(1.25, 0.5, 0.0)[0] == pytest.approx(math.pi / 2.0)
    assert env.picture_angles(-0.25, 0.5, 0.0)[0] == pytest.approx(-math.pi / 2.0)
    assert env.picture_angles(0.5, 2.0, 0.0)[1] == pytest.approx(math.pi / 2.0)
    assert env.picture_angles(0.5, -2.0, 0.0)[1] == pytest.approx(-math.pi / 2.0)
