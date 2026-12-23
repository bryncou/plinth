# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The Library's content records and the names of recoloured finishes (pure)."""

from __future__ import annotations

import re
import sys

import pytest
from helpers import REPO_ROOT
from plinth.core import catalog, drops, finishes

sys.path.insert(0, str(REPO_ROOT / "tools"))

import gen_library_sources  # noqa: E402
import library_content as content  # noqa: E402

SECTIONS = (
    (content.COLOURS, catalog.COLOUR_UUIDS),
    (content.ENVIRONMENTS, catalog.ENVIRONMENT_UUIDS),
    (content.BACKPLATES, catalog.BACKPLATE_UUIDS),
    (content.MODELS, catalog.MODEL_UUIDS),
)


def test_every_item_has_a_folder_a_source_and_a_free_licence() -> None:
    for items, folders in SECTIONS:
        assert {item.family for item in items} == set(folders)
        assert len({item.name for item in items}) == len(items)
        for item in items:
            assert item.licence == "CC0-1.0" and item.author and item.description, item.name
            assert item.source.startswith(("Self-made", "https://polyhaven.com/a/")), item.name


def test_sources_file_is_up_to_date() -> None:
    assert gen_library_sources.OUTPUT.read_text(encoding="utf-8") == gen_library_sources.text()


def test_colours_are_hex_and_models_use_library_finishes() -> None:
    assert all(re.fullmatch(r"#[0-9A-F]{6}", colour.hex) for colour in content.COLOURS)
    used = {finish for model in content.MODELS for finish in model.finishes}
    assert used <= set(finishes.FINISH_LIBRARY_BY_ID)


@pytest.mark.parametrize(
    ("name", "previous", "expected"),
    [
        ("White Satin Plastic", "", "Teal Satin Plastic"),
        ("Bright Red Satin Plastic", "Bright Red", "Teal Satin Plastic"),
        ("Speaker Shell", "", "Speaker Shell, Teal"),
        ("Speaker Shell, Bright Red", "Bright Red", "Speaker Shell, Teal"),
    ],
)
def test_recoloured_name(name: str, previous: str, expected: str) -> None:
    assert drops.recoloured_name(name, "Teal", previous) == expected
