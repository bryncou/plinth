# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""What a render in the queue can show: a camera, a model set, a material and so on.

A pick is a kind and a key, for example ``{"camera": "Front"}``. The choices come from Plinth's
own lists, and switching goes through the modules that own them, so a queued render shows
exactly what choosing the same thing in the Studio shows.
"""

from __future__ import annotations

import functools
import importlib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

import bpy

from ..core import render_queue as core
from ..ui import (
    camera_tab,
    environment_rig,
    image_styles,
    model_sets,
    multi_material,
)

_NOUNS = {
    "setup": "setup",
    "model_set": "model set",
    "environment": "environment",
    "multi_material": "material",
    "image_style": "image style",
    "camera": "camera",
}


@dataclass(frozen=True)
class Choice:
    kind: str
    key: str
    label: str
    current: bool


@functools.cache
def _setups() -> Any:
    """The saved setups module, or ``None`` in a Plinth that doesn't have it.

    Looked for once, because the choices are also read while Blender draws.
    """
    try:
        return importlib.import_module("..ui.setups", __package__)
    except ModuleNotFoundError:
        return None


def _by_name(items: Iterable[Any], key: str) -> Any:
    # The full name also says which linked file a thing is from, so it is never ambiguous.
    return next((item for item in items if item.name_full == key), None)


def _multi_materials(scene: Any) -> list[list[Any]]:
    """The alternatives of every multi-material, one list for each."""
    return [
        [item.material for item in group.items if item.material is not None]
        for group in scene.plinth_multi_materials
    ]


# ---------------------------------------------------------------------------
# What there is to choose from


def _setup_choices(scene: Any) -> list[Choice]:
    module = _setups()
    if module is None:
        return []
    return [Choice("setup", item.uid, item.name, False) for item in module.saved(scene)]


def _model_set_choices(scene: Any) -> list[Choice]:
    return [
        Choice("model_set", item.name_full, item.name, model_sets.is_isolated(scene, item))
        for item in model_sets.model_sets(scene)
    ]


def _environment_choices(scene: Any) -> list[Choice]:
    return [
        Choice("environment", item.name_full, item.name, item == scene.world)
        for item in environment_rig.environments()
    ]


def _multi_material_choices(scene: Any) -> dict[str, list[Choice]]:
    """One kind for each multi-material, so that their alternatives can be combined."""
    used = {slot.material for obj in scene.objects for slot in obj.material_slots}
    found = {}
    for number, materials in enumerate(_multi_materials(scene), 1):
        kind = "multi_material" if number == 1 else f"multi_material.{number}"
        found[kind] = [Choice(kind, item.name_full, item.name, item in used) for item in materials]
    return found


def _image_style_choices(scene: Any) -> list[Choice]:
    settings = scene.plinth_image_styles
    return [
        Choice("image_style", item.name, item.name, index == settings.active)
        for index, item in enumerate(settings.styles)
    ]


def _camera_choices(scene: Any) -> list[Choice]:
    return [
        Choice("camera", item.name_full, item.name, item == scene.camera)
        # By name, as in the Cameras list; the scene keeps them in the order of its collections.
        for item in sorted(camera_tab._scene_camera_objects(scene), key=lambda item: item.name)
    ]


_CHOICES: dict[str, Callable[[Any], list[Choice]]] = {
    "setup": _setup_choices,
    "model_set": _model_set_choices,
    "environment": _environment_choices,
    "image_style": _image_style_choices,
    "camera": _camera_choices,
}


def choices(scene: Any) -> dict[str, list[Choice]]:
    """The choices of each kind, leaving out kinds with nothing to choose from."""
    found = {kind: read(scene) for kind, read in _CHOICES.items()} | _multi_material_choices(scene)
    # One saved setup is a choice (use it or not); one camera is not.
    return {
        kind: found[kind]
        for kind in core.in_order(found)
        if len(found[kind]) > (0 if kind == "setup" else 1)
    }


def ids_for(scene: Any, picks: Mapping[str, str]) -> set[Any]:
    """What ``picks`` need besides the scene itself.

    The scene already holds its cameras, model sets and alternative materials, also the hidden
    ones. Only the environments it isn't using live outside it.
    """
    if "setup" in picks:
        return set(bpy.data.worlds)
    world = _by_name(bpy.data.worlds, picks.get("environment", ""))
    return {world} if world is not None else set()


# ---------------------------------------------------------------------------
# Switching: each returns False when the thing is no longer there


def _apply_model_set(scene: Any, key: str) -> bool:
    collection = _by_name(model_sets.model_sets(scene), key)
    if collection is None:
        return False
    model_sets.isolate(scene, collection)
    return True


def _apply_environment(scene: Any, key: str) -> bool:
    world = _by_name(bpy.data.worlds, key)
    if world is None:
        return False
    environment_rig.activate(scene, world)
    return True


def _apply_multi_material(scene: Any, key: str) -> bool:
    for materials in _multi_materials(scene):
        material = _by_name(materials, key)
        if material is not None:
            for other in materials:
                if other != material:
                    multi_material.replace_in_scene(scene, other, material)
            return True
    return False


def _apply_image_style(scene: Any, key: str) -> bool:
    index = scene.plinth_image_styles.styles.find(key)
    if index < 0:
        return False
    image_styles.select_style(scene, index)
    return True


def _apply_camera(scene: Any, key: str) -> bool:
    camera = _by_name(camera_tab._scene_camera_objects(scene), key)
    if camera is None:
        return False
    # Not through the tab's list: its rows are camera data, which two cameras can share.
    scene.camera = camera
    return True


_APPLY: dict[str, Callable[[Any, str], bool]] = {
    "model_set": _apply_model_set,
    "environment": _apply_environment,
    "multi_material": _apply_multi_material,
    "image_style": _apply_image_style,
    "camera": _apply_camera,
}


def _apply_setup(scene: Any, key: str) -> list[str]:
    module = _setups()
    item = module.find(scene, key) if module is not None else None
    if item is None:
        return ["the saved setup"]
    return [str(missing) for missing in module.apply(scene, item)]


def apply(scene: Any, picks: Mapping[str, str]) -> list[str]:
    """Switch ``scene`` to ``picks``; returns the labels of what is missing."""
    missing: list[str] = []
    for kind in core.in_order(picks):
        base = core.base_kind(kind)
        if base == "setup":
            missing += _apply_setup(scene, picks[kind])
        elif not _APPLY[base](scene, picks[kind]):
            missing.append(f'{_NOUNS[base]} "{picks[kind]}"')
    return missing
