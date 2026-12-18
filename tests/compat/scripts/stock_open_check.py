# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Open a .blend with UI in stock factory Blender and report workspaces/VIEW_3D areas."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, emit


def main() -> int:
    args = cli_args()
    if not args:
        raise SystemExit("usage: stock_open_check.py -- <file.blend>")
    filepath = args[0]

    import bpy

    result = bpy.ops.wm.open_mainfile(filepath=filepath, load_ui=True)
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not open {filepath}: {result}")
    workspaces = sorted(str(w.name) for w in bpy.data.workspaces)
    screens = []
    for screen in bpy.data.screens:
        areas = [str(area.type) for area in screen.areas]
        screens.append(
            {"name": screen.name, "areas": areas, "view3d_count": areas.count("VIEW_3D")}
        )
    layout = bpy.data.workspaces.get("Layout")
    layout_areas = []
    if layout is not None:
        for screen in layout.screens:
            layout_areas.extend(str(area.type) for area in screen.areas)
    try:
        active_workspace = bpy.context.window.workspace.name if bpy.context.window else ""
    except Exception:  # noqa: BLE001
        active_workspace = ""
    emit(
        {
            "file": filepath,
            "workspaces": workspaces,
            "layout_present": layout is not None,
            "layout_areas": layout_areas,
            "view3d_areas": sum(item["view3d_count"] for item in screens),
            "screens": screens,
            "active_workspace": active_workspace,
            "objects": sorted((obj.name, obj.type) for obj in bpy.data.objects),
            "loaded_addons": sorted(bpy.context.preferences.addons.keys()),
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
