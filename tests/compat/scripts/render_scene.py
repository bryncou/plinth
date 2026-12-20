# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Render a .blend at the fixed compat settings (256x256, 64 samples, CPU, denoise off)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, emit, enable_plinth_from_env, ensure_cycles, plinth_module


def main() -> int:
    args = cli_args()
    if len(args) < 2:
        raise SystemExit("usage: render_scene.py -- <file.blend> <out.png> [scene]")
    filepath, out_path = args[0], args[1]
    scene_name = args[2] if len(args) > 2 else ""
    studio_mode = os.environ.get("PLINTH_COMPAT_STUDIO") == "1"

    import bpy

    enable_plinth_from_env()
    ensure_cycles()
    if studio_mode:
        if bpy.ops.plinth.open_studio() != {"FINISHED"}:
            raise RuntimeError("open_studio failed")
        result = bpy.ops.plinth.open_blend(filepath=filepath)
        if result != {"FINISHED"}:
            raise RuntimeError(f"could not open {filepath} in Studio: {result}")
        shell = plinth_module("ui.studio_shell")
        shell.activate_active_window()
    else:
        result = bpy.ops.wm.open_mainfile(filepath=filepath, load_ui=False)
        if result != {"FINISHED"}:
            raise RuntimeError(f"could not open {filepath}: {result}")
    scene = bpy.data.scenes.get(scene_name) if scene_name else bpy.context.scene
    if scene is None:
        raise RuntimeError(f"scene not found in {filepath}: {scene_name!r}")

    scene.render.engine = "CYCLES"
    scene.render.resolution_x = 256
    scene.render.resolution_y = 256
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"
    scene.render.film_transparent = False
    scene.cycles.device = "CPU"
    scene.cycles.samples = 64
    scene.cycles.use_denoising = False
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.seed = 0
    scene.cycles.use_animated_seed = False
    scene.render.filepath = str(Path(out_path).resolve())
    render_result = bpy.ops.render.render(write_still=True, scene=scene.name)
    if render_result != {"FINISHED"}:
        raise RuntimeError(f"render failed for {filepath}: {render_result}")
    output = Path(out_path)
    if not output.is_file():
        raise RuntimeError(f"render did not write {output}")
    emit(
        {
            "file": filepath,
            "scene": scene.name,
            "engine": scene.render.engine,
            "studio": studio_mode,
            "out": str(output),
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
