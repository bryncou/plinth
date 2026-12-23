# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Which parts of Studio are on screen: the choice table and its JSON form (no bpy).

The top row buttons are off by default because they were removed from v11; the Library
choices are on by default so a fresh install looks the same as v11.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

GROUP_TOP = "top"
GROUP_LIBRARY = "library"

FILENAME = "screen_choices.json"

FOLDER_LIST_DESCRIPTION = (
    "Off gives the thumbnails the whole width and moves the categories to a dropdown"
)


@dataclass(frozen=True)
class Choice:
    """One checkbox of the Choose What Shows panel."""

    key: str
    label: str
    default: bool
    group: str
    description: str


CHOICES: tuple[Choice, ...] = (
    Choice("top_select", "Select", False, GROUP_TOP, "Show Select in the top row"),
    Choice("top_move", "Move", False, GROUP_TOP, "Show Move in the top row"),
    Choice(
        "top_place_highlight",
        "Place Highlight",
        False,
        GROUP_TOP,
        "Show Place Highlight in the top row",
    ),
    Choice("top_camera", "Camera", False, GROUP_TOP, "Show Camera in the top row"),
    Choice("top_set_target", "Set target", False, GROUP_TOP, "Show Set target in the top row"),
    Choice("top_frame", "Frame", False, GROUP_TOP, "Show Frame in the top row"),
    Choice("top_walkthrough", "Walkthrough", False, GROUP_TOP, "Show Walkthrough in the top row"),
    Choice("top_search", "Search", False, GROUP_TOP, "Show Search in the top row"),
    Choice(
        "lib_folders",
        "Folder list",
        True,
        GROUP_LIBRARY,
        FOLDER_LIST_DESCRIPTION,
    ),
    Choice(
        "lib_materials", "Materials", True, GROUP_LIBRARY, "Show the Materials category button"
    ),
    Choice("lib_colours", "Colours", True, GROUP_LIBRARY, "Show the Colours category button"),
    Choice(
        "lib_environments",
        "Environments",
        True,
        GROUP_LIBRARY,
        "Show the Environments category button",
    ),
    Choice("lib_lighting", "Lighting", True, GROUP_LIBRARY, "Show the Lighting category button"),
    Choice(
        "lib_backplates", "Backplates", True, GROUP_LIBRARY, "Show the Backplates category button"
    ),
    Choice("lib_models", "Models", True, GROUP_LIBRARY, "Show the Models category button"),
    Choice(
        "lib_favourites", "Favourites", True, GROUP_LIBRARY, "Show the Favourites category button"
    ),
    Choice(
        "lib_add_favourite",
        "Add to Favourites button",
        True,
        GROUP_LIBRARY,
        "Show the Add to Favourites button under the categories",
    ),
)

BY_KEY: dict[str, Choice] = {choice.key: choice for choice in CHOICES}
DEFAULTS: dict[str, bool] = {choice.key: choice.default for choice in CHOICES}

# The seven Library category buttons, in the order of asset_browser.CATEGORY_BUTTONS.
LIBRARY_CATEGORY_KEYS: tuple[str, ...] = (
    "lib_materials",
    "lib_colours",
    "lib_environments",
    "lib_lighting",
    "lib_backplates",
    "lib_models",
    "lib_favourites",
)


def choices_in(group: str) -> tuple[Choice, ...]:
    """The choices of one panel column, in display order."""
    return tuple(choice for choice in CHOICES if choice.group == group)


def category_choice_key(category_id: str) -> str:
    """The choice key for a Library category enum id (e.g. ``MODELS`` -> ``lib_models``)."""
    return f"lib_{str(category_id).lower()}"


def category_choice_enabled(category_id: str, values: Mapping[str, Any]) -> bool:
    """Whether the category button for ``category_id`` is ticked in ``values``."""
    key = category_choice_key(category_id)
    value = values.get(key, DEFAULTS.get(key, False))
    return bool(value) if isinstance(value, bool) else bool(DEFAULTS.get(key, False))


def load(text: str) -> dict[str, bool]:
    """Read choices from JSON; broken data, unknown keys and non-booleans fall back safely."""
    values = dict(DEFAULTS)
    try:
        raw = json.loads(text)
    except (TypeError, ValueError):
        return values
    if not isinstance(raw, dict):
        return values
    for key, value in raw.items():
        if key in values and isinstance(value, bool):
            values[key] = value
    return values


def dump(choices: Mapping[str, Any]) -> str:
    """Write every known choice as JSON; missing or non-boolean values use their default."""
    values: dict[str, bool] = {}
    for key, default in DEFAULTS.items():
        value = choices.get(key, default) if isinstance(choices, Mapping) else default
        values[key] = value if isinstance(value, bool) else default
    return json.dumps(values, indent=2) + "\n"
