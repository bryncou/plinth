# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stable part keys and geometry fingerprints (Stage 02/07)."""

from __future__ import annotations

import hashlib

DEFAULT_CAD_RGB: tuple[int, int, int] = (176, 176, 176)


def part_key(product_path: str, occurrence_index: int) -> str:
    """Return ``sha1(product-name path + occurrence index)`` as lowercase hex.

    ``product_path`` is the slash-joined cleaned XCAF product/instance name path
    from the root assembly to the part; ``occurrence_index`` is the zero-based
    index of that occurrence among parts with the same product path in the file
    traversal.  The key is deterministic for unchanged files.
    """
    payload = f"{product_path}{int(occurrence_index)}".encode()
    return hashlib.sha1(payload).hexdigest()


def cad_color_name(rgb: tuple[int, int, int]) -> str:
    """Return the placeholder CAD colour material name ``CAD #RRGGBB``."""
    r, g, b = (max(0, min(255, int(round(float(value))))) for value in rgb)
    return f"CAD #{r:02X}{g:02X}{b:02X}"


def rgb_from_quantity(color) -> tuple[int, int, int]:
    """Convert an OCCT ``Quantity_Color`` to 8-bit sRGB bytes for names/metadata."""
    values = []
    for attr in ("Red", "Green", "Blue"):
        value = float(getattr(color, attr)())
        values.append(max(0, min(255, int(round(value * 255.0)))))
    return (values[0], values[1], values[2])


def clean_name(raw: str | None, fallback: str) -> str:
    """Make a human-readable, single-line object name from an XCAF label name.

    XCAF uses ``=>[0:1:1:1]`` style names for anonymous component labels and
    sometimes whitespace/control characters; those are never shown as object
    names.  Fall back to the product name, then to ``fallback``.
    """
    text = " ".join(str(raw or "").replace("\x00", " ").split())
    if not text:
        text = " ".join(str(fallback or "").replace("\x00", " ").split())
    if not text:
        text = "Part"
    # Generated/XCAF instance labels: =>[0:1:1:2] or arrow-prefixed entries.
    if text.startswith("=>[") or text.startswith("=>"):
        inner = text[2:].strip("[] ")
        # If the fallback is meaningful use it; otherwise use the last tag number.
        fb = " ".join(str(fallback or "").split())
        if fb and not fb.startswith("=>"):
            text = fb
        else:
            text = f"Part {inner.split(':')[-1]}" if inner else "Part"
    # Keep names readable and avoid path separators in Blender object names.
    text = text.replace("/", "-").replace("\\", "-")
    return text or "Part"


def unique_name(base: str, used: set[str]) -> str:
    """Return a name unique within ``used`` (case-insensitive), appending `` 2`` etc."""
    if base not in used and base.lower() not in {name.lower() for name in used}:
        used.add(base)
        return base
    index = 2
    while True:
        candidate = f"{base} {index}"
        if candidate not in used and candidate.lower() not in {name.lower() for name in used}:
            used.add(candidate)
            return candidate
        index += 1
