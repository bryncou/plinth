# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stock-Blender helper: create an ordinary file with a Studio workspace and no Layout."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, emit


def main() -> int:
    args = cli_args()
    if len(args) < 2:
        raise SystemExit("usage: stock_studio_only_seed.py -- <in.blend> <out.blend>")
    source, target = args[0], args[1]

    import bpy

    if bpy.ops.wm.open_mainfile(filepath=source, load_ui=True) != {"FINISHED"}:
        raise RuntimeError(f"could not open {source}")
    workspaces = list(bpy.data.workspaces)
    screens = list(bpy.data.screens)
    if not workspaces or not screens:
        raise RuntimeError("seed has no workspace/screen")
    workspaces[0].name = "Studio"
    screens[0].name = "Studio"
    bpy.context.preferences.filepaths.save_version = 0
    result = bpy.ops.wm.save_as_mainfile(
        filepath=target, copy=False, relative_remap=False
    )
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not save {target}")
    emit(
        {
            "source": source,
            "target": target,
            "workspaces": sorted(str(item.name) for item in bpy.data.workspaces),
            "screens": sorted(str(item.name) for item in bpy.data.screens),
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
