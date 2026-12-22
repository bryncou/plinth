# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Environment tab rules: contrast gain, backplate crop and Flatten ground values."""

from __future__ import annotations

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
