# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Open an EEVEE .blend in Plinth Studio: engine is respected, banner/switch operator exists."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, emit, enable_plinth_from_env, plinth_module


def main() -> int:
    args = cli_args()
    if not args:
        raise SystemExit("usage: plinth_eevee_probe.py -- <eevee.blend>")
    source = args[0]

    import bpy

    module = enable_plinth_from_env()
    compat_core = plinth_module("core.compat")
    file_compat = plinth_module("ui.file_compat")
    studio_draw = plinth_module("ui.studio_draw")
    if bpy.ops.plinth.open_studio() != {"FINISHED"}:
        raise RuntimeError("open_studio failed")
    if bpy.ops.plinth.open_blend(filepath=source) != {"FINISHED"}:
        raise RuntimeError("open_blend failed")
    scene = bpy.context.scene
    engine_after_open = str(scene.render.engine)
    switch_available = hasattr(bpy.ops.plinth, "switch_to_cycles")
    banner_callable = callable(getattr(studio_draw, "_draw_engine_banner", None))
    switch_result = {"CANCELLED"}
    if switch_available:
        switch_result = bpy.ops.plinth.switch_to_cycles()
    engine_after_switch = str(scene.render.engine)
    emit(
        {
            "module": module,
            "file": source,
            "scene": scene.name,
            "engine_after_open": engine_after_open,
            "engine_after_switch": engine_after_switch,
            "switch_available": switch_available,
            "switch_result": sorted(switch_result),
            "switch_label": compat_core.SWITCH_TO_CYCLES_LABEL,
            "banner_callable": banner_callable,
            "warnings": file_compat.active_warnings(),
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
