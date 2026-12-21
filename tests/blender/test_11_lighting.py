# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 05 Lighting studio: preset assets, auto-scale, ground alpha, LightMix, Place Highlight."""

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
    script = scripts_dir() / "probe_lighting.py"
    result = run_blender_script(
        script, extension_module(), str(repo_root()), timeout=1200
    )
    output = (result.stdout or "") + "\n" + (result.stderr or "")
    assert result.returncode == 0, f"lighting probe exited {result.returncode}\n{output}"
    assert "LIGHTING_PROBE_OK" in output, output
    assert "Traceback" not in output, output
    metrics: dict = {}
    for line in output.splitlines():
        if line.startswith("LIGHTING_METRICS "):
            metrics = json.loads(line[len("LIGHTING_METRICS ") :])
    assert metrics, output
    return metrics, output


def test_lighting_probe_assets_apply_scale_ground_lightmix_tone_highlight() -> None:
    """One headless probe run covers every Stage 05 Lighting studio acceptance criterion.

    - 6 collection assets in lighting.blend with catalogs, descriptions, previews, thumbnails
    - dropping a preset replaces the rig in one undo-declared step and auto-scales to the
      model bounding box (2 m chair vs 30 mm earbud: distance x66.7, energy x4444)
    - transparent ground: background alpha 0, semi-transparent shadow, opaque object
    - LightMix compositor re-mix within 1 % of a direct render; -1 EV on Fill halves the Fill
      pass while the other passes stay put
    - exposure / white balance / view transform operators and the Lights / Scene Inspector keys
    - Place Highlight lands the specular peak at the clicked pixel, using interpolated normals
    """
    metrics, output = _run_probe()
    for line in output.splitlines():
        if line.startswith("LIGHTING_") and not line.startswith("LIGHTING_METRICS"):
            print(f"[lighting] {line}")

    assets = metrics["assets"]
    assert assets == {
        "presets": 6,
        "collection_assets": 6,
        "previews": 6,
        "thumbnails": 6,
    }, assets

    autoscale = metrics["autoscale"]
    assert abs(autoscale["distance_ratio"] - 66.67) < 1.0, autoscale
    assert abs(autoscale["energy_ratio"] - autoscale["expected_energy_ratio"]) / autoscale[
        "expected_energy_ratio"
    ] < 0.01, autoscale
    assert metrics["undo"] in {"declared-undo", "restored-clean-white"}, metrics["undo"]

    # Applying a preset twice leaves one Ground, linked into its rig collection only.
    ground_once = metrics["preset_ground_once"]
    assert ground_once == {
        "ground_objects": 1,
        "clean_white_links": ["Clean white"],
        "soft_grey_links": ["Soft grey"],
    }, ground_once

    alpha = metrics["ground_alpha"]
    assert alpha["corner_alpha"] == [0.0, 0.0], alpha
    assert alpha["transparent_pixels"] > 0.3 * 96 * 96, alpha
    assert alpha["semi_transparent_shadow_pixels"] > 30, alpha
    assert alpha["opaque_pixels"] > 20, alpha

    lightmix = metrics["lightmix"]
    assert lightmix["remix_mean_error"] <= 0.01, lightmix
    assert len(lightmix["pass_files"]) == 4, lightmix
    ratios = lightmix["pass_mean_ratios_after_fill_minus_1ev"]
    fill = next(name for name in ratios if "Fill" in name)
    assert abs(ratios[fill] - 0.5) <= 0.03, ratios
    for name, ratio in ratios.items():
        if name != fill:
            assert abs(ratio - 1.0) <= 0.03, (name, ratios)

    gizmo = metrics["gizmo_scroll"]
    assert gizmo["gizmo_classes"] == [
        "PLINTH_GT_softbox_size",
        "PLINTH_GT_softbox_aim",
        "PLINTH_GGT_softbox",
    ], gizmo
    assert gizmo["place_highlight_toolbar"] is True and gizmo["place_highlight_modal"] is True
    assert len(gizmo["scroll_hooks"]) == 4, gizmo
    assert gizmo["keymap_items"] >= 6, gizmo
    print(
        f"[lighting] Softbox size/aim Gizmo registered; {gizmo['keymap_items']} Studio keymap "
        "items (H Place Highlight, wheel EV, Ctrl+wheel size)"
    )

    highlight = metrics["place_highlight"]
    assert highlight["sphere"]["analytic"]["max_percent"] <= 5.0, highlight
    assert highlight["sphere"]["rendered_peak"]["median_percent"] <= 2.0, highlight
    assert highlight["fillets"]["analytic"]["max_percent"] <= 5.0, highlight
    assert highlight["fillets"]["normal_vs_face_degrees"]["max"] > 0.5, highlight
    coarse = highlight["coarse_sphere"]
    assert coarse["interpolated"]["median_percent"] < coarse["face_normal_baseline"][
        "median_percent"
    ] * 0.6, coarse
    print(
        "[lighting] place highlight: sphere rendered peak "
        f"{highlight['sphere']['rendered_peak']['median_percent']:.2f}% median, coarse sphere "
        f"{coarse['interpolated']['median_percent']:.2f}% interpolated vs "
        f"{coarse['face_normal_baseline']['median_percent']:.2f}% face-normal baseline"
    )


def test_camera_sees_the_designed_backdrop_not_the_hdri() -> None:
    """The camera-ray background matches each preset's designed colour/gradient.

    probe_lighting.py::check_camera_backdrop renders the world alone (no geometry) and
    asserts that turning the HDRI strength to 0 or 50x leaves every camera pixel
    identical, that the Light Path "Is Camera Ray" mix feeds the world output, and that
    the rendered sRGB pixels match the preset's camera backdrop colour (solid) or
    screen-space vertical gradient within tolerance.
    """
    metrics, _output = _run_probe()
    backdrops = metrics["camera_backdrop"]
    assert set(backdrops) == set(metrics["ground_geometry"]), backdrops
    for preset_id, result in backdrops.items():
        if result["kind"] == "solid":
            assert result["max_srgb_error"] <= 0.03, (preset_id, result)
        else:
            assert result["max_srgb_error"] <= 0.06, (preset_id, result)
            assert result["bottom_luma"] - result["top_luma"] > 0.30, (preset_id, result)
    assert backdrops["gradient_sweep"]["kind"] == "gradient", backdrops["gradient_sweep"]
    print(
        "[lighting] camera backdrop: max sRGB error "
        f"{max(item['max_srgb_error'] for item in backdrops.values()):.4f}"
    )


def test_dark_dramatic_is_dark_and_high_key_is_bright() -> None:
    """Mean background luminance: Dark dramatic below a low threshold, High-key above."""
    metrics, _output = _run_probe()
    looks = metrics["preset_looks"]
    dark = looks["dark_dramatic"]["background_top_luma"]
    high = looks["high_key_ecommerce"]["background_top_luma"]
    assert dark < 0.10, looks["dark_dramatic"]
    assert high > 0.88, looks["high_key_ecommerce"]
    assert looks["glossy_product"]["background_top_luma"] < 0.10, looks["glossy_product"]
    assert looks["clean_white"]["background_top_luma"] > 0.70, looks["clean_white"]
    assert dark < looks["soft_grey"]["background_top_luma"] < high, looks
    gradient = looks["gradient_sweep"]
    assert gradient["background_bottom_luma"] - gradient["background_top_luma"] > 0.15, gradient
    print(
        f"[lighting] background luminance: Dark dramatic {dark:.3f} (< 0.10), "
        f"High-key {high:.3f} (> 0.88), Gradient sweep "
        f"{gradient['background_bottom_luma']:.3f} -> {gradient['background_top_luma']:.3f}"
    )


def test_lighting_rig_is_native_and_renders_the_same_in_stock_blender() -> None:
    """Criterion 8: a Plinth studio rig is ordinary Blender data and renders the same in stock.

    Plinth applies the Glossy product preset to a generated sphere, places highlights twice and
    saves a plain .blend. Stock Blender 5.2 (no Plinth installed) opens it with no missing data
    or drivers, sees the same lights, light groups, packed Backdrop world, Shadow Catcher ground,
    view settings and LightMix compositor node group, and its render (compositor + LightMix EXR
    passes included) matches the Plinth Studio render. Softbox EV is derived from stored Watts.
    """
    temp = Path(tempfile.mkdtemp(prefix="plinth-lighting-compat-"))
    try:
        fixture = temp / "studio_rig.blend"
        built_result = compat.run_plinth(
            None, "plinth_lighting_fixture.py", fixture, blender=blender_binary()
        )
        built_output = (built_result.stdout or "") + "\n" + (built_result.stderr or "")
        assert "Traceback" not in built_output, built_output
        built = compat.parse_json(built_result)
        assert fixture.is_file(), fixture
        assert built["preset_id"] == "glossy_product", built
        assert built["preset_name"] == "Glossy product (strip lights)", built
        assert built["rig_scale"] == 1.0, built["rig_scale"]
        lights = built["lights"]
        assert 1 <= len(lights) <= 4, lights
        core = importlib.import_module(f"{extension_module()}.core.lighting")
        preset = core.preset("glossy_product")
        assert sorted(light["lightgroup"] for light in lights) == sorted(preset.groups[:-1])
        assert "Backdrop" in built["view_layer_lightgroups"]
        for light in lights:
            assert light["type"] == "AREA", light
            assert light["shape"] in {"RECTANGLE", "DISK", "ELLIPSE"}, light
            assert light["energy"] > 0.0, light
            assert light["visible_camera"] in {True, False}, light
            # The Inspector's EV is an ordinary-power view: round trip through the core maths.
            ev = core.ev_from_energy(light["energy"], light["rig_scale"])
            assert abs(ev - light["ev"]) < 1.0e-3, (light["name"], ev, light["ev"])
            watts = core.energy_from_ev(ev, light["rig_scale"])
            assert abs(watts - light["energy"]) <= max(light["energy"] * 1.0e-3, 1.0e-5)
        placed = built["placed"]
        assert len(placed) == 2 and placed[0]["position"] != placed[1]["position"], placed
        assert placed[0]["light"] == placed[1]["light"] == lights[0]["name"], placed
        compositor = built["compositor"]
        assert compositor["node_group_type"] == "CompositorNodeTree", compositor
        assert compositor["tree"] == "PLINTH LightMix", compositor
        assert "LightMix passes" in compositor["nodes"], compositor
        assert len(compositor["writer_items"]) == len(preset.groups), compositor
        world = built["world"]
        assert world["lightgroup"] == "Backdrop", world
        assert world["backdrop"] == preset.backdrop and world["backdrop_flag"] is True, world
        assert abs(core.backdrop_ev(world["strength"]) - world["backdrop_ev"]) < 1.0e-3, world
        packed = [image for image in built["images"] if image["packed"]]
        assert len(packed) == 1 and packed[0]["source"] == "FILE", built["images"]
        assert built["ground"]["present"] and built["ground"]["shadow_catcher"] is False
        assert built["ground"]["materials"], built["ground"]
        assert built["view"]["transform"] == "Khronos PBR Neutral", built["view"]
        assert built["view"]["white_balance"] is True, built["view"]
        assert built["view"]["temperature"] == 6500.0, built["view"]

        stock_result = compat.run_stock(
            fixture, "stock_lighting_check.py", blender=blender_binary()
        )
        stock_output = (stock_result.stdout or "") + "\n" + (stock_result.stderr or "")
        assert "Traceback" not in stock_output, stock_output
        stock = compat.parse_json(stock_result)
        assert stock["plinth_loaded"] is False, stock["plinth_loaded"]
        assert stock["missing"] == {"libraries": [], "images": [], "node_groups": []}, stock
        assert stock["drivers"] == [], stock["drivers"]
        assert stock["cameras"] == ["Compat Camera"], stock["cameras"]
        for key in ("tree", "node_group_type", "nodes", "links", "writer_items"):
            assert stock["compositor"][key] == compositor[key], (
                key,
                stock["compositor"],
                compositor,
            )
        assert stock["compositor"]["compositor_nodes"] >= 3, stock["compositor"]
        assert stock["view_layer_lightgroups"] == built["view_layer_lightgroups"]
        stock_world = stock["world"]
        assert stock_world["name"] == world["name"] and stock_world["lightgroup"] == "Backdrop"
        assert stock_world["backdrop"] == world["backdrop"]
        assert abs(stock_world["strength"] - world["strength"]) < 1.0e-6
        assert abs(stock_world["backdrop_ev"] - world["backdrop_ev"]) < 1.0e-4
        assert stock_world["images"] and all(image["packed"] for image in stock_world["images"])
        ground = stock["ground"]
        for key in ("present", "shadow_catcher", "location_z", "materials"):
            assert ground[key] == built["ground"][key], (key, ground, built["ground"])
        assert ground["hide_render"] is False
        stock_lights = {light["name"]: light for light in stock["lights"]}
        built_lights = {light["name"]: light for light in lights}
        assert sorted(stock_lights) == sorted(built_lights), (stock_lights, built_lights)
        for name, built_light in built_lights.items():
            stock_light = stock_lights[name]
            for key in (
                "type",
                "shape",
                "energy",
                "size",
                "size_y",
                "kelvin",
                "spread_deg",
                "visible_camera",
                "lightgroup",
            ):
                assert stock_light[key] == built_light[key], (name, key, stock_light, built_light)
            assert stock_light["visible_glossy"] is True
            assert stock_light["hide_render"] is False
        for key in ("transform", "look", "exposure", "white_balance", "temperature"):
            assert stock["view"][key] == built["view"][key], (key, stock["view"], built["view"])
        assert stock["render"]["use_compositing"] is True, stock["render"]

        renders = temp / "renders"
        metrics = compat.render_compare(
            fixture,
            fixture,
            a_runner="stock",
            b_runner="plinth_studio",
            blender=blender_binary(),
            out_dir=renders,
        )
        compat.assert_render_match(metrics)
        passes = sorted(path.name for path in (temp / "lightmix").glob("lightmix_*.exr"))
        expected = sorted(
            f"lightmix_{item}.exr" for item in built["compositor"]["writer_items"]
        )
        assert passes == expected, (passes, expected)
        print(
            "[lighting] stock compat: native rig ("
            f"{len(lights)} area lights, {len(stock['view_layer_lightgroups'])} light groups, "
            "packed Backdrop, LightMix compositor) renders the same; "
            f"MAE={metrics['mae_percent']:.4f}% p99={metrics['p99_percent']:.4f}%, "
            f"{len(passes)} LightMix EXR passes written in stock Blender"
        )
    finally:
        shutil.rmtree(temp, ignore_errors=True)
