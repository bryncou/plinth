# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""OCCT-backed Stage 02 tests (skipped when cadquery-ocp is unavailable)."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import os
import signal
import struct
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import pytest

try:
    import OCP  # noqa: F401
except ModuleNotFoundError:
    if os.environ.get("PLINTH_REQUIRE_OCP", "").strip() not in ("", "0", "false", "False"):
        raise AssertionError(
            "PLINTH_REQUIRE_OCP is set but OCP is not importable; the locked worker "
            "environment must be installed before running the Stage 02 OCP tests"
        ) from None
    pytest.skip("could not import 'OCP'", allow_module_level=True)

from helpers import IMPORTER_ROOT, REPO_ROOT  # noqa: E402
from plinth_importer.pipeline import run_import  # noqa: E402
from plinth_importer.xcaf import read_cad  # noqa: E402

DATA = REPO_ROOT / "tests" / "data"
EXPECTED = json.loads((DATA / "expected.json").read_text(encoding="utf-8"))["files"]
SMALL_FILES = (
    "simple_box.step",
    "simple_box.igs",
    "assembly_colours.step",
    "units_inch.step",
    "fillets_smooth.step",
)


def _parse_glb(path: Path) -> tuple[dict[str, Any], bytes]:
    raw = path.read_bytes()
    assert raw[:4] == b"glTF"
    offset = 12
    document: dict[str, Any] | None = None
    binary = b""
    while offset < len(raw):
        length, kind = struct.unpack("<I4s", raw[offset : offset + 8])
        offset += 8
        chunk = raw[offset : offset + length]
        offset += length
        if kind == b"JSON":
            document = json.loads(chunk)
        elif kind == b"BIN\x00":
            binary = chunk
    assert document is not None
    return document, binary


def _read_accessor(document: dict[str, Any], binary: bytes, index: int) -> list[Any]:
    accessor = document["accessors"][index]
    view = document["bufferViews"][accessor["bufferView"]]
    start = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
    count = accessor["count"]
    component = accessor["componentType"]
    formats = {5121: "B", 5123: "H", 5125: "I", 5126: "f"}
    sizes = {5121: 1, 5123: 2, 5125: 4, 5126: 4}
    code = formats[component]
    components = {"SCALAR": 1, "VEC2": 2, "VEC3": 3}[accessor["type"]]
    stride = view.get("byteStride", sizes[component] * components)
    values: list[Any] = []
    for item in range(count):
        base = start + item * stride
        unpacked = struct.unpack_from("<" + code * components, binary, base)
        values.append(unpacked[0] if components == 1 else unpacked)
    return values


def test_read_cad_structure_and_colours() -> None:
    for name in SMALL_FILES:
        expected = EXPECTED[name]
        document = read_cad(DATA / name)
        assert len(document.nodes) == expected["object_count"], name
        assert len(document.definitions) == expected["part_definition_count"], name
        assert document.units["name"] == expected["units"], name
        if name != "assembly_colours.step":
            assert [node.name for node in document.nodes] == expected["names"], name

    assembly = read_cad(DATA / "assembly_colours.step")
    names = [node.name for node in assembly.nodes]
    assert names == EXPECTED["assembly_colours.step"]["names"]
    root = assembly.nodes[0]
    assert root.kind == "empty" and root.parent is None
    assert [assembly.nodes[child].name for child in root.children] == ["Housing", "Mechanism"]
    housing = assembly.nodes[root.children[0]]
    assert [assembly.nodes[child].name for child in housing.children] == [
        "Housing Base",
        "Housing Cover",
        "Face Plate",
    ]
    mechanism = assembly.nodes[root.children[1]]
    mechanism_children = [assembly.nodes[child].name for child in mechanism.children]
    assert mechanism_children[0] == "Drive"
    assert mechanism_children[1:] == ["Clamp 1", "Clamp 2", "Clamp 3", "Clamp 4"]
    clamp_nodes = [node for node in assembly.nodes if node.instance_name.startswith("Clamp ")]
    assert len(clamp_nodes) == 4
    assert len({node.definition_id for node in clamp_nodes}) == 1
    assert len({node.part_key for node in clamp_nodes}) == 4
    assert [node.occurrence_index for node in clamp_nodes] == [0, 1, 2, 3]
    face_plate = next(node for node in assembly.nodes if node.name == "Face Plate")
    definition = assembly.definitions[face_plate.definition_id]
    assert {tuple(rgb) for rgb in definition.face_rgbs} == {
        (41, 128, 185),
        (39, 174, 96),
        (142, 68, 173),
    }
    clamp_zero = clamp_nodes[0]
    assert clamp_zero.global_matrix[3] == pytest.approx(0.3, abs=1e-9)
    housing_base = next(node for node in assembly.nodes if node.name == "Housing Base")
    assert housing_base.global_matrix[11] == pytest.approx(0.02, abs=1e-9)



def test_pipeline_small_fixtures_match_expected(tmp_path: Path) -> None:
    for name in SMALL_FILES:
        expected = EXPECTED[name]
        output_dir = tmp_path / Path(name).stem
        result = run_import(DATA / name, output_dir=output_dir, quality="standard")
        for key in (
            "object_count",
            "mesh_count",
            "empty_count",
            "part_count",
            "part_definition_count",
            "max_empty_depth",
        ):
            assert result[key] == expected[key], f"{name}:{key}"
        assert result["unique_colors"] == expected["unique_colors"], name
        assert set(result["color_hexes"]) == set(expected["color_hexes"]), name
        for actual, wanted in zip(
            result["bbox_size_mm"], expected["bbox_size_mm"], strict=True
        ):
            assert actual == pytest.approx(wanted, abs=0.01), f"{name} bbox"
        if name != "assembly_colours.step":
            assert [node["name"] for node in result["metadata"]["nodes"]] == expected[
                "names"
            ]
        sidecar = json.loads(Path(result["sidecar_path"]).read_text(encoding="utf-8"))
        assert sidecar["units"]["name"] == expected["units"]
        assert sidecar["counts"]["object_count"] == expected["object_count"]
        definitions = sidecar["definitions"]
        assert len(definitions) == expected["part_definition_count"]
        assert len(sidecar["parts"]) == expected["part_count"]
        part_keys = [part["part_key"] for part in sidecar["parts"]]
        assert len(set(part_keys)) == len(part_keys)
        brep_files = {definition["brep_cache"] for definition in definitions.values()}
        assert len(brep_files) == expected["part_definition_count"]
        for definition in definitions.values():
            brep_path = output_dir / definition["brep_cache"]
            assert brep_path.is_file() and brep_path.stat().st_size > 0
            data = brep_path.read_bytes()
            assert b"CASCADE" in data[:256]
            assert definition["fingerprint"] == hashlib.sha256(data).hexdigest()
        gltf, binary = _parse_glb(Path(result["glb_path"]))
        assert gltf["extensionsUsed"] == ["TM_brep_faces"]
        assert len(gltf["nodes"]) == expected["object_count"]
        assert len(gltf["meshes"]) == expected["part_definition_count"]
        mesh_nodes = [node for node in gltf["nodes"] if "mesh" in node]
        assert len(mesh_nodes) == expected["part_count"]
        assert all(node["extras"]["plinth_part_key"] for node in mesh_nodes)
        for mesh in gltf["meshes"]:
            for primitive in mesh["primitives"]:
                assert "POSITION" in primitive["attributes"]
                assert "NORMAL" in primitive["attributes"]
                assert "TEXCOORD_0" in primitive["attributes"]
                extension = primitive["extensions"]["TM_brep_faces"]
                indices = _read_accessor(gltf, binary, primitive["indices"])
                face_ids = _read_accessor(gltf, binary, extension["faceIndices"])
                assert len(face_ids) == len(indices) // 3
                assert len(extension["faces"]) == mesh["extras"]["face_count"]
                assert all(0 <= face_id < mesh["extras"]["face_count"] for face_id in face_ids)
        material_names = {material["name"] for material in gltf["materials"]}
        assert material_names == {
            "CAD #" + color.lstrip("#").upper() for color in expected["color_hexes"]
        }

    assembly_result = run_import(
        DATA / "assembly_colours.step", output_dir=tmp_path / "assembly"
    )
    expected = EXPECTED["assembly_colours.step"]
    instanced = assembly_result["instanced_part"]
    assert instanced["name"] == expected["instanced_part"]["name"]
    assert instanced["object_count"] == expected["instanced_part"]["object_count"]
    assert instanced["mesh_count"] == expected["instanced_part"]["mesh_count"]
    face_part = assembly_result["face_color_part"]
    assert face_part["name"] == expected["face_color_part"]["name"]
    assert face_part["material_slots"] == expected["face_color_part"]["material_slots"]
    nodes = [node for node in assembly_result["metadata"]["nodes"] if node["kind"] == "part"]
    clamps = [node for node in nodes if node["name"].startswith("Clamp ")]
    assert len({node["definition_id"] for node in clamps}) == 1
    assert len({node["brep_cache"] for node in clamps}) == 1
    face_plate = next(node for node in nodes if node["name"] == "Face Plate")
    face_definition = assembly_result["metadata"]["definitions"][face_plate["definition_id"]]
    assert len(face_definition["material_slots"]) == 3
    slot_polygons: dict[tuple[int, ...], int] = {}
    for face in face_definition["faces"]:
        key = tuple(int(value) for value in face["rgb"])
        slot_polygons[key] = slot_polygons.get(key, 0) + int(face["triangle_count"])
    assert len(slot_polygons) == 3
    assert all(count > 0 for count in slot_polygons.values()), slot_polygons


def _only_definition(result: dict[str, Any]) -> dict[str, Any]:
    definitions = list(result["metadata"]["definitions"].values())
    assert len(definitions) == 1
    return definitions[0]


def test_quality_presets_and_overrides_change_mesh(tmp_path: Path) -> None:
    source = DATA / "fillets_smooth.step"
    draft = run_import(source, output_dir=tmp_path / "draft", quality="draft")
    ultra = run_import(source, output_dir=tmp_path / "ultra", quality="ultra")
    draft_def = _only_definition(draft)
    ultra_def = _only_definition(ultra)
    assert ultra_def["linear_deflection_m"] < draft_def["linear_deflection_m"]
    assert ultra_def["angular_deflection_rad"] < draft_def["angular_deflection_rad"]
    assert ultra_def["triangle_count"] > draft_def["triangle_count"]
    override = run_import(
        source,
        output_dir=tmp_path / "override",
        quality="draft",
        linear_mm=0.05,
        angular_deg=4.0,
    )
    override_def = _only_definition(override)
    assert override_def["linear_deflection_m"] == pytest.approx(0.00005)
    assert override_def["angular_deflection_rad"] == pytest.approx(
        math.radians(4.0)
    )
    assert override["quality"] == {
        "preset": "draft",
        "linear_mm": 0.05,
        "angular_deg": 4.0,
    }
    with pytest.raises(ValueError):
        run_import(source, output_dir=tmp_path / "bad", quality="bogus")
    with pytest.raises(FileNotFoundError):
        run_import(DATA / "does_not_exist.step", output_dir=tmp_path / "missing")


def test_worker_stdio_protocol_and_cli(tmp_path: Path) -> None:
    env = os.environ.copy()
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        str(IMPORTER_ROOT) + (os.pathsep + existing if existing else "")
    )
    out_dir = tmp_path / "worker"
    requests = [
        {"id": "p1", "command": "ping"},
        {
            "id": "i1",
            "command": "import",
            "path": str(DATA / "simple_box.step"),
            "output_dir": str(out_dir),
            "quality": "standard",
        },
        {"id": "bad", "command": "import", "path": str(tmp_path / "missing.step")},
        {"id": "s1", "command": "shutdown"},
    ]
    input_text = "\n".join(json.dumps(item) for item in requests) + "\n"
    completed = subprocess.run(
        [sys.executable, "-m", "plinth_importer", "--stdio"],
        cwd=str(IMPORTER_ROOT),
        input=input_text,
        capture_output=True,
        text=True,
        timeout=180,
        env=env,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    lines = [json.loads(line) for line in completed.stdout.splitlines() if line.strip()]
    progress = [line for line in lines if line.get("event") == "progress"]
    assert progress, "worker did not emit progress lines"
    assert {line["stage"] for line in progress} >= {"read", "heal", "mesh", "write"}
    responses = [line for line in lines if line.get("event") != "progress"]
    assert [line.get("id") for line in responses] == ["p1", "i1", "bad", "s1"]
    assert responses[0]["ok"] is True
    assert responses[1]["ok"] is True
    assert Path(responses[1]["glb_path"]).is_file()
    assert Path(responses[1]["sidecar_path"]).is_file()
    assert responses[1]["counts"]["part_count"] == 1
    assert responses[2]["ok"] is False
    assert responses[2]["error"]["code"] == "not_found"
    assert responses[3]["ok"] is True and responses[3]["shutdown"] is True

    direct_dir = tmp_path / "direct"
    direct = subprocess.run(
        [
            sys.executable,
            "-m",
            "plinth_importer",
            str(DATA / "units_inch.step"),
            "--output-dir",
            str(direct_dir),
            "--compact",
            "--quality",
            "high",
        ],
        cwd=str(IMPORTER_ROOT),
        capture_output=True,
        text=True,
        timeout=180,
        env=env,
        check=False,
    )
    assert direct.returncode == 0, direct.stderr
    payload = json.loads(direct.stdout.strip().splitlines()[-1])
    assert payload["ok"] is True
    assert payload["units"]["name"] == "inch"
    assert payload["bbox_size_mm"] == pytest.approx([101.6, 76.2, 50.8], abs=0.01)
    assert Path(payload["glb_path"]).is_file()


def test_addon_client_one_shot_and_persistent(tmp_path: Path) -> None:
    from plinth.importers import client as import_client

    ping = import_client.ping(python=sys.executable)
    assert ping["ok"] is True
    assert "import" in ping["capabilities"]["formats"] or ".step" in ping["capabilities"]["formats"]
    response = import_client.import_file(
        DATA / "units_inch.step",
        output_dir=tmp_path / "client",
        quality="standard",
        python=sys.executable,
        timeout=180,
    )
    assert response["units"]["name"] == "inch"
    assert response["bbox_size_mm"] == pytest.approx([101.6, 76.2, 50.8], abs=0.01)
    with import_client.WorkerClient(python=sys.executable, timeout=180) as worker_client:
        first = worker_client.import_file(
            DATA / "simple_box.step", output_dir=tmp_path / "persist"
        )
        second = worker_client.import_file(
            DATA / "fillets_smooth.step", output_dir=tmp_path / "persist"
        )
        assert first["counts"]["part_count"] == 1
        assert second["counts"]["part_count"] == 1
        assert Path(second["sidecar_path"]).is_file()
    with pytest.raises(import_client.WorkerError):
        import_client.import_file(
            tmp_path / "missing.step", python=sys.executable, timeout=60
        )


def test_big_assembly_counts_hierarchy_and_performance(tmp_path: Path) -> None:
    expected = EXPECTED["big_assembly.step"]
    result = run_import(
        DATA / "big_assembly.step", output_dir=tmp_path / "big", quality="draft"
    )
    for key in (
        "object_count",
        "mesh_count",
        "empty_count",
        "part_count",
        "part_definition_count",
        "max_empty_depth",
        "max_hierarchy_depth",
    ):
        assert result[key] == expected[key], key
    assert result["unique_colors"] == expected["unique_colors"]
    assert set(result["color_hexes"]) == set(expected["color_hexes"])
    for actual, wanted in zip(
        result["bbox_size_mm"], expected["bbox_size_mm"], strict=True
    ):
        assert actual == pytest.approx(wanted, abs=0.01)
    assert result["instanced_part"]["name"] == expected["instanced_part"]["name"]
    assert (
        result["instanced_part"]["object_count"]
        == expected["instanced_part"]["object_count"]
    )
    assert result["instanced_part"]["mesh_count"] == 1
    sidecar = result["metadata"]
    nodes = sidecar["nodes"]
    assert len(nodes) == expected["object_count"]
    root = nodes[0]
    assert root["name"] == "Big Assembly"
    rows = [nodes[child] for child in root["children"]]
    assert len(rows) == expected["row_count"]
    assert all(len(row["children"]) == expected["parts_per_row"] for row in rows)
    assert all(row["name"].startswith("Row ") for row in rows)
    assert nodes[rows[0]["children"][0]]["name"] == "Part 001"
    first_row_last = nodes[rows[0]["children"][-1]]
    assert first_row_last["name"] == "Part 100"
    assert first_row_last["translation"] == pytest.approx([1.782, 0.0, 0.0], abs=1e-6)
    gltf, _binary = _parse_glb(Path(result["glb_path"]))
    assert len(gltf["nodes"]) == expected["object_count"]
    assert len(gltf["meshes"]) == expected["part_definition_count"]


def _glb_corners(
    glb_path: Path,
) -> list[tuple[tuple[float, float, float], tuple[float, float, float], int]]:
    gltf, binary = _parse_glb(glb_path)
    corners: list[tuple[tuple[float, float, float], tuple[float, float, float], int]] = []
    for mesh in gltf["meshes"]:
        for primitive in mesh["primitives"]:
            positions = _read_accessor(gltf, binary, primitive["attributes"]["POSITION"])
            normals = _read_accessor(gltf, binary, primitive["attributes"]["NORMAL"])
            indices = _read_accessor(gltf, binary, primitive["indices"])
            face_ids = _read_accessor(
                gltf, binary, primitive["extensions"]["TM_brep_faces"]["faceIndices"]
            )
            for tri in range(len(indices) // 3):
                ids = indices[tri * 3 : tri * 3 + 3]
                face_id = int(face_ids[tri])
                for vertex_index in ids:
                    corners.append(
                        (
                            tuple(float(v) for v in positions[vertex_index]),
                            tuple(float(v) for v in normals[vertex_index]),
                            face_id,
                        )
                    )
    return corners


def _max_corner_angle(corners: list[tuple[Any, Any, int]]) -> float:
    worst = 0.0
    for index in range(0, len(corners), 3):
        tri = corners[index : index + 3]
        if len(tri) < 3:
            break
        p0, p1, p2 = tri[0][0], tri[1][0], tri[2][0]
        e1 = [p1[k] - p0[k] for k in range(3)]
        e2 = [p2[k] - p0[k] for k in range(3)]
        geometric = [
            e1[1] * e2[2] - e1[2] * e2[1],
            e1[2] * e2[0] - e1[0] * e2[2],
            e1[0] * e2[1] - e1[1] * e2[0],
        ]
        glen = math.sqrt(sum(v * v for v in geometric))
        if glen <= 1e-18:
            continue
        geometric = [v / glen for v in geometric]
        for _p, normal, _face_id in tri:
            nlen = math.sqrt(sum(v * v for v in normal))
            if nlen <= 1e-12:
                return 180.0
            dot = max(-1.0, min(1.0, sum(geometric[k] * normal[k] / nlen for k in range(3))))
            worst = max(worst, math.degrees(math.acos(dot)))
    return worst


def test_no_corner_normal_over_90_degrees_all_fixtures_presets(tmp_path: Path) -> None:
    for name in EXPECTED:
        for preset in ("draft", "standard", "high", "ultra"):
            result = run_import(
                DATA / name,
                output_dir=tmp_path / f"{Path(name).stem}-{preset}",
                quality=preset,
            )
            corners = _glb_corners(Path(result["glb_path"]))
            assert corners
            worst = _max_corner_angle(corners)
            assert worst <= 90.001, f"{name} at {preset}: corner normal {worst:.3f} deg from face"


def _fillet_metrics(glb_path: Path) -> tuple[float, float, float]:
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepLProp import BRepLProp_SLProps
    from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
    from OCP.gp import gp_Pnt
    from OCP.TopAbs import TopAbs_REVERSED
    from plinth_importer.xcaf import face_shapes

    document = read_cad(DATA / "fillets_smooth.step")
    definition = next(iter(document.definitions.values()))
    faces = face_shapes(definition.shape)
    corners = _glb_corners(glb_path)
    worst_polygon = _max_corner_angle(corners)
    groups: dict[tuple[float, float, float], list[tuple[float, float, float]]] = defaultdict(list)
    for position, normal, _face_id in corners:
        length = math.sqrt(sum(value * value for value in normal))
        unit = (normal[0] / length, normal[1] / length, normal[2] / length)
        groups[tuple(round(value, 6) for value in position)].append(unit)
    worst_join = 0.0
    for normals in groups.values():
        unique: list[tuple[float, float, float]] = []
        for normal in normals:
            same = any(
                sum(normal[k] * other[k] for k in range(3)) > 1.0 - 1e-12
                for other in unique
            )
            if not same:
                unique.append(normal)
        for i in range(len(unique)):
            for j in range(i + 1, len(unique)):
                dot = max(-1.0, min(1.0, sum(unique[i][k] * unique[j][k] for k in range(3))))
                worst_join = max(worst_join, math.degrees(math.acos(dot)))
    step = max(1, len(corners) // 200)
    samples = corners[::step][:200]
    worst_analytic = 0.0
    for position, normal, face_id in samples:
        cad_point = (position[0], -position[2], position[1])
        cad_normal = (normal[0], -normal[2], normal[1])
        face = faces[face_id]
        surface = BRep_Tool.Surface_s(face)
        projection = GeomAPI_ProjectPointOnSurf(gp_Pnt(*cad_point), surface)
        assert projection.IsDone(), f"projection failed on face {face_id}"
        u, v = projection.LowerDistanceParameters()
        props = BRepLProp_SLProps(BRepAdaptor_Surface(face), 2, 1e-7)
        props.SetParameters(u, v)
        if not props.IsNormalDefined():
            props.SetParameters(u + 1e-6, v)
            assert props.IsNormalDefined()
        nv = props.Normal()
        sign = -1.0 if face.Orientation() == TopAbs_REVERSED else 1.0
        analytic = (nv.X() * sign, nv.Y() * sign, nv.Z() * sign)
        alen = math.sqrt(sum(value * value for value in analytic))
        nlen = math.sqrt(sum(value * value for value in cad_normal))
        dot = max(
            -1.0,
            min(1.0, sum(analytic[k] * cad_normal[k] for k in range(3)) / (alen * nlen)),
        )
        worst_analytic = max(worst_analytic, math.degrees(math.acos(dot)))
    return worst_polygon, worst_join, worst_analytic


def test_fillets_smooth_high_criterion_5_smoothness_numbers(tmp_path: Path) -> None:
    result = run_import(
        DATA / "fillets_smooth.step",
        output_dir=tmp_path / "fillets-high",
        quality="high",
    )
    worst_polygon, worst_join, worst_analytic = _fillet_metrics(Path(result["glb_path"]))
    print(
        f"[smoothness] fillets_smooth.step high: max polygon-normal angle "
        f"{worst_polygon:.6f} deg; max shared-position join angle {worst_join:.6f} deg; "
        f"max analytic deviation over 200 samples {worst_analytic:.6f} deg"
    )
    assert worst_polygon <= 90.001
    assert worst_join <= 2.0
    assert worst_analytic <= 1.0


def _load_gen_cad():
    path = REPO_ROOT / "tests" / "data" / "gen_cad.py"
    spec = importlib.util.spec_from_file_location("plinth_test_gen_cad", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _fp_from_import(result: dict[str, Any]) -> dict[str, Any]:
    definitions = result["metadata"]["definitions"]
    definition = next(iter(definitions.values()))
    return json.loads(definition["plinth_fp"])


def test_geometric_fingerprint_stable_and_sensitive_to_1mm_change(tmp_path: Path) -> None:
    gen_cad = _load_gen_cad()
    first_dir = tmp_path / "first"
    second_dir = tmp_path / "second"
    first_dir.mkdir()
    second_dir.mkdir()
    first_expected = gen_cad.generate_simple_box(first_dir)
    second_expected = gen_cad.generate_simple_box(second_dir)
    first = run_import(first_dir / first_expected["path"], output_dir=tmp_path / "a")
    second = run_import(second_dir / second_expected["path"], output_dir=tmp_path / "b")
    first_fp = _fp_from_import(first)
    second_fp = _fp_from_import(second)
    assert first_fp == second_fp
    assert set(first_fp) == {"volume", "area", "bbox", "centroid"}
    assert first_fp["bbox"] == pytest.approx([100.0, 60.0, 40.0], rel=1e-6)
    assert first_fp["volume"] == pytest.approx(240000.0, rel=1e-6)
    assert first_fp["area"] == pytest.approx(24800.0, rel=1e-6)

    longer_dir = tmp_path / "longer"
    longer_dir.mkdir()
    doc, shape_tool, color_tool = gen_cad.new_document(gen_cad.UnitsMethods_LengthUnit_Millimeter)
    shape = gen_cad.make_box(101.0, 60.0, 40.0)
    part = gen_cad.PartDef("Longer Box", shape, (64, 128, 192))
    gen_cad.add_part_label(shape_tool, color_tool, part)
    path = longer_dir / "longer_box.step"
    gen_cad.write_step(doc, path, "MM")
    longer = run_import(path, output_dir=tmp_path / "longer-out")
    longer_fp = _fp_from_import(longer)
    assert longer_fp != first_fp
    assert longer_fp["bbox"] == pytest.approx([101.0, 60.0, 40.0], rel=1e-6)


def test_cad_path_is_xcaf_label_entry_and_product_path_is_names(tmp_path: Path) -> None:
    document = read_cad(DATA / "assembly_colours.step")
    root = document.nodes[0]
    assert root.cad_path.count(":") >= 3
    assert root.product_path == "Assembly Colours"
    child = next(node for node in document.nodes if node.name == "Housing Base")
    assert child.cad_path.startswith(root.cad_path + "/")
    assert child.cad_path != child.product_path
    assert child.product_path == "Assembly Colours/Housing/Housing Base"
    result = run_import(DATA / "simple_box.step", output_dir=tmp_path / "cadpath")
    node = result["metadata"]["nodes"][0]
    assert node["cad_path"].count(":") >= 3
    assert node["product_path"] == "Simple Box"
    gltf, _binary = _parse_glb(Path(result["glb_path"]))
    extras = gltf["nodes"][0]["extras"]
    assert extras["plinth_cad_path"].count(":") >= 3
    assert extras["plinth_product_path"] == "Simple Box"
    assert extras["plinth_brep_sha"] == result["file_sha1"]
    assert json.loads(extras["plinth_fp"])["bbox"] == pytest.approx([100.0, 60.0, 40.0])


def test_corrupt_step_import_failed_and_popup_data(tmp_path: Path) -> None:
    from plinth.importers import client as import_client
    from plinth.importers import errors as import_errors

    corrupt = tmp_path / "corrupt.step"
    corrupt.write_text("this is not a STEP file\n", encoding="utf-8")
    with pytest.raises(import_client.WorkerError) as info:
        import_client.import_file(corrupt, output_dir=tmp_path / "out", python=sys.executable)
    assert info.value.code == "import_failed"
    data = import_errors.friendly_error(info.value)
    assert data["code"] == "import_failed"
    assert data["copy_button"] == "Copy details"
    assert data["close_button"] == "Close"
    assert "import_failed" in data["details"]


def test_kill_worker_mid_import_gives_worker_crashed(tmp_path: Path) -> None:
    from plinth.importers import client as import_client

    env = os.environ.copy()
    env["PLINTH_IMPORTER_FAKE_DELAY"] = "2"
    process = import_client.ImportProcess(
        {
            "command": "import",
            "path": str(DATA / "simple_box.step"),
            "output_dir": str(tmp_path / "killed"),
            "quality": "draft",
        },
        python=sys.executable,
        env=env,
        output_dir=tmp_path / "killed",
    )
    try:
        time.sleep(0.5)
        assert process.process.poll() is None
        if os.name == "nt":
            process.process.kill()
        else:
            os.kill(process.pid, signal.SIGKILL)
        with pytest.raises(import_client.WorkerError) as info:
            process.wait_result(timeout=20)
        assert info.value.code == "worker_crashed"
        assert process.process.poll() is not None
    finally:
        process.cancel()


def test_memory_cap_50mb_on_big_assembly_is_out_of_memory(tmp_path: Path) -> None:
    from plinth.importers import client as import_client

    with pytest.raises(import_client.WorkerError) as info:
        import_client.import_file(
            DATA / "big_assembly.step",
            output_dir=tmp_path / "memory",
            quality="draft",
            python=sys.executable,
            timeout=120,
            memory_limit_mb=50,
        )
    assert info.value.code == "out_of_memory"


def test_corrupt_step_with_explicit_8000mb_cap_is_import_failed(tmp_path: Path) -> None:
    """An explicit cap must not turn an ordinary failure into out_of_memory."""
    from plinth.importers import client as import_client

    corrupt = tmp_path / "corrupt_capped.step"
    corrupt.write_text("this is not a STEP file\n", encoding="utf-8")
    with pytest.raises(import_client.WorkerError) as info:
        import_client.import_file(
            corrupt,
            output_dir=tmp_path / "out",
            quality="draft",
            python=sys.executable,
            timeout=120,
            memory_limit_mb=8000,
        )
    assert info.value.code == "import_failed"
    assert info.value.code != "out_of_memory"


def test_streaming_corrupt_step_with_explicit_8000mb_cap_is_import_failed(
    tmp_path: Path,
) -> None:
    """The streaming client uses the same evidence rule as run_request."""
    from plinth.importers import client as import_client

    corrupt = tmp_path / "corrupt_stream.step"
    corrupt.write_text("this is not a STEP file\n", encoding="utf-8")
    output_dir = tmp_path / "stream_out"
    process = import_client.ImportProcess(
        {
            "command": "import",
            "path": str(corrupt),
            "output_dir": str(output_dir),
            "quality": "draft",
        },
        python=sys.executable,
        memory_limit_mb=8000,
        output_dir=output_dir,
    )
    try:
        with pytest.raises(import_client.WorkerError) as info:
            process.wait_result(timeout=120)
        assert info.value.code == "import_failed"
    finally:
        process.cancel()


# PART_TESTS4





