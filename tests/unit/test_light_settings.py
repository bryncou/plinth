# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Lighting presets: matching, limits and the saved presets file."""

from __future__ import annotations

from dataclasses import replace

from plinth.core import light_settings as core


def test_every_built_in_preset_is_recognised() -> None:
    assert len({preset.key for preset in core.PRESETS}) == len(core.PRESETS) == 5
    for preset in core.PRESETS:
        assert core.matching_preset(preset.settings) == preset.key
        assert core.normalise(core.asdict(preset.settings)) == preset.settings


def test_changed_settings_are_custom() -> None:
    changed = replace(core.PRESETS[2].settings, ray_bounces=21)
    assert core.matching_preset(changed) == core.CUSTOM
    assert core.matching_custom(changed, {"Mine": changed}) == "Mine"
    assert core.matching_custom(changed, {}) == ""


def test_shadow_quality_round_trips() -> None:
    for quality in range(core.SHADOW_QUALITY_MIN, core.SHADOW_QUALITY_MAX + 1):
        assert core.quality_from_resolution(core.map_resolution(quality)) == quality


def test_saved_presets_survive_and_damage_is_ignored() -> None:
    saved = {"Mine": replace(core.PRESETS[0].settings, caustics=True)}
    assert core.load_presets(core.dump_presets(saved)) == saved
    for damaged in ("", "[]", '{"Mine": 3}', '{"Mine": {"ray_bounces": "many"}}'):
        assert core.load_presets(damaged) == {}
    loose = core.load_presets('{"Mine": {"ray_bounces": 99999, "other": 1}}')["Mine"]
    assert loose.ray_bounces == core.RAY_BOUNCES_MAX
