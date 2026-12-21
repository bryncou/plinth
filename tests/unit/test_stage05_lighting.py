# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 05 pure-Python tests: studio presets, auto-scaling, EV and Place Highlight maths."""

from __future__ import annotations

import json
import math

import pytest
from plinth.core import highlight, lighting

PRESET_IDS = (
    "clean_white",
    "soft_grey",
    "dark_dramatic",
    "gradient_sweep",
    "high_key_ecommerce",
    "glossy_product",
)


def test_six_studio_presets_with_expected_names_and_structure() -> None:
    assert lighting.preset_names() == PRESET_IDS
    names = {preset.id: preset.name for preset in lighting.PRESETS}
    assert names["clean_white"] == "Clean white"
    assert names["soft_grey"] == "Soft grey"
    assert names["dark_dramatic"] == "Dark dramatic"
    assert names["gradient_sweep"] == "Gradient sweep"
    assert names["high_key_ecommerce"] == "High-key e-commerce"
    assert names["glossy_product"] == "Glossy product (strip lights)"
    for preset in lighting.PRESETS:
        assert 1 <= len(preset.softboxes) <= 4, preset.id
        assert lighting.is_backdrop_file(preset.backdrop), preset.backdrop
        assert preset.backdrop_strength > 0.0
        assert lighting.EXPOSURE_MIN <= preset.exposure_ev <= lighting.EXPOSURE_MAX
        assert preset.category in lighting.CATEGORIES
        assert len(preset.groups) == len(preset.softboxes) + 1
        assert len(set(preset.groups)) == len(preset.groups), preset.id
        assert preset.groups[-1] == lighting.BACKDROP_GROUP
        for box in preset.softboxes:
            assert box.shape in lighting.SHAPES
            assert box.size_mm > 0.0 and box.aspect > 0.0
            assert lighting.EV_MIN <= box.brightness_ev <= lighting.EV_MAX
            assert lighting.TEMPERATURE_MIN <= box.kelvin <= lighting.TEMPERATURE_MAX
            assert lighting.SPREAD_MIN <= box.spread_deg <= lighting.SPREAD_MAX
            assert box.position != box.target
    glossy = lighting.preset("glossy_product").softboxes
    grey = lighting.preset("soft_grey").softboxes
    dramatic = lighting.preset("dark_dramatic").softboxes
    assert any(box.shape == lighting.SHAPE_STRIP for box in glossy)
    assert any(box.reflections_only for box in dramatic)
    assert any(box.shape == lighting.SHAPE_DISK for box in grey)
    # Preset Softboxes default to Reflections only (camera-invisible).
    for preset in lighting.PRESETS:
        assert all(box.reflections_only for box in preset.softboxes), preset.id
        assert len(preset.camera_backdrop_colour) == 3, preset.id
    # Script-generated cyclorama Ground for the four sweep presets; flat plane otherwise.
    for preset_id in ("clean_white", "soft_grey", "gradient_sweep", "high_key_ecommerce"):
        assert lighting.preset(preset_id).ground.cyclorama, preset_id
    for preset_id in ("dark_dramatic", "glossy_product"):
        assert not lighting.preset(preset_id).ground.cyclorama, preset_id
    sweep = lighting.preset("gradient_sweep")
    assert sweep.ground.gradient_colours is not None
    assert sweep.camera_backdrop_top is not None
    assert sweep.camera_backdrop_top != sweep.camera_backdrop_colour
    # Distinct looks: Dark dramatic near-black backdrop, High-key near-white.
    dark = lighting.preset("dark_dramatic")
    high = lighting.preset("high_key_ecommerce")
    assert max(dark.camera_backdrop_colour) < 0.01
    assert min(high.camera_backdrop_colour) > 0.9


def test_preset_summary_is_json_serialisable_and_matches_presets() -> None:
    summary = lighting.preset_summary()
    text = json.dumps(summary)
    assert json.loads(text) == summary
    assert len(summary["presets"]) == 6
    assert summary["presets"][0]["id"] == "clean_white"
    assert summary["design_size"] == lighting.DESIGN_SIZE == 0.2


def test_unknown_preset_raises_key_error() -> None:
    with pytest.raises(KeyError):
        lighting.preset("no_such_preset")


def test_rig_scale_for_earbud_speaker_and_chair() -> None:
    assert lighting.rig_scale((0.03, 0.03, 0.03)) == pytest.approx(0.15)
    assert lighting.rig_scale((0.2, 0.1, 0.08)) == pytest.approx(1.0)
    assert lighting.rig_scale((0.5, 2.0, 0.9)) == pytest.approx(10.0)
    assert lighting.rig_scale((0.0, 0.0, 0.0)) == 1.0


def test_light_distances_sizes_and_power_scale_with_the_bounding_box() -> None:
    preset = lighting.preset("clean_white")
    box = preset.softboxes[0]
    small = lighting.rig_scale((0.03, 0.03, 0.03))
    large = lighting.rig_scale((2.0, 0.6, 0.9))
    centre = (0.1, 0.2, 0.3)
    near = lighting.scaled_position(box.position, centre, small)
    far = lighting.scaled_position(box.position, centre, large)
    for axis in range(3):
        distance_near = near[axis] - centre[axis]
        distance_far = far[axis] - centre[axis]
        assert distance_far == pytest.approx(distance_near * (large / small))
    assert lighting.scaled_size_m(box, large) == pytest.approx(
        lighting.scaled_size_m(box, small) * (large / small)
    )
    assert lighting.energy_from_ev(box.brightness_ev, large) == pytest.approx(
        lighting.energy_from_ev(box.brightness_ev, small) * (large / small) ** 2
    )
    # Ground/cyclorama scales with the bounding box (12x the longest dimension),
    # staying self-similar for a 30 mm earbud and a 2 m chair.
    assert lighting.ground_plane_size_m((0.03, 0.03, 0.03)) == pytest.approx(0.36)
    assert lighting.ground_plane_size_m((2.0, 0.5, 0.9)) == pytest.approx(24.0)
    assert lighting.ground_plane_size_m((0.0, 0.0, 0.0)) == pytest.approx(2.4)
    assert lighting.ground_min_z([(0.0, 0.0, -0.1), (0.2, 0.2, 0.3)]) == pytest.approx(-0.1)


def test_bbox_extents_centre_and_dims() -> None:
    centre, dims = lighting.bbox_extents([(-0.03, 0.0, 0.0), (0.03, 0.02, 0.06)])
    assert centre == pytest.approx((0.0, 0.01, 0.03))
    assert dims == pytest.approx((0.06, 0.02, 0.06))


def test_ev_to_energy_roundtrip_and_clamps() -> None:
    for ev in (0.0, 1.5, 4.65, 8.0):
        for scale in (0.15, 1.0, 10.0):
            energy = lighting.energy_from_ev(ev, scale)
            assert energy == pytest.approx(2.0**ev * lighting.EV_REFERENCE_W * scale * scale)
            assert lighting.ev_from_energy(energy, scale) == pytest.approx(ev)
    assert lighting.clamp_ev(-5.0) == lighting.EV_MIN
    assert lighting.clamp_ev(50.0) == lighting.EV_MAX
    assert lighting.clamp_exposure(-99.0) == lighting.EXPOSURE_MIN
    assert lighting.clamp_exposure(99.0) == lighting.EXPOSURE_MAX
    assert lighting.clamp_white_balance(10.0) == lighting.WHITE_BALANCE_MIN
    assert lighting.clamp_white_balance(1e6) == lighting.WHITE_BALANCE_MAX
    assert lighting.clamp_temperature(100.0) == lighting.TEMPERATURE_MIN
    assert lighting.spread_radians(180.0) == pytest.approx(math.pi)
    assert lighting.spread_radians(500.0) == pytest.approx(math.pi)


def test_lightmix_pass_names_and_gains() -> None:
    assert lighting.pass_name("Key") == "Combined_Key"
    assert lighting.remix_gain(1.0) == pytest.approx(2.0)
    assert lighting.remix_gain(-1.0) == pytest.approx(0.5)
    assert lighting.sanitize_group_name("  ") == lighting.BACKDROP_GROUP
    assert lighting.backdrop_strength_from_ev(lighting.backdrop_ev(0.45)) == pytest.approx(0.45)


def test_catalog_lines_lighting_definition() -> None:
    lines = lighting.catalog_lines()
    assert lines == [
        f"{lighting.catalog_uuid(category)}:{lighting.catalog_path(category)}:{category}"
        for category in lighting.CATEGORIES
    ]
    from plinth.core import finishes

    text = finishes.catalog_file_text()
    assert "VERSION 1" in text
    for line in lines:
        assert line in text
    assert "Materials/Plastics" in text
    from plinth.core import catalog

    assert f"{catalog.root_uuid('Lighting')}:Lighting:Lighting" in text


def test_highlight_reflection_law_and_position() -> None:
    point = (0.0, 0.0, 0.0)
    normal = (0.0, 0.0, 1.0)
    origin = (0.3, -0.4, 0.8)
    direction = highlight.reflection_direction(point, origin, normal)
    incoming = highlight.normalize(highlight._sub(point, origin))
    assert highlight.dot(incoming, normal) == pytest.approx(-highlight.dot(direction, normal))
    expected = tuple(
        incoming[i] - 2.0 * highlight.dot(incoming, normal) * normal[i] for i in range(3)
    )
    assert direction == pytest.approx(highlight.normalize(expected))
    position = highlight.place_light_position(point, direction, 0.5)
    assert highlight.length(highlight._sub(position, point)) == pytest.approx(0.5)
    # The light sits on the mirror ray: the viewer sees its reflection at the clicked point.
    assert highlight.dot(
        highlight.normalize(highlight._sub(position, point)), direction
    ) == pytest.approx(1.0)
    # Illuminate mode points along the viewer-facing normal.
    assert highlight.illuminate_direction(point, origin, (0.0, 0.0, -1.0)) == (0.0, 0.0, 1.0)
    assert highlight.orient_normal((0.0, 0.0, -1.0), origin, point) == (0.0, 0.0, 1.0)


def test_highlight_distance_defaults_and_clamp() -> None:
    assert highlight.default_distance(0.2) == pytest.approx(0.5)
    assert highlight.default_distance(0.001) == pytest.approx(0.05)
    assert highlight.clamp_distance(10.0, 0.2) == pytest.approx(1.6)
    assert highlight.clamp_distance(0.001, 0.2) == pytest.approx(0.05)
    assert highlight.clamp_distance(0.5, 0.2) == pytest.approx(0.5)


def test_gizmo_aim_and_size_helpers() -> None:
    """Size/aim Gizmo maths: direction swings azimuth/elevation and size scale clamps."""
    for direction in ((1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.3, 0.4, 0.5), (-0.2, 0.1, -0.9)):
        unit = highlight.normalize(direction)
        azimuth, elevation = lighting.direction_angles(unit)
        rebuilt = lighting.direction_from_angles(azimuth, elevation)
        assert rebuilt == pytest.approx(unit, abs=1.0e-9), (direction, rebuilt)
    assert lighting.direction_angles((0.0, 0.0, 1.0))[1] == pytest.approx(90.0)
    # Dragging right swings the aim around +Z; dragging up raises the elevation.
    start = lighting.direction_from_angles(90.0, 0.0)
    nudged = lighting.nudge_aim_direction(start, 20.0, 0.0, degrees_per_pixel=0.5)
    az, el = lighting.direction_angles(nudged)
    assert az == pytest.approx(100.0, abs=1.0e-6)
    assert el == pytest.approx(0.0, abs=1.0e-6)
    raised = lighting.nudge_aim_direction(start, 0.0, 40.0, degrees_per_pixel=0.5)
    assert lighting.direction_angles(raised)[1] == pytest.approx(20.0, abs=1.0e-6)
    # Elevation is clamped so the aim arrow never flips through the pole.
    assert lighting.direction_from_angles(0.0, 200.0)[2] == pytest.approx(
        math.sin(math.radians(89.0))
    )
    # Size drag is a percentage of the current size, clamped to the UI range.
    assert lighting.nudge_size_mm(500.0, 20.0) == pytest.approx(550.0)
    assert lighting.nudge_size_mm(500.0, -20.0) == pytest.approx(450.0)
    assert lighting.nudge_size_mm(20.0, -1000.0) == lighting.SIZE_MM_MIN
    assert lighting.nudge_size_mm(2500.0, 10000.0) == lighting.SIZE_MM_MAX
    # The Gizmo handle scales with the model: 30 mm earbud vs 2 m chair.
    small = lighting.gizmo_scale(0.03)
    large = lighting.gizmo_scale(2.0)
    assert small > 0.0 and large == pytest.approx(small * (2.0 / 0.03))
    assert lighting.gizmo_scale(0.0) == 1.0e-4


def test_barycentric_and_blended_normals() -> None:
    a, b, c = (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)
    weights = highlight.barycentric((0.25, 0.5, 0.0), a, b, c)
    assert weights == pytest.approx((0.25, 0.25, 0.5))
    assert sum(weights) == pytest.approx(1.0)
    blended = highlight.blend_normals(
        ((0.0, 0.0, 1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)), weights
    )
    assert highlight.length(blended) == pytest.approx(1.0)
    assert blended[0] > 0.0 and blended[1] > 0.0 and blended[2] > 0.0
    face = highlight.face_normal_and_barycentric_fallback((0.2, 0.2, 0.0), a, b, c)
    assert face == pytest.approx((0.0, 0.0, 1.0))


def test_preset_contact_sheet_and_metrics_meet_acceptance() -> None:
    """Criterion 3 evidence: 6 presets x 3 product sizes, < 1 % clipped, fast CPU renders."""
    import struct

    from helpers import REPO_ROOT

    sheet = REPO_ROOT / "handback" / "img" / "STAGE-05" / "presets_sheet.png"
    report_path = REPO_ROOT / "handback" / "img" / "STAGE-05" / "presets_metrics.json"
    assert sheet.is_file(), "run tools/render_lighting.py"
    assert report_path.is_file(), "run tools/render_lighting.py"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    tile_size = int(report["tile_size"])
    assert tile_size >= 256 and int(report["samples"]) >= 64, report
    assert report.get("denoiser") == "OPENIMAGEDENOISE", report.get("denoiser")
    header = sheet.read_bytes()[:24]
    assert header[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", header[16:24])
    assert (width, height) == (3 * tile_size, 6 * (tile_size + 28)), (width, height)
    rows = report["metrics"]
    pairs = {(row["preset"], row["product"]) for row in rows}
    assert len(rows) == 18 and len(pairs) == 18, len(rows)
    assert {row["preset"] for row in rows} == set(PRESET_IDS)
    assert {row["product"] for row in rows} == {"earbud", "speaker", "chair"}
    expected_scale = {"earbud": 0.15, "speaker": 1.0, "chair": 10.0}
    for row in rows:
        label = (row["preset"], row["product"])
        assert row["clipped_fraction"] < 0.01, (label, row["clipped_fraction"])
        assert row["clipped_fraction"] >= 0.0, label
        assert row["seconds"] <= 60.0, (label, row["seconds"])
        assert row["rig_scale"] == pytest.approx(expected_scale[row["product"]]), label
        assert row["device"] == report["device"], label
        assert row["preset_name"] == lighting.preset(row["preset"]).name, label
        assert min(row["bbox_dims_m"]) > 0.0, label
        assert 0.0 <= row["background_luma"] <= 1.0, label
        assert 0.0 <= row["background_bottom_luma"] <= 1.0, label
        assert 0.0 <= row["background_clipped_fraction"] <= 1.0, label
        if row["preset"] == "dark_dramatic":
            assert row["background_luma"] < 0.10, (label, row["background_luma"])
        if row["preset"] == "glossy_product":
            assert row["background_luma"] < 0.10, (label, row["background_luma"])
        if row["preset"] == "high_key_ecommerce":
            assert row["background_luma"] > 0.88, (label, row["background_luma"])
        if row["preset"] == "clean_white":
            assert row["background_luma"] > 0.70, (label, row["background_luma"])
        if row["preset"] == "soft_grey":
            assert 0.30 < row["background_luma"] < 0.70, (label, row["background_luma"])
        if row["preset"] == "gradient_sweep":
            assert row["background_bottom_luma"] - row["background_luma"] > 0.15, (
                label,
                row["background_luma"],
                row["background_bottom_luma"],
            )
    thumbnails = REPO_ROOT / "addon" / "plinth" / "assets" / "thumbnails" / "lighting"
    for preset_id in PRESET_IDS:
        thumb = thumbnails / f"{preset_id}.png"
        assert thumb.is_file(), thumb
        thumb_width, thumb_height = struct.unpack(">II", thumb.read_bytes()[16:24])
        assert thumb_width >= 128 and thumb_height >= 128, thumb


def test_applying_a_preset_frames_the_product() -> None:
    """The post-preset viewport framing distance scales with the model's bounds."""
    assert lighting.FRAME_DISTANCE_FACTOR == pytest.approx(2.2)
    assert lighting.frame_view_distance((0.30, 0.20, 0.10)) == pytest.approx(0.66)
    assert lighting.frame_view_distance((2.0, 0.6, 0.9)) == pytest.approx(4.4)
    assert lighting.frame_view_distance((0.0, 0.0, 0.0)) == pytest.approx(2.2e-4)
    # Product fills a sensible part of a ~39.6 degree perspective view: ~63 % of view height.
    import math

    for dims in ((0.30, 0.20, 0.10), (2.0, 0.6, 0.9)):
        visible = 2.0 * lighting.frame_view_distance(dims) * math.tan(math.radians(39.6 / 2.0))
        assert 0.45 <= max(dims) / visible <= 0.75, (dims, visible)
