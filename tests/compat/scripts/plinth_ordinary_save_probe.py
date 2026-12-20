# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Save an ordinary file with Plinth enabled (stock UI or Studio): it must stay untouched."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (
    cli_args,
    emit,
    enable_plinth_from_env,
    ordinary_file_snapshot,
    plinth_module,
)


def main() -> int:
    args = cli_args()
    if len(args) < 3:
        raise SystemExit(
            "usage: plinth_ordinary_save_probe.py -- <in.blend> <out.blend> <stock|studio>"
        )
    source, target, mode = args[0], args[1], args[2]

    import bpy

    module = enable_plinth_from_env()
    file_compat = plinth_module("ui.file_compat")
    plinth_props = plinth_module("ui.plinth_props")
    if mode == "studio":
        if bpy.ops.plinth.open_studio() != {"FINISHED"}:
            raise RuntimeError("open_studio failed")
        if bpy.ops.plinth.open_blend(filepath=source) != {"FINISHED"}:
            raise RuntimeError("open_blend failed")
        shell = plinth_module("ui.studio_shell")
        shell.activate_active_window()
    elif mode == "stock":
        if bpy.ops.wm.open_mainfile(filepath=source, load_ui=True) != {"FINISHED"}:
            raise RuntimeError(f"could not open {source}")
    else:
        raise RuntimeError(f"unknown mode: {mode}")

    scene = bpy.context.scene
    before = ordinary_file_snapshot()
    schema_before = plinth_props.scene_schema_version(scene) if scene else 0
    warnings_before = file_compat.active_warnings()
    show_warnings_result = sorted(bpy.ops.plinth.show_warnings()) if mode == "studio" else []
    result = bpy.ops.wm.save_as_mainfile(
        filepath=target, copy=False, relative_remap=False
    )
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not save {target}")
    saved_snapshot = ordinary_file_snapshot()
    schema_after = plinth_props.scene_schema_version(scene) if scene else 0
    emit(
        {
            "mode": mode,
            "module": module,
            "source": source,
            "target": target,
            "saved": True,
            "schema_before_save": schema_before,
            "schema_after_save": schema_after,
            "warnings_before_save": warnings_before,
            "warnings": file_compat.active_warnings(),
            "show_warnings_result": show_warnings_result,
            "before": before,
            "after": saved_snapshot,
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
