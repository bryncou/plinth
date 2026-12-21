# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Plinth side: append a stock material library, assign each Finish and render it.

Run as: blender -b --factory-startup --python plinth_finish_append.py -- <library.blend> <out_dir>
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _finishes  # noqa: E402
from _common import cli_args, emit, enable_plinth_from_env, ensure_cycles, plinth_module  # noqa: E402


def _graph_size(material) -> list[int]:
    tree = material.node_tree
    return [len(tree.nodes), len(tree.links)]


def _controls(model) -> list[dict[str, Any]]:
    return [
        {
            "key": control.key,
            "kind": control.kind,
            "text": control.text,
            "read_only": bool(control.read_only),
            "note": control.note,
        }
        for control in model.controls
    ]


def main() -> int:
    args = cli_args()
    if len(args) < 2:
        raise SystemExit(
            "usage: plinth_finish_append.py -- <library.blend> <out_dir>"
        )
    library = Path(args[0])
    out_dir = Path(args[1])
    out_dir.mkdir(parents=True, exist_ok=True)

    import bmesh
    import bpy
    from mathutils import Vector

    enable_plinth_from_env()
    ensure_cycles()
    finish_builder = plinth_module("ui.finish_builder")
    finish_inspector = plinth_module("ui.finish_inspector")
    studio_draw = plinth_module("ui.studio_draw")
    inspector_core = plinth_module("core.inspector")

    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for material in list(bpy.data.materials):
        bpy.data.materials.remove(material)
    scene = bpy.context.scene

    mesh = bpy.data.meshes.new("Finish Part")
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=0.05)
    bm.to_mesh(mesh)
    bm.free()
    for polygon in mesh.polygons:
        polygon.use_smooth = True
    part = bpy.data.objects.new("Finish Part", mesh)
    part.location = (0.0, 0.0, 0.05)
    scene.collection.objects.link(part)
    bpy.context.view_layer.objects.active = part
    part.select_set(True)

    target = Vector((0.0, 0.0, 0.05))
    camera_data = bpy.data.cameras.new("Camera")
    camera_data.lens = 50.0
    camera = bpy.data.objects.new("Camera", camera_data)
    camera.location = (0.0, -0.42, 0.16)
    camera.rotation_euler = (target - camera.location).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(camera)
    scene.camera = camera

    light_data = bpy.data.lights.new("Light", "AREA")
    light_data.energy = 20.0
    light_data.size = 0.4
    light = bpy.data.objects.new("Light", light_data)
    light.location = (-0.25, -0.3, 0.4)
    light.rotation_euler = (target - light.location).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(light)

    world = bpy.data.worlds.new("World")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.2, 0.2, 0.22, 1.0)
    scene.world = world

    # Append every material from the stock library, like dropping it onto a part.
    with bpy.data.libraries.load(str(library), link=False) as (data_from, data_to):
        stock_names = [
            str(getattr(item, "name", item)) for item in list(data_from.materials)
        ]
        data_to.materials = list(stock_names)

    results: list[dict[str, Any]] = []
    for name in stock_names:
        material = bpy.data.materials.get(name)
        if material is None:
            results.append({"name": name, "appended": False})
            continue
        mesh.materials.clear()
        mesh.materials.append(material)
        before = _graph_size(material)
        model = finish_inspector.build_model(bpy.context)
        after_select = _graph_size(material)
        items = inspector_core.layout(model, 300.0, 900.0, 1.0)
        row: dict[str, Any] = {
            "name": name,
            "appended": True,
            "is_asset": material.asset_data is not None,
            "finish_name": model.finish_name,
            "note": model.note,
            "has_finish_type": bool(model.type_choices),
            "controls": _controls(model),
            "open_graph_button": inspector_core.KEY_OPEN_GRAPH
            in [item.key for item in items],
            "make_unique_button": inspector_core.KEY_MAKE_UNIQUE
            in [item.key for item in items],
            "graph_before": before,
            "graph_after_select": after_select,
            "graph_size_unchanged_by_select": before == after_select,
        }
        if any(control.key == "gloss" for control in model.controls):
            gloss = next(control for control in model.controls if control.key == "gloss")
            if not gloss.read_only:
                result = bpy.ops.plinth.finish_set_control(key="gloss", value=80.0)
                row["gloss_edit"] = result == {"FINISHED"}
                row["graph_after_edit"] = _graph_size(material)
                row["graph_size_unchanged_by_edit"] = row["graph_after_edit"] == before
        render_path = out_dir / f"{name.replace(' ', '_')}.png"
        try:
            _finishes.render_small(str(render_path), size=64, samples=4)
            row["rendered"] = render_path.is_file()
        except Exception as exc:  # noqa: BLE001
            row["rendered"] = False
            row["render_error"] = f"{type(exc).__name__}: {exc}"
        results.append(row)

    # Make unique: the part gets its own single-user copy of the finish.
    first = bpy.data.materials.get(stock_names[0]) if stock_names else None
    unique_ok = False
    if first is not None:
        part.material_slots[0].material = first
        result = bpy.ops.plinth.finish_make_unique()
        copy = part.material_slots[0].material
        unique_ok = result == {"FINISHED"} and copy is not None and copy != first
    emit(
        {
            "library": str(library),
            "stock_names": stock_names,
            "results": results,
            "make_unique": unique_ok,
            "ui_scale": studio_draw.ui_scale(bpy.context),
            "builder_available": hasattr(finish_builder, "create_finish_material"),
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
