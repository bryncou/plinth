# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Choose What Shows: the choice table and its JSON round trip (pure)."""

from __future__ import annotations

import re

from helpers import EXTENSION_DIR
from plinth.core import screen_choices as core

ASSET_BROWSER = EXTENSION_DIR / "ui" / "asset_browser.py"

EXPECTED_DEFAULTS = {
    "top_select": False,
    "top_move": False,
    "top_place_highlight": False,
    "top_camera": False,
    "top_set_target": False,
    "top_frame": False,
    "top_walkthrough": False,
    "top_search": False,
    "lib_folders": True,
    "lib_materials": True,
    "lib_colours": True,
    "lib_environments": True,
    "lib_lighting": True,
    "lib_backplates": True,
    "lib_models": True,
    "lib_favourites": True,
    "lib_add_favourite": True,
}


def test_defaults_and_labels_match_the_table() -> None:
    assert core.DEFAULTS == EXPECTED_DEFAULTS
    labels = {choice.key: choice.label for choice in core.CHOICES}
    assert labels["top_select"] == "Select"
    assert labels["top_move"] == "Move"
    assert labels["top_place_highlight"] == "Place Highlight"
    assert labels["top_camera"] == "Camera"
    assert labels["top_set_target"] == "Set target"
    assert labels["top_frame"] == "Frame"
    assert labels["top_walkthrough"] == "Walkthrough"
    assert labels["top_search"] == "Search"
    assert labels["lib_folders"] == "Folder list"
    assert labels["lib_add_favourite"] == "Add to Favourites button"
    assert [choice.key for choice in core.choices_in(core.GROUP_TOP)] == [
        key for key in EXPECTED_DEFAULTS if key.startswith("top_")
    ]
    assert [choice.key for choice in core.choices_in(core.GROUP_LIBRARY)] == [
        key for key in EXPECTED_DEFAULTS if key.startswith("lib_")
    ]
    folder = core.BY_KEY["lib_folders"]
    assert folder.description == (
        "Off gives the thumbnails the whole width and moves the categories to a dropdown"
    )


def test_category_labels_come_from_the_category_buttons() -> None:
    source = ASSET_BROWSER.read_text(encoding="utf-8")
    pairs = dict(
        re.findall(r'"id": "([A-Z]+)",\s*\n\s*"category":.*?\n\s*"label": "([^"]+)"', source)
    )
    assert pairs["MODELS"] == "Models"
    for category_id, label in pairs.items():
        key = core.category_choice_key(category_id)
        assert core.BY_KEY[key].label == label, (key, label)


def test_dump_and_load_round_trip() -> None:
    changed = {key: not value for key, value in EXPECTED_DEFAULTS.items()}
    text = core.dump(changed)
    assert core.load(text) == changed
    assert core.load(core.dump(core.DEFAULTS)) == core.DEFAULTS


def test_bad_json_unknown_and_missing_keys_and_non_booleans_fall_back() -> None:
    assert core.load("") == core.DEFAULTS
    assert core.load("{not json") == core.DEFAULTS
    assert core.load("[]") == core.DEFAULTS
    assert core.load('"text"') == core.DEFAULTS
    loaded = core.load('{"top_move": true, "unknown": false, "lib_folders": "no"}')
    assert loaded["top_move"] is True
    assert loaded["lib_folders"] is True
    assert "unknown" not in loaded
    assert loaded["top_select"] is False
    partial = core.load('{"top_search": true}')
    assert partial["top_search"] is True
    assert all(
        partial[key] == default
        for key, default in core.DEFAULTS.items()
        if key != "top_search"
    )
    assert core.dump({"top_move": "yes", "unknown": True}) == core.dump(core.DEFAULTS)
