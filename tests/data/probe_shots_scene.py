#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Open the Stage 06 fixture in headless Blender and print a JSON summary.

Run::

    blender -b --factory-startup --python-exit-code 1 \\
        --python tests/data/probe_shots_scene.py -- tests/data/shots_scene.blend

The summary is emitted between ``PLINTH_FIXTURE_JSON_BEGIN`` and
``PLINTH_FIXTURE_JSON_END`` so unit tests can compare the committed .blend with
``expected_shots.json`` and with a regenerated copy without importing bpy.
"""

from __future__ import annotations

import json
import sys
from typing import Any

BEGIN = "PLINTH_FIXTURE_JSON_BEGIN"
END = "PLINTH_FIXTURE_JSON_END"


def _round6(values) -> list[float]:
    return [round(float(value), 6) + 0.0 for value in values]


def _summarise() -> dict[str, Any]:
    import bpy

    scene = bpy.context.scene
    collections = {
        collection.name: sorted(obj.name for obj in collection.objects)
        for collection in bpy.data.collections
    }
    parts = []
    for obj in sorted(bpy.data.objects, key=lambda item: item.name):
        if obj.type != "MESH":
            continue
        parts.append(
            {
                "name": obj.name,
                "type": obj.type,
                "plinth_part_key": str(obj.get("plinth_part_key", "")),
                "plinth_product_path": str(obj.get("plinth_product_path", "")),
                "plinth_product_name": str(obj.get("plinth_product_name", "")),
                "location_m": _round6(obj.location),
                "dimensions_m": _round6(obj.dimensions),
                "materials": [
                    slot.material.name if slot.material is not None else ""
                    for slot in obj.material_slots
                ],
            }
        )
    cameras = []
    for obj in sorted(bpy.data.objects, key=lambda item: item.name):
        if obj.type != "CAMERA":
            continue
        data = obj.data
        cameras.append(
            {
                "name": obj.name,
                "lens_mm": round(float(data.lens), 6),
                "sensor_width_mm": round(float(data.sensor_width), 6),
                "sensor_fit": data.sensor_fit,
                "location_m": _round6(obj.location),
                "rotation_euler_rad": _round6(obj.rotation_euler),
                "clip_start_m": round(float(data.clip_start), 6),
                "clip_end_m": round(float(data.clip_end), 6),
                "use_dof": bool(data.dof.use_dof),
                "plinth_shot_name": str(obj.get("plinth_shot_name", "")),
                "plinth_shot_resolution": [
                    int(value) for value in obj.get("plinth_shot_resolution", [])
                ],
                "plinth_shot_target": _round6(obj.get("plinth_shot_target", [])),
            }
        )
    lights = []
    for obj in sorted(bpy.data.objects, key=lambda item: item.name):
        if obj.type != "LIGHT":
            continue
        data = obj.data
        lights.append(
            {
                "name": obj.name,
                "type": data.type,
                "shape": getattr(data, "shape", ""),
                "energy_w": round(float(data.energy), 6),
                "size_m": [
                    round(float(data.size), 6),
                    round(float(getattr(data, "size_y", data.size)), 6),
                ],
                "location_m": _round6(obj.location),
                "rotation_euler_rad": _round6(obj.rotation_euler),
            }
        )
    materials: dict[str, Any] = {}
    for material in sorted(bpy.data.materials, key=lambda item: item.name):
        tree = material.node_tree
        bsdf = None
        if tree is not None:
            bsdf = next((node for node in tree.nodes if node.type == "BSDF_PRINCIPLED"), None)
        if bsdf is None:
            continue
        colour = bsdf.inputs["Base Color"].default_value
        materials[material.name] = {
            "base_color_linear": _round6(colour[:3]),
            "roughness": round(float(bsdf.inputs["Roughness"].default_value), 6),
            "metallic": round(float(bsdf.inputs["Metallic"].default_value), 6),
        }
    world = scene.world
    world_summary: dict[str, Any] = {}
    if world is not None:
        background = next(
            (node for node in world.node_tree.nodes if node.type == "BACKGROUND"),
            None,
        )
        if background is not None:
            world_summary = {
                "name": world.name,
                "background_linear_rgb": _round6(background.inputs["Color"].default_value[:3]),
                "strength": round(float(background.inputs["Strength"].default_value), 6),
            }

    def _json_prop(key: str) -> Any:
        raw_value = scene.get(key)
        if not raw_value:
            return None
        try:
            return json.loads(str(raw_value))
        except json.JSONDecodeError:
            return None

    drivers = 0
    for datablocks in (bpy.data.objects, bpy.data.materials, bpy.data.worlds):
        for datablock in datablocks:
            animation = getattr(datablock, "animation_data", None)
            if animation is not None:
                drivers += len(animation.drivers)

    return {
        "scene": {
            "name": scene.name,
            "engine": scene.render.engine,
            "device": scene.cycles.device,
            "samples": int(scene.cycles.samples),
            "use_denoising": bool(scene.cycles.use_denoising),
            "use_adaptive_sampling": bool(scene.cycles.use_adaptive_sampling),
            "resolution": [
                int(scene.render.resolution_x),
                int(scene.render.resolution_y),
            ],
            "resolution_percentage": int(scene.render.resolution_percentage),
            "film_transparent": bool(scene.render.film_transparent),
            "view_transform": scene.view_settings.view_transform,
            "exposure": round(float(scene.view_settings.exposure), 6),
            "gamma": round(float(scene.view_settings.gamma), 6),
            "camera": scene.camera.name if scene.camera is not None else "",
            "unit_system": scene.unit_settings.system,
            "scale_length": round(float(scene.unit_settings.scale_length), 6),
            "length_unit": scene.unit_settings.length_unit,
        },
        "parts": parts,
        "cameras": cameras,
        "lights": lights,
        "materials": materials,
        "world": world_summary,
        "collections": collections,
        "plinth_fixture": str(scene.get("plinth_fixture", "")),
        "plinth_project_name": str(scene.get("plinth_project_name", "")),
        "plinth_filename_template": str(scene.get("plinth_filename_template", "")),
        "plinth_variants": _json_prop("plinth_variants"),
        "plinth_shots": _json_prop("plinth_shots"),
        "has_layout_workspace": "Layout" in bpy.data.workspaces,
        "drivers": drivers,
    }


def main() -> int:
    raw = sys.argv
    args = raw[raw.index("--") + 1 :] if "--" in raw else []
    if len(args) != 1:
        print("usage: blender -b --python probe_shots_scene.py -- <file.blend>")
        return 2
    import bpy

    bpy.ops.wm.open_mainfile(filepath=args[0])
    summary = _summarise()
    print(BEGIN)
    print(json.dumps(summary, indent=2, sort_keys=True))
    print(END)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
