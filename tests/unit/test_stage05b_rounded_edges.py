# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 05b rounded-edges pure-Python tests: quality, units and metadata reading."""

from __future__ import annotations

import math

import pytest
from plinth.core import rounded_edges as core


def test_quality_choices_map_to_bevel_samples() -> None:
    assert core.QUALITIES == ("draft", "standard", "high")
    assert core.QUALITY_LABELS == {"draft": "Draft", "standard": "Standard", "high": "High"}
    assert core.quality_samples("draft") == 4
    assert core.quality_samples("standard") == 8
    assert core.quality_samples("high") == 16
    assert core.normalize_quality("HIGH") == "high"
    with pytest.raises(ValueError):
        core.normalize_quality("ultra")
    assert core.quality_from_props({"plinth_round_quality": "high"}) == "high"
    assert core.quality_from_props({"plinth_round_quality": "bogus"}) == core.QUALITY_DEFAULT
    assert core.quality_from_props({}) == core.QUALITY_DEFAULT


def test_combined_samples_takes_the_highest_quality() -> None:
    assert core.combined_samples(["draft", "high"]) == 16
    assert core.combined_samples(["draft", "standard"]) == 8
    assert core.combined_samples(["draft"]) == 4
    assert core.combined_samples([]) == 8
    assert core.combined_samples(["bogus"]) == 8


def test_radius_units_and_property_reading() -> None:
    assert core.radius_m(1.0) == pytest.approx(0.001)
    assert core.radius_m(2.5) == pytest.approx(0.0025)
    assert core.radius_mm(0.001) == pytest.approx(1.0)
    assert core.radius_mm(0.0025) == pytest.approx(2.5)
    assert core.radius_m(0.0) == 0.0
    assert core.radius_mm(0.0) == 0.0
    assert core.radius_m(-3.0) == 0.0
    assert core.clamp_radius_mm(-1.0) == 0.0
    assert core.clamp_radius_mm(99999.0) == core.RADIUS_MM_MAX
    assert core.is_rounding_on(0.0) is False
    assert core.is_rounding_on(1.0) is True
    # plinth_round_mm is the readable millimetre value; plinth_round_m is the metres fallback.
    assert core.radius_from_props(
        {core.KEY_ROUND_MM: 2.0, core.KEY_ROUND_M: 0.002}
    ) == pytest.approx(2.0)
    assert core.radius_from_props({core.KEY_ROUND_M: 0.002}) == pytest.approx(2.0)
    assert core.radius_from_props({}) == 0.0
    assert core.radius_from_props({core.KEY_ROUND_MM: "bad", core.KEY_ROUND_M: 0.001}) == (
        pytest.approx(1.0)
    )


def test_node_and_property_names_match_the_spec() -> None:
    assert core.NODE_NAME == "Plinth Rounded Edges"
    assert core.ATTRIBUTE_NAME == "plinth_round_m"
    assert core.KEY_ROUND_MM == "plinth_round_mm"
    assert core.KEY_ROUND_M == "plinth_round_m"
    assert core.KEY_ROUND_QUALITY == "plinth_round_quality"
    assert core.DEFAULT_RADIUS_MM == 1.0


def test_minimum_edge_angle_range_and_names() -> None:
    assert core.KEY_ROUND_MIN_ANGLE == "plinth_round_min_angle"
    assert core.DEFAULT_MIN_ANGLE == pytest.approx(math.radians(30.0))
    assert core.clamp_min_angle(-1.0) == 0.0
    assert core.clamp_min_angle(10.0) == pytest.approx(math.radians(90.0))
    assert core.mix_node_name(0) == "Plinth Rounded Edges Mix"
    assert core.mix_node_name(1) == "Plinth Rounded Edges Mix 2"
    # The other nodes share the prefix but are not Bevel nodes.
    assert core.is_bevel_node_name(core.bevel_node_name(1))
    assert not core.is_bevel_node_name(core.ANGLE_NODE_NAME)
    assert not core.is_bevel_node_name(core.mix_node_name(1))
