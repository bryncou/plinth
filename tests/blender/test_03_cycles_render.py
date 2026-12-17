# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Cycles availability and a headless 64x64, 4-sample CPU render of the default cube."""

from __future__ import annotations

import struct
import tempfile
import time
from pathlib import Path

import bpy


def test_cycles_is_available_and_selectable() -> None:
    scene = bpy.context.scene
    if "cycles" not in bpy.context.preferences.addons:
        assert bpy.ops.preferences.addon_enable(module="cycles") == {"FINISHED"}
    scene.render.engine = "CYCLES"
    assert scene.render.engine == "CYCLES"
    assert hasattr(scene, "cycles")
    assert scene.cycles is not None


def test_headless_cpu_render_of_default_cube_completes_under_60s() -> None:
    scene = bpy.context.scene
    assert any(obj.type == "MESH" for obj in scene.objects), "default cube scene expected"
    assert any(obj.type == "CAMERA" for obj in scene.objects), "default camera expected"

    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 4
    scene.cycles.use_denoising = False
    scene.render.resolution_x = 64
    scene.render.resolution_y = 64
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.use_file_extension = True

    output_dir = Path(tempfile.mkdtemp(prefix="plinth-render-test-"))
    output_path = output_dir / "default_cube.png"
    scene.render.filepath = str(output_path)

    started = time.monotonic()
    result = bpy.ops.render.render(write_still=True)
    elapsed = time.monotonic() - started

    assert result == {"FINISHED"}, f"render returned {result}"
    assert output_path.is_file(), f"render did not write {output_path}"
    data = output_path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", data[16:24])
    assert (width, height) == (64, 64), f"unexpected render size {width}x{height}"
    print(f"[cycles-test] 64x64, 4 samples, CPU rendered in {elapsed:.2f}s")
    assert elapsed < 60.0, f"headless CPU render took {elapsed:.1f}s (limit 60s)"
