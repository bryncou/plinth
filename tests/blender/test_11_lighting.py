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

    # Applying a preset twice leaves one plane per ground role (shadow, reflection,
    # occlusion), each linked into its rig collection only.
    ground_once = metrics["preset_ground_once"]
    assert ground_once == {
        "ground_objects": 3,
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
        assert result["kind"] in {"solid", "gradient"}, (preset_id, result)
        assert result["max_error_255"] <= 2.0, (preset_id, result)
        assert len(result["top_corners_rgb255"]) == 3, result
        assert len(result["expected_rgb255"]) == 3, result
    assert backdrops["gradient_sweep"]["kind"] == "gradient", backdrops["gradient_sweep"]
    print(
        "[lighting] camera backdrop: max tone-mapped error "
        f"{max(item['max_error_255'] for item in backdrops.values()):.2f}/255 "
        f"({len(backdrops)} presets)"
    )


def test_backdrop_colour_change_only_changes_background() -> None:
    """Stage 05c criterion 2: recolouring the backdrop changes background pixels only."""
    metrics, _output = _run_probe()
    info = metrics["backdrop_colour_only"]
    assert info["product_pixels"] > 500, info
    assert info["product_mae_percent"] < 0.5, info
    assert info["background_change_255"] > 25.0, info
    print(
        "[lighting] backdrop colour change: background moved "
        f"{info['background_change_255']:.1f}/255, product MAE {info['product_mae_percent']:.3f}% "
        f"({info['product_pixels']} pixels)"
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
    preset_ids = sorted(looks)
    for index, first in enumerate(preset_ids):
        for second in preset_ids[index + 1 :]:
            delta = max(
                abs(looks[first][key][channel] - looks[second][key][channel])
                for key in ("top_rgb255", "bottom_rgb255")
                for channel in range(3)
            )
            assert delta > 8.0, (first, second, delta)
    print(
        f"[lighting] background luminance: Dark dramatic {dark:.3f} (< 0.10), "
        f"High-key {high:.3f} (> 0.88), Gradient sweep "
        f"{gradient['background_bottom_luma']:.3f} -> {gradient['background_top_luma']:.3f}; "
        "all six backdrops distinct"
    )


def test_ground_plane_shadows_occlusion_reflections_and_chrome_sphere() -> None:
    """Stage 05c criteria 1, 3, 4, 5: three flat planes and the Ground pixel behaviour."""
    metrics, _output = _run_probe()

    geometry = metrics["ground_geometry"]
    assert len(geometry) == 6, geometry
    for preset_id, item in geometry.items():
        assert item["planes"] == 3, (preset_id, item)
        assert item["max_vertices"] <= 4 and item["polygons"] == 1, (preset_id, item)

    shadows = metrics["ground_shadows"]
    assert shadows["region_pixels"] >= 100, shadows
    assert shadows["full_diff_255"] >= 15.0, shadows
    assert shadows["off_max_deviation_255"] <= 3.0, shadows
    assert abs(shadows["off_mean_diff_255"]) <= 3.0, shadows
    assert 3.0 <= shadows["half_diff_255"] <= shadows["full_diff_255"] - 3.0, shadows
    assert (
        0.25 * shadows["full_diff_255"]
        <= shadows["half_diff_255"]
        <= 0.75 * shadows["full_diff_255"]
    ), shadows

    occlusion = metrics["ground_occlusion"]
    assert occlusion["near_patches"] >= 10, occlusion
    assert occlusion["near_darkening_mean_255"] >= 10.0, occlusion
    assert occlusion["far_pixel_max_deviation_255"] <= 2.0, occlusion
    assert occlusion["far_patch_max_deviation_255"] <= 2.0, occlusion
    assert occlusion["far_pixels"] >= 100, occlusion

    reflections = metrics["ground_reflections"]
    assert set(reflections) == {"0.0", "1.0"}, reflections
    for occlusion_key, item in reflections.items():
        assert item["changed_pixels"] >= 200, (occlusion_key, item)
        assert item["red_green_ratio"] >= 1.2, (occlusion_key, item)
        assert item["delta_red_mean"] > 0.0, (occlusion_key, item)
        assert item["floor_pixels"] >= 500, (occlusion_key, item)
        assert item["floor_max_deviation_255"] <= 3.0, (occlusion_key, item)
        assert item["floor_mean_deviation_255"] <= 1.5, (occlusion_key, item)

    chrome = metrics["ground_chrome_sphere"]
    assert chrome["floor_reflection_pixels"] >= 100, chrome
    assert chrome["shadows_off_luma255"] >= 0.70 * 255.0, chrome
    assert (
        chrome["shadows_off_luma255"] - chrome["no_ground_luma255"] >= 0.30 * 255.0
    ), chrome
    assert abs(chrome["shadows_off_luma255"] - chrome["shadows_on_luma255"]) <= 0.05 * 255.0, chrome

    print(
        "[lighting] ground pixels: "
        f"shadow 100%={shadows['full_diff_255']:.1f}/255, 50%={shadows['half_diff_255']:.1f}, "
        f"off<={shadows['off_max_deviation_255']:.1f}; "
        f"occlusion near={occlusion['near_darkening_mean_255']:.1f}/255, "
        f"far<={occlusion['far_pixel_max_deviation_255']:.1f}; "
        f"reflections R/G={reflections['0.0']['red_green_ratio']:.2f} (occlusion off) and "
        f"{reflections['1.0']['red_green_ratio']:.2f} (on), "
        f"floor<={reflections['0.0']['floor_max_deviation_255']:.1f}/255; "
        f"chrome sphere floor reflection {chrome['shadows_off_luma255']:.0f}/255 "
        f"vs {chrome['no_ground_luma255']:.0f}/255 with the ground hidden"
    )


def _run_stage05_migration(temp: Path, *, shared: bool = False) -> tuple[dict, dict]:
    suffix = "shared" if shared else "normal"
    legacy = temp / f"stage05_legacy_{suffix}.blend"
    fixture_args = [legacy] if not shared else [legacy, "gradient_sweep", "shared"]
    fixture_result = compat.run_plinth(
        None,
        "plinth_stage05_legacy_fixture.py",
        *fixture_args,
        blender=blender_binary(),
    )
    fixture_output = (fixture_result.stdout or "") + "\n" + (fixture_result.stderr or "")
    assert "Traceback" not in fixture_output, fixture_output
    fixture = compat.parse_json(fixture_result)
    resaved = temp / f"stage05_migrated_{suffix}.blend"
    probe_result = compat.run_plinth(
        None,
        "plinth_stage05_migration_probe.py",
        legacy,
        resaved,
        blender=blender_binary(),
    )
    probe_output = (probe_result.stdout or "") + "\n" + (probe_result.stderr or "")
    assert "Traceback" not in probe_output, probe_output
    assert resaved.is_file(), resaved
    return fixture, compat.parse_json(probe_result)


def _assert_designed_gradient_kept(fixture: dict, state: dict) -> None:
    gradient = state["designed_gradient"]
    assert gradient is not None and len(gradient) == 2, state
    for element, expected in zip(
        gradient,
        (fixture["camera_backdrop_colour"], fixture["camera_backdrop_top"]),
        strict=True,
    ):
        for channel in range(3):
            assert abs(element[channel] - expected[channel]) < 1.0e-4, (element, expected)


def test_stage05_file_migrates_once_and_has_no_cyclorama() -> None:
    """Stage 05c criterion 7: a Stage 05 file migrates once and drops the Cyclorama mesh."""
    temp = Path(tempfile.mkdtemp(prefix="plinth-stage05c-migration-"))
    try:
        fixture, probe = _run_stage05_migration(temp)
        assert fixture["schema_version"] == 1, fixture
        assert fixture["cyclorama_mesh"] is True, fixture
        assert fixture["cyclorama_vertices"] > 4, fixture
        assert fixture["preset_id"] == "gradient_sweep", fixture

        opened = probe["after_open"]
        assert opened["schema_version"] == 2, opened
        assert opened["cyclorama_mesh"] is False, opened
        assert opened["cyclorama_object"] is False, opened
        assert opened["legacy_ground_object"] is False, opened
        assert opened["legacy_ground_material"] is False, opened
        assert [item["role"] for item in opened["grounds"]] == [
            "occlusion",
            "reflection",
            "shadow",
        ], opened["grounds"]
        for item in opened["grounds"]:
            assert item["vertices"] == 4 and item["polygons"] == 1, item
            assert item["materials"], item
        by_role = {item["role"]: item for item in opened["grounds"]}
        assert by_role["shadow"]["shadow_catcher"] is True, by_role
        assert by_role["reflection"]["shadow_catcher"] is False, by_role
        assert by_role["occlusion"]["shadow_catcher"] is False, by_role
        spec = opened["ground_spec"]
        assert spec["shadows"] is True and spec["occlusion"] is True, spec
        assert abs(spec["shadow_strength"] - 0.75) < 1.0e-3, spec
        assert abs(spec["roughness"] - 0.25) < 1.0e-3, spec
        assert abs(spec["reflections"] - 0.5) < 1.0e-3, spec
        assert opened["world_mask"] is True and opened["world_mask_linked"] is True, opened
        _assert_designed_gradient_kept(fixture, opened)
        assert opened["warnings"] == [], opened["warnings"]

        assert probe["repeat_result"]["migrated"] is False, probe["repeat_result"]
        after_repeat = probe["after_repeat"]
        assert after_repeat["grounds"] == opened["grounds"], after_repeat
        reopened = probe["after_reopen"]
        assert reopened["schema_version"] == 2, reopened
        assert reopened["cyclorama_mesh"] is False, reopened
        assert reopened["grounds"] == opened["grounds"], (reopened["grounds"], opened["grounds"])
        assert reopened["world_mask"] is True and reopened["world_mask_linked"] is True, reopened
        _assert_designed_gradient_kept(fixture, reopened)
        assert reopened["warnings"] == [], reopened["warnings"]
        assert probe["repeat_reopen"]["migrated"] is False, probe["repeat_reopen"]
        print(
            "[lighting] Stage 05 migration: Cyclorama removed, three flat planes built, "
            "gradient backdrop and old ground settings kept; second open and repeat are no-ops"
        )
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def test_stage05_migration_keeps_cyc_mesh_that_a_stock_object_uses() -> None:
    """Stage 05c A1: the Cyclorama mesh is deleted only when the rig alone used it."""
    temp = Path(tempfile.mkdtemp(prefix="plinth-stage05c-shared-"))
    try:
        fixture, probe = _run_stage05_migration(temp, shared=True)
        assert fixture["shared"] is True and fixture["cyclorama_mesh"] is True, fixture
        opened = probe["after_open"]
        assert opened["schema_version"] == 2, opened
        assert opened["cyclorama_object"] is False, opened
        assert opened["stock_holder"] is True, opened
        assert opened["cyclorama_mesh"] is True, opened
        assert opened["legacy_ground_object"] is False, opened
        assert len(opened["grounds"]) == 3, opened["grounds"]
        assert opened["world_mask"] is True and opened["world_mask_linked"] is True, opened
        _assert_designed_gradient_kept(fixture, opened)
        assert probe["repeat_result"]["migrated"] is False, probe["repeat_result"]
        print(
            "[lighting] Stage 05 migration: shared Cyclorama mesh kept for the stock object; "
            "rig objects replaced"
        )
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def test_lighting_rig_is_native_and_renders_the_same_in_stock_blender() -> None:
    """Criterion 8: a Plinth studio rig is ordinary Blender data and renders the same in stock.

    Plinth applies the Glossy product preset to a generated sphere, places highlights twice and
    saves a plain .blend. Stock Blender 5.2 (no Plinth installed) opens it with no missing data
    or drivers, sees the same lights, light groups, packed Backdrop world (with the floor
    reflection mask), the three flat Ground planes (shadow catcher + camera-only overlays),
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
        assert built["ground"]["present"] and built["ground"]["shadow_catcher"] is True
        assert built["ground"]["materials"], built["ground"]
        assert built["world_mask"] is True, built
        grounds = built["grounds"]
        assert [item["role"] for item in grounds] == ["occlusion", "reflection", "shadow"]
        for item in grounds:
            assert item["vertices"] <= 4 and item["polygons"] == 1, item
            assert item["hide_render"] is False, item
            assert item["materials"], item
        by_role = {item["role"]: item for item in grounds}
        assert by_role["shadow"]["shadow_catcher"] is True
        assert by_role["reflection"]["shadow_catcher"] is False
        assert by_role["occlusion"]["shadow_catcher"] is False
        assert by_role["shadow"]["visible_camera"] is True
        for role in ("reflection", "occlusion"):
            assert by_role[role]["visible_camera"] is True
            assert by_role[role]["visible_diffuse"] is False
            assert by_role[role]["visible_glossy"] is False
            assert by_role[role]["visible_transmission"] is False
            assert by_role[role]["visible_volume_scatter"] is False
            assert by_role[role]["visible_shadow"] is False
        assert "Plinth Ground Emission" in by_role["shadow"]["material_nodes"]
        assert "Plinth Shadow Lift" in by_role["shadow"]["material_nodes"]
        assert "Plinth Ground Glossy" in by_role["reflection"]["material_nodes"]
        assert "Plinth Ground AO" in by_role["occlusion"]["material_nodes"]
        assert "Plinth Occlusion Strength" in by_role["occlusion"]["material_nodes"]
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
        # Stage 05c: applying a preset creates the Studio Free Camera even when a
        # camera already exists, so the stock file has both cameras.
        assert stock["cameras"] == ["Compat Camera", "Free Camera"], stock["cameras"]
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
        assert stock["world_mask"] is True, stock
        assert stock["grounds"] == built["grounds"], (stock["grounds"], built["grounds"])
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
