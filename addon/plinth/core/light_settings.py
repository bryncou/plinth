# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""How light is calculated: the five Lighting presets and the user's own (pure data).

A preset is a set of :class:`LightSettings`. Which preset is active is never stored: it is
found by comparing the scene's real values with each preset, so it can't go stale when a value
is changed somewhere else or the file was made in plain Blender.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields, replace
from typing import Any

TECHNIQUE_PRODUCT = "PRODUCT"
TECHNIQUE_INTERIOR = "INTERIOR"
TECHNIQUES: tuple[tuple[str, str, str], ...] = (
    (TECHNIQUE_PRODUCT, "Product", "Best for one product lit by lights and an environment"),
    (
        TECHNIQUE_INTERIOR,
        "Interior",
        "Learns where light comes from, for rooms and enclosed products. "
        "Only changes renders made on the CPU",
    ),
)

SHADOW_QUALITY_MIN = 1
SHADOW_QUALITY_MAX = 5
SHADOW_QUALITY_DEFAULT = 3
RAY_BOUNCES_MIN = 1
RAY_BOUNCES_MAX = 64
GI_BOUNCES_MAX = 32
TRANSPARENT_BOUNCES_MIN = 8

CUSTOM = "CUSTOM"
PRESETS_FILENAME = "plinth_lighting_presets.json"


@dataclass(frozen=True)
class LightSettings:
    """The values shown under the Lighting presets."""

    shadow_quality: int = SHADOW_QUALITY_DEFAULT
    ground_illumination: bool = True
    ray_bounces: int = 12
    global_illumination: bool = True
    gi_bounces: int = 4
    caustics: bool = False
    technique: str = TECHNIQUE_PRODUCT


@dataclass(frozen=True)
class LightPreset:
    key: str
    name: str
    description: str
    settings: LightSettings


PRESETS: tuple[LightPreset, ...] = (
    LightPreset(
        "PERFORMANCE",
        "Performance",
        "Fastest: direct light and few bounces, for setting up a scene",
        LightSettings(1, False, 4, False, 1, False, TECHNIQUE_PRODUCT),
    ),
    LightPreset(
        "BASIC",
        "Basic",
        "Direct light and shadows, with enough bounces for simple glass",
        LightSettings(2, False, 8, False, 1, False, TECHNIQUE_PRODUCT),
    ),
    LightPreset(
        "PRODUCT",
        "Product",
        "Light bounces between parts. A good start for most products",
        LightSettings(3, True, 12, True, 4, False, TECHNIQUE_PRODUCT),
    ),
    LightPreset(
        "INTERIOR",
        "Interior",
        "More bounced light, for rooms and the inside of products",
        LightSettings(3, True, 16, True, 12, False, TECHNIQUE_INTERIOR),
    ),
    LightPreset(
        "JEWELLERY",
        "Jewellery",
        "Many bounces and caustics, for gems, glass and polished metal. Slowest",
        LightSettings(4, True, 32, True, 8, True, TECHNIQUE_PRODUCT),
    ),
)
PRESET_BY_KEY: dict[str, LightPreset] = {preset.key: preset for preset in PRESETS}


def _clamp(value: Any, low: int, high: int) -> int:
    return max(low, min(high, int(value)))


def normalise(values: Mapping[str, Any]) -> LightSettings:
    """Build settings from loose values (a JSON preset), clamped, unknown keys ignored."""
    known = {field.name for field in fields(LightSettings)}
    merged = {**asdict(LightSettings()), **{k: v for k, v in values.items() if k in known}}
    technique = str(merged["technique"]).upper()
    if technique not in {item[0] for item in TECHNIQUES}:
        technique = TECHNIQUE_PRODUCT
    return LightSettings(
        shadow_quality=_clamp(merged["shadow_quality"], SHADOW_QUALITY_MIN, SHADOW_QUALITY_MAX),
        ground_illumination=bool(merged["ground_illumination"]),
        ray_bounces=_clamp(merged["ray_bounces"], RAY_BOUNCES_MIN, RAY_BOUNCES_MAX),
        global_illumination=bool(merged["global_illumination"]),
        gi_bounces=_clamp(merged["gi_bounces"], 1, GI_BOUNCES_MAX),
        caustics=bool(merged["caustics"]),
        technique=technique,
    )


def same(first: LightSettings, second: LightSettings, *, has_ground: bool = True) -> bool:
    """Whether two settings give the same image.

    Bounces don't count while global illumination is off, nor does ground illumination in a
    scene without a Ground.
    """
    if not has_ground:
        second = replace(second, ground_illumination=first.ground_illumination)
    if not first.global_illumination and not second.global_illumination:
        first = replace(first, gi_bounces=1)
        second = replace(second, gi_bounces=1)
    return first == second


def matching_preset(settings: LightSettings, *, has_ground: bool = True) -> str:
    """Key of the built-in preset these settings equal, or ``CUSTOM``."""
    for preset in PRESETS:
        if same(preset.settings, settings, has_ground=has_ground):
            return preset.key
    return CUSTOM


def matching_custom(
    settings: LightSettings, presets: Mapping[str, LightSettings], *, has_ground: bool = True
) -> str:
    """Name of the saved preset these settings equal, or an empty string."""
    for name, saved in presets.items():
        if same(saved, settings, has_ground=has_ground):
            return name
    return ""


def map_resolution(quality: int) -> int:
    """Environment sampling map size for a shadow quality of 1 to 5 (256 to 4096 px)."""
    return 128 * 2 ** _clamp(quality, SHADOW_QUALITY_MIN, SHADOW_QUALITY_MAX)


def quality_from_resolution(resolution: int) -> int:
    """Shadow quality closest to an environment sampling map size."""
    return min(
        range(SHADOW_QUALITY_MIN, SHADOW_QUALITY_MAX + 1),
        key=lambda quality: abs(map_resolution(quality) - int(resolution)),
    )


def dump_presets(presets: Mapping[str, LightSettings]) -> str:
    return json.dumps({name: asdict(value) for name, value in presets.items()}, indent=2)


def load_presets(text: str) -> dict[str, LightSettings]:
    """Read saved presets; a damaged file gives no presets instead of an error."""
    try:
        raw = json.loads(text)
    except ValueError:
        return {}
    if not isinstance(raw, dict):
        return {}
    presets: dict[str, LightSettings] = {}
    for name, values in raw.items():
        if isinstance(values, dict):
            try:
                presets[str(name)] = normalise(values)
            except (TypeError, ValueError):
                continue
    return presets
