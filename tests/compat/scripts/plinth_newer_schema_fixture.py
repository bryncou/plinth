# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Write a fixture with ``schema_version = current + 1``, bypassing the save hook guard."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, emit, enable_plinth_from_env, plinth_module


def main() -> int:
    args = cli_args()
    if len(args) < 2:
        raise SystemExit("usage: plinth_newer_schema_fixture.py -- <in.blend> <out.blend>")
    source, target = args[0], args[1]

    import bpy

    enable_plinth_from_env()
    migrations = plinth_module("core.migrations")
    file_compat = plinth_module("ui.file_compat")
    if bpy.ops.wm.open_mainfile(filepath=source, load_ui=True) != {"FINISHED"}:
        raise RuntimeError(f"could not open {source}")
    if file_compat.on_save_pre in bpy.app.handlers.save_pre:
        bpy.app.handlers.save_pre.remove(file_compat.on_save_pre)
    scene = bpy.context.scene
    newer = migrations.CURRENT_SCHEMA_VERSION + 1
    scene.plinth.schema_version = newer
    result = bpy.ops.wm.save_as_mainfile(filepath=target, copy=False)
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not save {target}: {result}")
    emit(
        {
            "source": source,
            "target": target,
            "schema_version": newer,
            "current": migrations.CURRENT_SCHEMA_VERSION,
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
