# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""OCCT-backed Stage 02 tests (skipped when cadquery-ocp is unavailable)."""

from __future__ import annotations

import hashlib
import json
import math
import os
import struct
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("OCP")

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
    assert [line.get("id") for line in lines] == ["p1", "i1", "bad", "s1"]
    assert lines[0]["ok"] is True
    assert lines[1]["ok"] is True
    assert Path(lines[1]["glb_path"]).is_file()
    assert Path(lines[1]["sidecar_path"]).is_file()
    assert lines[1]["counts"]["part_count"] == 1
    assert lines[2]["ok"] is False
    assert lines[2]["error"]["code"] == "not_found"
    assert lines[3]["ok"] is True and lines[3]["shutdown"] is True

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
    assert payload["bbox_size_mm"] == pytest.approx([4.0, 3.0, 2.0], abs=0.01)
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
    assert response["bbox_size_mm"] == pytest.approx([4.0, 3.0, 2.0], abs=0.01)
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


