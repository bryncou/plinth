# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Image styles and output sizes: names, stored settings and linked sizes."""

from __future__ import annotations

import pytest
from plinth.core import image_rig as rig_core
from plinth.core import image_styles as core

# Blender RNA ranges for the view settings a look may set.
LOOK_VIEW_RANGES = {
    "exposure": (-32.0, 32.0),
    "use_white_balance": (False, True),
    "white_balance_temperature": (1800.0, 100000.0),
    "white_balance_tint": (-500.0, 500.0),
}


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


def test_looks_match_the_agreed_values() -> None:
    expected = {
        "crisp_catalogue": (
            "Crisp Catalogue",
            {},
            {"contrast": 0.15, "vibrance": 0.15},
        ),
        "soft_airy": (
            "Soft and Airy",
            {"exposure": 0.2},
            {
                "contrast": -0.25,
                "saturation": -0.1,
                "bloom_intensity": 0.35,
                "bloom_radius": 0.7,
                "bloom_threshold": 0.9,
            },
        ),
        "rich_colour": (
            "Rich Colour",
            {"exposure": -0.1},
            {"contrast": 0.12, "saturation": 0.12, "vibrance": 0.3},
        ),
        "dramatic": (
            "Dramatic",
            {"exposure": -0.35},
            {"contrast": 0.45, "vignette_strength": 0.65, "vignette_size": 0.35},
        ),
        "warm_film": (
            "Warm Film",
            {
                "use_white_balance": True,
                "white_balance_temperature": 7400.0,
                "white_balance_tint": 10.0,
            },
            {
                "contrast": -0.1,
                "saturation": -0.15,
                "vignette_strength": 0.35,
                "vignette_size": 0.45,
                "aberration": 0.12,
            },
        ),
        "cool_clean": (
            "Cool and Clean",
            {
                "use_white_balance": True,
                "white_balance_temperature": 6200.0,
                "white_balance_tint": 10.0,
            },
            {"contrast": 0.15, "saturation": -0.1},
        ),
        "black_white": (
            "Black and White",
            {"exposure": -0.3},
            {"contrast": 0.15, "saturation": -1.0},
        ),
    }
    assert list(core.LOOKS) == list(expected)
    for look_id, (name, view, controls) in expected.items():
        data = core.LOOKS[look_id]
        assert data["name"] == name
        shift = {"exposure": data["exposure"]} if data["exposure"] else {}
        assert {**data["view"], **shift} == view, look_id
        assert {
            key: value for key, value in data["controls"].items() if not key.endswith("_on")
        } == controls, look_id


def test_looks_have_valid_keys_ranges_and_switch_every_used_section_on() -> None:
    for look_id, data in core.LOOKS.items():
        assert isinstance(data["name"], str) and data["name"], look_id
        assert "exposure" not in data["view"], "a look shifts the exposure, it never sets it"
        for key, value in {**data["view"], "exposure": data["exposure"]}.items():
            assert key in LOOK_VIEW_RANGES, (look_id, key)
            low, high = LOOK_VIEW_RANGES[key]
            assert low <= value <= high, (look_id, key, value)
        controls = data["controls"]
        for key, value in controls.items():
            assert key in rig_core.IMAGE_CONTROL_BY_KEY, (look_id, key)
            control = rig_core.IMAGE_CONTROL_BY_KEY[key]
            assert control.minimum <= value <= control.maximum, (look_id, key, value)
        used_sections = {
            rig_core.IMAGE_CONTROL_BY_KEY[key].section
            for key in controls
            if not key.endswith("_on")
        }
        for section in used_sections:
            on_key = rig_core.IMAGE_SECTION_ON_KEY[section]
            assert controls.get(on_key) == 1.0, (look_id, section)
        for key, value in controls.items():
            if key.endswith("_on"):
                assert key in rig_core.IMAGE_SECTION_BY_ON_KEY, (look_id, key)
                assert value == 1.0, (look_id, key)


def test_size_presets_are_valid() -> None:
    for preset in core.SIZE_PRESETS:
        if preset is not None:
            _label, width, height = preset
            assert core.clamp_size(width) == width and core.clamp_size(height) == height
