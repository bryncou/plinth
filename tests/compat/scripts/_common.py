# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared helpers for subprocess scripts run inside Blender by the compat harness."""

from __future__ import annotations

import importlib
import json
import os
import sys
from typing import Any

BEGIN = "PLINTH_COMPAT_JSON_BEGIN"
END = "PLINTH_COMPAT_JSON_END"

ID_COLLECTIONS = (
    "actions",
    "armatures",
    "cameras",
    "collections",
    "curves",
    "fonts",
    "grease_pencils",
    "images",
    "lights",
    "materials",
    "meshes",
    "node_groups",
    "objects",
    "scenes",
    "texts",
    "textures",
    "volumes",
    "workspaces",
    "worlds",
    "screens",
    "window_managers",
)


def cli_args() -> list[str]:
    raw = sys.argv
    return raw[raw.index("--") + 1 :] if "--" in raw else []


def jsonable(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    items = getattr(value, "items", None)
    if callable(items):
        try:
            return {str(key): jsonable(item) for key, item in items()}
        except Exception:  # noqa: BLE001
            pass
    if isinstance(value, (list, tuple)):
        return [jsonable(item) for item in value]
    try:
        return [jsonable(item) for item in value]
    except Exception:  # noqa: BLE001
        return repr(value)


def emit(payload: dict[str, Any]) -> None:
    print(BEGIN, flush=True)
    print(json.dumps(payload, sort_keys=True, ensure_ascii=False), flush=True)
    print(END, flush=True)


def enable_plinth_from_env() -> str:
    import bpy

    module = os.environ.get("PLINTH_COMPAT_ENABLE_MODULE", "")
    if not module:
        return ""
    if module not in bpy.context.preferences.addons:
        result = bpy.ops.preferences.addon_enable(module=module)
        if result != {"FINISHED"}:
            raise RuntimeError(f"could not enable {module}: {result}")
    return module


def plinth_module(name: str = ""):
    """Import a module from the enabled Plinth extension by dotted name."""
    module_name = os.environ.get("PLINTH_COMPAT_ENABLE_MODULE", "bl_ext.user_default.plinth")
    full_name = f"{module_name}.{name}" if name else module_name
    return importlib.import_module(full_name)


def ensure_cycles() -> None:
    import addon_utils

    try:
        if not addon_utils.check("cycles")[1]:
            addon_utils.enable("cycles", default_set=False)
    except Exception:  # noqa: BLE001
        pass


def _safe_items(block) -> dict[str, Any]:
    result: dict[str, Any] = {}
    try:
        keys = list(block.keys())
    except Exception:  # noqa: BLE001
        return result
    for key in keys:
        try:
            result[str(key)] = jsonable(block[key])
        except Exception:  # noqa: BLE001
            continue
    return result


def file_snapshot() -> dict[str, Any]:
    import bpy

    ids: dict[str, list[str]] = {}
    custom_properties: dict[str, dict[str, Any]] = {}
    for attr in ID_COLLECTIONS:
        collection = getattr(bpy.data, attr, None)
        if collection is None:
            continue
        names: list[str] = []
        try:
            blocks = list(collection)
        except Exception:  # noqa: BLE001
            blocks = []
        for block in blocks:
            try:
                name = str(block.name)
            except Exception:  # noqa: BLE001
                continue
            names.append(name)
            props = _safe_items(block)
            if props:
                custom_properties[f"{attr}:{name}"] = props
        ids[attr] = sorted(names)
    scene = bpy.context.scene
    return {
        "ids": ids,
        "custom_properties": custom_properties,
        "scene": {
            "name": scene.name if scene is not None else None,
            "render_engine": scene.render.engine if scene is not None else None,
            "camera": scene.camera.name if scene and scene.camera else None,
            "world": scene.world.name if scene and scene.world else None,
        },
        "objects": sorted(
            [(obj.name, obj.type) for obj in getattr(bpy.data, "objects", [])]
        ),
    }


def metadata_snapshot() -> dict[str, Any]:
    import bpy

    scene = bpy.context.scene
    schema_version = 0
    read_only = False
    try:
        schema_version = int(scene.plinth.schema_version)
        read_only = bool(scene.plinth.read_only)
    except Exception:  # noqa: BLE001
        pass
    object_pointer: dict[str, dict[str, str]] = {}
    for obj in sorted(getattr(bpy.data, "objects", []), key=lambda item: item.name):
        try:
            group = obj.plinth
        except Exception:  # noqa: BLE001
            continue
        object_pointer[obj.name] = {
            "part_key": str(getattr(group, "part_key", "") or ""),
            "fingerprint": str(getattr(group, "fingerprint", "") or ""),
            "brep_cache": str(getattr(group, "brep_cache", "") or ""),
        }
    raw_custom: dict[str, dict[str, Any]] = {}
    for attr in ID_COLLECTIONS:
        collection = getattr(bpy.data, attr, None)
        if collection is None:
            continue
        try:
            blocks = list(collection)
        except Exception:  # noqa: BLE001
            blocks = []
        for block in blocks:
            props = {
                key: value
                for key, value in _safe_items(block).items()
                if key == "plinth" or key.startswith("plinth")
            }
            if props:
                try:
                    name = str(block.name)
                except Exception:  # noqa: BLE001
                    name = "?"
                raw_custom[f"{attr}:{name}"] = props
    return {
        "scene_name": scene.name if scene is not None else None,
        "schema_version": schema_version,
        "read_only": read_only,
        "object_pointer": object_pointer,
        "raw_custom_properties": raw_custom,
    }


def parse_snapshot(output: str) -> dict[str, Any]:
    if BEGIN not in output or END not in output:
        raise ValueError(f"missing snapshot markers in output:\n{output}")
    payload = output.split(BEGIN, 1)[1].split(END, 1)[0]
    start = payload.find("{")
    if start < 0:
        raise ValueError(f"missing JSON in snapshot:\n{output}")
    value, _end = json.JSONDecoder().raw_decode(payload[start:])
    return value
