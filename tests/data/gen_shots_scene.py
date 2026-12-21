#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate the Stage 06 ``shots_scene.blend`` fixture and ``expected_shots.json``.

Run headless with the pinned Blender, without the Plinth extension::

    blender -b --factory-startup --python-exit-code 1 \\
        --python tests/data/gen_shots_scene.py -- \\
        --output tests/data/shots_scene.blend \\
        --expected tests/data/expected_shots.json

The scene is plain native Blender data: a three-part product, six native
Principled finish materials, two named Variants (``Black / Orange`` and
``Sand / Grey``) stored as JSON in the ``plinth_variants`` scene custom
property, three camera objects in a ``Plinth Shots`` collection, three area
lights, a neutral world and Cycles CPU 4-sample settings.  It never needs the
add-on to render and carries no Python drivers.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

DEFAULT_OUTPUT = Path(__file__).resolve().parent / "shots_scene.blend"
DEFAULT_EXPECTED = Path(__file__).resolve().parent / "expected_shots.json"

SCENE_NAME = "Shots Sample"
PROJECT_NAME = "shots_sample"
RESOLUTION = (160, 120)
SAMPLES = 4
FILENAME_TEMPLATE = "{project}_{shot}_{variant}_{w}x{h}.{ext}"
PART_KEY_RULE = "sha1(product_path + occurrence_index)"

PART_SPECS: tuple[dict[str, Any], ...] = (
    {
        "name": "Product Body",
        "size": (0.16, 0.10, 0.04),
        "location": (0.0, 0.0, 0.03),
        "material": "Black",
        "variant_driven": True,
    },
    {
        "name": "Product Accent",
        "size": (0.04, 0.005, 0.03),
        "location": (0.04, -0.0525, 0.03),
        "material": "Orange",
        "variant_driven": True,
    },
    {
        "name": "Product Base",
        "size": (0.18, 0.12, 0.01),
        "location": (0.0, 0.0, 0.005),
        "material": "Base Grey",
        "variant_driven": False,
    },
)
FINISH_SPECS: tuple[dict[str, Any], ...] = (
    {"name": "Black", "srgb_hex": "#1A1A1A", "roughness": 0.45, "metallic": 0.0},
    {"name": "Sand", "srgb_hex": "#D8C3A5", "roughness": 0.55, "metallic": 0.0},
    {"name": "Sage", "srgb_hex": "#9CAF88", "roughness": 0.55, "metallic": 0.0},
    {"name": "Orange", "srgb_hex": "#E67E22", "roughness": 0.35, "metallic": 0.0},
    {"name": "Grey", "srgb_hex": "#7F8C8D", "roughness": 0.40, "metallic": 0.0},
    {"name": "Base Grey", "srgb_hex": "#7F8C8D", "roughness": 0.60, "metallic": 0.0},
)
VARIANT_SPECS: tuple[dict[str, Any], ...] = (
    {
        "name": "Black / Orange",
        "assignments": {"Product Body": "Black", "Product Accent": "Orange"},
    },
    {
        "name": "Sand / Grey",
        "assignments": {"Product Body": "Sand", "Product Accent": "Grey"},
    },
)
SHOT_SPECS: tuple[dict[str, Any], ...] = (
    {
        "name": "Shot Front",
        "location": (0.0, -0.55, 0.10),
        "target": (0.0, 0.0, 0.03),
        "lens_mm": 50.0,
        "resolution": (160, 120),
    },
    {
        "name": "Shot Three Quarter",
        "location": (0.38, -0.42, 0.26),
        "target": (0.0, 0.0, 0.03),
        "lens_mm": 65.0,
        "resolution": (160, 120),
    },
    {
        "name": "Shot Detail",
        "location": (0.10, -0.24, 0.075),
        "target": (0.04, -0.0525, 0.03),
        "lens_mm": 85.0,
        "resolution": (120, 120),
    },
)
LIGHT_SPECS: tuple[dict[str, Any], ...] = (
    {
        "name": "Softbox Key",
        "location": (0.35, -0.45, 0.55),
        "target": (0.0, 0.0, 0.03),
        "energy_w": 40.0,
        "size_m": (0.8, 0.6),
    },
    {
        "name": "Softbox Fill",
        "location": (-0.45, -0.30, 0.35),
        "target": (0.0, 0.0, 0.03),
        "energy_w": 15.0,
        "size_m": (0.6, 0.6),
    },
    {
        "name": "Softbox Rim",
        "location": (0.05, 0.50, 0.45),
        "target": (0.0, 0.0, 0.04),
        "energy_w": 25.0,
        "size_m": (0.5, 0.3),
    },
)
WORLD_SPEC: dict[str, Any] = {
    "name": "Shots Sample World",
    "background_linear_rgb": (0.20, 0.20, 0.20),
    "strength": 0.35,
}
SENSOR_WIDTH_MM = 36.0
CLIP_START_M = 0.001
CLIP_END_M = 100.0
COLOURWAY_ROWS: tuple[dict[str, Any], ...] = (
    {"part": "Product Body", "label": "Body", "options": ["Black", "Sand", "Sage"]},
    {"part": "Product Accent", "label": "Accent", "options": ["Orange", "Grey"]},
)


def script_args(argv: list[str] | None = None) -> list[str]:
    if argv is not None:
        return argv
    raw = sys.argv
    return raw[raw.index("--") + 1 :] if "--" in raw else []


def srgb_to_linear(value: float) -> float:
    if value <= 0.04045:
        return value / 12.92
    return ((value + 0.055) / 1.055) ** 2.4


def hex_to_linear(hex_colour: str) -> tuple[float, float, float]:
    text = hex_colour.lstrip("#")
    channels = [int(text[index : index + 2], 16) / 255.0 for index in (0, 2, 4)]
    linear = [round(srgb_to_linear(channel), 6) for channel in channels]
    return (linear[0], linear[1], linear[2])


def part_key(product_path_value: str, occurrence_index: int = 0) -> str:
    payload = f"{product_path_value}{int(occurrence_index)}".encode()
    return hashlib.sha1(payload).hexdigest()


def safe_filename(text: str) -> str:
    """Replace runs of characters outside [A-Za-z0-9._-] with a single underscore."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("_")
    return cleaned or "item"


def product_path(name: str) -> str:
    return f"{SCENE_NAME}/{name}"


def _round6(values: tuple[float, ...] | list[float]) -> list[float]:
    return [round(float(value), 6) + 0.0 for value in values]


def _camera_signature(payload: dict[str, Any]) -> str:
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def _aim_euler(location: tuple[float, float, float], target: tuple[float, float, float]):
    from mathutils import Vector

    direction = Vector(target) - Vector(location)
    return direction.to_track_quat("-Z", "Y").to_euler()


def build_expected() -> dict[str, Any]:
    """Return the expected_shots.json payload derived from the scene constants."""
    keys = {spec["name"]: part_key(product_path(spec["name"]), 0) for spec in PART_SPECS}
    finishes = {
        spec["name"]: {
            "srgb_hex": spec["srgb_hex"],
            "linear_rgb": list(hex_to_linear(spec["srgb_hex"])),
            "roughness": spec["roughness"],
            "metallic": spec["metallic"],
        }
        for spec in FINISH_SPECS
    }
    variants = [
        {
            "name": spec["name"],
            "assignments": [
                {
                    "part": part,
                    "part_key": keys[part],
                    "finish": finish,
                    "material_slot": 0,
                }
                for part, finish in spec["assignments"].items()
            ],
        }
        for spec in VARIANT_SPECS
    ]
    shots = []
    for spec in SHOT_SPECS:
        euler = _aim_euler(spec["location"], spec["target"])
        base = {
            "name": spec["name"],
            "camera": spec["name"],
            "location_m": _round6(spec["location"]),
            "rotation_euler_rad": _round6((euler.x, euler.y, euler.z)),
            "lens_mm": float(spec["lens_mm"]),
            "sensor_width_mm": SENSOR_WIDTH_MM,
            "resolution": list(spec["resolution"]),
        }
        base["camera_params_sha256"] = _camera_signature(base)
        base["target_m"] = _round6(spec["target"])
        shots.append(base)
    lights = []
    for spec in LIGHT_SPECS:
        euler = _aim_euler(spec["location"], spec["target"])
        lights.append(
            {
                "name": spec["name"],
                "type": "AREA",
                "shape": "RECTANGLE",
                "location_m": _round6(spec["location"]),
                "rotation_euler_rad": _round6((euler.x, euler.y, euler.z)),
                "energy_w": float(spec["energy_w"]),
                "size_m": [float(value) for value in spec["size_m"]],
            }
        )
    files = []
    for shot in shots:
        for variant in variants:
            width, height = shot["resolution"]
            stem = (
                f"{safe_filename(PROJECT_NAME)}_{safe_filename(shot['name'])}_"
                f"{safe_filename(variant['name'])}_{width}x{height}"
            )
            files.append(
                {
                    "shot": shot["name"],
                    "variant": variant["name"],
                    "width": width,
                    "height": height,
                    "camera_params_sha256": shot["camera_params_sha256"],
                    "finishes": {item["part"]: item["finish"] for item in variant["assignments"]},
                    "png": stem + ".png",
                    "exr": stem + ".exr",
                }
            )
    colourway_names = [
        f"{body} / {accent}"
        for body in COLOURWAY_ROWS[0]["options"]
        for accent in COLOURWAY_ROWS[1]["options"]
    ]
    return {
        "generator": "tests/data/gen_shots_scene.py",
        "stage": "06",
        "scene": {
            "name": SCENE_NAME,
            "file": "shots_scene.blend",
            "engine": "CYCLES",
            "device": "CPU",
            "samples": SAMPLES,
            "use_denoising": False,
            "use_adaptive_sampling": False,
            "resolution": list(RESOLUTION),
            "resolution_percentage": 100,
            "film_transparent": False,
            "view_transform": "AgX",
            "exposure": 0.0,
            "gamma": 1.0,
        },
        "project_name": PROJECT_NAME,
        "filename_template": FILENAME_TEMPLATE,
        "filename_sanitising": {
            "rule": "replace runs of characters outside [A-Za-z0-9._-] with '_'",
            "examples": {
                "Shot Three Quarter": safe_filename("Shot Three Quarter"),
                "Black / Orange": safe_filename("Black / Orange"),
            },
        },
        "part_key_rule": PART_KEY_RULE,
        "parts": [
            {
                "name": spec["name"],
                "type": "MESH",
                "plinth_part_key": keys[spec["name"]],
                "plinth_product_path": product_path(spec["name"]),
                "location_m": _round6(spec["location"]),
                "size_m": [float(value) for value in spec["size"]],
                "material": spec["material"],
                "variant_driven": bool(spec["variant_driven"]),
            }
            for spec in PART_SPECS
        ],
        "finish_materials": finishes,
        "variants": variants,
        "colourway_builder": {
            "rows": [
                {
                    "label": row["label"],
                    "part": row["part"],
                    "part_key": keys[row["part"]],
                    "options": list(row["options"]),
                }
                for row in COLOURWAY_ROWS
            ],
            "expected_count": len(colourway_names),
            "expected_variant_names": colourway_names,
        },
        "shots": shots,
        "lights": lights,
        "world": {
            "name": WORLD_SPEC["name"],
            "background_linear_rgb": list(WORLD_SPEC["background_linear_rgb"]),
            "strength": float(WORLD_SPEC["strength"]),
        },
        "collections": {
            "Plinth Shots": [spec["name"] for spec in SHOT_SPECS],
            "Product": [spec["name"] for spec in PART_SPECS],
            "Lighting": [spec["name"] for spec in LIGHT_SPECS],
        },
        "expected_batch": {
            "shots": len(SHOT_SPECS),
            "variants": len(VARIANT_SPECS),
            "combinations": len(SHOT_SPECS) * len(VARIANT_SPECS),
            "files": files,
        },
    }


def _clear_scene(bpy) -> None:
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for collection in list(bpy.data.collections):
        try:
            bpy.data.collections.remove(collection)
        except Exception:  # noqa: BLE001
            pass


def _make_box_object(bpy, name: str, size: tuple[float, float, float], location, material):
    mesh = bpy.data.meshes.new(f"{name} Mesh")
    hx, hy, hz = (value / 2.0 for value in size)
    vertices = [
        (-hx, -hy, -hz),
        (hx, -hy, -hz),
        (hx, hy, -hz),
        (-hx, hy, -hz),
        (-hx, -hy, hz),
        (hx, -hy, hz),
        (hx, hy, hz),
        (-hx, hy, hz),
    ]
    faces = [
        (0, 1, 2, 3),
        (4, 7, 6, 5),
        (0, 4, 5, 1),
        (1, 5, 6, 2),
        (2, 6, 7, 3),
        (3, 7, 4, 0),
    ]
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    if material is not None:
        mesh.materials.append(material)
    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    return obj


def _make_material(bpy, spec: dict[str, Any]):
    material = bpy.data.materials.new(spec["name"])
    # Blender 5.2 creates the material node tree by default; use_nodes is deprecated.
    tree = material.node_tree
    bsdf = next(node for node in tree.nodes if node.type == "BSDF_PRINCIPLED")
    red, green, blue = hex_to_linear(spec["srgb_hex"])
    bsdf.inputs["Base Color"].default_value = (red, green, blue, 1.0)
    bsdf.inputs["Roughness"].default_value = float(spec["roughness"])
    bsdf.inputs["Metallic"].default_value = float(spec["metallic"])
    # Finish materials not used by the default variant must still be saved.
    material.use_fake_user = True
    return material


def _make_world(bpy, spec: dict[str, Any]):
    world = bpy.data.worlds.new(spec["name"])
    tree = world.node_tree
    tree.nodes.clear()
    background = tree.nodes.new("ShaderNodeBackground")
    output = tree.nodes.new("ShaderNodeOutputWorld")
    red, green, blue = spec["background_linear_rgb"]
    background.inputs["Color"].default_value = (red, green, blue, 1.0)
    background.inputs["Strength"].default_value = float(spec["strength"])
    tree.links.new(background.outputs["Background"], output.inputs["Surface"])
    return world


def _make_camera(bpy, spec: dict[str, Any], collection):
    data = bpy.data.cameras.new(f"{spec['name']} Camera")
    data.lens = float(spec["lens_mm"])
    data.sensor_fit = "AUTO"
    data.sensor_width = SENSOR_WIDTH_MM
    data.clip_start = CLIP_START_M
    data.clip_end = CLIP_END_M
    data.dof.use_dof = False
    obj = bpy.data.objects.new(spec["name"], data)
    obj.location = spec["location"]
    obj.rotation_euler = _aim_euler(spec["location"], spec["target"])
    obj["plinth_shot_name"] = spec["name"]
    obj["plinth_shot_resolution"] = [int(spec["resolution"][0]), int(spec["resolution"][1])]
    obj["plinth_shot_target"] = [float(value) for value in spec["target"]]
    collection.objects.link(obj)
    return obj


def _make_light(bpy, spec: dict[str, Any], collection):
    data = bpy.data.lights.new(spec["name"], "AREA")
    data.shape = "RECTANGLE"
    data.size = float(spec["size_m"][0])
    data.size_y = float(spec["size_m"][1])
    data.energy = float(spec["energy_w"])
    obj = bpy.data.objects.new(spec["name"], data)
    obj.location = spec["location"]
    obj.rotation_euler = _aim_euler(spec["location"], spec["target"])
    collection.objects.link(obj)
    return obj


def _build_scene(bpy) -> None:
    scene = bpy.context.scene
    scene.name = SCENE_NAME
    _clear_scene(bpy)
    shots_collection = bpy.data.collections.new("Plinth Shots")
    product_collection = bpy.data.collections.new("Product")
    lighting_collection = bpy.data.collections.new("Lighting")
    scene.collection.children.link(product_collection)
    scene.collection.children.link(lighting_collection)
    scene.collection.children.link(shots_collection)

    materials = {spec["name"]: _make_material(bpy, spec) for spec in FINISH_SPECS}
    for spec in PART_SPECS:
        obj = _make_box_object(
            bpy, spec["name"], spec["size"], spec["location"], materials[spec["material"]]
        )
        obj["plinth_part_key"] = part_key(product_path(spec["name"]), 0)
        obj["plinth_product_path"] = product_path(spec["name"])
        obj["plinth_product_name"] = spec["name"]
        product_collection.objects.link(obj)

    cameras = [_make_camera(bpy, spec, shots_collection) for spec in SHOT_SPECS]
    for spec in LIGHT_SPECS:
        _make_light(bpy, spec, lighting_collection)

    scene.world = _make_world(bpy, WORLD_SPEC)
    scene.camera = cameras[0]
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = SAMPLES
    scene.cycles.use_denoising = False
    scene.cycles.use_adaptive_sampling = False
    scene.render.resolution_x = RESOLUTION[0]
    scene.render.resolution_y = RESOLUTION[1]
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    scene.unit_settings.length_unit = "MILLIMETERS"
    try:
        scene.view_settings.view_transform = "AgX"
    except Exception:  # noqa: BLE001
        pass
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0

    expected = build_expected()
    variants_payload = {
        "schema": "plinth.fixture.variants/1",
        "stage": "06",
        "finish_materials": expected["finish_materials"],
        "variants": expected["variants"],
        "colourway_builder": expected["colourway_builder"],
    }
    shots_payload = {
        "schema": "plinth.fixture.shots/1",
        "stage": "06",
        "project_name": PROJECT_NAME,
        "filename_template": FILENAME_TEMPLATE,
        "shots": expected["shots"],
    }
    scene["plinth_fixture"] = "stage06-shots-variants"
    scene["plinth_project_name"] = PROJECT_NAME
    scene["plinth_filename_template"] = FILENAME_TEMPLATE
    scene["plinth_variants"] = json.dumps(variants_payload, sort_keys=True)
    scene["plinth_shots"] = json.dumps(shots_payload, sort_keys=True)

    # Remove orphan datablocks left by the factory startup scene.
    for attr in (
        "meshes",
        "materials",
        "lights",
        "cameras",
        "images",
        "node_groups",
        "worlds",
    ):
        collection = getattr(bpy.data, attr, None)
        if collection is None:
            continue
        for block in list(collection):
            try:
                if block.users == 0 and not getattr(block, "use_fake_user", False):
                    collection.remove(block)
            except Exception:  # noqa: BLE001
                pass
    try:
        for window in bpy.context.window_manager.windows:
            window.scene = scene
            window.workspace = bpy.data.workspaces.get("Layout", window.workspace)
    except Exception:  # noqa: BLE001
        pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--expected", type=Path, default=DEFAULT_EXPECTED)
    args = parser.parse_args(script_args(argv))

    import bpy

    _build_scene(bpy)
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        bpy.context.preferences.filepaths.save_version = 0
    except Exception:  # noqa: BLE001
        pass
    bpy.ops.wm.save_as_mainfile(filepath=str(output))
    expected = build_expected()
    expected_path = args.expected.resolve()
    expected_path.parent.mkdir(parents=True, exist_ok=True)
    expected_path.write_text(
        json.dumps(expected, indent=2, sort_keys=False) + "\n", encoding="utf-8"
    )
    print(f"Wrote shots fixture {output} and {expected_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
