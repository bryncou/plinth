# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Fresh-process check: a saved custom layout and the toolbar ticks survive a restart.

Run as: blender -b --factory-startup --python probe_workspaces_restart.py -- <module> <blend>
"""

from __future__ import annotations

import importlib
import sys
from types import SimpleNamespace

import bpy


def _args() -> list[str]:
    raw = sys.argv
    return raw[raw.index("--") + 1 :] if "--" in raw else []


def main() -> None:
    args = _args()
    if len(args) < 2:
        raise SystemExit("usage: ... -- <extension module> <blend path>")
    module_name, blend_path = args[0], args[1]
    assert bpy.ops.preferences.addon_enable(module=module_name) == {"FINISHED"}
    workspaces = importlib.import_module(f"{module_name}.ui.workspaces")
    # The add-on preferences (toolbar ticks, saved layout names) were saved to userpref.
    assert "frame" in workspaces.toolbar_tools("lighting"), workspaces.toolbar_tools("lighting")
    assert "Lit layout" in workspaces.saved_layouts(), workspaces.saved_layouts()
    assert bpy.ops.wm.open_mainfile(filepath=blend_path, load_ui=True) == {"FINISHED"}
    # The saved custom layout workspace came back with the project file.
    saved = bpy.data.workspaces.get("Lit layout")
    assert saved is not None, sorted(ws.name for ws in bpy.data.workspaces)
    assert len(saved.screens) == 1, [screen.name for screen in saved.screens]
    assert len(saved.screens[0].areas) == 4, len(saved.screens[0].areas)
    assert saved.get("plinth_task") is None, "workspaces must carry no Plinth metadata"
    assert workspaces.active_task(SimpleNamespace(workspace=saved)) == "studio"
    for name in ("Studio", "Set up", "Finishes", "Lighting", "Shots & Output", "Graph"):
        assert bpy.data.workspaces.get(name) is not None, name
    print("WORKSPACES_RESTART_OK", flush=True)


if __name__ == "__main__":
    main()
