# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Schema versioning and migrations for Plinth file metadata (Stage 01c).

Plinth metadata lives under the ``plinth`` namespace (``scene.plinth``, ``object.plinth`` and
custom ID properties prefixed ``plinth``). The schema version is an int stored in
``scene.plinth.schema_version``. Older schemas are upgraded by pure functions in this module;
files newer than the installed Plinth are treated as read-only.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

# Version 2 (Stage 05c) replaces the Stage 05 cyclorama mesh Ground with the
# world camera backdrop plus three flat Ground planes. ``ui/file_compat.py`` runs
# the native-data migration (``ui/lighting_builder.migrate_stage05_backdrop``)
# once when an older file is opened; ``_migrate_1_to_2`` records the metadata step.
CURRENT_SCHEMA_VERSION = 2
STAGE05C_SCHEMA_VERSION = 2
SCHEMA_VERSION_KEY = "schema_version"
SCHEMA_VERSION_UNSET = 0

SCHEMA_NONE = "none"
SCHEMA_CURRENT = "current"
SCHEMA_OLDER = "older"
SCHEMA_NEWER = "newer"


def normalize_version(value: Any) -> int:
    """Return a non-negative schema version int, treating missing/invalid values as unset."""
    try:
        version = int(value)
    except (TypeError, ValueError):
        return SCHEMA_VERSION_UNSET
    return max(SCHEMA_VERSION_UNSET, version)


def classify_schema(version: Any, *, has_metadata: bool) -> str:
    """Classify a file's schema state relative to the installed Plinth."""
    normalized = normalize_version(version)
    if normalized > CURRENT_SCHEMA_VERSION:
        return SCHEMA_NEWER
    if normalized < CURRENT_SCHEMA_VERSION:
        if has_metadata or normalized > SCHEMA_VERSION_UNSET:
            return SCHEMA_OLDER
        return SCHEMA_NONE
    return SCHEMA_CURRENT


def is_read_only(version: Any) -> bool:
    """Whether Plinth data for this schema version must be treated as read-only."""
    return normalize_version(version) > CURRENT_SCHEMA_VERSION


def needs_migration(version: Any) -> bool:
    """Whether a file schema is older than the installed Plinth schema."""
    normalized = normalize_version(version)
    return normalized < CURRENT_SCHEMA_VERSION


def _migrate_0_to_1(metadata: Mapping[str, Any]) -> dict[str, Any]:
    """Adopt pre-schema Plinth metadata as schema version 1 without dropping any keys."""
    upgraded = dict(metadata)
    upgraded[SCHEMA_VERSION_KEY] = 1
    return upgraded


def _migrate_1_to_2(metadata: Mapping[str, Any]) -> dict[str, Any]:
    """Stage 05c metadata step: keep every key and stamp schema version 2.

    The native-data half of this migration (delete the ``Cyclorama`` mesh, build
    the three flat Ground planes, keep the preset colours, add the world floor
    reflection mask) needs ``bpy`` and runs once from the file load hook.
    """
    upgraded = dict(metadata)
    upgraded[SCHEMA_VERSION_KEY] = STAGE05C_SCHEMA_VERSION
    return upgraded


_MIGRATIONS: dict[int, Callable[[Mapping[str, Any]], dict[str, Any]]] = {
    0: _migrate_0_to_1,
    1: _migrate_1_to_2,
}


def migrate_metadata(metadata: Mapping[str, Any] | None) -> dict[str, Any]:
    """Upgrade a metadata mapping to ``CURRENT_SCHEMA_VERSION``, preserving unknown keys.

    This function never downgrades a newer schema; callers should classify first with
    :func:`classify_schema` and leave newer files read-only.
    """
    data = dict(metadata or {})
    version = normalize_version(data.get(SCHEMA_VERSION_KEY, SCHEMA_VERSION_UNSET))
    while version < CURRENT_SCHEMA_VERSION:
        migration = _MIGRATIONS.get(version)
        if migration is None:
            # No migration step exists for this gap; set the current version so the file is
            # usable but keep every unknown key intact.
            break
        data = migration(data)
        version += 1
    data[SCHEMA_VERSION_KEY] = CURRENT_SCHEMA_VERSION
    return data
