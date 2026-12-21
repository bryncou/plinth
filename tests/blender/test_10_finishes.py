# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 03 Finishes: type/library probe, stock round trips, stock library append, sheet."""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

from bl_helpers import blender_binary, extension_module, repo_root, run_blender_script, scripts_dir

_TESTS_DIR = str(repo_root() / "tests")
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

from compat import harness as compat  # noqa: E402

TYPES_SHEET = compat.FIXTURES / "finish_types_sheet.blend"
TYPE_LABELS = (
    "Plastic",
    "Soft-touch",
    "Clear plastic",
    "Translucent",
    "Rubber / TPU",
    "Metal",
    "Brushed metal",
    "Anodised",
    "Paint",
    "Metallic paint",
    "Glass",
    "Emissive",
)


def _tmp_dir(prefix: str) -> Path:
    return Path(tempfile.mkdtemp(prefix=prefix))


def _output(result) -> str:
    return (result.stdout or "") + "\n" + (result.stderr or "")


def _render_metrics(label: str, metrics: dict) -> None:
    print(
        f"[finishes] {label}: MAE={metrics['mae_percent']:.4f}% "
        f"p99={metrics['p99_percent']:.4f}% "
        f"(limits {compat.MAE_LIMIT * 100:.1f}% / {compat.P99_LIMIT * 100:.1f}%)"
    )


def _control(row: dict, key: str) -> dict:
    matches = [control for control in row["controls"] if control["key"] == key]
    assert len(matches) == 1, (row["name"], key, row["controls"])
    return matches[0]


def test_finishes_probe() -> None:
    script = scripts_dir() / "probe_finishes.py"
    result = run_blender_script(script, extension_module(), timeout=600)
    output = _output(result)
    assert result.returncode == 0, f"finishes probe exited {result.returncode}\n{output}"
    assert "FINISH_PROBE_OK" in output, output
    assert "Traceback" not in output, output
    for line in output.splitlines():
        if line.startswith("FINISH_"):
            print(f"[finishes] {line}")


def test_finish_types_show_brush_direction_and_translucency() -> None:
    """Brushed linear vs radial differs; Translucent default transmits backlight."""
    script = scripts_dir() / "probe_finish_appearance.py"
    result = run_blender_script(script, extension_module(), timeout=300)
    output = _output(result)
    assert result.returncode == 0, f"appearance probe exited {result.returncode}\n{output}"
    assert "FINISH_APPEARANCE_OK" in output, output
    assert "Traceback" not in output, output
    for line in output.splitlines():
        if line.startswith("FINISH_APPEARANCE_"):
            print(f"[finishes] {line}")


def test_plinth_to_stock_finish_roundtrip_keeps_graphs_and_render() -> None:
    """Plinth saves 12 typed finishes; stock Blender opens them unchanged and matches."""
    temp = _tmp_dir("plinth-finish-roundtrip-")
    try:
        fixture = temp / "all_finish_types.blend"
        built = compat.parse_json(
            compat.run_plinth(
                None, "plinth_finish_fixture.py", fixture, blender=blender_binary()
            )
        )
        assert fixture.is_file()
        assert built["dependencies"]["missing_groups"] == [], built["dependencies"]
        assert built["dependencies"]["missing_images"] == [], built["dependencies"]
        assert built["dependencies"]["libraries"] == [], built["dependencies"]
        assert len(built["assigned"]) == 12, sorted(built["assigned"])
        assert len(built["materials"]) == 12, sorted(built["materials"])
        assert len(set(built["assigned"].values())) == 12
        type_groups = sorted(
            name for name in built["node_groups"] if name.startswith("PL_Type_")
        )
        assert len(type_groups) == 12, type_groups

        stock_png = temp / "stock.png"
        stock_result = compat.run_stock(
            fixture, "stock_finish_roundtrip.py", stock_png, blender=blender_binary()
        )
        stock_output = _output(stock_result)
        assert "Traceback" not in stock_output, stock_output
        # Log lines before the JSON payload: no missing-library/image warnings from Blender.
        stock_log = stock_output.split("PLINTH_COMPAT_JSON_BEGIN", 1)[0].lower()
        for marker in ("missing", "not found", "cannot be found", "unable to open", "warning"):
            assert marker not in stock_log, stock_log
        stock = compat.parse_json(stock_result)
        assert stock["plinth_loaded"] is False, stock["plinth_loaded"]
        assert stock["dependencies"] == built["dependencies"], (
            stock["dependencies"],
            built["dependencies"],
        )
        assert sorted(stock["materials"]) == sorted(built["materials"])
        for name, saved in built["materials"].items():
            opened = stock["materials"][name]
            assert opened["tree"] == saved["tree"], f"stock changed the graph of {name}"
            assert opened["custom_properties"] == saved["custom_properties"], name
        assert stock["node_groups"] == built["node_groups"], "type node groups changed in stock"
        assert stock_png.is_file()

        plinth_png = temp / "plinth.png"
        plinth_result = compat.run_plinth(
            fixture, "plinth_finish_roundtrip.py", plinth_png, blender=blender_binary()
        )
        plinth_output = _output(plinth_result)
        assert "Traceback" not in plinth_output, plinth_output
        plinth = compat.parse_json(plinth_result)
        assert plinth["materials"] == stock["materials"], "Plinth reopen differs from stock"
        assert plinth["node_groups"] == built["node_groups"]
        assert plinth["dependencies"] == built["dependencies"]
        assert plinth_png.is_file()

        metrics = compat.compare_pngs(stock_png, plinth_png)
        _render_metrics("plinth->stock finish round trip", metrics)
        compat.assert_render_match(metrics)
        assert metrics["mae"] <= 0.01, metrics
        print(
            f"[finishes] plinth->stock: {len(built['materials'])} typed finishes, "
            "identical materials/type groups, no missing dependencies, same render"
        )
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def test_stock_material_library_appends_with_inspector_controls() -> None:
    """A stock material asset library is appended as-is and editable from the Inspector."""
    temp = _tmp_dir("plinth-finish-library-")
    try:
        library = temp / "stock_materials.blend"
        built = compat.parse_json(
            compat.run_stock(
                None, "stock_finish_library.py", library, blender=blender_binary()
            )
        )
        assert built["plinth_loaded"] is False
        assert built["materials"] == built["assets"], built
        assert len(built["materials"]) == 4, built["materials"]

        renders = temp / "renders"
        result = compat.run_plinth(
            None,
            "plinth_finish_append.py",
            library,
            renders,
            blender=blender_binary(),
        )
        output = _output(result)
        assert "Traceback" not in output, output
        probe = compat.parse_json(result)
        assert sorted(probe["stock_names"]) == built["materials"], probe["stock_names"]
        assert probe["make_unique"] is True, probe
        rows = {row["name"]: row for row in probe["results"]}
        for name in built["materials"]:
            row = rows[name]
            assert row["appended"] is True, row
            assert row["is_asset"] is True, row
            assert row["has_finish_type"] is False, row
            assert row["open_graph_button"] is True, row
            assert row["graph_size_unchanged_by_select"] is True, row
            assert row["rendered"] is True, row
            assert (renders / f"{name.replace(' ', '_')}.png").is_file(), name

        red = rows["Stock Red Plastic"]
        assert red["note"] == "Custom finish → Open graph", red
        assert red["finish_name"] == "Stock Red Plastic", red
        assert [control["key"] for control in red["controls"]] == [
            "colour",
            "gloss",
            "metallic",
            "transmission",
            "coat",
        ], red["controls"]
        colour = _control(red, "colour")
        assert colour["read_only"] is False
        assert colour["text"].startswith("#") and len(colour["text"]) == 7, colour
        assert _control(red, "gloss")["text"] == "75 %", _control(red, "gloss")
        assert _control(red, "metallic")["text"] == "0 %", _control(red, "metallic")
        assert _control(red, "coat")["text"] == "0 %", _control(red, "coat")
        assert red["gloss_edit"] is True, red
        assert red["graph_size_unchanged_by_edit"] is True, red

        steel = rows["Stock Satin Steel"]
        assert _control(steel, "gloss")["text"] == "65 %", _control(steel, "gloss")
        assert _control(steel, "metallic")["text"] == "100 %", _control(steel, "metallic")
        assert _control(steel, "coat")["text"] == "40 %", _control(steel, "coat")
        assert steel["note"] == "Custom finish → Open graph", steel

        textured = rows["Stock Textured"]
        texture_colour = _control(textured, "colour")
        assert texture_colour["read_only"] is True, texture_colour
        assert texture_colour["text"] == "from texture", texture_colour
        assert texture_colour["note"] == "from texture", texture_colour
        assert _control(textured, "gloss")["text"] == "50 %", _control(textured, "gloss")
        assert _control(textured, "gloss")["read_only"] is False

        glow = rows["Stock Emission Shader"]
        assert glow["controls"] == [], glow
        assert glow["note"] == "Blender material – Open graph", glow
        assert glow["graph_size_unchanged_by_select"] is True, glow
        print(
            "[finishes] stock library: 4 stock materials appended unchanged, Inspector shows "
            "plain controls, 'from texture' read-only colour and the Open graph escape hatch"
        )
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def test_types_sheet_scene_is_portable_and_renders_the_same() -> None:
    """tests/compat/fixtures/finish_types_sheet.blend: 12 type balls, no drivers, same render."""
    assert TYPES_SHEET.is_file(), f"{TYPES_SHEET} is missing; run tools/render_thumbnails.py"
    probe = compat.open_in_plinth_studio(TYPES_SHEET, blender=blender_binary())
    assert probe["render_engine"] == "CYCLES", probe["render_engine"]
    assert probe["warnings"] == [], probe["warnings"]
    object_types = dict(probe["objects"])
    for label in TYPE_LABELS:
        assert object_types.get(f"Type Ball {label}") == "MESH", (label, object_types)
        assert probe["inspector_headings"][f"Type Ball {label}"] == f"Part: Type Ball {label}"
    for label in ("Plastic", "Brushed metal", "Emissive"):
        assert probe["finish_labels"][f"Type {label}"] == f"Type {label}", probe["finish_labels"]
    assert probe["scene_tree_objects"].count("Type Ball Glass") == 1

    scan = compat.scan_python_drivers(TYPES_SHEET, blender=blender_binary())
    assert scan["python_drivers"] == [], scan
    assert scan["driver_count"] == 0, scan
    ordinary = compat.ordinary_snapshot(TYPES_SHEET, blender=blender_binary())
    assert ordinary["drivers"] == [], ordinary["drivers"]
    for image in ordinary["images"]:
        if image["source"] != "FILE":
            continue
        assert image["packed"] is True, image
    # The fixture is a Plinth project: its optional `plinth` metadata (schema version) is
    # readable by stock Blender and survives a stock open/save (checked below).
    stock_system = compat.plinth_system_property_check(TYPES_SHEET, blender=blender_binary())
    assert stock_system["any_plinth"] is True, stock_system
    with_metadata = [
        info for info in stock_system["scenes"].values() if info["has_plinth_system_property"]
    ]
    assert len(with_metadata) == 1, stock_system
    assert "schema_version" in with_metadata[0]["plinth_property_keys"], stock_system

    metrics = compat.render_compare(
        TYPES_SHEET,
        TYPES_SHEET,
        a_runner="stock",
        b_runner="plinth_studio",
        blender=blender_binary(),
    )
    _render_metrics("finish types sheet stock vs Plinth Studio", metrics)
    compat.assert_render_match(metrics)

    metadata = compat.metadata_survives(TYPES_SHEET, blender=blender_binary())
    assert metadata["metadata"]["schema_version"] >= 1, metadata["metadata"]
    print(
        "[finishes] finish_types_sheet.blend: 12 type balls, packed studio HDRI, no Python "
        "drivers, Plinth metadata survives stock, stock and Studio renders match"
    )
