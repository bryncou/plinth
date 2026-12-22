# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Image styles and output sizes: names, stored settings and linked sizes."""

from __future__ import annotations

import pytest
from plinth.core import image_styles as core


def test_names_stay_unique() -> None:
    assert core.unique_name("Warm", set()) == "Warm"
    assert core.unique_name("Warm", {"Warm"}) == "Warm 2"
    assert core.unique_name("Warm 2", {"Warm", "Warm 2"}) == "Warm 3"
    assert core.unique_name("  ", {core.NEW_STYLE_NAME}) == f"{core.NEW_STYLE_NAME} 2"


def test_stored_settings_survive_and_damage_reads_as_empty() -> None:
    look = {"view": {"exposure": 0.5}, "curves": [[[0.0, 0.0, "AUTO"]]]}
    assert core.load_look(core.dump_look(look)) == look
    for damaged in ("", "{", "[1]", "null"):
        assert core.load_look(damaged) == {}


@pytest.mark.parametrize("size", [(1920, 1080), (1080, 1350), (4961, 3508)])
def test_linked_size_comes_back_after_going_small(size: tuple[int, int]) -> None:
    width, height = size
    aspect = core.aspect_of(width, height)
    small = core.clamp_size(37)
    small_height = core.clamp_size(small / aspect)
    kept = core.aspect_of(small, small_height, aspect)
    assert kept == aspect
    assert core.clamp_size(width / kept) == height


def test_a_size_set_elsewhere_replaces_the_remembered_shape() -> None:
    assert core.aspect_of(1000, 1000, 16.0 / 9.0) == 1.0


def test_size_presets_are_valid() -> None:
    for preset in core.SIZE_PRESETS:
        if preset is not None:
            _label, width, height = preset
            assert core.clamp_size(width) == width and core.clamp_size(height) == height
