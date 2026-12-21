# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 02 headless Blender tests: STEP import through the worker and glTF hooks."""

from __future__ import annotations

import importlib
import json
import shutil
import tempfile
from pathlib import Path

from bl_helpers import extension_module, repo_root


def _base_name(name: str) -> str:
    return name.rsplit(".", 1)[0] if name.rsplit(".", 1)[-1].isdigit() else name


def _new_objects(before: set) -> list:
    import bpy

    return [obj for obj in bpy.context.scene.objects if obj not in before]


def _remove_objects(before: set) -> None:
    import bpy

    for obj in list(bpy.data.objects):
        if obj not in before:
            try:
                bpy.data.objects.remove(obj, do_unlink=True)
            except Exception:  # noqa: BLE001
                pass


def _ping_worker(client) -> dict:
    try:
        response = client.ping(timeout=30)
    except Exception as exc:  # noqa: BLE001
        raise AssertionError(
            f"CAD worker is unreachable; set PLINTH_WORKER_PYTHON to the bootstrapped "
            f"venv python (or install it in preferences): {exc}"
        ) from exc
    assert response.get("ok"), response
    return response


def test_cad_extension_registered_and_operator_declared() -> None:
    import bpy

    module_name = extension_module()
    module = importlib.import_module(module_name)
    assert hasattr(module, "glTF2ImportUserExtension")
    assert hasattr(bpy.types, "PLINTH_FH_cad")
    handler = bpy.types.PLINTH_FH_cad
    assert handler.bl_import_operator == "plinth.import_cad"
    for extension in (".step", ".stp", ".iges", ".igs"):
        assert extension in handler.bl_file_extensions
    assert "import_cad" in dir(bpy.ops.plinth)
    ops = importlib.import_module(module_name + ".ui.import_ops")
    assert ops.import_menu_labels() == ("STEP / IGES CAD…",)


def test_cad_import_assembly_creates_parts_metadata_and_face_ids() -> None:
    import bpy
    from mathutils import Vector

    module_name = extension_module()
    client = importlib.import_module(module_name + ".importers.client")
    _ping_worker(client)
    ops = importlib.import_module(module_name + ".ui.import_ops")
    data_dir = repo_root() / "tests" / "data"
    expected = json.loads((data_dir / "expected.json").read_text(encoding="utf-8"))["files"][
        "assembly_colours.step"
    ]
    temp = Path(tempfile.mkdtemp(prefix="plinth-cad-import-test-"))
    before = set(bpy.data.objects)
    try:
        response = ops.import_cad_into_scene(
            bpy.context,
            str(data_dir / "assembly_colours.step"),
            output_dir=str(temp),
            quality="standard",
        )
        counts = response["counts"]
        assert counts["object_count"] == expected["object_count"]
        assert counts["part_count"] == expected["part_count"]
        assert counts["empty_count"] == expected["empty_count"]
        objects = _new_objects(before)
        assert len(objects) == expected["object_count"]
        by_name = {_base_name(obj.name): obj for obj in objects}
        for wanted in expected["names"]:
            assert wanted in by_name, wanted
        meshes = [obj for obj in objects if obj.type == "MESH"]
        empties = [obj for obj in objects if obj.type == "EMPTY"]
        assert len(meshes) == expected["mesh_count"]
        assert len(empties) == expected["empty_count"]
        assert by_name["Housing"].parent == by_name["Assembly Colours"]
        assert by_name["Housing Base"].parent == by_name["Housing"]
        assert by_name["Face Plate"].parent == by_name["Housing"]
        assert by_name["Drive"].parent == by_name["Mechanism"]
        assert by_name["Clamp 1"].parent == by_name["Mechanism"]
        clamps = [by_name[f"Clamp {index}"] for index in range(1, 5)]
        assert len({obj.data.as_pointer() for obj in clamps}) == 1
        assert len({obj.plinth.part_key for obj in clamps}) == 4
        assert len({obj["plinth_definition_id"] for obj in clamps}) == 1
        for obj in clamps:
            assert obj.plinth.part_key
            cache_path = Path(bpy.path.abspath(obj.plinth.brep_cache))
            assert obj.plinth.brep_cache and cache_path.is_file()
            assert obj["plinth_brep_sha"]
        face_plate = by_name["Face Plate"]
        material_names = {material.name for material in face_plate.data.materials}
        expected_face_colors = {
            "CAD #2980B9",
            "CAD #27AE60",
            "CAD #8E44AD",
        }
        assert material_names == expected_face_colors
        assert len(face_plate.data.materials) == 3
        slot_polygons = [0] * len(face_plate.data.materials)
        for polygon in face_plate.data.polygons:
            slot_polygons[polygon.material_index] += 1
        assert all(count > 0 for count in slot_polygons), slot_polygons
        attribute = face_plate.data.attributes.get("plinth_brep_face")
        assert attribute is not None
        assert len(attribute.data) == len(face_plate.data.polygons)
        face_ids = [attribute.data[index].value for index in range(len(attribute.data))]
        assert all(0 <= face_id < 6 for face_id in face_ids)
        assert len(set(face_ids)) == 6
        assert face_plate.plinth.part_key
        assert face_plate.plinth.fingerprint
        assert (
            face_plate.plinth.brep_cache
            and Path(bpy.path.abspath(face_plate.plinth.brep_cache)).is_file()
        )
        coords = []
        for obj in meshes:
            coords.extend(obj.matrix_world @ Vector(corner) for corner in obj.bound_box)
        low = [min(point[index] for point in coords) for index in range(3)]
        high = [max(point[index] for point in coords) for index in range(3)]
        for actual, wanted in zip(
            [high[index] - low[index] for index in range(3)],
            [value / 1000.0 for value in expected["bbox_size_mm"]],
            strict=True,
        ):
            assert abs(actual - wanted) < 0.0005
        assert bpy.context.scene.plinth.schema_version >= 1
        assert "CAD #C0392B" in {material.name for material in bpy.data.materials}
    finally:
        _remove_objects(before)
        shutil.rmtree(temp, ignore_errors=True)


def test_cad_import_operator_finishes_and_imports_simple_box() -> None:
    import bpy

    module_name = extension_module()
    client = importlib.import_module(module_name + ".importers.client")
    _ping_worker(client)
    data_dir = repo_root() / "tests" / "data"
    before = set(bpy.data.objects)
    try:
        result = bpy.ops.plinth.import_cad(
            filepath=str(data_dir / "simple_box.step"), quality="draft"
        )
        assert result == {"FINISHED"}
        objects = _new_objects(before)
        assert len(objects) == 1
        obj = objects[0]
        assert _base_name(obj.name) == "Simple Box"
        assert obj.type == "MESH"
        assert len(obj.data.materials) == 1
        assert obj.data.materials[0].name == "CAD #4080C0"
        for actual, wanted in zip(obj.dimensions, (0.1, 0.06, 0.04), strict=True):
            assert abs(actual - wanted) < 1e-5
        assert obj.plinth.part_key
        assert obj.plinth.fingerprint
    finally:
        _remove_objects(before)
