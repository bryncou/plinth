# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 02 criterion 10: CAD .blend compatibility in stock Blender."""

from __future__ import annotations

import importlib
import shutil
import sys
import tempfile
from pathlib import Path

from bl_helpers import blender_binary, extension_module, repo_root

_TESTS_DIR = str(repo_root() / "tests")
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

from compat import harness as compat  # noqa: E402


def _add_camera_and_light() -> None:
    import bpy
    from mathutils import Vector

    scene = bpy.context.scene
    camera_data = bpy.data.cameras.new("CadCompatCamera")
    camera = bpy.data.objects.new("CadCompatCamera", camera_data)
    scene.collection.objects.link(camera)
    camera.location = (0.38, -0.52, 0.36)
    look_at = Vector((0.05, 0.0, 0.05))
    camera.rotation_euler = (look_at - camera.location).to_track_quat("-Z", "Y").to_euler()
    camera_data.lens = 50.0
    scene.camera = camera
    light_data = bpy.data.lights.new("CadCompatLight", "AREA")
    light_data.energy = 80.0
    light_data.size = 0.5
    light = bpy.data.objects.new("CadCompatLight", light_data)
    scene.collection.objects.link(light)
    light.location = (0.2, -0.3, 0.6)
    light.rotation_euler = (0.3, 0.0, 0.2)
    world = bpy.data.worlds.new("CadCompatWorld")
    world.use_nodes = True
    background = world.node_tree.nodes.get("Background")
    if background is not None:
        background.inputs["Color"].default_value = (0.05, 0.06, 0.07, 1.0)
        background.inputs["Strength"].default_value = 0.6
    scene.world = world


def test_criterion_10_stock_open_save_render_and_missing_cache() -> None:
    import bpy

    module_name = extension_module()
    ops = importlib.import_module(module_name + ".ui.import_ops")
    data_dir = repo_root() / "tests" / "data"
    temp = Path(tempfile.mkdtemp(prefix="plinth-cad-compat-"))
    plinth_saved = temp / "cad_compat.blend"
    stock_resaved = temp / "cad_compat_stock.blend"
    try:
        for obj in list(bpy.data.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        ops.import_cad_into_scene(
            bpy.context, str(data_dir / "assembly_colours.step"), quality="standard"
        )
        _add_camera_and_light()
        result = bpy.ops.wm.save_as_mainfile(filepath=str(plinth_saved))
        assert result == {"FINISHED"}
        assert plinth_saved.is_file()
        meshes = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
        assert len(meshes) == 12
        relative_caches = [str(obj.plinth.brep_cache) for obj in meshes]
        assert all(path.startswith("//.plinth_cache/") for path in relative_caches), relative_caches
        cache_root = temp / ".plinth_cache"
        assert cache_root.is_dir()

        # Stock Blender: custom normals, UVs, material slots/index, B-rep face attribute.
        stock_attrs = compat.parse_json(
            compat.run_stock(plinth_saved, "stock_cad_attributes.py", blender=blender_binary())
        )
        assert stock_attrs["mesh_count"] == 12
        for entry in stock_attrs["meshes"]:
            assert entry["has_custom_normals"] is True, entry["object"]
            assert entry["corner_normal_count"] > 0, entry["object"]
            assert entry["uv_layer_count"] >= 1, entry["object"]
            assert entry["material_slots"], entry["object"]
            assert entry["material_index_count"] == entry["polygon_count"], entry["object"]
            assert entry["brep_face_attribute"] is True, entry["object"]
            assert entry["brep_face_count"] == entry["polygon_count"], entry["object"]
            assert all(value >= 0 for value in entry["brep_face_values"]), entry["object"]
        metrics = compat.render_compare(
            plinth_saved,
            plinth_saved,
            a_runner="plinth",
            b_runner="stock",
            blender=blender_binary(),
        )
        print(
            f"[compat cad] plinth->stock: MAE={metrics['mae_percent']:.4f}% "
            f"p99={metrics['p99_percent']:.4f}%"
        )
        compat.assert_render_match(metrics)

        # Stock open/save, reopen in Plinth: metadata and relative cache path survive.
        saved = compat.run_stock(
            plinth_saved,
            "stock_open_save.py",
            str(stock_resaved),
            blender=blender_binary(),
        )
        assert saved.returncode == 0
        reopened = compat.parse_json(
            compat.run_plinth(stock_resaved, "plinth_cad_snapshot.py", blender=blender_binary())
        )
        assert len(reopened["objects"]) == 12
        for entry in reopened["objects"]:
            assert entry.get("part_key"), entry
            assert entry.get("plinth_fp"), entry
            assert str(entry.get("brep_cache", "")).startswith("//.plinth_cache/"), entry
            assert entry.get("brep_cache_available") is True, entry
        snapshot_by_name = {item["object"]: item for item in reopened["objects"]}
        face_plate = next(
            item for name, item in snapshot_by_name.items() if name.startswith("Face Plate")
        )
        assert face_plate["plinth_cad_path"].count(":") >= 3
        assert face_plate["plinth_product_path"].endswith("Face Plate")


        # Delete the cache: file still opens/renders; brep_cache_available is False.
        shutil.rmtree(cache_root, ignore_errors=True)
        missing_snapshot = compat.parse_json(
            compat.run_plinth(plinth_saved, "plinth_cad_snapshot.py", blender=blender_binary())
        )
        assert len(missing_snapshot["objects"]) == 12
        assert all(
            item.get("brep_cache_available") is False for item in missing_snapshot["objects"]
        )
        render_path = temp / "cad_without_cache.png"
        rendered = compat.run_stock(
            plinth_saved,
            "render_scene.py",
            str(render_path),
            blender=blender_binary(),
        )
        assert rendered.returncode == 0, rendered.stderr[-1000:]
        assert render_path.is_file() and render_path.stat().st_size > 0
    finally:
        for obj in list(bpy.data.objects):
            try:
                bpy.data.objects.remove(obj, do_unlink=True)
            except Exception:  # noqa: BLE001
                pass
        shutil.rmtree(temp, ignore_errors=True)


