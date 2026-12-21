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
from . import asset_browser, surround


def _surround_updated(_self, context) -> None:
    """Push the Surround choice to the Studio viewport surround (Studio workspace only)."""
    try:
        surround.sync(getattr(context, "scene", None))
    except Exception:  # noqa: BLE001
        pass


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
    surround: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Surround",
        description="Flat colour around the camera frame in the Studio viewport",
        items=surround.SURROUND_ITEMS,
        default=surround.DEFAULT_SURROUND,
        update=_surround_updated,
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
        description="Optional Blender-relative path to the B-rep cache for this object",
        default="",
    )


def _library_category_updated(self, context) -> None:
    """Apply a Library category button to the Studio Asset Browser's params (spec §2.1)."""
    try:
        asset_browser.apply_category(context, self.library_category)
    except Exception:  # noqa: BLE001 - never break a property update
        pass


class PLINTH_PG_ui(bpy.types.PropertyGroup):
    """Transient UI state on the WindowManager (``wm.plinth_ui``); not a render input."""

    library_category: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Library Category",
        description="Which category of the Plinth asset library the Library shows",
        items=asset_browser.CATEGORY_ENUM_ITEMS,
        default="ALL",
        update=_library_category_updated,
    )
    drop_mode: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Drop applies to",
        description="What an asset dropped from the Library changes",
        items=asset_browser.DROP_MODE_ITEMS,
        default="replace",
    )


plinth_property_classes: tuple[type[Any], ...] = (
    PLINTH_PG_scene,
    PLINTH_PG_object,
    PLINTH_PG_ui,
)

_SCENE_PROPERTY = "plinth"
_OBJECT_PROPERTY = "plinth"
_WM_PROPERTY = "plinth_ui"


def register() -> None:
    """Register the property groups and attach them to Scene and Object (idempotent)."""
    for cls in plinth_property_classes:
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    if not hasattr(bpy.types.Scene, _SCENE_PROPERTY):
        bpy.types.Scene.plinth = bpy.props.PointerProperty(type=PLINTH_PG_scene)  # type: ignore[attr-defined]
    if not hasattr(bpy.types.Object, _OBJECT_PROPERTY):
        bpy.types.Object.plinth = bpy.props.PointerProperty(type=PLINTH_PG_object)  # type: ignore[attr-defined]
    if not hasattr(bpy.types.WindowManager, _WM_PROPERTY):
        bpy.types.WindowManager.plinth_ui = bpy.props.PointerProperty(  # type: ignore[attr-defined]
            type=PLINTH_PG_ui
        )


def unregister() -> None:
    """Detach the properties and unregister the property groups (idempotent)."""
    for owner, attr in (
        (bpy.types.Scene, _SCENE_PROPERTY),
        (bpy.types.Object, _OBJECT_PROPERTY),
        (bpy.types.WindowManager, _WM_PROPERTY),
    ):
        if hasattr(owner, attr):
            try:
                delattr(owner, attr)
            except Exception:  # noqa: BLE001
                pass
    for cls in reversed(plinth_property_classes):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)


def _stored_system_plinth(owner):
    """Return the stored system ``plinth`` property group without creating it.

    Accessing a registered pointer property (``scene.plinth``/``object.plinth``) makes Blender
    allocate and save an empty ``plinth`` system property. Ordinary files must stay untouched,
    so read-only checks inspect ``bl_system_properties_get()`` first and only touch the pointer
    when stored Plinth data actually exists.
    """
    getter = getattr(owner, "bl_system_properties_get", None)
    if getter is None:
        return None
    try:
        system_props = getter()
    except Exception:  # noqa: BLE001
        return None
    if system_props is None:
        return None
    try:
        return system_props.get("plinth")
    except Exception:  # noqa: BLE001
        return None


def stored_plinth_group(owner):
    """Return the stored ``plinth`` property group without instantiating it."""
    return _stored_system_plinth(owner)


def scene_schema_version(scene) -> int:
    """Return ``scene.plinth.schema_version`` or 0 when the scene is not a Plinth scene."""
    if _stored_system_plinth(scene) is None:
        return migrations.SCHEMA_VERSION_UNSET
    try:
        return migrations.normalize_version(scene.plinth.schema_version)
    except Exception:  # noqa: BLE001
        return migrations.SCHEMA_VERSION_UNSET


def set_scene_schema_version(scene, version: int) -> None:
    """Set ``scene.plinth.schema_version``."""
    scene.plinth.schema_version = int(version)


def scene_is_read_only(scene) -> bool:
    """Whether Plinth metadata for this scene is read-only (newer schema)."""
    if _stored_system_plinth(scene) is None:
        return False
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
    if _stored_system_plinth(obj) is None:
        return {}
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


def _object_has_metadata(obj) -> bool:
    if object_metadata(obj):
        return True
    try:
        return any(str(key).startswith("plinth") for key in obj.keys())
    except Exception:  # noqa: BLE001
        return False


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
        if _object_has_metadata(obj):
            return True
    return False


def is_plinth_project() -> bool:
    """Whether the open file is a Plinth project, without instantiating ``scene.plinth``.

    True when any scene has a schema version above 0 or any Plinth metadata
    (``scene_has_metadata``), including metadata on objects not linked to a scene.
    """
    try:
        scenes = list(bpy.data.scenes)
    except Exception:  # noqa: BLE001
        scenes = []
    for scene in scenes:
        try:
            if scene_schema_version(scene) > migrations.SCHEMA_VERSION_UNSET:
                return True
            if scene_has_metadata(scene):
                return True
        except Exception:  # noqa: BLE001
            continue
    try:
        objects = list(bpy.data.objects)
    except Exception:  # noqa: BLE001
        objects = []
    for obj in objects:
        try:
            if _object_has_metadata(obj):
                return True
        except Exception:  # noqa: BLE001
            continue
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
