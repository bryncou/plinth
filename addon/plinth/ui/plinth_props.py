# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The ``plinth`` metadata namespace: scene and object property groups (Stage 01c).

Everything Plinth stores is metadata under the ``plinth`` namespace. Rendering never depends on
these properties; stock Blender keeps the values when the add-on is not installed. ``object.plinth``
is only populated lazily by features that need part keys/fingerprints/B-rep cache paths.
"""

from __future__ import annotations

from typing import Any

import bpy

from ..core import compat as compat_core
from ..core import migrations


class PLINTH_PG_scene(bpy.types.PropertyGroup):
    """Plinth metadata stored on a Scene (``scene.plinth``)."""

    schema_version: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Schema Version",
        description="Plinth metadata schema version",
        default=migrations.SCHEMA_VERSION_UNSET,
        min=migrations.SCHEMA_VERSION_UNSET,
    )
    read_only: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Read Only",
        description="Plinth metadata is read-only because the file uses a newer schema",
        default=False,
        options={"SKIP_SAVE", "HIDDEN"},
    )


class PLINTH_PG_object(bpy.types.PropertyGroup):
    """Placeholder object metadata stored under ``object.plinth``.

    Fields are created/read lazily: opening an ordinary .blend does not populate them.
    """

    part_key: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Part Key",
        description="Stable part key used by Plinth features (lazily created)",
        default="",
    )
    fingerprint: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Fingerprint",
        description="Geometry fingerprint used by update-geometry (lazily created)",
        default="",
    )
    brep_cache: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="B-rep Cache",
        description="Optional relative path to the B-rep cache for this object",
        default="",
        subtype="FILE_PATH",
    )


plinth_property_classes: tuple[type[Any], ...] = (PLINTH_PG_scene, PLINTH_PG_object)

_SCENE_PROPERTY = "plinth"
_OBJECT_PROPERTY = "plinth"


def register() -> None:
    """Register the property groups and attach them to Scene and Object (idempotent)."""
    for cls in plinth_property_classes:
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    if not hasattr(bpy.types.Scene, _SCENE_PROPERTY):
        bpy.types.Scene.plinth = bpy.props.PointerProperty(type=PLINTH_PG_scene)  # type: ignore[attr-defined]
    if not hasattr(bpy.types.Object, _OBJECT_PROPERTY):
        bpy.types.Object.plinth = bpy.props.PointerProperty(type=PLINTH_PG_object)  # type: ignore[attr-defined]


def unregister() -> None:
    """Detach the properties and unregister the property groups (idempotent)."""
    for owner, attr in ((bpy.types.Scene, _SCENE_PROPERTY), (bpy.types.Object, _OBJECT_PROPERTY)):
        if hasattr(owner, attr):
            try:
                delattr(owner, attr)
            except Exception:  # noqa: BLE001
                pass
    for cls in reversed(plinth_property_classes):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)


def scene_schema_version(scene) -> int:
    """Return ``scene.plinth.schema_version`` or 0 when the scene is not a Plinth scene."""
    try:
        return migrations.normalize_version(scene.plinth.schema_version)
    except Exception:  # noqa: BLE001
        return migrations.SCHEMA_VERSION_UNSET


def set_scene_schema_version(scene, version: int) -> None:
    """Set ``scene.plinth.schema_version``."""
    scene.plinth.schema_version = int(version)


def scene_is_read_only(scene) -> bool:
    """Whether Plinth metadata for this scene is read-only (newer schema)."""
    try:
        return bool(scene.plinth.read_only)
    except Exception:  # noqa: BLE001
        return False


def set_scene_read_only(scene, value: bool) -> None:
    """Set the runtime read-only flag for Plinth metadata on this scene."""
    try:
        scene.plinth.read_only = bool(value)
    except Exception:  # noqa: BLE001
        pass


def object_metadata(obj) -> dict[str, str]:
    """Return the non-empty ``object.plinth`` placeholder fields for an object."""
    try:
        group = obj.plinth
    except Exception:  # noqa: BLE001
        return {}
    values = {
        "part_key": str(getattr(group, "part_key", "") or ""),
        "fingerprint": str(getattr(group, "fingerprint", "") or ""),
        "brep_cache": str(getattr(group, "brep_cache", "") or ""),
    }
    return {key: value for key, value in values.items() if value}


def scene_has_metadata(scene) -> bool:
    """Whether a scene/file contains any Plinth metadata (pointer fields or plinth_* props)."""
    if scene_schema_version(scene) > migrations.SCHEMA_VERSION_UNSET:
        return True
    try:
        if any(str(key).startswith("plinth") for key in scene.keys()):
            return True
    except Exception:  # noqa: BLE001
        pass
    try:
        objects = list(scene.objects)
    except Exception:  # noqa: BLE001
        objects = []
    for obj in objects:
        if object_metadata(obj):
            return True
        try:
            if any(str(key).startswith("plinth") for key in obj.keys()):
                return True
        except Exception:  # noqa: BLE001
            pass
    return False


def ensure_scene_metadata(scene) -> None:
    """Mark a scene as a Plinth project by writing the current schema version."""
    if not scene_is_read_only(scene):
        set_scene_schema_version(scene, migrations.CURRENT_SCHEMA_VERSION)


def ensure_object_metadata(obj) -> bool:
    """Lazily create the object.plinth placeholder on an object the first time it is needed.

    Returns True when the placeholder already existed (or was created).
    """
    try:
        _ = obj.plinth.part_key
    except Exception:  # noqa: BLE001
        return False
    return True


def finish_material_is_plinth(material) -> bool:
    """Whether a Blender material is marked as a Plinth Finish (Stage 03+)."""
    if material is None:
        return False
    try:
        if material.get("plinth_finish_id") or material.get("plinth_finish"):
            return True
    except Exception:  # noqa: BLE001
        pass
    return False


def material_finish_label(material) -> str:
    """Return the user-facing Finish label for a Blender material."""
    name = ""
    if material is not None:
        try:
            name = str(material.get("plinth_finish_name", "") or material.name)
        except Exception:  # noqa: BLE001
            name = getattr(material, "name", "")
    return compat_core.finish_display_label(
        is_plinth_finish=finish_material_is_plinth(material), finish_name=name
    )
