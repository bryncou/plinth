# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Open a file with missing externals in Plinth Studio: no exception, warning, render works."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, emit, enable_plinth_from_env, ensure_cycles, plinth_module


def main() -> int:
    args = cli_args()
    if len(args) < 2:
        raise SystemExit("usage: plinth_missing_probe.py -- <in.blend> <out.png>")
    source, out_path = args[0], args[1]

    import bpy

    module = enable_plinth_from_env()
    file_compat = plinth_module("ui.file_compat")
    if bpy.ops.plinth.open_studio() != {"FINISHED"}:
        raise RuntimeError("open_studio failed")
    if bpy.ops.plinth.open_blend(filepath=source) != {"FINISHED"}:
        raise RuntimeError("open_blend failed")
    scene = bpy.context.scene
    missing = file_compat.missing_externals()
    last_missing = file_compat.last_missing_externals()
    ensure_cycles()
    scene.render.engine = "CYCLES"
    scene.render.resolution_x = 64
    scene.render.resolution_y = 64
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 4
    scene.cycles.use_denoising = False
    scene.cycles.use_adaptive_sampling = False
    scene.render.filepath = str(Path(out_path).resolve())
    render_result = bpy.ops.render.render(write_still=True, scene=scene.name)
    if render_result != {"FINISHED"}:
        raise RuntimeError(f"render failed: {render_result}")
    image = bpy.data.images.load(str(Path(out_path).resolve()), check_existing=False)
    pixels = list(image.pixels)
    pinkish = 0
    pixel_count = len(pixels) // 4
    for index in range(pixel_count):
        r, g, b = pixels[index * 4 : index * 4 + 3]
        if r > 0.25 and b > 0.25 and g < min(r, b) * 0.6:
            pinkish += 1
    emit(
        {
            "module": module,
            "file": source,
            "missing": missing,
            "last_missing": last_missing,
            "warnings": file_compat.active_warnings(),
            "show_warnings_result": sorted(bpy.ops.plinth.show_warnings()),
            "render_result": sorted(render_result),
            "pinkish_pixels": pinkish,
            "pixel_count": pixel_count,
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
