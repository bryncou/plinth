# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 06–08 test fixtures: expected values, geometry deltas and deterministic generators."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path
from typing import Any

import pytest
from helpers import REPO_ROOT, load_toml, load_tool

DATA = REPO_ROOT / "tests" / "data"
LABELS = DATA / "labels"


def _load_script(module_name: str, filename: str) -> Any:
    path = DATA / filename
    spec = importlib.util.spec_from_file_location(module_name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _require_ocp() -> None:
    try:
        import OCP  # noqa: F401
    except ModuleNotFoundError:
        if os.environ.get("PLINTH_REQUIRE_OCP", "").strip() not in ("", "0", "false", "False"):
            raise AssertionError(
                "PLINTH_REQUIRE_OCP is set but OCP is not importable; the worker venv "
                "must be active for the Stage 07 fixture tests"
            ) from None
        pytest.skip("could not import 'OCP'")


def _part_key(product_path: str, occurrence_index: int = 0) -> str:
    return hashlib.sha1(f"{product_path}{occurrence_index}".encode()).hexdigest()


def _assert_close(actual: Any, expected: Any, path: str = "$", tol: float = 1e-3) -> None:
    """Compare parsed JSON allowing tiny float differences from arithmetic order."""
    if isinstance(expected, dict):
        assert isinstance(actual, dict), f"{path}: expected dict, got {type(actual)}"
        assert set(actual) == set(expected), f"{path}: keys {sorted(actual)} != {sorted(expected)}"
        for key in expected:
            _assert_close(actual[key], expected[key], f"{path}.{key}", tol)
    elif isinstance(expected, list):
        assert isinstance(actual, list), f"{path}: expected list, got {type(actual)}"
        assert len(actual) == len(expected), f"{path}: length {len(actual)} != {len(expected)}"
        for index, (left, right) in enumerate(zip(actual, expected, strict=True)):
            _assert_close(left, right, f"{path}[{index}]", tol)
    elif isinstance(expected, bool) or expected is None or isinstance(expected, str):
        assert actual == expected, f"{path}: {actual!r} != {expected!r}"
    elif isinstance(expected, (int, float)):
        assert actual == pytest.approx(expected, rel=tol, abs=tol), (
            f"{path}: {actual!r} != {expected!r}"
        )
    else:
        assert actual == expected, f"{path}: {actual!r} != {expected!r}"


# --- Stage 07: update-geometry revision pair ------------------------------------------------


def test_update_fixture_files_and_expected_structure() -> None:
    expected_update = _load_json(DATA / "expected_update.json")
    expected_cad = _load_json(DATA / "expected.json")
    for path in (DATA / "product_v1.step", DATA / "product_v2.step", DATA / "expected_update.json"):
        assert path.is_file(), path
        assert path.stat().st_size > 1000, path
    for name in ("product_v1.step", "product_v2.step"):
        assert name in expected_cad["files"]
        assert expected_cad["files"][name]["path"] == name
    assert expected_cad["files"]["product_v1.step"]["part_count"] == 15
    assert expected_cad["files"]["product_v2.step"]["part_count"] == 16
    assert expected_cad["files"]["product_v1.step"]["empty_count"] == 4
    assert expected_cad["files"]["product_v2.step"]["empty_count"] == 3

    assert expected_update["generator"] == "tests/data/gen_cad.py"
    assert expected_update["files"] == {"v1": "product_v1.step", "v2": "product_v2.step"}
    assert expected_update["assembly_name"] == "Revision Product"
    assert len(expected_update["parts"]["v1"]) == 15
    assert len(expected_update["parts"]["v2"]) == 16
    for version in ("v1", "v2"):
        keys = [entry["part_key"] for entry in expected_update["parts"][version]]
        assert len(set(keys)) == len(keys)
        for entry in expected_update["parts"][version]:
            assert entry["part_key"] == _part_key(entry["product_path"], entry["occurrence_index"])
            assert entry["name"] == entry["product_name"]
            assert entry["face_colours_hex"]

    matches = expected_update["matches"]
    added = expected_update["added"]
    removed = expected_update["removed"]
    assert len(matches) == 12
    assert len(added) == 4
    assert len(removed) == 3
    assert {match["method"] for match in matches} == {"exact_key", "shape"}
    v1_matched = {match["v1_part_key"] for match in matches}
    v1_removed = {item["part_key"] for item in removed}
    v2_matched = {match["v2_part_key"] for match in matches}
    v2_added = {item["part_key"] for item in added}
    v1_keys = {entry["part_key"] for entry in expected_update["parts"]["v1"]}
    v2_keys = {entry["part_key"] for entry in expected_update["parts"]["v2"]}
    assert v1_matched | v1_removed == v1_keys
    assert not (v1_matched & v1_removed)
    assert v2_matched | v2_added == v2_keys
    assert not (v2_matched & v2_added)
    for match in matches:
        assert match["expected_finish_kept"] is True

    criteria = expected_update["criteria"]
    criterion2 = criteria["criterion_2_update_accuracy"]
    assert criterion2["continuing_parts"] == 12
    assert criterion2["matched_expected"] == 12
    assert criterion2["match_method_expected_counts"] == {
        "exact_key": 8,
        "name": 0,
        "shape": 4,
        "probable": 0,
    }
    assert criterion2["min_automatic_finish_retention"] == 0.95
    assert criterion2["false_matches_max"] == 0
    assert criterion2["thresholds"] == {"accept": 0.9, "probable_min": 0.7}
    assert criterion2["renamed_count"] == 3
    assert sorted(criterion2["renamed_matched_by_shape"]) == [
        "Mounting Bracket",
        "Pivot Arm",
        "Upper Cover",
    ]
    assert [item["change"] for item in criterion2["geometry_changed_matched"]] == [
        "hole_added",
        "fillet_radius_changed",
        "resized_1mm",
    ]
    for item in criterion2["geometry_changed_matched"]:
        assert item["allowed_match"] == ["exact_key", "probable"]
    assert sorted(criterion2["added_expected"]) == [
        "Cable Gland",
        "Clamp A Left",
        "Clamp A Right",
        "Sensor Housing",
    ]
    assert sorted(criterion2["removed_expected"]) == [
        "Bearing Cap",
        "Clamp A",
        "Vent Grille",
    ]
    assert sorted(criterion2["added_new_parts"]) == ["Cable Gland", "Sensor Housing"]
    assert sorted(criterion2["removed_plain_parts"]) == ["Bearing Cap", "Vent Grille"]
    assert criterion2["split_source_removed"] == "Clamp A"
    assert criterion2["split_halves_added"] == ["Clamp A Left", "Clamp A Right"]

    criterion3 = criteria["criterion_3_variants_and_shots_survive"]
    assert criterion3["run_stage06_batch_on"] == "product_v2.step"
    assert len(criterion3["v1_part_keys_preserved"]) == 8
    assert len(criterion3["rekeyed_pairs"]) == 4
    assert criteria["criterion_4_manual_locks_and_user_props"]["user_prop_name"].startswith(
        "plinth_user_"
    )
    assert criteria["criterion_7a_rounded_edges_survive"]["continuing_part"] == "Housing Shell"
    assert criteria["criterion_7b_split_surfaces"]["split_angle_deg"] == 30.0
    assert criteria["criterion_7b_split_surfaces"]["top_face_normal"] == [0.0, 0.0, 1.0]
    assert (
        criteria["criterion_8_stock_edit_fallback"]["scenarios"][0]["expected_fallback"]
        == "geometric_fingerprint"
    )


def test_update_expected_bbox_deltas_are_internally_consistent() -> None:
    expected = _load_json(DATA / "expected_update.json")
    v1 = {entry["name"]: entry for entry in expected["parts"]["v1"]}
    v2 = {entry["name"]: entry for entry in expected["parts"]["v2"]}
    for match in expected["matches"]:
        first = v1[match["v1_name"]]
        second = v2[match["v2_name"]]
        expected_delta = [
            round(second["bbox_size_mm"][axis] - first["bbox_size_mm"][axis], 4) + 0.0
            for axis in range(3)
        ]
        assert match["bbox_size_delta_mm"] == expected_delta, match["v2_name"]
        translation_delta = [
            round(second["translation_mm"][axis] - first["translation_mm"][axis], 4) + 0.0
            for axis in range(3)
        ]
        assert match["translation_delta_mm"] == translation_delta, match["v2_name"]
        assert match["face_colours_changed"] == (
            first["face_colours_hex"] != second["face_colours_hex"]
        )

    moved = expected["changed"]["moved"]
    assert len(moved) == 1
    assert moved[0]["part"] == "Status Lens"
    assert moved[0]["translation_mm_v1"] == [120.0, 20.0, 20.0]
    assert moved[0]["translation_mm_v2"] == [120.0, 20.0, 28.0]
    assert moved[0]["delta_mm"] == [0.0, 0.0, 8.0]

    resized = expected["changed"]["resized_1mm"]
    assert len(resized) == 1
    assert resized[0]["part"] == "Motor Can"
    assert resized[0]["bbox_size_mm_v1"] == [40.0, 40.0, 30.0]
    assert resized[0]["bbox_size_mm_v2"] == [40.0, 40.0, 31.0]
    assert resized[0]["bbox_delta_mm"] == [0.0, 0.0, 1.0]
    assert resized[0]["resized_axis"] == "z"

    renamed = expected["changed"]["renamed"]
    assert len(renamed) == 3
    assert all(item["shape_identical"] for item in renamed)
    reparented = expected["changed"]["reparented"]
    assert len(reparented) == 1
    assert reparented[0]["part"] == "Sensor Board"
    assert reparented[0]["v1_product_path"] == "Revision Product/Electronics/Sensor Board"
    assert reparented[0]["v2_product_path"] == "Revision Product/Mechanism/Sensor Board"
    assert reparented[0]["shape_identical"] is True
    assert v1["Sensor Board"]["translation_mm"] == v2["Sensor Board"]["translation_mm"]
    assert v1["Sensor Board"]["part_key"] != v2["Sensor Board"]["part_key"]

    face = expected["changed"]["face_colours"]
    assert len(face) == 1
    assert face[0]["part"] == "Front Panel"
    assert face[0]["v1_face_colours_hex"] == ["#27AE60", "#2980B9", "#8E44AD"]
    assert face[0]["v2_face_colours_hex"] == ["#2980B9", "#E74C3C"]
    assert face[0]["base_colour_hex"] == "#ECF0F1"

    split = expected["changed"]["split_into_two"]
    assert len(split) == 1
    assert split[0]["v1_part"] == "Clamp A"
    assert split[0]["v2_parts"] == ["Clamp A Left", "Clamp A Right"]
    assert split[0]["v1_bbox_size_mm"] == [30.0, 15.0, 25.0]
    assert split[0]["v2_bbox_size_mm"] == [[15.0, 15.0, 25.0], [15.0, 15.0, 25.0]]
    assert sum(split[0]["volume_ratio"]) == pytest.approx(1.0)

    geometry = {item["part"]: item for item in expected["changed"]["geometry"]}
    assert geometry["Gear Wheel"]["change"] == "hole_added"
    assert geometry["Gear Wheel"]["v2_volume_mm3"] < geometry["Gear Wheel"]["v1_volume_mm3"]
    assert geometry["Gear Wheel"]["v2_area_mm2"] > geometry["Gear Wheel"]["v1_area_mm2"]
    assert geometry["Corner Block"]["change"] == "fillet_radius_changed"
    assert geometry["Corner Block"]["fillet_radius_mm_v1"] == 2.0
    assert geometry["Corner Block"]["fillet_radius_mm_v2"] == 4.0
    assert geometry["Corner Block"]["v2_volume_mm3"] < geometry["Corner Block"]["v1_volume_mm3"]
    assert geometry["Motor Can"]["change"] == "resized_1mm"
    assert geometry["Motor Can"]["v1_volume_mm3"] == pytest.approx(40 * 40 * 30)
    assert geometry["Motor Can"]["v2_volume_mm3"] == pytest.approx(40 * 40 * 31)


def test_update_step_geometry_matches_expected_update() -> None:
    _require_ocp()
    from plinth_importer.keys import part_key as importer_part_key
    from plinth_importer.pipeline import geometric_fingerprint
    from plinth_importer.xcaf import read_cad

    expected = _load_json(DATA / "expected_update.json")
    documents = {}
    for version in ("v1", "v2"):
        documents[version] = read_cad(DATA / f"product_{version}.step")
        document = documents[version]
        nodes = [node for node in document.nodes if node.kind == "part"]
        entries = expected["parts"][version]
        assert len(nodes) == len(entries)
        by_path = {entry["product_path"]: entry for entry in entries}
        for node in nodes:
            entry = by_path[node.product_path]
            assert node.name == entry["name"]
            assert node.part_key == entry["part_key"]
            assert node.part_key == importer_part_key(node.product_path, node.occurrence_index)
            translation = [
                round(node.global_matrix[3] * 1000.0, 4) + 0.0,
                round(node.global_matrix[7] * 1000.0, 4) + 0.0,
                round(node.global_matrix[11] * 1000.0, 4) + 0.0,
            ]
            assert translation == entry["translation_mm"], node.name
            definition = document.definitions[node.definition_id]
            face_hexes = sorted(
                {"#{:02X}{:02X}{:02X}".format(*rgb) for rgb in definition.face_rgbs}
            )
            assert face_hexes == entry["face_colours_hex"], node.name
            fingerprint = geometric_fingerprint(definition.shape)
            _assert_close(
                fingerprint["volume"], entry["volume_mm3"], f"{version}:{node.name}:volume", 1e-4
            )
            _assert_close(
                fingerprint["area"], entry["area_mm2"], f"{version}:{node.name}:area", 1e-4
            )
            _assert_close(
                fingerprint["bbox"],
                entry["bbox_size_mm"],
                f"{version}:{node.name}:bbox",
                1e-4,
            )
            _assert_close(
                fingerprint["centroid"],
                entry["geometry_fingerprint"]["centroid"],
                f"{version}:{node.name}:centroid",
                1e-4,
            )
        summary = expected["assemblies"][version]
        assert summary["part_count"] == len(nodes)
        assert summary["object_count"] == len(document.nodes)
        assert summary["empty_count"] == len(document.nodes) - len(nodes)
        assert summary["part_definition_count"] == len(document.definitions)

    def definition_for(version: str, name: str):
        document = documents[version]
        node = next(node for node in document.nodes if node.kind == "part" and node.name == name)
        return document.definitions[node.definition_id]

    # Renamed, reparented and unchanged parts keep an identical geometric fingerprint.
    for match in expected["matches"]:
        first = geometric_fingerprint(definition_for("v1", match["v1_name"]).shape)
        second = geometric_fingerprint(definition_for("v2", match["v2_name"]).shape)
        if match["fingerprint_identical"]:
            _assert_close(first, second, f"{match['v1_name']}->{match['v2_name']}", 1e-4)
        else:
            assert first != second, f"{match['v1_name']} should have changed geometry"

    # Bounding box deltas measured from the two STEP files.
    def local_bbox_size(version: str, name: str) -> list[float]:
        shape = definition_for(version, name).shape
        return [round(value, 4) + 0.0 for value in geometric_fingerprint(shape)["bbox"]]

    motor_v1 = local_bbox_size("v1", "Motor Can")
    motor_v2 = local_bbox_size("v2", "Motor Can")
    assert motor_v1 == [40.0, 40.0, 30.0]
    assert motor_v2 == [40.0, 40.0, 31.0]
    assert [round(motor_v2[i] - motor_v1[i], 4) for i in range(3)] == [0.0, 0.0, 1.0]
    clamp_v1 = local_bbox_size("v1", "Clamp A")
    assert clamp_v1 == [30.0, 15.0, 25.0]
    assert local_bbox_size("v2", "Clamp A Left") == [15.0, 15.0, 25.0]
    assert local_bbox_size("v2", "Clamp A Right") == [15.0, 15.0, 25.0]

    # The moved part keeps its geometry but moves +8 mm in Z.
    lens_v1 = next(n for n in documents["v1"].nodes if n.name == "Status Lens")
    lens_v2 = next(n for n in documents["v2"].nodes if n.name == "Status Lens")
    assert lens_v1.global_matrix[11] == pytest.approx(0.020, abs=1e-9)
    assert lens_v2.global_matrix[11] == pytest.approx(0.028, abs=1e-9)

    # The reparented part keeps the same global position but gets a new product path/key.
    board_v1 = next(n for n in documents["v1"].nodes if n.name == "Sensor Board")
    board_v2 = next(n for n in documents["v2"].nodes if n.name == "Sensor Board")
    assert board_v1.global_matrix[3] == pytest.approx(board_v2.global_matrix[3], abs=1e-9)
    assert board_v1.global_matrix[7] == pytest.approx(board_v2.global_matrix[7], abs=1e-9)
    assert board_v1.global_matrix[11] == pytest.approx(board_v2.global_matrix[11], abs=1e-9)
    assert board_v1.product_path != board_v2.product_path
    assert board_v1.part_key != board_v2.part_key

    # Face colours changed on Front Panel, base colour unchanged.
    panel_v1 = next(n for n in documents["v1"].nodes if n.name == "Front Panel")
    panel_v2 = next(n for n in documents["v2"].nodes if n.name == "Front Panel")
    colours_v1 = {
        "#{:02X}{:02X}{:02X}".format(*rgb)
        for rgb in documents["v1"].definitions[panel_v1.definition_id].face_rgbs
    }
    colours_v2 = {
        "#{:02X}{:02X}{:02X}".format(*rgb)
        for rgb in documents["v2"].definitions[panel_v2.definition_id].face_rgbs
    }
    assert colours_v1 == {"#27AE60", "#2980B9", "#8E44AD"}
    assert colours_v2 == {"#2980B9", "#E74C3C"}


def test_update_generator_is_deterministic(tmp_path: Path) -> None:
    _require_ocp()
    from plinth_importer.pipeline import geometric_fingerprint
    from plinth_importer.xcaf import read_cad

    gen_cad = _load_script("plinth_fixture_gen_cad", "gen_cad.py")
    first_dir = tmp_path / "first"
    second_dir = tmp_path / "second"
    first_dir.mkdir()
    second_dir.mkdir()
    first = gen_cad.generate_revision_pair(first_dir)
    second = gen_cad.generate_revision_pair(second_dir)
    # The generated expected values are deterministic bytes on a given machine.
    first_expected = (first_dir / "expected_update.json").read_text(encoding="utf-8")
    second_expected = (second_dir / "expected_update.json").read_text(encoding="utf-8")
    assert first_expected == second_expected
    assert first["update"] == second["update"]
    committed = _load_json(DATA / "expected_update.json")
    _assert_close(json.loads(first_expected), committed, "$", 1e-4)

    # Parsed geometry from two fresh runs is identical and matches the committed fixtures.
    for version in ("v1", "v2"):
        committed_doc = read_cad(DATA / f"product_{version}.step")
        first_doc = read_cad(first_dir / f"product_{version}.step")
        second_doc = read_cad(second_dir / f"product_{version}.step")
        for regenerated in (first_doc, second_doc):
            assert [(n.name, n.product_path, n.part_key) for n in regenerated.nodes] == [
                (n.name, n.product_path, n.part_key) for n in committed_doc.nodes
            ]
            for node, other in zip(regenerated.nodes, committed_doc.nodes, strict=True):
                for index in (3, 7, 11):
                    assert node.global_matrix[index] == pytest.approx(
                        other.global_matrix[index], abs=1e-9
                    )
            for definition_id, definition in regenerated.definitions.items():
                committed_definition = committed_doc.definitions[definition_id]
                _assert_close(
                    geometric_fingerprint(definition.shape),
                    geometric_fingerprint(committed_definition.shape),
                    f"{version}:{definition.product_name}",
                    1e-4,
                )


# --- Stage 08: label images ---------------------------------------------------------------


def _read_png_rgba(path: Path) -> tuple[int, int, bytes]:
    """Decode an 8-bit RGBA non-interlaced PNG to raw RGBA bytes."""
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", path
    pos = 8
    width = height = 0
    colour_type = 0
    bit_depth = 0
    idat = bytearray()
    while pos + 8 <= len(data):
        length, kind = struct.unpack(">I4s", data[pos : pos + 8])
        pos += 8
        chunk = data[pos : pos + length]
        pos += length + 4
        if kind == b"IHDR":
            width, height, bit_depth, colour_type, _comp, _filt, interlace = struct.unpack(
                ">IIBBBBB", chunk
            )
            assert interlace == 0, path
        elif kind == b"IDAT":
            idat.extend(chunk)
        elif kind == b"IEND":
            break
    assert width and height and idat, path
    assert bit_depth == 8 and colour_type == 6, f"{path}: not 8-bit RGBA"
    bpp = 4
    stride = width * bpp
    raw = zlib.decompress(bytes(idat))
    rows: list[bytes] = []
    previous = bytearray(stride)
    offset = 0
    for _row in range(height):
        filter_type = raw[offset]
        offset += 1
        line = bytearray(raw[offset : offset + stride])
        offset += stride
        for index in range(stride):
            left = line[index - bpp] if index >= bpp else 0
            up = previous[index]
            up_left = previous[index - bpp] if index >= bpp else 0
            if filter_type == 1:
                line[index] = (line[index] + left) & 0xFF
            elif filter_type == 2:
                line[index] = (line[index] + up) & 0xFF
            elif filter_type == 3:
                line[index] = (line[index] + ((left + up) >> 1)) & 0xFF
            elif filter_type == 4:
                p = left + up - up_left
                pa, pb, pc = abs(p - left), abs(p - up), abs(p - up_left)
                predictor = left if pa <= pb and pa <= pc else (up if pb <= pc else up_left)
                line[index] = (line[index] + predictor) & 0xFF
        rows.append(bytes(line))
        previous = line
    return width, height, b"".join(rows)


def _png_stats(width: int, height: int, pixels: bytes) -> dict[str, Any]:
    alpha_values = sorted({pixels[index] for index in range(3, len(pixels), 4)})
    opaque = transparent = semi = 0
    colours: set[str] = set()
    for index in range(0, len(pixels), 4):
        red, green, blue, alpha = pixels[index : index + 4]
        colours.add(f"#{red:02X}{green:02X}{blue:02X}")
        if alpha == 0:
            transparent += 1
        elif alpha == 255:
            opaque += 1
        else:
            semi += 1
    return {
        "width": width,
        "height": height,
        "png_color_type": "RGBA",
        "bit_depth": 8,
        "has_alpha": True,
        "alpha_values": alpha_values,
        "opaque_pixels": opaque,
        "transparent_pixels": transparent,
        "semi_transparent_pixels": semi,
        "unique_rgb_hex": sorted(colours),
        "pixel_sha256": hashlib.sha256(pixels).hexdigest(),
    }


def test_label_fixture_images_match_expected_labels() -> None:
    expected = _load_json(LABELS / "expected_labels.json")
    assert expected["generator"] == "tests/data/gen_labels.py"
    assert expected["stage"] == "08"
    assert "GPL-3.0-or-later" in expected["licence"]
    images = expected["images"]
    assert set(images) == {
        "label_alpha_256.png",
        "label_logo_512.png",
        "label_text_strip_512x128.png",
        "label_qr_256.png",
        "label_measure_512.png",
    }
    used_criteria: set[str] = set()
    for filename, entry in images.items():
        path = LABELS / filename
        assert path.is_file(), path
        assert path.suffix == ".png"
        assert entry["filename"] == filename
        assert entry["licence"] == "GPL-3.0-or-later"
        assert entry["origin"] == "self-made by tests/data/gen_labels.py"
        width, height, pixels = _read_png_rgba(path)
        stats = _png_stats(width, height, pixels)
        for key, value in stats.items():
            assert entry[key] == value, f"{filename}:{key}"
        assert entry["has_alpha"] is True
        used_criteria.update(entry["used_by"])

    alpha = images["label_alpha_256.png"]
    assert (alpha["width"], alpha["height"]) == (256, 256)
    assert alpha["alpha_values"] == [0, 96, 255]
    assert alpha["transparent_pixels"] > 0
    assert alpha["semi_transparent_pixels"] > 0
    assert alpha["opaque_pixels"] > 0
    logo = images["label_logo_512.png"]
    assert (logo["width"], logo["height"]) == (512, 512)
    assert logo["alpha_values"] == [0, 255]
    assert logo["transparent_pixels"] > 0 and logo["opaque_pixels"] > 0
    strip = images["label_text_strip_512x128.png"]
    assert (strip["width"], strip["height"]) == (512, 128)
    assert strip["transparent_pixels"] > 0
    qr = images["label_qr_256.png"]
    assert (qr["width"], qr["height"]) == (256, 256)
    assert qr["alpha_values"] == [255]
    assert qr["unique_rgb_hex"] == ["#101010", "#FAFAFA"]
    measure = images["label_measure_512.png"]
    assert (measure["width"], measure["height"]) == (512, 512)
    assert measure["suggested_label_size_mm"] == 40.0
    assert measure["alpha_values"] == [255]
    assert measure["transparent_pixels"] == 0
    assert measure["unique_rgb_hex"] == ["#2980B9"]

    for criterion in (
        "stage08.criterion_1_no_bleed",
        "stage08.criterion_2_size_accuracy",
        "stage08.criterion_3_curved_surfaces",
        "stage08.criterion_6_foil_emboss",
        "stage08.criterion_7_file_compat",
        "stage08.criterion_8_copy_paste",
    ):
        assert criterion in used_criteria, criterion


def test_label_generator_is_deterministic(tmp_path: Path) -> None:
    gen_labels = _load_script("plinth_fixture_gen_labels", "gen_labels.py")
    first_dir = tmp_path / "first"
    second_dir = tmp_path / "second"
    first = gen_labels.generate_labels(first_dir)
    second = gen_labels.generate_labels(second_dir)
    assert first == second
    committed_json = (LABELS / "expected_labels.json").read_text(encoding="utf-8")
    assert (first_dir / "expected_labels.json").read_text(encoding="utf-8") == committed_json
    assert (second_dir / "expected_labels.json").read_text(encoding="utf-8") == committed_json
    for filename in first["images"]:
        first_bytes = (first_dir / filename).read_bytes()
        assert first_bytes == (second_dir / filename).read_bytes(), filename
        assert first_bytes == (LABELS / filename).read_bytes(), filename


def test_label_and_fixture_licence_entries_exist() -> None:
    licences = (REPO_ROOT / "addon" / "plinth" / "assets" / "LICENSES.md").read_text(
        encoding="utf-8"
    )
    for needle in (
        "tests/data/labels/*.png",
        "tests/data/labels/expected_labels.json",
        "tests/data/gen_labels.py",
        "tests/data/shots_scene.blend",
        "tests/data/product_v1.step",
    ):
        assert needle in licences, needle
    readme = (LABELS / "README.md").read_text(encoding="utf-8")
    assert "GPL-3.0-or-later" in readme and "CC0-1.0" in readme
    reuse = load_toml(REPO_ROOT / "REUSE.toml")
    annotated: set[str] = set()
    for annotation in reuse["annotations"]:
        paths = annotation["path"]
        annotated.update([paths] if isinstance(paths, str) else paths)
    for pattern in (
        "tests/data/labels/*.png",
        "tests/data/labels/expected_labels.json",
        "tests/data/*.step",
        "tests/data/expected_update.json",
        "tests/data/expected_shots.json",
        "tests/data/shots_scene.blend",
    ):
        assert pattern in annotated, pattern


# --- Stage 06: shots sample scene ---------------------------------------------------------


def test_shots_fixture_and_expected_shots_exist() -> None:
    gen_shots = _load_script("plinth_fixture_gen_shots_scene", "gen_shots_scene.py")
    expected = _load_json(DATA / "expected_shots.json")
    blend = DATA / "shots_scene.blend"
    assert blend.is_file() and blend.stat().st_size > 20_000
    data = blend.read_bytes()
    magic = (b"BLENDER", b"\x28\xb5\x2f\xfd", b"\x1f\x8b")
    assert data.startswith(magic) or b"BLENDER" in data[:64]

    assert expected["generator"] == "tests/data/gen_shots_scene.py"
    assert expected["stage"] == "06"
    assert expected["scene"]["name"] == "Shots Sample"
    assert expected["scene"]["file"] == "shots_scene.blend"
    assert expected["scene"]["engine"] == "CYCLES"
    assert expected["scene"]["device"] == "CPU"
    assert expected["scene"]["samples"] == 4
    assert expected["scene"]["resolution"] == [160, 120]
    assert expected["project_name"] == "shots_sample"
    assert expected["filename_template"] == "{project}_{shot}_{variant}_{w}x{h}.{ext}"
    assert expected["filename_sanitising"]["examples"] == {
        "Shot Three Quarter": "Shot_Three_Quarter",
        "Black / Orange": "Black_Orange",
    }
    assert gen_shots.safe_filename("Black / Orange") == "Black_Orange"

    parts = expected["parts"]
    assert [part["name"] for part in parts] == [
        "Product Body",
        "Product Accent",
        "Product Base",
    ]
    for part in parts:
        assert part["type"] == "MESH"
        assert part["plinth_product_path"] == f"Shots Sample/{part['name']}"
        assert part["plinth_part_key"] == _part_key(part["plinth_product_path"], 0)
        assert part["plinth_part_key"] == gen_shots.part_key(part["plinth_product_path"], 0)
        assert part["material"] in expected["finish_materials"]

    materials = expected["finish_materials"]
    assert set(materials) == {"Black", "Sand", "Sage", "Orange", "Grey", "Base Grey"}
    for name, entry in materials.items():
        assert entry["srgb_hex"].startswith("#") and len(entry["srgb_hex"]) == 7, name
        channels = [int(entry["srgb_hex"][index : index + 2], 16) / 255.0 for index in (1, 3, 5)]
        linear = [gen_shots.srgb_to_linear(channel) for channel in channels]
        assert entry["linear_rgb"] == pytest.approx(linear, abs=1e-6)
        assert 0.0 <= entry["roughness"] <= 1.0
        assert 0.0 <= entry["metallic"] <= 1.0

    variants = expected["variants"]
    assert [variant["name"] for variant in variants] == ["Black / Orange", "Sand / Grey"]
    keys = {part["name"]: part["plinth_part_key"] for part in parts}
    assert variants[0]["assignments"] == [
        {
            "part": "Product Body",
            "part_key": keys["Product Body"],
            "finish": "Black",
            "material_slot": 0,
        },
        {
            "part": "Product Accent",
            "part_key": keys["Product Accent"],
            "finish": "Orange",
            "material_slot": 0,
        },
    ]
    assert [item["finish"] for item in variants[1]["assignments"]] == ["Sand", "Grey"]
    driven_materials = [part["material"] for part in parts if part["variant_driven"]]
    assert driven_materials == ["Black", "Orange"]

    colourway = expected["colourway_builder"]
    assert colourway["expected_count"] == 6
    assert colourway["expected_variant_names"] == [
        "Black / Orange",
        "Black / Grey",
        "Sand / Orange",
        "Sand / Grey",
        "Sage / Orange",
        "Sage / Grey",
    ]
    assert [row["options"] for row in colourway["rows"]] == [
        ["Black", "Sand", "Sage"],
        ["Orange", "Grey"],
    ]

    shots = expected["shots"]
    assert len(shots) == 3
    assert [shot["camera"] for shot in shots] == [
        "Shot Front",
        "Shot Three Quarter",
        "Shot Detail",
    ]
    assert expected["collections"]["Plinth Shots"] == [shot["camera"] for shot in shots]
    assert expected["collections"]["Product"] == [part["name"] for part in parts]
    assert expected["collections"]["Lighting"] == [light["name"] for light in expected["lights"]]
    for shot in shots:
        base = {
            "name": shot["name"],
            "camera": shot["camera"],
            "location_m": shot["location_m"],
            "rotation_euler_rad": shot["rotation_euler_rad"],
            "lens_mm": shot["lens_mm"],
            "sensor_width_mm": shot["sensor_width_mm"],
            "resolution": shot["resolution"],
        }
        canonical = json.dumps(base, sort_keys=True, separators=(",", ":"))
        assert shot["camera_params_sha256"] == hashlib.sha256(canonical.encode()).hexdigest()
    assert len({shot["camera_params_sha256"] for shot in shots}) == 3

    batch = expected["expected_batch"]
    assert batch["shots"] == 3 and batch["variants"] == 2 and batch["combinations"] == 6
    files = batch["files"]
    assert len(files) == 6
    assert len({item["png"] for item in files}) == 6
    assert len({item["exr"] for item in files}) == 6
    shot_by_name = {shot["name"]: shot for shot in shots}
    variant_by_name = {variant["name"]: variant for variant in variants}
    for item in files:
        shot = shot_by_name[item["shot"]]
        variant = variant_by_name[item["variant"]]
        assert [item["width"], item["height"]] == shot["resolution"]
        assert item["camera_params_sha256"] == shot["camera_params_sha256"]
        assert item["finishes"] == {
            entry["part"]: entry["finish"] for entry in variant["assignments"]
        }
        stem = (
            "shots_sample_"
            f"{gen_shots.safe_filename(item['shot'])}_"
            f"{gen_shots.safe_filename(item['variant'])}_{item['width']}x{item['height']}"
        )
        assert item["png"] == stem + ".png"
        assert item["exr"] == stem + ".exr"


def _blender_binary() -> str | None:
    env_blender = os.environ.get("PLINTH_BLENDER")
    if env_blender and Path(env_blender).is_file():
        return env_blender
    discovered = shutil.which("blender")
    if discovered:
        return discovered
    try:
        fetch = load_tool("plinth_fixture_fetch_blender", "fetch_blender.py")
        tag, _extension = fetch.platform_tag()
        root = fetch.CACHE / f"blender-{fetch.VERSION}-{tag}"
        if not root.exists():
            return None
        executable = fetch.executable(root)
        return str(executable) if executable.is_file() else None
    except (Exception, SystemExit):  # noqa: BLE001
        return None


def _run_blender(blender: str, script: Path, *args: str) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        [
            blender,
            "-b",
            "--factory-startup",
            "--python-exit-code",
            "1",
            "--python",
            str(script),
            "--",
            *args,
        ],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    output = (result.stdout or "") + "\n" + (result.stderr or "")
    assert result.returncode == 0, f"{script.name} exited {result.returncode}\n{output}"
    return result


def _probe_shots_scene(blender: str, blend: Path) -> dict[str, Any]:
    result = _run_blender(blender, DATA / "probe_shots_scene.py", str(blend))
    output = (result.stdout or "") + "\n" + (result.stderr or "")
    assert "PLINTH_FIXTURE_JSON_BEGIN" in output and "PLINTH_FIXTURE_JSON_END" in output
    payload = output.split("PLINTH_FIXTURE_JSON_BEGIN", 1)[1]
    start = payload.find("{")
    assert start >= 0
    summary, _end = json.JSONDecoder().raw_decode(payload[start:])
    return summary


def _shot_signature(shot: dict[str, Any]) -> str:
    base = {
        "name": shot["name"],
        "camera": shot["camera"],
        "location_m": shot["location_m"],
        "rotation_euler_rad": shot["rotation_euler_rad"],
        "lens_mm": shot["lens_mm"],
        "sensor_width_mm": shot["sensor_width_mm"],
        "resolution": shot["resolution"],
    }
    canonical = json.dumps(base, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _check_shot_signatures(document: dict[str, Any]) -> None:
    by_name = {shot["name"]: shot for shot in document["shots"]}
    for shot in document["shots"]:
        assert shot["camera_params_sha256"] == _shot_signature(shot), shot["name"]
    for item in document["expected_batch"]["files"]:
        assert item["camera_params_sha256"] == by_name[item["shot"]]["camera_params_sha256"]


def _strip_camera_hashes(document: dict[str, Any]) -> dict[str, Any]:
    copy = json.loads(json.dumps(document))
    for shot in copy["shots"]:
        shot.pop("camera_params_sha256", None)
    for item in copy["expected_batch"]["files"]:
        item.pop("camera_params_sha256", None)
    return copy


def _assert_probe_matches_expected(summary: dict[str, Any], expected: dict[str, Any]) -> None:
    scene = summary["scene"]
    for key in (
        "name",
        "engine",
        "device",
        "samples",
        "use_denoising",
        "use_adaptive_sampling",
        "resolution",
        "resolution_percentage",
        "film_transparent",
        "view_transform",
        "exposure",
        "gamma",
    ):
        assert scene[key] == expected["scene"][key], f"scene.{key}"
    assert scene["camera"] == expected["shots"][0]["camera"]
    assert scene["unit_system"] == "METRIC"
    assert scene["length_unit"] == "MILLIMETERS"
    assert scene["scale_length"] == pytest.approx(1.0)
    assert summary["has_layout_workspace"] is True
    assert summary["drivers"] == 0

    probe_parts = {part["name"]: part for part in summary["parts"]}
    assert set(probe_parts) == {part["name"] for part in expected["parts"]}
    for part in expected["parts"]:
        probe = probe_parts[part["name"]]
        assert probe["type"] == "MESH"
        assert probe["plinth_part_key"] == part["plinth_part_key"]
        assert probe["plinth_product_path"] == part["plinth_product_path"]
        assert probe["plinth_product_name"] == part["name"]
        assert probe["location_m"] == pytest.approx(part["location_m"], abs=1e-5)
        assert probe["dimensions_m"] == pytest.approx(part["size_m"], abs=1e-5)
        assert probe["materials"] == [part["material"]]

    probe_cameras = {camera["name"]: camera for camera in summary["cameras"]}
    assert set(probe_cameras) == {shot["camera"] for shot in expected["shots"]}
    for shot in expected["shots"]:
        camera = probe_cameras[shot["camera"]]
        assert camera["lens_mm"] == pytest.approx(shot["lens_mm"], abs=1e-6)
        assert camera["sensor_width_mm"] == pytest.approx(shot["sensor_width_mm"], abs=1e-6)
        assert camera["location_m"] == pytest.approx(shot["location_m"], abs=1e-5)
        assert camera["rotation_euler_rad"] == pytest.approx(shot["rotation_euler_rad"], abs=1e-5)
        assert camera["use_dof"] is False
        assert camera["plinth_shot_name"] == shot["name"]
        assert camera["plinth_shot_resolution"] == shot["resolution"]
        assert camera["plinth_shot_target"] == pytest.approx(shot["target_m"], abs=1e-5)
        assert (
            _shot_signature(
                {
                    "name": camera["name"],
                    "camera": camera["plinth_shot_name"],
                    "location_m": camera["location_m"],
                    "rotation_euler_rad": camera["rotation_euler_rad"],
                    "lens_mm": camera["lens_mm"],
                    "sensor_width_mm": camera["sensor_width_mm"],
                    "resolution": camera["plinth_shot_resolution"],
                }
            )
            == shot["camera_params_sha256"]
        )

    probe_lights = {light["name"]: light for light in summary["lights"]}
    assert set(probe_lights) == {light["name"] for light in expected["lights"]}
    for light in expected["lights"]:
        probe = probe_lights[light["name"]]
        assert probe["type"] == light["type"]
        assert probe["shape"] == light["shape"]
        assert probe["energy_w"] == pytest.approx(light["energy_w"], abs=1e-5)
        assert probe["size_m"] == pytest.approx(light["size_m"], abs=1e-5)
        assert probe["location_m"] == pytest.approx(light["location_m"], abs=1e-5)
        assert probe["rotation_euler_rad"] == pytest.approx(light["rotation_euler_rad"], abs=1e-5)

    assert set(summary["materials"]) == set(expected["finish_materials"])
    for name, finish in expected["finish_materials"].items():
        probe = summary["materials"][name]
        assert probe["base_color_linear"] == pytest.approx(finish["linear_rgb"], abs=1e-5)
        assert probe["roughness"] == pytest.approx(finish["roughness"], abs=1e-5)
        assert probe["metallic"] == pytest.approx(finish["metallic"], abs=1e-5)

    assert summary["world"]["name"] == expected["world"]["name"]
    assert summary["world"]["background_linear_rgb"] == pytest.approx(
        expected["world"]["background_linear_rgb"], abs=1e-5
    )
    assert summary["world"]["strength"] == pytest.approx(expected["world"]["strength"], abs=1e-5)
    assert set(summary["collections"]) == set(expected["collections"])
    for collection, members in expected["collections"].items():
        assert summary["collections"][collection] == sorted(members), collection
    assert summary["plinth_fixture"] == "stage06-shots-variants"
    assert summary["plinth_project_name"] == expected["project_name"]
    assert summary["plinth_filename_template"] == expected["filename_template"]
    variants_payload = summary["plinth_variants"]
    assert variants_payload is not None
    assert variants_payload["finish_materials"] == expected["finish_materials"]
    assert variants_payload["variants"] == expected["variants"]
    assert variants_payload["colourway_builder"] == expected["colourway_builder"]
    shots_payload = summary["plinth_shots"]
    assert shots_payload is not None
    assert shots_payload["project_name"] == expected["project_name"]
    assert shots_payload["filename_template"] == expected["filename_template"]
    _assert_close(shots_payload["shots"], expected["shots"], "$.plinth_shots", 1e-6)


def test_shots_scene_generator_is_deterministic(tmp_path: Path) -> None:
    blender = _blender_binary()
    if not blender:
        pytest.skip("Blender binary not available; run python tools/fetch_blender.py")

    outputs: list[dict[str, Any]] = []
    for name in ("first", "second"):
        work = tmp_path / name
        work.mkdir()
        blend = work / "shots_scene.blend"
        expected_file = work / "expected_shots.json"
        _run_blender(
            blender,
            DATA / "gen_shots_scene.py",
            "--output",
            str(blend),
            "--expected",
            str(expected_file),
        )
        assert blend.is_file() and blend.stat().st_size > 20_000
        assert expected_file.is_file()
        outputs.append(_load_json(expected_file))

    first_expected, second_expected = outputs
    assert first_expected == second_expected
    committed = _load_json(DATA / "expected_shots.json")
    for document in (first_expected, second_expected, committed):
        _check_shot_signatures(document)
    _assert_close(
        _strip_camera_hashes(first_expected),
        _strip_camera_hashes(committed),
        "expected_shots",
        1e-5,
    )

    first_probe = _probe_shots_scene(blender, tmp_path / "first" / "shots_scene.blend")
    second_probe = _probe_shots_scene(blender, tmp_path / "second" / "shots_scene.blend")
    assert first_probe == second_probe

    committed_probe = _probe_shots_scene(blender, DATA / "shots_scene.blend")
    _assert_probe_matches_expected(committed_probe, committed)
    _assert_probe_matches_expected(first_probe, first_expected)
    _assert_close(first_probe, committed_probe, "probe", 1e-5)
