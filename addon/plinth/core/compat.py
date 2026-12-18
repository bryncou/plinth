# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure-Python helpers for two-way .blend file compatibility (Stage 01c)."""

from __future__ import annotations

import os

CUSTOM_FINISH_LABEL = "Custom finish → Open graph"
BLENDER_OBJECT_LABEL = "Blender object"
SWITCH_TO_CYCLES_LABEL = "Switch to Cycles"
OPEN_BLEND_LABEL = "Open .blend…"
APPEND_BLEND_LABEL = "Append from .blend…"
SAVE_AS_PACKAGE_LABEL = "Save as package"


def is_python_driver(driver_type: str, expression: str = "") -> bool:
    """Return whether a Blender driver requires Python at evaluation time.

    Blender's ``SCRIPTED`` driver type evaluates ``driver.expression`` with Python (including
    expressions with variables or registered functions). Simple variable/average/sum/min/max
    drivers are allowed. The ``expression`` argument is accepted so callers can also pass a raw
    expression; expressions beginning with ``#`` are Python expressions.
    """
    if str(driver_type).upper() == "SCRIPTED":
        return True
    return str(expression).lstrip().startswith("#")


def is_relative_blend_path(path: str) -> bool:
    """Return whether a Blender path is relative (``//`` or a plain relative path)."""
    if not path:
        return True
    if path.startswith("//"):
        return True
    if os.path.isabs(path):
        return False
    # A Windows drive path is absolute even when queried on another platform.
    return not (len(path) >= 2 and path[0].isalpha() and path[1] == ":")


def missing_external_paths(paths: list[tuple[str, bool]]) -> list[str]:
    """Return unique missing paths from ``(path, exists)`` pairs, preserving order."""
    missing: list[str] = []
    for path, exists in paths:
        if path and not exists and path not in missing:
            missing.append(path)
    return missing


def finish_display_label(*, is_plinth_finish: bool, finish_name: str = "") -> str:
    """Return the Inspector label for a Finish slot.

    Any Blender material is a valid Finish. Plinth finishes (from Stage 03) have a finish
    metadata marker; ordinary Blender materials display as a custom finish with the escape hatch.
    """
    if is_plinth_finish:
        return finish_name or "Plinth Finish"
    return CUSTOM_FINISH_LABEL


def missing_external_message(paths: list[str]) -> str:
    """Return the single-line user-facing warning for missing external files."""
    if not paths:
        return ""
    joined = ", ".join(paths)
    return f"Plinth warning: missing external files: {joined}"


def newer_schema_message(version: int, installed: int, *, path: str = "") -> str:
    """Return the warning shown when a file schema is newer than installed Plinth."""
    location = f" ({path})" if path else ""
    return (
        f"Plinth warning: file schema version {version}{location} is newer than this Plinth "
        f"supports ({installed}); Plinth data is read-only, Blender data stays editable."
    )


def python_driver_message(offenders: list[dict[str, str]]) -> str:
    """Return a concise error/warning message for Python drivers found during save."""
    details = "; ".join(
        f"{item.get('id', '?')}:{item.get('data_path', '?')} ({item.get('expression', '')})"
        for item in offenders
    )
    return f"Plinth: Python drivers are not allowed in a Plinth project: {details}"
