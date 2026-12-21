# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Capture the Stage 01b GUI screenshots into handback/img/STAGE-01b/.

Run with the extension installed in a throw-away ``BLENDER_USER_RESOURCES`` directory and
the splash turned off::

    BLENDER_USER_RESOURCES=<temp user> blender --python tests/blender/gui/gui_stage01b.py

The script enables Plinth, opens the Studio template, screenshots every task workspace
(Set up, Finishes, Lighting, Shots & Output, Graph) and the Studio shell, then switches to
Normal Blender (Open in Blender) for ``normal-blender.png``. Progress goes to
``/tmp/gui_stage01b.log``.
"""

from __future__ import annotations

import os
import time
import traceback
from pathlib import Path

import bpy

REPO = Path(os.environ.get("PLINTH_REPO_ROOT", Path.cwd())).resolve()
SHOTS = Path(os.environ.get("PLINTH_GUI_SHOTS", str(REPO / "handback" / "img" / "STAGE-01b")))
LOG = Path(os.environ.get("PLINTH_GUI_LOG", "/tmp/gui_stage01b.log"))
MODULE = os.environ.get("PLINTH_EXTENSION_MODULE", "bl_ext.user_default.plinth")


def log(*args) -> None:
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(" ".join(str(arg) for arg in args) + "\n")


def window():
    return bpy.context.window_manager.windows[0]


def settle(ticks: int = 6) -> None:
    for _ in range(ticks):
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
        time.sleep(0.15)


def screenshot(name: str) -> None:
    path = SHOTS / name
    path.parent.mkdir(parents=True, exist_ok=True)
    win = window()
    area = win.screen.areas[0]
    region = next((r for r in area.regions if r.type == "WINDOW"), None)
    with bpy.context.temp_override(window=win, screen=win.screen, area=area, region=region):
        bpy.ops.screen.screenshot(filepath=str(path))
    log("shot", path)


def _load_template() -> None:
    bpy.ops.preferences.addon_enable(module=MODULE)
    bpy.context.preferences.view.show_splash = False
    bpy.ops.wm.read_homefile(app_template="plinth_studio", load_ui=True)
    scene = bpy.context.scene
    scene.cycles.preview_samples = 24
    scene.cycles.use_preview_denoising = False


def _show_workspace(name: str):
    def step() -> None:
        win = window()
        workspace = bpy.data.workspaces.get(name)
        if workspace is None:
            log("missing workspace", name)
            return
        # Switch through the top-bar dropdown's operator so the task focus (Library tab,
        # Properties section) and the Rendered/Properties viewport chrome are applied.
        result = {"CANCELLED"}
        try:
            with bpy.context.temp_override(window=win, screen=win.screen):
                result = bpy.ops.plinth.switch_workspace(workspace=name)
        except Exception:  # noqa: BLE001
            log(traceback.format_exc())
        if result != {"FINISHED"}:
            win.workspace = workspace

    return step


def _log_state(tag: str) -> None:
    try:
        import importlib

        library = importlib.import_module(f"{MODULE}.ui.library")
        properties_panel = importlib.import_module(f"{MODULE}.ui.properties_panel")
        win = window()
        log("state", tag, "workspace", win.workspace.name)
        for area in win.screen.areas:
            if area.type != "VIEW_3D":
                continue
            space = area.spaces.active
            ui = next((r for r in area.regions if r.type == "UI"), None)
            category = getattr(ui, "active_panel_category", None) if ui is not None else None
            log(
                "state",
                tag,
                "area",
                area.x,
                "shading",
                space.shading.type,
                "show_ui",
                space.show_region_ui,
                "category",
                category,
            )
        log(
            "state",
            tag,
            "library_tab",
            library.state().tab,
            "properties_focus",
            properties_panel.focused_section(),
        )
    except Exception:  # noqa: BLE001
        log(traceback.format_exc())


def _shot(name: str, settle_ticks: int = 8):
    def step() -> None:
        settle(settle_ticks)
        _log_state(name)
        screenshot(name)

    return step


def _select_part():
    def step() -> None:
        obj = bpy.data.objects.get("Speaker Body")
        if obj is not None:
            with bpy.context.temp_override(window=window(), scene=bpy.context.scene):
                obj.select_set(True)
                bpy.context.view_layer.objects.active = obj

    return step


def _normal_blender():
    def step() -> None:
        bpy.ops.plinth.open_in_blender()

    return step


def _quit():
    def step() -> None:
        bpy.ops.wm.quit_blender()

    return step


STEPS = [
    _load_template,
    _select_part(),
    _show_workspace("Set up"),
    _shot("setup.png", 14),
    _show_workspace("Finishes"),
    _shot("finishes.png", 10),
    _show_workspace("Lighting"),
    _shot("lighting.png", 10),
    _show_workspace("Shots & Output"),
    _shot("shots-output.png", 10),
    _show_workspace("Graph"),
    _shot("graph.png", 10),
    _show_workspace("Studio"),
    _shot("studio.png", 10),
    _normal_blender(),
    _shot("normal-blender.png", 10),
    _quit(),
]

_state = {"index": 0}


def _tick():
    index = _state["index"]
    if index >= len(STEPS):
        return None
    _state["index"] = index + 1
    try:
        STEPS[index]()
    except Exception:  # noqa: BLE001
        log(traceback.format_exc())
    # Loading the template homefile resets Blender's Python timers; re-register after it.
    if not bpy.app.timers.is_registered(_tick):
        bpy.app.timers.register(_tick, first_interval=1.0)
        return None
    return 1.0


def main() -> None:
    LOG.write_text("", encoding="utf-8")
    bpy.app.timers.register(_tick, first_interval=3.0)


if __name__ == "__main__":
    main()
