# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Open a .blend, make a named scene active, and save a copy."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, emit


def main() -> int:
    args = cli_args()
    if len(args) < 3:
        raise SystemExit("usage: stock_copy_active_scene.py -- <in.blend> <out.blend> <scene>")
    source, target, scene_name = args[0], args[1], args[2]

    import bpy

    if bpy.ops.wm.open_mainfile(filepath=source, load_ui=True) != {"FINISHED"}:
        raise RuntimeError(f"could not open {source}")
    scene = bpy.data.scenes.get(scene_name)
    if scene is None:
        raise RuntimeError(f"scene not found: {scene_name}")
    try:
        for window in bpy.context.window_manager.windows:
            window.scene = scene
    except Exception:  # noqa: BLE001
        pass
    if bpy.context.window is not None:
        bpy.context.window.scene = scene
    if bpy.ops.wm.save_as_mainfile(filepath=target, copy=False) != {"FINISHED"}:
        raise RuntimeError(f"could not save {target}")
    emit(
        {
            "source": source,
            "target": target,
            "scene": scene_name,
            "engine": scene.render.engine,
            "active_scene": bpy.context.scene.name if bpy.context.scene else "",
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
