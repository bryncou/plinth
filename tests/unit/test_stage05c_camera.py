# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 05c Part B: pure camera maths (no Blender, no GUI)."""

from __future__ import annotations

import math
import random

import pytest
from plinth.core import camera as cam
from plinth.core import lighting


def _matrix_close(a, b, tol=1e-6):
    for row_a, row_b in zip(a, b, strict=True):
        for value_a, value_b in zip(row_a, row_b, strict=True):
            assert abs(value_a - value_b) <= tol, (a, b)


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b, strict=True))


def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b, strict=True))


def _length(v):
    return math.sqrt(_dot(v, v))


def _angle_between_degrees(a, b):
    a_len = _length(a)
    b_len = _length(b)
    cosine = max(-1.0, min(1.0, _dot(a, b) / (a_len * b_len)))
    return math.degrees(math.acos(cosine))


def _random_camera(rng):
    target = (rng.uniform(-2, 2), rng.uniform(-2, 2), rng.uniform(-1, 1.5))
    azimuth = rng.uniform(-180, 180)
    inclination = rng.uniform(-89.0, 89.0)
    twist = rng.uniform(-179.0, 179.0)
    distance = rng.uniform(0.2, 12.0)
    matrix = cam.matrix_from_spherical(target, distance, azimuth, inclination, twist)
    return matrix, distance, target, azimuth, inclination, twist


def test_spherical_matrix_round_trip_200_random_cameras() -> None:
    rng = random.Random(20260512)
    for _ in range(200):
        matrix, distance, target, azimuth, inclination, twist = _random_camera(rng)
        values = cam.spherical_from_matrix(matrix, distance)
        assert values["distance"] == pytest.approx(distance, abs=1e-9)
        assert values["azimuth"] == pytest.approx(azimuth, abs=1e-6)
        assert values["inclination"] == pytest.approx(inclination, abs=1e-6)
        assert abs(cam.wrap_angle(values["twist"] - twist)) <= 1e-6
        rebuilt = cam.matrix_from_spherical(
            target,
            values["distance"],
            values["azimuth"],
            values["inclination"],
            values["twist"],
        )
        _matrix_close(matrix, rebuilt)
        derived_target = cam.target_from_matrix(matrix, distance)
        assert _length(_sub(derived_target, target)) <= 1e-6


def test_tumble_keeps_distance_and_target_fixed() -> None:
    rng = random.Random(7)
    for _ in range(50):
        matrix, distance, target, _az, _inc, _twist = _random_camera(rng)
        delta_az = rng.uniform(-120, 120)
        delta_inc = rng.uniform(-45, 45)
        tumbled, new_distance = cam.tumble(matrix, distance, delta_az, delta_inc)
        assert abs(new_distance - distance) <= 1e-6
        new_target = cam.target_from_matrix(tumbled, new_distance)
        assert _length(_sub(new_target, target)) <= 1e-6
        moved = cam.position_from_matrix(tumbled)
        assert abs(_length(_sub(moved, new_target)) - distance) <= 1e-6
        before = cam.spherical_from_matrix(matrix, distance)
        after = cam.spherical_from_matrix(tumbled, new_distance)
        expected_inc = max(-90.0, min(90.0, before["inclination"] + delta_inc))
        assert after["inclination"] == pytest.approx(expected_inc, abs=1e-6)
        if abs(expected_inc) < 89.999:
            assert abs(
                cam.wrap_angle(after["azimuth"] - before["azimuth"] - delta_az)
            ) <= 1e-6


def test_tumble_stay_above_ground_clamps_inclination() -> None:
    matrix = cam.matrix_from_spherical((0, 0, 0), 2.0, -90.0, 20.0, 0.0)
    level, _ = cam.tumble(matrix, 2.0, 0.0, -60.0, stay_above_ground=True)
    assert cam.spherical_from_matrix(level, 2.0)["inclination"] == pytest.approx(0.0)
    below, _ = cam.tumble(matrix, 2.0, 0.0, -60.0, stay_above_ground=False)
    assert cam.spherical_from_matrix(below, 2.0)["inclination"] == pytest.approx(-40.0)


def test_pan_moves_camera_and_target_by_same_vector() -> None:
    rng = random.Random(11)
    for _ in range(20):
        matrix, distance, target, _az, _inc, _twist = _random_camera(rng)
        panned = cam.pan(matrix, 0.37, -0.21)
        old_pos = cam.position_from_matrix(matrix)
        new_pos = cam.position_from_matrix(panned)
        old_target = cam.target_from_matrix(matrix, distance)
        new_target = cam.target_from_matrix(panned, distance)
        camera_delta = _sub(new_pos, old_pos)
        target_delta = _sub(new_target, old_target)
        assert _length(_sub(camera_delta, target_delta)) <= 1e-6
        assert camera_delta != (0.0, 0.0, 0.0)
        axis = (panned[0][2], panned[1][2], panned[2][2])
        assert _dot(camera_delta, axis) == pytest.approx(0.0, abs=1e-6)
        for axis_a, axis_b in zip(
            cam.axes_from_matrix(panned), cam.axes_from_matrix(matrix), strict=True
        ):
            assert axis_a == pytest.approx(axis_b)


def test_dolly_keeps_view_direction_and_target() -> None:
    rng = random.Random(13)
    for _ in range(20):
        matrix, distance, target, _az, _inc, _twist = _random_camera(rng)
        moved, new_distance = cam.dolly(matrix, distance, 0.7)
        assert new_distance == pytest.approx(distance * 0.7)
        assert _length(
            _sub(cam.forward_from_matrix(moved), cam.forward_from_matrix(matrix))
        ) <= 1e-6
        assert _length(_sub(cam.target_from_matrix(moved, new_distance), target)) <= 1e-6
        clamped, clamped_distance = cam.dolly(matrix, distance, 0.001, min_distance=0.5)
        assert clamped_distance == pytest.approx(0.5)
        assert _length(_sub(cam.target_from_matrix(clamped, clamped_distance), target)) <= 1e-6


def test_fov_keeps_camera_position_and_clamps_focal_length() -> None:
    matrix = cam.matrix_from_spherical((0.1, -0.2, 0.05), 2.0, -45.0, 30.0, 12.0)
    position = cam.position_from_matrix(matrix)
    # The FOV step only touches the lens; nothing in it can move the camera.
    lens = 50.0
    for _ in range(10):
        lens = cam.fov_step(lens, 1.0)
    assert lens == pytest.approx(50.0 * cam.FOV_FACTOR_PER_STEP**10)
    assert cam.fov_step(295.0, 5.0) == pytest.approx(cam.LENS_MM_MAX)
    assert cam.fov_step(9.0, -5.0) == pytest.approx(cam.LENS_MM_MIN)
    assert cam.position_from_matrix(matrix) == pytest.approx(position)


def test_twist_keeps_position_and_view_direction() -> None:
    rng = random.Random(17)
    for _ in range(20):
        matrix, distance, _target, _az, _inc, twist = _random_camera(rng)
        rolled = cam.twist(matrix, distance, 25.0)
        assert _length(
            _sub(cam.position_from_matrix(rolled), cam.position_from_matrix(matrix))
        ) <= 1e-6
        assert _length(
            _sub(cam.forward_from_matrix(rolled), cam.forward_from_matrix(matrix))
        ) <= 1e-6
        assert cam.spherical_from_matrix(rolled, distance)["twist"] == pytest.approx(
            cam.wrap_angle(twist + 25.0), abs=1e-6
        )


def test_set_target_keeps_position_and_view_axis_passes_through_target() -> None:
    rng = random.Random(19)
    for _ in range(20):
        matrix, distance, _target, _az, _inc, _twist = _random_camera(rng)
        new_target = (rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-1, 1))
        aimed, new_distance = cam.set_target(matrix, distance, new_target)
        position = cam.position_from_matrix(matrix)
        assert _length(_sub(cam.position_from_matrix(aimed), position)) <= 1e-6
        to_target = _sub(new_target, position)
        assert abs(new_distance - _length(to_target)) <= 1e-6
        angle = _angle_between_degrees(cam.forward_from_matrix(aimed), to_target)
        assert angle < 0.01
        assert _length(_sub(cam.target_from_matrix(aimed, new_distance), new_target)) <= 1e-6


def test_set_position_and_keep_view_direction() -> None:
    matrix = cam.matrix_from_spherical((0.0, 0.0, 0.0), 2.0, -60.0, 25.0, 15.0)
    target = cam.target_from_matrix(matrix, 2.0)
    new_pos = (0.3, -0.4, 1.1)
    aimed, new_distance = cam.set_position(matrix, 2.0, new_pos)
    assert _length(_sub(cam.position_from_matrix(aimed), new_pos)) <= 1e-6
    assert _length(_sub(cam.target_from_matrix(aimed, new_distance), target)) <= 1e-6
    angle = _angle_between_degrees(
        cam.forward_from_matrix(aimed), _sub(target, new_pos)
    )
    assert angle < 0.01
    kept, kept_distance = cam.set_position(
        matrix, 2.0, new_pos, keep_view_direction=True
    )
    assert kept_distance == pytest.approx(2.0)
    assert _length(_sub(cam.position_from_matrix(kept), new_pos)) <= 1e-6
    assert _length(
        _sub(cam.forward_from_matrix(kept), cam.forward_from_matrix(matrix))
    ) <= 1e-6
    expected_target = tuple(
        old + (new - old_pos)
        for old, new, old_pos in zip(
            target, new_pos, cam.position_from_matrix(matrix), strict=True
        )
    )
    assert _length(_sub(cam.target_from_matrix(kept, kept_distance), expected_target)) <= 1e-6


def test_standard_views_keep_target_distance_and_lens_independent() -> None:
    matrix = cam.matrix_from_spherical((0.2, -0.3, 0.1), 1.7, 23.0, 31.0, 42.0)
    target = cam.target_from_matrix(matrix, 1.7)
    for key, _label, azimuth, inclination in cam.VIEWS:
        viewed = cam.standard_view(matrix, 1.7, key)
        assert _length(_sub(cam.target_from_matrix(viewed, 1.7), target)) <= 1e-6
        values = cam.spherical_from_matrix(viewed, 1.7)
        assert values["inclination"] == pytest.approx(inclination, abs=1e-6)
        if abs(inclination) < 90.0:
            assert abs(cam.wrap_angle(values["azimuth"] - azimuth)) <= 1e-6
        assert values["twist"] == pytest.approx(0.0, abs=1e-6)
    with pytest.raises(KeyError):
        cam.standard_view(matrix, 1.7, "diagonal")


def test_lens_fov_round_trip_and_shift_bounds() -> None:
    for lens in (8.0, 24.0, 50.0, 85.0, 300.0):
        fov = cam.fov_from_lens(lens, 36.0)
        assert cam.lens_from_fov(fov, 36.0) == pytest.approx(lens, rel=1e-9)
    assert cam.clamp_lens(3.0) == 8.0
    assert cam.clamp_lens(1000.0) == 300.0
    assert cam.clamp_shift(-9.0) == -2.0
    assert cam.clamp_shift(9.0) == 2.0
    assert cam.zoom_ortho(2.0, 0.5) == pytest.approx(1.0)
    assert cam.zoom_ortho(0.01, 0.0001) == cam.ORTHO_SCALE_MIN


def test_ndc_y_shift_matches_blender_calibration() -> None:
    matrix = cam.look_at_matrix((0.0, -2.0, 0.0), (0.0, 0.0, 0.0))
    base = cam.ndc_y(matrix, (0.0, 0.0, 0.0), aspect=16.0 / 9.0, shift_y=0.0)
    assert base == pytest.approx(0.5)
    # Measured in Blender 5.2: AUTO 1920x1080 (aspect 1.7778) -> dNDC/dshift = -1.7778.
    shifted = cam.ndc_y(matrix, (0.0, 0.0, 0.0), aspect=16.0 / 9.0, shift_y=0.1)
    assert shifted - base == pytest.approx(-0.1 * 16.0 / 9.0, abs=1e-6)
    # AUTO 1080x1920 (aspect 0.5625) -> -1.0; VERTICAL 1920x1080 -> -1.0.
    portrait = cam.ndc_y(matrix, (0.0, 0.0, 0.0), aspect=0.5625, shift_y=0.1)
    assert portrait - base == pytest.approx(-0.1, abs=1e-6)
    vertical = cam.ndc_y(
        matrix,
        (0.0, 0.0, 0.0),
        sensor_fit="VERTICAL",
        aspect=16.0 / 9.0,
        shift_y=0.1,
    )
    assert vertical - base == pytest.approx(-0.1, abs=1e-6)
    horizontal_portrait = cam.ndc_y(
        matrix,
        (0.0, 0.0, 0.0),
        sensor_fit="HORIZONTAL",
        aspect=0.5625,
        shift_y=0.1,
    )
    assert horizontal_portrait - base == pytest.approx(-0.1 * 0.5625, abs=1e-6)


def test_ndc_y_matches_blender_off_centre_calibration() -> None:
    # Measured in Blender 5.2.2 with world_to_camera_view (camera at (0, -2, 0) looking +Y,
    # 36 x 24 mm sensor, point (0, 0, 0.5) or (0.2, 0, 0.5)).
    matrix = cam.look_at_matrix((0.0, -2.0, 0.0), (0.0, 0.0, 0.0))
    point = (0.0, 0.0, 0.5)
    cases = (
        (55.0, "AUTO", 16.0 / 9.0, 0.0, point, None, 1.179013),
        (55.0, "AUTO", 16.0 / 9.0, 0.1, point, None, 1.001235),
        (24.0, "AUTO", 9.0 / 16.0, 0.1, (0.2, 0.0, 0.5), None, 0.566667),
        (55.0, "VERTICAL", 16.0 / 9.0, 0.0, point, None, 1.072917),
        (55.0, "HORIZONTAL", 16.0 / 9.0, 0.1, point, None, 1.001235),
        (55.0, "AUTO", 16.0 / 9.0, 0.0, point, 2.0, 0.944445),
        (55.0, "AUTO", 16.0 / 9.0, 0.1, point, 2.0, 0.766667),
        (55.0, "AUTO", 9.0 / 16.0, -0.2, (0.2, 0.0, 0.5), 2.0, 0.95),
        (55.0, "VERTICAL", 16.0 / 9.0, 0.1, point, 2.0, 0.65),
    )
    for lens, fit, aspect, shift, coord, ortho_scale, expected in cases:
        value = cam.ndc_y(
            matrix,
            coord,
            lens_mm=lens,
            sensor_fit=fit,
            aspect=aspect,
            shift_y=shift,
            ortho_scale=ortho_scale,
        )
        assert value == pytest.approx(expected, abs=1e-5), (lens, fit, aspect, shift, ortho_scale)


def test_level_rotation_and_vertical_shift_keep_target_screen_height() -> None:
    rng = random.Random(23)
    for _ in range(30):
        matrix, distance, target, _az, _inc, _twist = _random_camera(rng)
        aspect = rng.choice((16.0 / 9.0, 9.0 / 16.0, 1.0))
        lens = rng.uniform(18.0, 120.0)
        before = cam.ndc_y(
            matrix, target, lens_mm=lens, aspect=aspect, shift_y=0.0
        )
        assert before is not None
        leveled = cam.level_rotation(matrix)
        assert leveled is not None
        assert cam.spherical_from_matrix(leveled, distance)["inclination"] == pytest.approx(
            0.0, abs=1e-6
        )
        # Position is unchanged by levelling.
        assert _length(
            _sub(cam.position_from_matrix(leveled), cam.position_from_matrix(matrix))
        ) <= 1e-6
        shift = cam.estimate_vertical_shift(leveled, target, lens_mm=lens, aspect=aspect)
        assert shift is not None
        assert cam.SHIFT_MIN <= shift <= cam.SHIFT_MAX
        base = cam.ndc_y(leveled, target, lens_mm=lens, aspect=aspect, shift_y=0.0)
        assert base is not None
        half_y = cam.frame_y_half("AUTO", aspect)
        raw = (base - 0.5) * 2.0 * half_y
        assert shift == pytest.approx(max(cam.SHIFT_MIN, min(cam.SHIFT_MAX, raw)))
        after = cam.ndc_y(leveled, target, lens_mm=lens, aspect=aspect, shift_y=shift)
        assert after == pytest.approx(base - shift / (2.0 * half_y), abs=1e-6)
        if abs(raw) <= cam.SHIFT_MAX:
            assert after == pytest.approx(0.5, abs=1e-6)


def test_level_rotation_ortho_shift_and_pole() -> None:
    matrix = cam.matrix_from_spherical((0.0, 0.0, 0.0), 3.0, -90.0, 40.0, 0.0)
    leveled = cam.level_rotation(matrix)
    assert leveled is not None
    shift = cam.estimate_vertical_shift(
        leveled, (0.0, 0.0, 0.0), aspect=16.0 / 9.0, ortho_scale=2.0
    )
    assert shift is not None
    base = cam.ndc_y(
        leveled, (0.0, 0.0, 0.0), aspect=16.0 / 9.0, shift_y=0.0, ortho_scale=2.0
    )
    assert base is not None
    half_y = cam.frame_y_half("AUTO", 16.0 / 9.0)
    raw = (base - 0.5) * 2.0 * half_y
    assert shift == pytest.approx(max(cam.SHIFT_MIN, min(cam.SHIFT_MAX, raw)))
    after = cam.ndc_y(
        leveled, (0.0, 0.0, 0.0), aspect=16.0 / 9.0, shift_y=shift, ortho_scale=2.0
    )
    assert after == pytest.approx(base - shift / (2.0 * half_y), abs=1e-6)
    if abs(raw) <= cam.SHIFT_MAX:
        assert after == pytest.approx(0.5, abs=1e-6)
    straight_down = cam.look_at_matrix((0.0, 0.0, 2.0), (0.0, 0.0, 0.0))
    assert cam.level_rotation(straight_down) is None


def test_frame_distance_reuses_stage_05_framing_and_ortho_scale() -> None:
    dims = (0.30, 0.20, 0.10)
    assert cam.frame_distance(dims, 50.0) == pytest.approx(
        lighting.frame_view_distance(dims)
    )
    assert cam.frame_distance(dims, 50.0) == pytest.approx(0.66)
    assert cam.frame_distance(dims, 100.0) == pytest.approx(1.32)
    assert cam.frame_distance(dims, 25.0) == pytest.approx(0.33)
    assert cam.ortho_scale_for(dims) == pytest.approx(0.30 / cam.ORTHO_FRAME_FILL)


def test_frame_fit_distance_fills_the_camera_frame_without_clipping() -> None:
    dims = (0.12, 0.08, 0.18)
    target = (0.0, 0.0, 0.09)
    probe = cam.matrix_from_spherical(
        target, 1.0, -45.0, cam.ISO_INCLINATION_DEG, 0.0
    )
    right, up, back = cam.axes_from_matrix(probe)
    forward = (-back[0], -back[1], -back[2])
    distance = cam.frame_fit_distance(
        dims, right, up, forward, lens_mm=50.0, aspect=16.0 / 9.0
    )
    # Never closer than Stage 05's framing distance; the real 16:9 frame needs more room.
    assert distance > cam.frame_distance(dims, 50.0)
    fitted = cam.matrix_from_spherical(
        target, distance, -45.0, cam.ISO_INCLINATION_DEG, 0.0
    )
    ys = []
    for sign_x in (-1.0, 1.0):
        for sign_y in (-1.0, 1.0):
            for sign_z in (-1.0, 1.0):
                point = (
                    target[0] + sign_x * dims[0] * 0.5,
                    target[1] + sign_y * dims[1] * 0.5,
                    target[2] + sign_z * dims[2] * 0.5,
                )
                value = cam.ndc_y(fitted, point, lens_mm=50.0, aspect=16.0 / 9.0)
                assert value is not None
                ys.append(value)
    assert min(ys) >= 0.0 and max(ys) <= 1.0
    assert max(ys) - min(ys) <= cam.FRAME_FILL + 1e-6
    assert max(ys) - min(ys) >= cam.FRAME_FILL - 0.05
    # Long lenses need roughly proportionally more distance.
    longer = cam.frame_fit_distance(
        dims, right, up, forward, lens_mm=100.0, aspect=16.0 / 9.0
    )
    assert distance * 1.9 < longer < distance * 2.0


def test_camera_names_and_list_order() -> None:
    assert cam.next_camera_name([]) == "Camera 1"
    assert cam.next_camera_name(["Camera 1", "Camera 3"]) == "Camera 2"
    entries = cam.ordered_entries(
        (
            cam.CameraEntry("Camera 2", locked=True, unsaved=True),
            cam.CameraEntry("Free Camera", is_free=True),
            cam.CameraEntry("Camera 1"),
        )
    )
    assert [entry.name for entry in entries] == ["Free Camera", "Camera 1", "Camera 2"]
    assert entries[2].label == "Camera 2 (unsaved) [locked]"
    assert entries[1].label == "Camera 1"
    assert cam.camera_row_label("Camera 1", unsaved=True) == "Camera 1 (unsaved)"
    assert cam.camera_row_label("Free Camera", locked=True) == "Free Camera"


def test_snapshot_matches_compares_numbers_with_tolerance() -> None:
    saved = {
        "matrix": [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0]],
        "lens": 50.0,
        "type": "PERSP",
        "dof": {"use_dof": False, "focus_object": ""},
    }
    live = {
        "matrix": [[1.0 + 1e-7, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0]],
        "lens": 50.000001,
        "type": "PERSP",
        "dof": {"use_dof": False, "focus_object": ""},
    }
    assert cam.snapshot_matches(live, saved)
    live["lens"] = 50.01
    assert not cam.snapshot_matches(live, saved)
    live["lens"] = 50.0
    live["type"] = "ORTHO"
    assert not cam.snapshot_matches(live, saved)
    live["type"] = "PERSP"
    live["dof"]["use_dof"] = 1
    assert not cam.snapshot_matches(live, saved)
