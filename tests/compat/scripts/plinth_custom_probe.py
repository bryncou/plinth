# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Open a custom-HDRI scene in Studio: activation may only change cycles.device."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, emit, enable_plinth_from_env, plinth_module, render_world_snapshot


def main() -> int:
    args = cli_args()
    if not args:
        raise SystemExit("usage: plinth_custom_probe.py -- <file.blend>")
    source = args[0]

    import bpy

    module = enable_plinth_from_env()
    file_compat = plinth_module("ui.file_compat")
    defaults = plinth_module("ui.defaults")
    shell = plinth_module("ui.studio_shell")
    if bpy.ops.plinth.open_studio() != {"FINISHED"}:
        raise RuntimeError("open_studio failed")
    if bpy.ops.plinth.open_blend(filepath=source) != {"FINISHED"}:
        raise RuntimeError("open_blend failed")
    shell.activate_active_window()
    scene = bpy.context.scene
    after_open = render_world_snapshot()
    world = defaults.ensure_studio_backdrop(scene)
    after_backdrop = render_world_snapshot()
    emit(
        {
            "module": module,
            "file": source,
            "snapshot": after_open,
            "after_backdrop": after_backdrop,
            "backdrop_world_name": world.name if world is not None else "",
            "warnings": file_compat.active_warnings(),
            "gpu_available": defaults.detect_cycles_device(bpy.context) == "GPU",
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
