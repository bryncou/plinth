# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 05b Image backend pure-Python tests: curve shortcuts, response curves, Plinth Image."""

from __future__ import annotations

import math

import pytest
from plinth.core import image_rig as core


def test_curve_shortcut_points_have_five_fixed_x_positions_and_endpoints() -> None:
    points = core.shortcut_points()
    assert len(points) == 7
    assert points[0] == (0.0, 0.0)
    assert points[-1] == (1.0, 1.0)
    for index, key in enumerate(core.CURVE_SHORTCUT_KEYS):
        x, y = points[index + 1]
        assert x == pytest.approx(core.CURVE_SHORTCUT_X[key])
        assert y == pytest.approx(x)
    assert [core.CURVE_SHORTCUT_X[key] for key in core.CURVE_SHORTCUT_KEYS] == sorted(
        core.CURVE_SHORTCUT_X.values()
    )
    assert core.CURVE_SHORTCUT_LABELS["shadows"] == "Shadows"
    assert core.CURVE_SHORTCUT_LABELS["highlights"] == "Highlights"


def test_curve_shortcut_values_round_trip_and_clamp() -> None:
    values = {
        "shadows": -0.4,
        "midtones": 0.25,
        "lights": 0.0,
        "whites": 0.6,
        "highlights": 1.0,
    }
    points = core.shortcut_points(values)
    back = core.shortcut_values(points)
    for key, expected in values.items():
        assert back[key] == pytest.approx(expected, abs=1.0e-6), key
    # A single slider moves only its own point's y.
    lights = dict(values)
    lights["lights"] = 0.5
    moved = core.shortcut_points(lights)
    for before, after, key in zip(points, moved, ("", *core.CURVE_SHORTCUT_KEYS, ""), strict=True):
        if key == "lights":
            assert after[1] > before[1]
        else:
            assert after == pytest.approx(before)
    assert core.clamp_curve_shortcut(5.0) == 1.0
    assert core.clamp_curve_shortcut(-5.0) == -1.0
    # Extreme slider values stay inside the curve's 0..1 range.
    extreme = {key: 1.0 for key in core.CURVE_SHORTCUT_KEYS}
    assert all(0.0 <= y <= 1.0 for _x, y in core.shortcut_points(extreme))
    assert core.shortcut_values(core.CURVE_DEFAULT_POINTS) == {
        key: 0.0 for key in core.CURVE_SHORTCUT_KEYS
    }


def test_response_curves_and_looks() -> None:
    assert core.RESPONSE_CURVES == ("linear", "low_contrast", "high_contrast")
    assert core.RESPONSE_LABELS["low_contrast"] == "Low contrast"
    assert core.normalize_response("HIGH_CONTRAST") == "high_contrast"
    with pytest.raises(ValueError):
        core.normalize_response("punchy")
    linear = core.response_curve_points("linear")
    low = core.response_curve_points("low_contrast")
    high = core.response_curve_points("high_contrast")
    assert linear == [(0.0, 0.0), (1.0, 1.0)]
    # Low contrast compresses, high contrast expands around the mid point.
    low_mid = dict(low)[0.25]
    high_mid = dict(high)[0.25]
    assert 0.25 < low_mid < 0.5
    assert 0.0 < high_mid < 0.25
    assert dict(low)[0.5] == dict(high)[0.5] == 0.5
    assert core.response_curve_preset_of([(0.0, 0.0), (1.0, 1.0)]) == "linear"
    assert core.response_curve_preset_of(low) == "low_contrast"
    assert core.response_curve_preset_of([(0.0, 0.0), (0.5, 0.9), (1.0, 1.0)]) is None
    # AgX prefixes its contrast looks; Standard/Khronos/Filmic use the bare names.
    assert core.look_candidates("low_contrast") == ("AgX - Low Contrast", "Low Contrast")
    assert core.look_candidates("high_contrast") == ("AgX - High Contrast", "High Contrast")
    assert core.look_candidates("linear") == ("None",)


def test_image_controls_have_identity_defaults_and_ranges() -> None:
    defaults = core.default_image_controls()
    assert set(defaults) == {control.key for control in core.IMAGE_CONTROLS}
    for key in (
        "contrast",
        "contrast_on",
        "saturation",
        "saturation_on",
        "vibrance",
        "vibrance_on",
        "denoise_blend",
        "denoise_on",
        "bloom_on",
    ):
        assert defaults[key] == 0.0, key
    assert defaults["bloom_intensity"] == 1.0
    assert defaults["bloom_radius"] == 0.5
    assert defaults["bloom_threshold"] == 1.0
    assert core.IMAGE_SECTION_ON_KEY == {
        "contrast": "contrast_on",
        "saturation": "saturation_on",
        "vibrance": "vibrance_on",
        "denoise": "denoise_on",
        "bloom": "bloom_on",
        "vignette": "vignette_on",
        "aberration": "aberration_on",
    }
    sections = {section for section, _label, _on_key in core.IMAGE_SECTIONS}
    assert sections == set(core.IMAGE_SECTION_ON_KEY)
    for control in core.IMAGE_CONTROLS:
        assert control.key in core.IMAGE_CONTROL_BY_KEY
        assert control.minimum <= control.default <= control.maximum
        assert control.section in sections
    with pytest.raises(KeyError):
        core.clamp_image_control("nope", 1.0)
    assert core.clamp_image_control("contrast", 9.0) == 1.0
    assert core.clamp_image_control("contrast", -9.0) == -1.0
    assert core.clamp_image_control("denoise_blend", 2.0) == 1.0
    assert core.section_for_control("bloom_on") == "bloom"


def test_contrast_saturation_vibrance_and_bloom_maths() -> None:
    assert core.contrast_slope(0.0) == pytest.approx(1.0)
    assert core.contrast_offset(0.0) == pytest.approx(0.0)
    assert core.contrast_slope(1.0) == pytest.approx(2.0)
    assert core.contrast_slope(-1.0) == pytest.approx(0.5)
    # The pivot stays fixed: slope * pivot + offset = pivot.
    for contrast in (-0.7, 0.0, 0.4, 1.0):
        pivot = core.contrast_slope(contrast) * core.CONTRAST_PIVOT + core.contrast_offset(
            contrast
        )
        assert pivot == pytest.approx(core.CONTRAST_PIVOT)
    assert core.saturation_value(0.0) == pytest.approx(1.0)
    assert core.saturation_value(0.5) == pytest.approx(1.5)
    assert core.saturation_value(-1.0) == pytest.approx(0.0)
    # Vibrance moves pale colours more than saturated ones and never boosts a pure vivid one.
    vivid = core.vibrance_factor(0.8, 0.9)
    pale = core.vibrance_factor(0.8, 0.2)
    assert pale > vivid > 1.0
    assert core.vibrance_factor(0.8, 1.0) == pytest.approx(1.0)
    assert core.vibrance_factor(-0.8, 0.2) < 1.0
    assert core.vibrance_factor(0.0, 0.2) == pytest.approx(1.0)
    strength, size, threshold = core.bloom_parameters(9.0, -1.0, 50.0)
    assert (strength, size, threshold) == (2.0, 0.0, 10.0)
    assert core.bloom_parameters(1.0, 0.5, 1.0) == (1.0, 0.5, 1.0)
    assert math.isfinite(core.inv_weight(0.25))
    assert core.inv_weight(0.25) == pytest.approx(0.75)


def test_vignette_keeps_the_middle_and_darkens_the_corners() -> None:
    assert core.vignette_factor(0.0, 1.0, 0.5) == 1.0
    assert core.vignette_factor(1.0, 1.0, 0.5) == 0.0
    assert core.vignette_factor(1.0, 0.0, 0.5) == 1.0
    # A larger size leaves more of the image clear.
    assert core.vignette_factor(0.8, 1.0, 0.8) > core.vignette_factor(0.8, 1.0, 0.2)
