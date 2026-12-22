# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""startup.blend: Stage 01 Studio layout, sample scene, render defaults and determinism."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from bl_helpers import ADDON_TEMPLATE, MIRROR_TEMPLATE, blender_binary, repo_root, scripts_dir

BEGIN = "PLINTH_STARTUP_JSON_BEGIN"
END = "PLINTH_STARTUP_JSON_END"


def _inspect(blend_path: Path) -> dict:
    result = subprocess.run(
        [
            blender_binary(),
            "-b",
            "--factory-startup",
            str(blend_path),
            "--python",
            str(scripts_dir() / "inspect_startup.py"),
        ],
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )
    output = (result.stdout or "") + "\n" + (result.stderr or "")
    assert result.returncode == 0, f"inspect failed for {blend_path}:\n{output}"
    assert BEGIN in output and END in output, f"inspect produced no snapshot:\n{output}"
    payload = output.split(BEGIN, 1)[1].split(END, 1)[0]
    start = payload.find("{")
    assert start != -1, f"inspect produced no JSON object:\n{output}"
    value, _end = json.JSONDecoder().raw_decode(payload[start:])
    return value


def _generate(output: Path) -> dict:
    script = repo_root() / "tools" / "make_startup.py"
    try:
        result = subprocess.run(
            [
                blender_binary(),
                "-b",
                "--factory-startup",
                "--python-exit-code",
                "1",
                "--python",
                str(script),
                "--",
                "--output",
                str(output),
                "--no-mirror",
            ],
            cwd=str(repo_root()),
            env=os.environ.copy(),
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise AssertionError(
            f"make_startup timed out\nstdout:\n{exc.stdout}\nstderr:\n{exc.stderr}"
        ) from exc
    output_text = (result.stdout or "") + "\n" + (result.stderr or "")
    assert result.returncode == 0, f"make_startup failed:\n{output_text}"
    assert output.is_file(), f"make_startup did not write {output}\n{output_text}"
    return _inspect(output)


def _structure(snapshot: dict) -> dict:
    """Layout/default signature that must match across machines (paths are basenames)."""
    scene = dict(snapshot["scene"])
    if scene.get("world_image"):
        scene["world_image"] = Path(scene["world_image"]).name
    return {
        "objects": snapshot["objects"],
        "active_object": snapshot["active_object"],
        "selected_objects": snapshot["selected_objects"],
        "hide_select_objects": snapshot["hide_select_objects"],
        "scene": scene,
        "active_screen": snapshot["active_screen"],
        "workspaces": snapshot["workspaces"],
        "screens": [
            {
                "name": screen["name"],
                "show_fullscreen": screen["show_fullscreen"],
                "show_statusbar": screen["show_statusbar"],
                "areas": [
                    {
                        "type": area["type"],
                        "ui_type": area.get("ui_type"),
                        "shading": area.get("shading"),
                        "view_perspective": area.get("view_perspective"),
                        "show_region_header": area.get("show_region_header"),
                        "show_region_tool_header": area.get("show_region_tool_header"),
                        "show_region_toolbar": area.get("show_region_toolbar"),
                        "show_region_ui": area.get("show_region_ui"),
                        "show_region_asset_shelf": area.get("show_region_asset_shelf"),
                        "show_region_hud": area.get("show_region_hud"),
                        "show_overlays": area.get("show_overlays"),
                        "show_gizmo": area.get("show_gizmo"),
                        "display_mode": area.get("display_mode"),
                        "context": area.get("context"),
                        "use_pin_id": area.get("use_pin_id"),
                    }
                    for area in screen["areas"]
                ],
            }
            for screen in snapshot["screens"]
        ],
    }


def test_committed_startup_has_studio_shell_sample_scene_and_defaults() -> None:
    addon_blend = ADDON_TEMPLATE / "startup.blend"
    mirror_blend = MIRROR_TEMPLATE / "startup.blend"
    assert addon_blend.read_bytes() == mirror_blend.read_bytes()
    snapshot = _inspect(addon_blend)
    assert _inspect(mirror_blend) == snapshot

    objects = dict(snapshot["objects"])
    assert objects["Speaker Body"] == "MESH"
    assert objects["Speaker Driver"] == "MESH"
    assert objects["Speaker Tweeter"] == "MESH"
    # Stage 05c: the sample opens on the Clean white studio (three flat ground planes, three
    # Softboxes) seen through the Free Camera.
    for name in ("Plinth Ground", "Plinth Ground Reflection", "Plinth Ground Occlusion"):
        assert objects[name] == "MESH", name
    for name in ("Softbox Key", "Softbox Fill", "Softbox Top"):
        assert objects[name] == "LIGHT", name
    assert objects["Free Camera"] == "CAMERA"
    assert len(objects) == 10
    assert snapshot["active_object"] is None
    assert snapshot["selected_objects"] == []
    assert "Speaker Body" not in snapshot["hide_select_objects"]

    scene = snapshot["scene"]
    assert scene["length_unit"] == "MILLIMETERS"
    assert scene["scale_length"] == 1.0
    assert scene["unit_system"] == "METRIC"
    assert scene["render_engine"] == "CYCLES"
    assert scene["cycles_device"] == "CPU"  # deterministic saved default; runtime detects GPU
    assert scene["samples"] == 1024
    assert scene["preview_samples"] == 1024
    assert scene["use_denoising"] is True
    assert scene["denoiser"] == "OPENIMAGEDENOISE"
    assert scene["use_preview_denoising"] is True
    assert scene["preview_denoiser"] == "OPENIMAGEDENOISE"
    assert scene["use_adaptive_sampling"] is True
    assert scene["use_preview_adaptive_sampling"] is True
    assert scene["view_transform"] == "Khronos PBR Neutral"
    # Stage 05c: the Clean white preset's exposure and designed backdrop world.
    assert scene["exposure"] == -0.25
    assert scene["world"] == "Backdrop – Clean white"
    assert scene["world_image"] and scene["world_image"].endswith(
        os.path.join("studiolights", "world", "studio.exr")
    )
    assert scene["camera"] == "Free Camera"

    workspaces = {workspace["name"]: workspace["screens"] for workspace in snapshot["workspaces"]}
    assert workspaces == {"Layout": ["Layout"], "Studio": ["Studio"]}
    assert snapshot["active_screen"] == "Studio"
    screens = {screen["name"]: screen for screen in snapshot["screens"]}
    assert set(screens) == {"Layout", "Studio"}
    layout_screen = screens["Layout"]
    layout_view3d = [area for area in layout_screen["areas"] if area["type"] == "VIEW_3D"]
    assert layout_view3d
    assert layout_screen["show_statusbar"] is True
    assert all(area.get("show_region_header") is True for area in layout_view3d)
    screen = screens["Studio"]
    assert screen["show_fullscreen"] is False
    assert screen["show_statusbar"] is False
    areas = screen["areas"]
    # Stage 01b layout: the only VIEW_3D is the centre image; the left full-height area is
    # the Library placeholder (screen_contract turns it into the Asset Browser in the GUI),
    # the top-right area is the Scene Outliner and the bottom-right one is Properties.
    assert [area["type"] for area in areas] == [
        "VIEW_3D",
        "OUTLINER",
        "PROPERTIES",
        "OUTLINER",
    ]
    assert [area["ui_type"] for area in areas] == [
        "VIEW_3D",
        "OUTLINER",
        "PROPERTIES",
        "OUTLINER",
    ]
    assert sum(1 for area in areas if area["type"] == "VIEW_3D") == 1
    center, library, project, scene = areas
    # Centre: camera view, header + HUD shown, no tool shelf/sidebar/asset shelf. (Rendered
    # shading is in the contract, but headless Blender falls back to Solid on load.)
    assert center["view_perspective"] == "CAMERA"
    assert center["show_region_header"] is True
    assert center["show_region_hud"] is True
    assert center["show_region_tool_header"] is False
    assert center["show_region_toolbar"] is False
    assert center["show_region_ui"] is False
    assert center["show_region_asset_shelf"] is False
    assert center["show_overlays"] is False
    assert center["show_gizmo"] is True
    # Library placeholder: leftmost, full height, Outliner View Layer defaults.
    assert library["show_region_header"] is True
    assert library["display_mode"] == "VIEW_LAYER"
    assert library["x"] == 0
    assert library["height"] >= center["height"] - 1
    assert center["width"] > library["width"]
    # Project Properties: right column, bottom, Scene context, unpinned.
    assert project["show_region_header"] is True
    assert project["context"] == "SCENE"
    assert project["use_pin_id"] is False
    assert project["x"] > center["x"]
    # Scene Outliner: right column top, View Layer mode, 30% of the right column height.
    assert scene["show_region_header"] is True
    assert scene["display_mode"] == "VIEW_LAYER"
    assert scene["x"] == project["x"]
    assert scene["y"] > project["y"]
    assert scene["height"] < project["height"]
    top_share = scene["height"] / float(scene["height"] + project["height"])
    assert abs(top_share - 0.30) < 0.03, top_share


def test_regenerating_startup_is_deterministic_and_matches_committed() -> None:
    tmp_dir = Path(tempfile.mkdtemp(prefix="plinth-startup-test-"))
    try:
        first = _generate(tmp_dir / "run1" / "startup.blend")
        second = _generate(tmp_dir / "run2" / "startup.blend")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    assert first == second, "two make_startup.py runs produced different layouts"
    committed = _inspect(ADDON_TEMPLATE / "startup.blend")
    assert _structure(first) == _structure(committed)
    first_studio = next(screen for screen in first["screens"] if screen["name"] == "Studio")
    assert [area["type"] for area in first_studio["areas"]] == [
        "VIEW_3D",
        "OUTLINER",
        "PROPERTIES",
        "OUTLINER",
    ]
