# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 01c: two-way .blend compatibility acceptance tests (run on all 3 OSes)."""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

from bl_helpers import ADDON_TEMPLATE, blender_binary, repo_root

_TESTS_DIR = str(repo_root() / "tests")
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

from compat import harness as compat  # noqa: E402

STOCK_SCENE = compat.STOCK_SCENE_FIXTURE
STARTUP = ADDON_TEMPLATE / "startup.blend"


def _tmp_dir(prefix: str) -> Path:
    return Path(tempfile.mkdtemp(prefix=prefix))


def _render_metrics(label: str, metrics: dict) -> None:
    print(
        f"[compat] {label}: MAE={metrics['mae_percent']:.4f}% "
        f"p99={metrics['p99_percent']:.4f}% "
        f"(limits {compat.MAE_LIMIT * 100:.1f}% / {compat.P99_LIMIT * 100:.1f}%)"
    )


def _make_plinth_saved_copy(temp: Path) -> Path:
    target = temp / "plinth_saved.blend"
    compat.run_plinth(STARTUP, "plinth_open_save.py", target, blender=blender_binary())
    assert target.is_file()
    return target


def test_plinth_to_stock_opens_with_layout_no_drivers_and_same_render() -> None:
    temp = _tmp_dir("plinth-compat-plinth-stock-")
    try:
        plinth_saved = _make_plinth_saved_copy(temp)
        # Stock Blender without Plinth, UI loaded: Layout + usable VIEW_3D areas.
        stock_result = compat.run_stock(
            plinth_saved, "stock_open_check.py", blender=blender_binary()
        )
        stock_output = (stock_result.stdout or "") + "\n" + (stock_result.stderr or "")
        assert "Traceback" not in stock_output, stock_output
        assert "Error:" not in stock_output, stock_output
        stock_check = compat.parse_json(stock_result)
        assert stock_check["layout_present"] is True
        assert "VIEW_3D" in stock_check["layout_areas"]
        assert stock_check["view3d_areas"] >= 1
        assert "Studio" in stock_check["workspaces"]
        assert not any("plinth" in name for name in stock_check["loaded_addons"])

        # Python-driver lint scan on the saved file, run in clean stock Blender.
        scan = compat.scan_python_drivers(plinth_saved, blender=blender_binary())
        assert scan["python_drivers"] == [], scan
        assert scan["driver_count"] == 0

        metrics = compat.render_compare(
            plinth_saved,
            plinth_saved,
            a_runner="stock",
            b_runner="plinth",
            blender=blender_binary(),
        )
        _render_metrics("plinth->stock", metrics)
        compat.assert_render_match(metrics)
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def test_stock_to_plinth_shows_every_object_and_same_render() -> None:
    probe = compat.open_in_plinth_studio(STOCK_SCENE, blender=blender_binary())
    assert probe["render_engine"] == "CYCLES"
    object_types = dict(probe["objects"])
    assert object_types.get("Stock Plate") == "MESH"
    assert object_types.get("Stock Curve") == "CURVE"
    assert object_types.get("Stock Text") == "FONT"
    assert object_types.get("Stock Geometry Nodes") == "MESH"
    assert object_types.get("Stock Area Light") == "LIGHT"
    assert object_types.get("Stock Camera") == "CAMERA"
    all_names = [name for name, _type in probe["objects"]]
    assert sorted(probe["scene_tree_objects"]) == sorted(all_names)
    assert probe["inspector_headings"]["Stock Curve"] == "Blender object"
    assert probe["inspector_headings"]["Stock Text"] == "Blender object"
    assert probe["finish_labels"]["Stock Custom Finish"] == "Custom finish → Open graph"
    assert probe["workspaces"].count("Studio") == 1
    assert "Layout" in probe["workspaces"]
    assert probe["warnings"] == [], probe

    metrics = compat.render_compare(
        STOCK_SCENE,
        STOCK_SCENE,
        a_runner="stock",
        b_runner="plinth_studio",
        blender=blender_binary(),
    )
    _render_metrics("stock->plinth (Studio)", metrics)
    compat.assert_render_match(metrics)



def test_stock_scene_saved_untouched_keeps_ids_custom_props_and_render() -> None:
    temp = _tmp_dir("plinth-compat-untouched-")
    try:
        before = compat.stock_snapshot(STOCK_SCENE, blender=blender_binary())
        resaved = temp / "stock_resaved_by_plinth.blend"
        probe = compat.open_in_plinth_studio(
            STOCK_SCENE, save_to=resaved, blender=blender_binary()
        )
        assert probe["saved"] is True
        assert probe["schema_version"] == 0
        assert probe["schema_after_save"] == 0
        after = compat.stock_snapshot(resaved, blender=blender_binary())

        # Custom properties and scene/object data are untouched.
        assert after["custom_properties"] == before["custom_properties"], (
            f"custom properties changed: {before['custom_properties']} -> "
            f"{after['custom_properties']}"
        )
        assert after["scene"] == before["scene"], (before["scene"], after["scene"])
        assert after["objects"] == before["objects"], (before["objects"], after["objects"])

        saved_meta = compat.parse_json(
            compat.run_plinth(resaved, "plinth_snapshot.py", blender=blender_binary())
        )
        assert saved_meta["metadata"]["schema_version"] == 0

        # Stock Blender reads bl_system_properties_get(): scene.plinth must not be written.
        stock_system = compat.plinth_system_property_check(
            resaved, blender=blender_binary()
        )
        assert stock_system["any_plinth"] is False, stock_system
        for scene_name, info in stock_system["scenes"].items():
            assert info["has_plinth_system_property"] is False, (scene_name, info)
            assert "plinth" not in info["system_property_keys"], (scene_name, info)

        # The only allowed ID additions are the documented Studio workspace and its screen.
        for attr, before_names in before["ids"].items():
            after_names = after["ids"].get(attr, [])
            added = sorted(set(after_names) - set(before_names))
            removed = sorted(set(before_names) - set(after_names))
            if attr == "workspaces":
                assert added == ["Studio"], (attr, added)
            elif attr == "screens":
                assert added == ["Studio"], (attr, added)
            else:
                assert added == [], f"unexpected added {attr}: {added}"
            assert removed == [], f"unexpected removed {attr}: {removed}"

        metrics = compat.render_compare(
            STOCK_SCENE,
            resaved,
            a_runner="stock",
            b_runner="stock",
            blender=blender_binary(),
        )
        _render_metrics("stock untouched re-save", metrics)
        compat.assert_render_match(metrics)
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def test_metadata_survives_stock_roundtrip() -> None:
    temp = _tmp_dir("plinth-compat-metadata-")
    try:
        prepared = temp / "prepared.blend"
        prepared_info = compat.prepare_metadata_file(
            STARTUP, prepared, blender=blender_binary()
        )
        metadata = prepared_info["metadata"]
        assert metadata["schema_version"] == 2
        scene_props = next(
            props
            for key, props in metadata["raw_custom_properties"].items()
            if key.startswith("scenes:")
        )
        raw = scene_props["plinth_test_metadata"]
        assert raw["project"] == "speaker"
        part_keys = {
            fields["part_key"]
            for fields in metadata["object_pointer"].values()
            if fields["part_key"]
        }
        assert "part-speaker-body" in part_keys

        result = compat.metadata_survives(prepared, blender=blender_binary())
        assert result["metadata"]["schema_version"] == 2
        assert result["metadata"]["raw_custom_properties"] == metadata["raw_custom_properties"]
        assert result["metadata"]["object_pointer"] == metadata["object_pointer"]
        print(
            "[compat] metadata survived Plinth save -> stock open/save -> Plinth open "
            f"(schema={result['metadata']['schema_version']})"
        )
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def test_python_driver_lint_saved_file_has_none() -> None:
    temp = _tmp_dir("plinth-compat-lint-")
    try:
        plinth_saved = _make_plinth_saved_copy(temp)
        scan = compat.scan_python_drivers(plinth_saved, blender=blender_binary())
        assert scan["python_drivers"] == []
        assert scan["driver_count"] == 0
        print("[compat] python-driver lint: 0 Python drivers in Plinth-saved sample files")
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def test_plinth_project_python_driver_is_kept_and_warned() -> None:
    temp = _tmp_dir("plinth-compat-driver-keep-")
    try:
        kept = temp / "driver_kept.blend"
        result = compat.run_plinth(
            STARTUP,
            "plinth_driver_keep_probe.py",
            kept,
            blender=blender_binary(),
        )
        output = (result.stdout or "") + "\n" + (result.stderr or "")
        assert "Traceback" not in output, output
        assert "Plinth warning: Python drivers found (flagged, not removed)" in output, output
        assert 'len("ab")' in output, output
        probe = compat.parse_json(result)
        assert probe["schema_version"] == 2
        assert probe["before_count"] == 1, probe
        assert probe["after_count"] == 1, probe
        assert probe["after"] == probe["before"], probe
        assert probe["warnings"], probe
        assert any(
            "Python drivers found" in message
            and "flagged, not removed" in message
            and 'len("ab")' in message
            for message in probe["warnings"]
        ), probe["warnings"]
        scan_after = compat.scan_python_drivers(kept, blender=blender_binary())
        assert scan_after["driver_count"] == 1, scan_after
        assert scan_after["python_drivers"][0]["expression"] == 'len("ab")', scan_after
        print("[compat] Plinth project Python driver kept unchanged and flagged with warning")
    finally:
        shutil.rmtree(temp, ignore_errors=True)



def test_missing_externals_warn_and_render_without_exception() -> None:
    temp = _tmp_dir("plinth-compat-missing-")
    try:
        fixture = temp / "missing_externals.blend"
        info = compat.create_missing_externals_fixture(
            STARTUP, fixture, blender=blender_binary()
        )
        assert info["missing_image"] == "//missing_label.png"
        assert info["missing_brep"] == "//missing_part.brep"
        png = temp / "missing_render.png"
        result = compat.run_plinth(
            fixture,
            "plinth_missing_probe.py",
            png,
            blender=blender_binary(),
        )
        output = (result.stdout or "") + "\n" + (result.stderr or "")
        assert "Traceback" not in output, output
        assert "Plinth warning: missing external files" in output, output
        assert "//missing_label.png" in output, output
        assert "//missing_part.brep" in output, output
        probe = compat.parse_json(result)
        assert "//missing_label.png" in probe["missing"], probe
        assert "//missing_part.brep" in probe["missing"], probe
        assert "//missing_label.png" in probe["last_missing"], probe
        assert probe["warnings"], probe
        assert any(
            "missing external files" in message
            and "//missing_label.png" in message
            and "//missing_part.brep" in message
            for message in probe["warnings"]
        ), probe["warnings"]
        assert probe["show_warnings_result"] == ["FINISHED"], probe
        assert probe["render_result"] == ["FINISHED"], probe
        assert probe["pinkish_pixels"] > 0, probe
        assert png.is_file()
        print(
            "[compat] missing externals warned and rendered; "
            f"pink-ish pixels={probe['pinkish_pixels']}/{probe['pixel_count']}"
        )
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def test_newer_schema_warns_read_only_and_keeps_blender_editable() -> None:
    temp = _tmp_dir("plinth-compat-schema-")
    try:
        newer = temp / "newer_schema.blend"
        info = compat.create_newer_schema_fixture(
            STARTUP, newer, blender=blender_binary()
        )
        assert info["schema_version"] == info["current"] + 1
        saved = temp / "newer_resaved.blend"
        result = compat.run_plinth(
            newer,
            "plinth_schema_guard_probe.py",
            saved,
            blender=blender_binary(),
        )
        output = (result.stdout or "") + "\n" + (result.stderr or "")
        assert "Traceback" not in output, output
        assert "newer than this Plinth supports" in output, output
        assert "Plinth data is read-only" in output, output
        probe = compat.parse_json(result)
        assert probe["schema_before_save"] == info["current"] + 1
        assert probe["read_only"] is True
        assert probe["studio_defaults_poll"] is False, probe
        assert probe["warnings"], probe
        assert any(
            "newer than this Plinth supports" in message and "read-only" in message
            for message in probe["warnings"]
        ), probe["warnings"]
        assert probe["blender_edit_ok"] is True
        assert probe["metadata"]["schema_version"] == info["current"] + 1
        assert probe["metadata"]["read_only"] is True

        # Saving with Plinth must preserve the newer schema version (read-only Plinth data).
        after = compat.parse_json(
            compat.run_plinth(saved, "plinth_snapshot.py", blender=blender_binary())
        )
        assert after["metadata"]["schema_version"] == info["current"] + 1
        assert after["metadata"]["read_only"] is True
        print(
            "[compat] schema guard: newer schema warned, Plinth data read-only, "
            "Blender data editable, schema preserved"
        )
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def test_eevee_file_is_respected_and_has_switch_banner_operator() -> None:
    temp = _tmp_dir("plinth-compat-eevee-")
    try:
        eevee_copy = temp / "eevee_scene.blend"
        copied = compat.copy_active_scene(
            STOCK_SCENE,
            eevee_copy,
            "EEVEE Scene",
            blender=blender_binary(),
        )
        assert copied["engine"] == "BLENDER_EEVEE"
        result = compat.run_plinth(
            eevee_copy, "plinth_eevee_probe.py", blender=blender_binary()
        )
        output = (result.stdout or "") + "\n" + (result.stderr or "")
        assert "Traceback" not in output, output
        probe = compat.parse_json(result)
        assert probe["engine_after_open"] == "BLENDER_EEVEE"
        assert probe["switch_label"] == "Switch to Cycles"
        # Stage 01b Step A removed the painted engine banner: the file's engine is respected,
        # the switch is a native top-bar button, and studio_draw no longer paints anything.
        assert probe["painted_banner"] is False
        assert probe["studio_draw_clean"] is True
        assert probe["topbar_is_plinth"] is True
        assert probe["show_warnings_available"] is True
        assert probe["switch_available"] is True
        assert probe["switch_result"] == ["FINISHED"]
        assert probe["engine_after_switch"] == "CYCLES"
        print(
            "[compat] EEVEE respected on open; Switch to Cycles operator switched on click"
        )
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def test_save_hook_adds_factory_layout_when_missing() -> None:
    temp = _tmp_dir("plinth-compat-layout-")
    try:
        seed = repo_root() / "tools" / "startup_seed.blend"
        studio_seed = temp / "studio_only_seed.blend"
        created = compat.create_studio_only_seed(
            seed, studio_seed, blender=blender_binary()
        )
        assert "Studio" in created["workspaces"], created
        assert "Layout" not in created["workspaces"], created
        before = compat.parse_json(
            compat.run_stock(studio_seed, "stock_open_check.py", blender=blender_binary())
        )
        assert before["layout_present"] is False
        assert "Studio" in before["workspaces"]
        resaved = temp / "with_layout.blend"
        saved = compat.parse_json(
            compat.run_plinth(
                studio_seed, "plinth_open_save.py", resaved, blender=blender_binary()
            )
        )
        assert saved["target"] == str(resaved)
        assert saved["metadata"]["schema_version"] == 0
        stock_system = compat.plinth_system_property_check(
            resaved, blender=blender_binary()
        )
        assert stock_system["any_plinth"] is False, stock_system
        check = compat.parse_json(
            compat.run_stock(resaved, "stock_open_check.py", blender=blender_binary())
        )
        assert check["layout_present"] is True
        assert "VIEW_3D" in check["layout_areas"]
        assert check["view3d_areas"] >= 1
        print(
            "[compat] save hook added standard Layout workspace with VIEW_3D "
            "(ordinary file with Studio workspace; no schema stamp)"
        )
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def test_file_menu_entries_open_append_and_save_as_package() -> None:
    temp = _tmp_dir("plinth-compat-ops-")
    try:
        package = temp / "package.blend"
        result = compat.run_plinth(
            STOCK_SCENE,
            "plinth_ops_probe.py",
            package,
            temp,
            blender=blender_binary(),
        )
        output = (result.stdout or "") + "\n" + (result.stderr or "")
        assert "Traceback" not in output, output
        probe = compat.parse_json(result)
        assert probe["labels"] == [
            "Open .blend…",
            "Append from .blend…",
            "Save as package",
        ]
        assert probe["menu_registered"] is True
        assert all(probe["operators"].values()), probe["operators"]
        assert probe["open_result"] == ["FINISHED"]
        assert Path(probe["opened_filepath"]).resolve() == Path(STOCK_SCENE).resolve()
        opened = dict(probe["opened_objects"])
        assert opened.get("Stock Curve") == "CURVE"
        assert opened.get("Stock Text") == "FONT"
        assert probe["package_result"] == ["FINISHED"]
        assert probe["package_exists"] is True
        assert probe["external_before_packed"] is False
        assert probe["external_after_packed"] is True
        assert probe["missing"] == []
        print(
            "[compat] File menu/operators OK: Open .blend, native Append, Save as package "
            "packed external image"
        )
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def test_ordinary_file_drivers_and_absolute_path_are_never_changed() -> None:
    temp = _tmp_dir("plinth-compat-ordinary-")
    try:
        fixture = temp / "ordinary_drivers.blend"
        image_path = temp / "external_label_abs.png"
        image_abs = str(image_path.resolve())
        info = compat.create_ordinary_fixture(
            STOCK_SCENE, fixture, image_path, blender=blender_binary()
        )
        assert info["image_path"] == image_abs
        before = compat.ordinary_snapshot(fixture, blender=blender_binary())
        drivers_by_expr = {item["expression"]: item for item in before["drivers"]}
        assert set(drivers_by_expr) == {"sin(frame)*0.1", 'len("ab")'}, before["drivers"]
        assert drivers_by_expr["sin(frame)*0.1"]["is_simple_expression"] is True
        assert drivers_by_expr['len("ab")']["is_simple_expression"] is False
        absolute_images = [
            item for item in before["images"] if item["filepath"] == image_abs
        ]
        assert len(absolute_images) == 1, before["images"]
        assert absolute_images[0]["packed"] is False

        for mode in ("stock", "studio"):
            saved = temp / f"ordinary_saved_{mode}.blend"
            result = compat.run_plinth(
                fixture,
                "plinth_ordinary_save_probe.py",
                saved,
                mode,
                blender=blender_binary(),
            )
            output = (result.stdout or "") + "\n" + (result.stderr or "")
            assert "Traceback" not in output, output
            assert "Plinth warning: Python drivers found (flagged, not removed)" in output, output
            assert 'len("ab")' in output, output
            probe = compat.parse_json(result)
            assert probe["mode"] == mode, probe
            assert probe["saved"] is True, probe
            assert probe["schema_before_save"] == 0, probe
            assert probe["schema_after_save"] == 0, probe
            assert probe["warnings"], probe
            assert any(
                "Python drivers found" in message
                and "flagged, not removed" in message
                and 'len("ab")' in message
                for message in probe["warnings"]
            ), probe["warnings"]
            assert not any("sin(frame)*0.1" in message for message in probe["warnings"])
            if mode == "studio":
                assert probe["show_warnings_result"] == ["FINISHED"], probe
            assert probe["after"]["drivers"] == before["drivers"], (mode, probe["after"])

            after = compat.ordinary_snapshot(saved, blender=blender_binary())
            assert after["drivers"] == before["drivers"], (
                mode,
                before["drivers"],
                after["drivers"],
            )
            assert after["images"] == before["images"], (
                mode,
                before["images"],
                after["images"],
            )
            scan_saved = compat.scan_python_drivers(saved, blender=blender_binary())
            assert scan_saved["driver_count"] == 1, (mode, scan_saved)
            assert scan_saved["python_drivers"][0]["expression"] == 'len("ab")', (
                mode,
                scan_saved,
            )
            assert any(
                item["filepath"] == image_abs and not item["packed"]
                for item in after["images"]
            ), after["images"]
            for scene_name, scene_info in after["scenes_system_properties"].items():
                assert scene_info["has_plinth_system_property"] is False, (mode, scene_name)
                assert "plinth" not in scene_info["system_property_keys"], (mode, scene_name)
            stock_system = compat.plinth_system_property_check(saved, blender=blender_binary())
            assert stock_system["any_plinth"] is False, (mode, stock_system)
        print(
            "[compat] ordinary file kept both drivers, absolute image path and schema 0 "
            "in stock UI and Studio; Python driver flagged with warning"
        )
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def test_custom_hdri_world_and_render_settings_untouched_except_gpu_device() -> None:
    temp = _tmp_dir("plinth-compat-world-")
    try:
        fixture = temp / "custom_hdri.blend"
        created = compat.create_hdri_fixture(
            STOCK_SCENE, fixture, blender=blender_binary()
        )
        assert created["snapshot"]["cycles_samples"] == 64
        before = compat.custom_snapshot(fixture, blender=blender_binary())
        assert before["render_engine"] == "CYCLES", before
        assert before["cycles_samples"] == 64, before
        assert before["view_transform"] == "AgX", before
        assert before["world_name"] == "Custom HDRI World", before
        assert before["world_custom_hdri_marker"] == "keep-me", before
        assert before["world_backdrop_marker"] == "", before
        node_types = {node["type"] for node in before["world_nodes"]}
        expected_types = {
            "TEX_COORD",
            "MAPPING",
            "TEX_ENVIRONMENT",
            "BACKGROUND",
            "OUTPUT_WORLD",
        }
        assert expected_types <= node_types, node_types
        assert len(before["world_links"]) >= 4, before["world_links"]

        result = compat.run_plinth(
            fixture, "plinth_custom_probe.py", blender=blender_binary()
        )
        output = (result.stdout or "") + "\n" + (result.stderr or "")
        assert "Traceback" not in output, output
        probe = compat.parse_json(result)
        after = probe["snapshot"]
        after_backdrop = probe["after_backdrop"]
        assert after["world_nodes"] == before["world_nodes"], (before, after)
        assert after["world_links"] == before["world_links"], (before, after)
        assert after["cycles_samples"] == 64, after
        assert after["view_transform"] == "AgX", after

        def without_device(snapshot: dict) -> dict:
            return {
                key: value
                for key, value in snapshot.items()
                if key != "cycles_device"
            }

        assert without_device(after) == without_device(before), (before, after)
        assert without_device(after_backdrop) == without_device(before), (
            before,
            after_backdrop,
        )
        assert after["cycles_device"] in {"CPU", "GPU"}, after
        assert after_backdrop["cycles_device"] == after["cycles_device"]
        assert probe["backdrop_world_name"] == "Custom HDRI World", probe
        assert after_backdrop["world_name"] == "Custom HDRI World", after_backdrop
        if before["cycles_device"] == "CPU" and probe["gpu_available"]:
            assert after["cycles_device"] == "GPU", (before, probe)
        print(
            "[compat] custom HDRI world/64 samples/AgX unchanged in Studio; "
            f"device {before['cycles_device']}->{after['cycles_device']} "
            f"(gpu_available={probe['gpu_available']}); backdrop left untouched"
        )
    finally:
        shutil.rmtree(temp, ignore_errors=True)

