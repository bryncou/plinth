# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 05b backend subset: Image controls, Plinth Image and rounded edges."""

from __future__ import annotations

import importlib
import json
import shutil
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

from bl_helpers import (
    blender_binary,
    extension_module,
    repo_root,
    run_blender_script,
    scripts_dir,
)

_TESTS_DIR = str(repo_root() / "tests")
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

from compat import harness as compat  # noqa: E402


@lru_cache(maxsize=1)
def _run_probe() -> tuple[dict, str]:
    script = scripts_dir() / "probe_stage05b.py"
    result = run_blender_script(
        script, extension_module(), str(repo_root()), timeout=1800
    )
    output = (result.stdout or "") + "\n" + (result.stderr or "")
    assert result.returncode == 0, f"stage 05b probe exited {result.returncode}\n{output}"
    assert "STAGE05B_PROBE_OK" in output, output
    assert "Traceback" not in output, output
    metrics: dict = {}
    for line in output.splitlines():
        if line.startswith("STAGE05B_METRICS "):
            metrics = json.loads(line[len("STAGE05B_METRICS ") :])
    assert metrics, output
    return metrics, output


def test_image_controls_curves_response_and_plinth_image() -> None:
    """Curve shortcuts, response curves and every Plinth Image control move their measure.

    probe_stage05b.py drives a headless 64x64 Cycles render before/after each control:
    - Midtones +1/-1 raise/lower mean luminance; reset restores identical pixels (max diff 0)
    - response Low/High maps to the AgX and Standard/Khronos looks, and to curve presets on
      ACES 1.3 (a view transform with no contrast looks); high contrast raises luma std
    - Plinth Image is chained between the LightMix result (Keep alpha) and Composite, with a
      real Noisy Image link from Render Layers, is idempotent and built from built-in nodes
    - Contrast raises/lowers luma std; Saturation raises/lowers chroma; Vibrance moves pale
      colours more than vivid; Denoise blend mixes the raw Noisy Image pass; Bloom adds
      energy to dark pixels; each section's off switch is a pixel-identical bypass
    - operators write the same controls with UNDO declared; no drivers exist anywhere
    """
    metrics, output = _run_probe()
    for line in output.splitlines():
        if line.startswith("STAGE05B_") and not line.startswith("STAGE05B_METRICS"):
            print(f"[stage05b] {line}")

    assert metrics["operators"] == [
        "curve_shortcut_set",
        "curve_shortcut_reset",
        "response_curve_set",
        "image_set_control",
        "image_reset",
        "round_set",
        "round_quality",
        "round_toggle",
    ], metrics["operators"]

    curves = metrics["curves"]
    assert curves["midtones_plus_luma"] > curves["base_luma"] + 0.005, curves
    assert curves["midtones_minus_luma"] < curves["base_luma"] - 0.005, curves
    assert curves["reset_max_diff"] <= 2.0, curves

    response = metrics["response_curve"]
    assert response["looks"] == {
        "AgX": "AgX - Low Contrast",
        "Standard": "Low Contrast",
        "Khronos PBR Neutral": "Low Contrast",
    }, response
    assert response["look_high_std"] > response["look_low_std"] * 1.05, response
    assert response["curve_high_std"] > response["curve_low_std"] * 1.2, response

    wiring = metrics["wiring"]
    for name in (
        "Render Layers",
        "Add Fill",
        "Add Top",
        "Add Backdrop",
        "Keep alpha",
        "LightMix passes",
        "Plinth Image",
        "Composite",
    ):
        assert name in wiring["lightmix_nodes"], wiring["lightmix_nodes"]
    assert wiring["group_inputs"] == [
        "Image",
        "Noisy Image",
        "Contrast",
        "Contrast on",
        "Saturation",
        "Saturation on",
        "Vibrance",
        "Vibrance on",
        "Denoise blend",
        "Denoise on",
        "Bloom intensity",
        "Bloom radius",
        "Bloom threshold",
        "Bloom on",
        "Vignette strength",
        "Vignette size",
        "Vignette on",
        "Chromatic aberration",
        "Chromatic aberration on",
    ], wiring["group_inputs"]
    assert wiring["group_nodes"] >= 30 and wiring["group_links"] >= 40, wiring

    renders = metrics["image_renders"]
    assert renders["identity_max_diff"] == 0.0, renders
    contrast = renders["contrast"]
    assert contrast["plus_std"] > contrast["base_std"] * 1.15, contrast
    assert contrast["minus_std"] < contrast["base_std"] * 0.9, contrast
    saturation = renders["saturation"]
    assert saturation["plus_chroma"] > saturation["base_chroma"] * 1.2, saturation
    assert saturation["minus_chroma"] < saturation["base_chroma"] * 0.5, saturation
    vibrance = renders["vibrance"]
    assert vibrance["right_gain"] > 0.15, vibrance
    assert vibrance["left_gain"] > 0.0, vibrance
    assert vibrance["right_gain"] > vibrance["left_gain"] * 2.0, vibrance
    denoise = renders["denoise"]
    assert denoise["raw_vs_denoised_mae"] > 0.005, denoise
    assert 0.0005 < denoise["half_vs_denoised_mae"] < denoise["raw_vs_denoised_mae"], denoise
    assert denoise["raw_vs_denoised_changed"] > 100, denoise
    bloom = renders["bloom"]
    assert bloom["dark_mean_bloom"] > bloom["dark_mean_base"] + 0.01, bloom
    assert bloom["energy_gain"] > 0.01, bloom
    assert bloom["changed_pixels"] > 200, bloom
    print(
        "[stage05b] image controls: contrast std "
        f"{contrast['base_std']:.4f} -> {contrast['plus_std']:.4f}/{contrast['minus_std']:.4f}, "
        f"saturation chroma {saturation['base_chroma']:.3f} -> "
        f"{saturation['plus_chroma']:.3f}/{saturation['minus_chroma']:.3f}, vibrance gains "
        f"{vibrance['left_gain']:.3f} vivid vs {vibrance['right_gain']:.3f} pale, "
        f"denoise MAE {denoise['raw_vs_denoised_mae']:.4f}, "
        f"bloom energy +{bloom['energy_gain']:.4f}"
    )


def test_rounded_edges_highlight_band_shared_material_and_removal() -> None:
    """A 20 mm cube at 1 mm shows a highlight band; shared materials honour per-part radii.

    - vertex, polygon and triangle counts are unchanged (8 verts / 6 quads / 12 tris)
    - Attribute(Object, plinth_round_m) -> Factor -> Bevel Radius, bump -> Bevel Normal ->
      BSDF Normal, with the node inserted once (idempotent) and samples 4/8/16
    - pixel band around projected cube edges changes at 1 mm, with the outside band unchanged
    - two cubes sharing one material: A at 1 mm changes only A's band, B at 4 mm changes only
      B's band (more pixels than 1 mm), so radii are read per object by the Attribute node
    - turning off every user removes both nodes and restores the original Bump -> BSDF link
    - operators set radius/quality/toggle; the Plinth finish-type group is supported; a
      material with no BSDF Normal is left alone; no drivers exist
    """
    metrics, _output = _run_probe()
    rounded = metrics["rounded_edges"]
    assert rounded["mesh_counts"]["before"] == rounded["mesh_counts"]["after"], rounded
    assert rounded["mesh_counts"]["after"] == {
        "a": [8, 6, 12],
        "b": [8, 6, 12],
    }, rounded
    assert rounded["band_pixels"] > 150, rounded
    assert rounded["band_mae_0_vs_1mm_255"] >= 1.5, rounded
    assert rounded["band_max_0_vs_1mm_255"] >= 8.0, rounded
    # A blown-out cube only flickers along its outline (229 px); lit edges change along their
    # whole length.
    assert rounded["band_changed_0_vs_1mm"] >= 600, rounded
    assert rounded["outside_band_mae_255"] <= rounded["band_mae_0_vs_1mm_255"] * 0.25, rounded
    assert rounded["shared_a_band_mae_255"] >= 1.5, rounded
    assert (
        rounded["shared_a_untouched_b_band_mae_255"]
        <= rounded["shared_a_band_mae_255"] * 0.3
    ), rounded
    assert rounded["shared_b_band_changed_4mm"] > rounded["band_changed_0_vs_1mm"] * 1.3, rounded
    assert rounded["shared_b_vs_a_change"] > 3.0, rounded
    assert rounded["quality_samples"] == {"draft": 4, "standard": 8, "high": 16}, rounded
    assert rounded["removed_restores_links"] is True, rounded
    assert rounded["finish_group_node_removed"] is True, rounded
    assert set(rounded["minimum_angle_change_255"]) == {"0", "30", "80"}, rounded
    assert rounded["nodes_after"] == [
        "Bump",
        "Material Output",
        "Noise Texture",
        "Principled BSDF",
    ], rounded
    print(
        "[stage05b] rounded edges: 0 vs 1 mm band MAE "
        f"{rounded['band_mae_0_vs_1mm_255']:.3f}/255 (max "
        f"{rounded['band_max_0_vs_1mm_255']:.0f}/255, {rounded['band_changed_0_vs_1mm']} px), "
        f"outside {rounded['outside_band_mae_255']:.4f}/255; shared material A band "
        f"{rounded['shared_a_band_mae_255']:.3f} vs untouched B "
        f"{rounded['shared_a_untouched_b_band_mae_255']:.4f}; B 4 mm changes "
        f"{rounded['shared_b_band_changed_4mm']} px"
    )


def test_stage05b_is_native_and_renders_the_same_in_stock_blender() -> None:
    """Criterion 4: no Python at render time; stock Blender renders the same pixels.

    Plinth saves a scene with two 20 mm cubes sharing one material (1 mm High, 3 mm Standard),
    Plinth Image controls on all five sections, AgX + AgX - High Contrast and five curve
    shortcut points. Stock Blender (no Plinth installed) sees the same native compositor
    tree, node group inputs, material Attribute/Bevel chain, object properties, curve
    mapping and look, has no missing data and no drivers, and its render matches (MAE <= 0.5%).
    A compositor-off copy renders measurably differently, proving the compat render ran the
    Plinth Image compositor group.
    """
    temp = Path(tempfile.mkdtemp(prefix="plinth-stage05b-compat-"))
    try:
        fixture = temp / "stage05b.blend"
        built_result = compat.run_plinth(
            None, "plinth_stage05b_fixture.py", fixture, blender=blender_binary()
        )
        built_output = (built_result.stdout or "") + "\n" + (built_result.stderr or "")
        assert "Traceback" not in built_output, built_output
        built = compat.parse_json(built_result)
        assert fixture.is_file(), fixture
        assert built["drivers"] == [], built["drivers"]

        compositor = built["compositor"]
        assert compositor["tree"] == "PLINTH Image", compositor
        assert compositor["node_group_type"] == "CompositorNodeTree", compositor
        assert compositor["group_node"] == "Plinth Image", compositor
        assert compositor["group_tree"] == "Plinth Image", compositor
        assert compositor["group_tree_type"] == "CompositorNodeTree", compositor
        for name in ("Render Layers", "Plinth Image", "Composite"):
            assert name in compositor["nodes"], compositor["nodes"]
        allowed = ("CompositorNode", "ShaderNode", "NodeGroupInput", "NodeGroupOutput")
        assert all(
            bl_idname.startswith(allowed) for bl_idname in compositor["group_node_types"]
        ), compositor["group_node_types"]
        expected_controls = {
            "Contrast": 0.6,
            "Contrast on": 1.0,
            "Saturation": 0.5,
            "Saturation on": 1.0,
            "Vibrance": 0.4,
            "Vibrance on": 1.0,
            "Denoise blend": 0.25,
            "Denoise on": 1.0,
            "Bloom intensity": 1.0,
            "Bloom radius": 0.6,
            "Bloom threshold": 0.8,
            "Bloom on": 1.0,
        }
        settings = compositor["group_settings"]
        for key, value in expected_controls.items():
            assert abs(settings[key] - value) < 1e-6, (key, settings)
        interface = {
            (item[0], item[1]): item[2] for item in compositor["group_interface"]
        }
        assert interface[("Image", "INPUT")] == "NodeSocketColor"
        assert interface[("Noisy Image", "INPUT")] == "NodeSocketColor"
        assert interface[("Image", "OUTPUT")] == "NodeSocketColor"
        for label in expected_controls:
            assert interface[(label, "INPUT")] == "NodeSocketFloat", label

        material = built["material"]
        assert material["name"] == "Compat Shared"
        assert material["bevel"] == {"samples": 16, "type": "ShaderNodeBevel"}, material
        assert material["attribute"] == {"type": "OBJECT", "name": "plinth_round_m"}, (
            material
        )
        for link in (
            ["Compat Bump", "Normal", "Plinth Rounded Edges", "Normal"],
            ["Plinth Rounded Edges", "Normal", "Plinth Rounded Edges Mix", "B"],
            ["Compat Bump", "Normal", "Plinth Rounded Edges Mix", "A"],
            ["Plinth Rounded Edges Mix", "Result", "Principled BSDF", "Normal"],
            ["Plinth Rounded Edges Angle", "Keep", "Plinth Rounded Edges Mix", "Factor"],
            ["Plinth Rounded Edges Radius", "Factor", "Plinth Rounded Edges", "Radius"],
            ["Compat Bump Noise", "Factor", "Compat Bump", "Height"],
        ):
            assert link in material["links"], (link, material["links"])

        objects = built["objects"]
        assert set(objects) == {"Compat Cube A", "Compat Cube B"}, objects
        cube_a = objects["Compat Cube A"]
        cube_b = objects["Compat Cube B"]
        for cube in (cube_a, cube_b):
            assert cube["mesh_counts"] == {"vertices": 8, "polygons": 6}, cube
        for cube, mm, metres, quality in (
            (cube_a, 1.0, 0.001, "high"),
            (cube_b, 3.0, 0.003, "standard"),
        ):
            props = cube["properties"]
            assert abs(props["plinth_round_mm"] - mm) < 1e-9, props
            assert abs(props["plinth_round_m"] - metres) < 1e-12, props
            assert props["plinth_round_quality"] == quality, props

        view = built["view"]
        assert view["transform"] == "AgX" and view["look"] == "AgX - High Contrast", view
        assert view["response"] == "high_contrast", view
        assert view["use_curve_mapping"] is True, view
        image_core = importlib.import_module(f"{extension_module()}.core.image_rig")
        expected_points = image_core.shortcut_points({"shadows": -0.3, "highlights": 0.3})
        assert image_core.points_close(
            [tuple(point) for point in view["curve_points"]], expected_points
        ), view["curve_points"]
        assert built["render"]["use_compositing"] is True, built["render"]
        # CPU compositor: the GPU compositor crashes headless stock Blender on Windows CI.
        assert built["render"]["compositor_device"] == "CPU", built["render"]

        stock_result = compat.run_stock(
            fixture, "stock_stage05b_check.py", blender=blender_binary()
        )
        stock_output = (stock_result.stdout or "") + "\n" + (stock_result.stderr or "")
        assert "Traceback" not in stock_output, stock_output
        stock = compat.parse_json(stock_result)
        assert stock["plinth_loaded"] is False, stock["plinth_loaded"]
        assert stock["missing"] == {"libraries": [], "images": [], "node_groups": []}, stock[
            "missing"
        ]
        assert stock["drivers"] == [], stock["drivers"]
        for key in (
            "tree",
            "node_group_type",
            "nodes",
            "links",
            "group_node",
            "group_tree",
            "group_tree_type",
            "group_nodes",
            "group_node_types",
            "group_settings",
            "group_interface",
        ):
            assert stock["compositor"][key] == compositor[key], (
                key,
                stock["compositor"],
                compositor,
            )
        assert stock["compositor"]["render_layers_has_noisy"] is True, stock["compositor"]
        assert stock["material"] == material, (stock["material"], material)
        assert set(stock["objects"]) == set(objects), stock["objects"]
        for name in objects:
            assert stock["objects"][name]["properties"] == objects[name]["properties"]
            assert stock["objects"][name]["mesh_counts"] == objects[name]["mesh_counts"]
            assert stock["objects"][name]["shares_material"] is True, name
        for key in ("transform", "look", "use_curve_mapping", "curve_points"):
            assert stock["view"][key] == view[key], (key, stock["view"], view)
        assert stock["render"]["use_compositing"] is True, stock["render"]
        assert stock["render"]["compositor_device"] == "CPU", stock["render"]
        assert stock["denoising_store_passes"] is True, stock["denoising_store_passes"]

        renders = temp / "renders"
        metrics = compat.render_compare(
            fixture,
            fixture,
            a_runner="stock",
            b_runner="plinth",
            blender=blender_binary(),
            out_dir=renders,
        )
        compat.assert_render_match(metrics)
        assert metrics["mae"] <= 0.005, metrics

        # Disabling the compositor must change the compat render's pixels.
        nocomp = temp / "stage05b_nocomp.blend"
        nocomp_result = compat.run_stock(
            fixture, "stock_stage05b_nocomp.py", nocomp, blender=blender_binary()
        )
        nocomp_output = (nocomp_result.stdout or "") + "\n" + (nocomp_result.stderr or "")
        assert "Traceback" not in nocomp_output, nocomp_output
        nocomp_payload = compat.parse_json(nocomp_result)
        assert nocomp_payload["use_compositing"] is False, nocomp_payload
        off_png = temp / "render_nocomp.png"
        compat.run_stock(nocomp, "render_scene.py", off_png, blender=blender_binary())
        active = compat.compare_pngs(metrics["render_a"], off_png)
        assert active["mae"] > 0.002, active
        print(
            "[stage05b] stock compat: Plinth Image + curve mapping + look + rounded edges are "
            f"native data; MAE={metrics['mae_percent']:.4f}% "
            f"p99={metrics['p99_percent']:.4f}%, compositor-off diff "
            f"{active['mae_percent']:.2f}% proves the compositor ran"
        )
    finally:
        shutil.rmtree(temp, ignore_errors=True)