# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Rounded edges backend rules (Stage 05b, moved from Stage 07 section 3).

The mesh is never changed. Each part carries its radius as object metadata
(``plinth_round_mm`` in millimetres for the UI, and ``plinth_round_m`` in metres as the
internal value the material's Attribute node reads). Each material that has a BSDF gets
one idempotent node named ``Plinth Rounded Edges``:

    Attribute (type Object, name plinth_round_m) -> Factor -> Bevel Radius
    existing bump/normal source -> Bevel Normal -> Mix -> BSDF Normal

The Mix keeps the unrounded normal at edges shallower than the part's minimum edge angle
(``plinth_round_min_angle``), as decided by the ``Plinth Edge Angle`` node group.

The Attribute node reads the rendered object's own property, so two parts sharing one
material render with different radii. The Bevel node's ``samples`` come from the Quality
choice, taking the highest quality among the parts using that material.

Pure Python only (no ``bpy``): quality and unit rules are unit-tested without Blender.
``addon/plinth/ui/rounded_edges.py`` inserts/removes the nodes and owns the operators.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping

from . import units

NODE_NAME = "Plinth Rounded Edges"
ATTRIBUTE_NODE_NAME = "Plinth Rounded Edges Radius"
ATTRIBUTE_NAME = "plinth_round_m"
ANGLE_ATTRIBUTE_NODE_NAME = "Plinth Rounded Edges Minimum Angle"
ANGLE_ATTRIBUTE_NAME = "plinth_round_min_angle"
# Node group that decides, per shading point, whether the nearest edge is sharp enough.
ANGLE_GROUP_NAME = "Plinth Edge Angle"
ANGLE_NODE_NAME = "Plinth Rounded Edges Angle"
SURFACE_NODE_NAME = "Plinth Rounded Edges Surface"
MIX_NODE_NAME = "Plinth Rounded Edges Mix"

KEY_ROUND_MM = "plinth_round_mm"
KEY_ROUND_M = "plinth_round_m"
KEY_ROUND_QUALITY = "plinth_round_quality"
KEY_ROUND_LAST_MM = "plinth_round_last_mm"
# Radians, as the material's Attribute node reads it. A part without it rounds every edge.
KEY_ROUND_MIN_ANGLE = ANGLE_ATTRIBUTE_NAME

DEFAULT_RADIUS_MM = 1.0
RADIUS_MM_MIN = 0.0
RADIUS_MM_MAX = 1000.0
DEFAULT_MIN_ANGLE = math.radians(30.0)
MIN_ANGLE_MAX = math.radians(90.0)

QUALITY_DRAFT = "draft"
QUALITY_STANDARD = "standard"
QUALITY_HIGH = "high"
QUALITIES: tuple[str, ...] = (QUALITY_DRAFT, QUALITY_STANDARD, QUALITY_HIGH)
QUALITY_DEFAULT = QUALITY_STANDARD
QUALITY_LABELS: dict[str, str] = {
    QUALITY_DRAFT: "Draft",
    QUALITY_STANDARD: "Standard",
    QUALITY_HIGH: "High",
}
# Bevel shader sample counts: Draft 4 / Standard 8 / High 16.
QUALITY_SAMPLES: dict[str, int] = {
    QUALITY_DRAFT: 4,
    QUALITY_STANDARD: 8,
    QUALITY_HIGH: 16,
}


def mix_node_name(index: int) -> str:
    """Name of the Mix node behind the Nth Bevel node."""
    return MIX_NODE_NAME if index <= 0 else f"{MIX_NODE_NAME} {index + 1}"


def bevel_node_name(index: int) -> str:
    """Name of the Nth Bevel node in a tree: the plain name first, then ``... 2``, ``... 3``."""
    return NODE_NAME if index <= 0 else f"{NODE_NAME} {index + 1}"


def is_bevel_node_name(name: str) -> bool:
    """Whether a node name is one of Plinth's Bevel nodes (not the radius Attribute node)."""
    text = str(name)
    return text == NODE_NAME or (
        text.startswith(f"{NODE_NAME} ") and text[len(NODE_NAME) + 1 :].isdigit()
    )


def normalize_quality(value: str) -> str:
    """Return a valid quality id or raise ``ValueError``."""
    text = str(value or "").strip().lower()
    if text not in QUALITIES:
        raise ValueError(f"unknown rounded-edges quality {value!r}")
    return text


def quality_from_props(props: Mapping[str, object] | object) -> str:
    """Read a part's quality property, falling back to Standard when missing or invalid."""
    try:
        raw = props.get(KEY_ROUND_QUALITY, "")  # type: ignore[union-attr]
    except Exception:  # noqa: BLE001 - plain dicts and ID property bags both occur
        raw = ""
    text = str(raw or "").strip().lower()
    return text if text in QUALITIES else QUALITY_DEFAULT


def quality_samples(quality: str) -> int:
    """Return the Bevel shader sample count for a quality choice (4 / 8 / 16)."""
    return QUALITY_SAMPLES[normalize_quality(quality)]


def combined_samples(qualities: Iterable[str]) -> int:
    """Bevel samples for a material used by several parts: the highest quality wins."""
    best = 0
    for quality in qualities:
        text = str(quality or "").strip().lower()
        if text in QUALITY_SAMPLES:
            best = max(best, QUALITY_SAMPLES[text])
    return best if best > 0 else QUALITY_SAMPLES[QUALITY_DEFAULT]


def clamp_radius_mm(radius_mm: float) -> float:
    """Clamp a rounded-edge radius in millimetres to the supported range."""
    return max(RADIUS_MM_MIN, min(RADIUS_MM_MAX, float(radius_mm)))


def clamp_min_angle(angle: float) -> float:
    """Clamp a minimum edge angle in radians to 0-90 degrees."""
    return max(0.0, min(MIN_ANGLE_MAX, float(angle)))


def radius_m(radius_mm: float) -> float:
    """Convert a rounded-edge radius from millimetres to metres (stored value)."""
    return units.mm_to_m(clamp_radius_mm(radius_mm))


def radius_mm(radius_m: float) -> float:
    """Convert a stored rounded-edge radius from metres to millimetres."""
    return units.m_to_mm(max(0.0, float(radius_m)))


def is_rounding_on(radius_mm_value: float) -> bool:
    """Rounded edges are on when the part's radius is above zero."""
    return float(radius_mm_value) > 0.0


def radius_from_props(props: Mapping[str, object] | object) -> float:
    """Read a part's radius in millimetres, falling back to the stored metres value."""
    try:
        raw_mm = props.get(KEY_ROUND_MM)  # type: ignore[union-attr]
    except Exception:  # noqa: BLE001
        raw_mm = None
    if isinstance(raw_mm, (int, float, str)):
        try:
            return clamp_radius_mm(float(raw_mm))
        except (TypeError, ValueError):
            pass
    try:
        raw_m = props.get(KEY_ROUND_M)  # type: ignore[union-attr]
    except Exception:  # noqa: BLE001
        raw_m = None
    if isinstance(raw_m, (int, float, str)):
        try:
            return clamp_radius_mm(radius_mm(float(raw_m)))
        except (TypeError, ValueError):
            pass
    return 0.0
