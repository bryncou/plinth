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


def drivers_snapshot() -> list[dict[str, Any]]:
    """Return every driver on every ID with type, expression and is_simple_expression."""
    import bpy

    drivers: list[dict[str, Any]] = []
    seen_anim: set[int] = set()
    for attr in ID_COLLECTIONS:
        collection = getattr(bpy.data, attr, None)
        if collection is None:
            continue
        try:
            blocks = list(collection)
        except Exception:  # noqa: BLE001
            blocks = []
        for block in blocks:
            owners = [(block, str(getattr(block, "name", "?")))]
            node_tree = getattr(block, "node_tree", None)
            if node_tree is not None:
                owners.append((node_tree, f"{block.name}.node_tree"))
            shape_keys = getattr(block, "shape_keys", None)
            if shape_keys is not None:
                owners.append((shape_keys, f"{block.name}.shape_keys"))
            for owner, label in owners:
                anim = getattr(owner, "animation_data", None)
                if anim is None or id(anim) in seen_anim:
                    continue
                seen_anim.add(id(anim))
                try:
                    fcurves = list(anim.drivers)
                except Exception:  # noqa: BLE001
                    continue
                for fcurve in fcurves:
                    try:
                        driver = fcurve.driver
                    except Exception:  # noqa: BLE001
                        continue
                    if driver is None:
                        continue
                    drivers.append(
                        {
                            "id": label,
                            "data_path": str(getattr(fcurve, "data_path", "")),
                            "array_index": int(getattr(fcurve, "array_index", 0)),
                            "type": str(getattr(driver, "type", "")),
                            "expression": str(getattr(driver, "expression", "") or ""),
                            "is_simple_expression": bool(
                                getattr(driver, "is_simple_expression", False)
                            ),
                        }
                    )
    return sorted(
        drivers,
        key=lambda item: (
            item["id"],
            item["data_path"],
            item["array_index"],
            item["type"],
            item["expression"],
        ),
    )


def images_snapshot() -> list[dict[str, Any]]:
    """Return image datablocks and their file paths (for external path checks)."""
    import bpy

    images: list[dict[str, Any]] = []
    for image in sorted(getattr(bpy.data, "images", []), key=lambda item: item.name):
        try:
            images.append(
                {
                    "name": str(image.name),
                    "source": str(image.source),
                    "filepath": str(image.filepath or ""),
                    "packed": image.packed_file is not None,
                }
            )
        except Exception:  # noqa: BLE001
            continue
    return images


def ordinary_file_snapshot() -> dict[str, Any]:
    """Snapshot drivers and image paths for ordinary-file non-rewrite tests."""
    import bpy

    scenes: dict[str, Any] = {}
    for scene in sorted(getattr(bpy.data, "scenes", []), key=lambda item: item.name):
        system_props = None
        try:
            system_props = scene.bl_system_properties_get()
        except Exception:  # noqa: BLE001
            system_props = None
        keys = list(system_props.keys()) if system_props is not None else []
        scenes[str(scene.name)] = {
            "system_property_keys": sorted(str(key) for key in keys),
            "has_plinth_system_property": "plinth" in keys,
        }
    return {
        "drivers": drivers_snapshot(),
        "images": images_snapshot(),
        "scenes_system_properties": scenes,
    }


def render_world_snapshot() -> dict[str, Any]:
    """Snapshot world node tree, Cycles samples, view transform and render settings."""
    import bpy

    scene = bpy.context.scene
    world = scene.world if scene is not None else None
    nodes: list[dict[str, Any]] = []
    links: list[dict[str, Any]] = []
    if world is not None:
        try:
            tree = world.node_tree
        except Exception:  # noqa: BLE001
            tree = None
        if tree is not None:
            for node in tree.nodes:
                nodes.append(
                    {
                        "name": str(node.name),
                        "type": str(node.type),
                        "label": str(getattr(node, "label", "") or ""),
                        "mute": bool(getattr(node, "mute", False)),
                    }
                )
            for link in tree.links:
                links.append(
                    {
                        "from_node": str(link.from_node.name),
                        "from_socket": str(link.from_socket.name),
                        "to_node": str(link.to_node.name),
                        "to_socket": str(link.to_socket.name),
                    }
                )
    nodes.sort(key=lambda item: item["name"])
    links.sort(
        key=lambda item: (
            item["from_node"],
            item["from_socket"],
            item["to_node"],
            item["to_socket"],
        )
    )
    return {
        "scene": str(scene.name) if scene is not None else "",
        "render_engine": str(scene.render.engine) if scene is not None else "",
        "resolution_x": int(scene.render.resolution_x) if scene is not None else 0,
        "resolution_y": int(scene.render.resolution_y) if scene is not None else 0,
        "resolution_percentage": (
            int(scene.render.resolution_percentage) if scene is not None else 0
        ),
        "cycles_samples": int(scene.cycles.samples) if scene is not None else 0,
        "cycles_device": str(scene.cycles.device) if scene is not None else "",
        "view_transform": (
            str(scene.view_settings.view_transform) if scene is not None else ""
        ),
        "view_look": str(scene.view_settings.look) if scene is not None else "",
        "view_exposure": float(scene.view_settings.exposure) if scene is not None else 0.0,
        "view_gamma": float(scene.view_settings.gamma) if scene is not None else 0.0,
        "unit_system": str(scene.unit_settings.system) if scene is not None else "",
        "unit_scale": float(scene.unit_settings.scale_length) if scene is not None else 0.0,
        "length_unit": str(scene.unit_settings.length_unit) if scene is not None else "",
        "camera": (
            str(scene.camera.name)
            if scene is not None and scene.camera is not None
            else None
        ),
        "world_name": str(world.name) if world is not None else None,
        "world_use_nodes": bool(getattr(world, "use_nodes", False))
        if world is not None
        else False,
        "world_custom_hdri_marker": (
            str(world.get("custom_hdri_world", "")) if world is not None else ""
        ),
        "world_backdrop_marker": (
            str(world.get("plinth_backdrop", "")) if world is not None else ""
        ),
        "world_nodes": nodes,
        "world_links": links,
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
