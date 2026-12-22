# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The three Plinth scene collections (layout-spec §2.3, Step C item 1).

Plinth arranges a scene into three collections:

* **Model** — imported CAD parts (Stage 02)
* **Cameras** — cameras added from the Camera tab
* **Studio** — the Stage 05 lighting rig (its preset collection lives under Studio)

They are created only when the user acts in Plinth (an import, a preset apply, adding a
camera) or inside files Plinth itself creates (the Studio template). Nothing here runs on
``load_post``: opening an ordinary ``.blend`` changes nothing (Stage 01c rule).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import bpy

MODEL_NAME = "Model"
STUDIO_NAME = "Studio"
CAMERAS_NAME = "Cameras"
COLLECTION_NAMES: tuple[str, ...] = (MODEL_NAME, STUDIO_NAME, CAMERAS_NAME)


def ensure_collection(scene: Any, name: str) -> Any:
    """Return the top-level scene collection ``name``, creating and linking it if needed."""
    collection = bpy.data.collections.get(name)
    if collection is None:
        collection = bpy.data.collections.new(name)
    try:
        if collection.name not in scene.collection.children:
            scene.collection.children.link(collection)
    except Exception:  # noqa: BLE001 - already linked (deeper) or mid-load
        pass
    return collection


def model_collection(scene: Any) -> Any:
    """Return (creating on first use) the top-level **Model** collection."""
    return ensure_collection(scene, MODEL_NAME)


def studio_collection(scene: Any) -> Any:
    """Return (creating on first use) the top-level **Studio** collection."""
    return ensure_collection(scene, STUDIO_NAME)


def cameras_collection(scene: Any) -> Any:
    """Return (creating on first use) the top-level **Cameras** collection."""
    return ensure_collection(scene, CAMERAS_NAME)


def _scene_collections(scene: Any) -> list[Any]:
    try:
        return [scene.collection, *scene.collection.children_recursive]
    except Exception:  # noqa: BLE001
        return [scene.collection]


def move_objects(scene: Any, objects: Iterable[Any], target: Any) -> int:
    """Link ``objects`` into ``target`` and unlink them from other collections of ``scene``."""
    members = _scene_collections(scene)
    moved = 0
    for obj in objects:
        if obj is None:
            continue
        if target.name not in obj.users_collection:
            try:
                target.objects.link(obj)
            except Exception:  # noqa: BLE001 - already linked
                pass
        for collection in list(obj.users_collection):
            if collection == target or collection not in members:
                continue
            try:
                collection.objects.unlink(obj)
            except Exception:  # noqa: BLE001
                pass
        moved += 1
    return moved


def place_imported(scene: Any, objects: Iterable[Any]) -> Any:
    """Put freshly imported parts into the active model set (first import creates **Model**)."""
    from . import model_sets

    target = model_sets.active_set(scene) or model_collection(scene)
    return move_objects(scene, objects, target)


def place_rig_in_studio(scene: Any, collection: Any) -> Any:
    """Put a Stage 05 rig collection under **Studio** (first preset apply creates Studio)."""
    studio = studio_collection(scene)
    try:
        if collection != studio and collection.name not in studio.children:
            studio.children.link(collection)
    except Exception:  # noqa: BLE001
        pass
    try:
        if collection.name in scene.collection.children:
            scene.collection.children.unlink(collection)
    except Exception:  # noqa: BLE001
        pass
    return studio
