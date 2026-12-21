# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Open an EEVEE .blend in Plinth Studio: engine is respected, native switch operator exists."""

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
    studio_shell = plinth_module("ui.studio_shell")
    if bpy.ops.plinth.open_studio() != {"FINISHED"}:
        raise RuntimeError("open_studio failed")
    if bpy.ops.plinth.open_blend(filepath=source) != {"FINISHED"}:
        raise RuntimeError("open_blend failed")
    scene = bpy.context.scene
    engine_after_open = str(scene.render.engine)
    switch_available = hasattr(bpy.ops.plinth, "switch_to_cycles")
    # Stage 01b Step A deleted the painted engine banner; the switch button is now drawn by
    # Plinth's native top-bar header (PLINTH_HT_topbar) through the plinth.switch_to_cycles
    # operator, and warnings use the native plinth.show_warnings popup.
    painted_banner = callable(getattr(studio_draw, "_draw_engine_banner", None))
    draw_source = Path(studio_draw.__file__).read_text(encoding="utf-8")
    studio_draw_clean = not any(
        token in draw_source for token in ("blf", "gpu", "batch_for_shader")
    )
    topbar_is_plinth = (
        bpy.types.TOPBAR_HT_upper_bar.draw is studio_shell.PLINTH_HT_topbar.draw
    )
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
            "painted_banner": painted_banner,
            "studio_draw_clean": studio_draw_clean,
            "topbar_is_plinth": topbar_is_plinth,
            "show_warnings_available": hasattr(bpy.ops.plinth, "show_warnings"),
            "warnings": file_compat.active_warnings(),
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
