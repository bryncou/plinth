#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""GUI gate shots for the ui-v3 KeyShot gaps (G1, G2, G4) in Blender 5.2.2, 1440x900.

Run inside a visible Blender GUI with a throw-away user folder that has the Plinth extension
installed (same setup as ``tools/check_screen_gui.py``)::

    BLENDER_USER_RESOURCES=<temp user dir> \\
        /Applications/Blender.app/Contents/MacOS/Blender --factory-startup \\
        --window-geometry 0 0 1440 900 --python tools/take_stage01b_ks_shots.py

Takes four screenshots into ``handback/img/STAGE-01b/`` (override with ``PLINTH_KS_SHOTS``):

* ``KS-scene.png``: Scene tab with the part selected.
* ``KS-lighting.png``: Lighting tab (Clean white preset).
* ``KS-environment.png``: Environment tab (Clean white preset).
* ``KS-library.png``: Library with the Asset Browser catalog tree visible beside a grid
  of at least two thumbnail columns (Materials category).

On every shot the Scene Outliner stays at the top of the Project column (~30% height) and
the six Project tabs are the two-row grid (icon + label) at the top of Properties.

Logs the Project column geometry for every shot to ``/tmp/stage01b_ks_shots.log`` and ends
with ``STAGE01B_KS_SHOTS_OK``.
"""

from __future__ import annotations

import importlib
import os
import traceback
from pathlib import Path

import bpy

MODULE = os.environ.get("PLINTH_EXTENSION_MODULE", "bl_ext.user_default.plinth")
REPO = Path(__file__).resolve().parents[1]
SHOTS = Path(
    os.environ.get("PLINTH_KS_SHOTS", str(REPO / "handback" / "img" / "STAGE-01b"))
)
LOG = Path(os.environ.get("PLINTH_KS_SHOTS_LOG", "/tmp/stage01b_ks_shots.log"))
WAIT = float(os.environ.get("PLINTH_SCREEN_WAIT", "6.0"))
TEMPLATE_ID = "plinth_studio"
_STATE = {"preset": False}


def log(*args) -> None:
    text = " ".join(str(arg) for arg in args)
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(text + "\n")
    print(text, flush=True)


def window():
    return bpy.context.window_manager.windows[0]


def studio_screen():
    workspace = bpy.data.workspaces.get("Studio")
    if workspace is not None and len(workspace.screens) > 0:
        for item in bpy.context.window_manager.windows:
            for screen in workspace.screens:
                if item.screen == screen:
                    return screen
        return workspace.screens[0]
    return window().screen


def redraw_rounds(count: int, then) -> None:
    state = {"left": count}

    def tick():
        try:
            with bpy.context.temp_override(window=window(), screen=window().screen):
                bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
        except Exception as exc:  # noqa: BLE001
            log("REDRAW_ERR", repr(exc))
        state["left"] -= 1
        if state["left"] <= 0:
            then()
            return None
        return 0.4

    tick.__name__ = "stage01b_ks_redraw"
    bpy.app.timers.register(tick, first_interval=0.2, persistent=True)


def screenshot(name: str) -> Path:
    path = SHOTS / name
    SHOTS.mkdir(parents=True, exist_ok=True)
    win = window()
    screen = studio_screen()
    with bpy.context.temp_override(window=win, screen=screen):
        result = bpy.ops.screen.screenshot(filepath=str(path))
    log("SHOT", name, result, path.stat().st_size if path.is_file() else None)
    return path



def log_column(tag: str) -> None:
    """Log the Studio area geometry (Outliner / Properties / Library) for the shot."""
    screen = studio_screen()
    project_tabs = importlib.import_module(MODULE + ".ui.project_tabs")
    contract = importlib.import_module(MODULE + ".ui.screen_contract")
    window_info = window()
    log("WINDOW", window_info.width, window_info.height, "SCREEN", screen.name)
    outliner = next(
        (area for area in screen.areas if project_tabs.is_scene_outliner(screen, area)), None
    )
    properties = next(
        (area for area in screen.areas if project_tabs.is_project_area(screen, area)), None
    )
    header = next(
        (
            int(region.height)
            for region in getattr(outliner, "regions", ())
            if region.type == "HEADER"
        ),
        None,
    )
    if outliner is not None and properties is not None:
        total = int(outliner.height) + int(properties.height)
        log(
            "COLUMN",
            tag,
            "tab",
            bpy.context.window_manager.plinth_ui.project_tab,
            "outliner_h",
            int(outliner.height),
            "outliner_w",
            int(outliner.width),
            "outliner_y",
            int(outliner.y),
            "header_h",
            header,
            "properties_h",
            int(properties.height),
            "properties_y",
            int(properties.y),
            "share",
            round(int(outliner.height) / float(total), 4),
            "props_header",
            getattr(properties.spaces.active, "show_region_header", None),
            "props_regions",
            [
                (region.type, int(region.width), int(region.height))
                for region in properties.regions
            ],
        )
    else:
        log("COLUMN", tag, "missing", outliner, properties)
    library = contract.library_area(screen)
    if library is not None:
        space = library.spaces.active
        log(
            "LIBRARY",
            tag,
            "x",
            int(library.x),
            "w",
            int(library.width),
            "h",
            int(library.height),
            "ui_type",
            library.ui_type,
            "toolbar_flag",
            getattr(space, "show_region_toolbar", None),
            "regions",
            [(region.type, int(region.width), int(region.height)) for region in library.regions],
        )


def select_part() -> None:
    scene = bpy.context.scene
    obj = scene.objects.get("Speaker Body")
    if obj is None:
        return
    for other in scene.objects:
        try:
            other.select_set(False)
        except Exception:  # noqa: BLE001
            pass
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    log("ACTIVE", bpy.context.view_layer.objects.active.name)


def apply_preset() -> None:
    if _STATE["preset"]:
        return
    _STATE["preset"] = True
    result = bpy.ops.plinth.apply_studio_preset(preset_id="clean_white")
    log("PRESET", "clean_white", result, "world", getattr(bpy.context.scene.world, "name", None))


def set_tab(tab: str) -> None:
    project_tabs = importlib.import_module(MODULE + ".ui.project_tabs")
    project_tabs.set_tab(bpy.context, tab)
    project_tabs.apply(bpy.context, tab)


def take_next(index: int = 0) -> None:
    shots = ("SCENE", "LIGHTING", "ENVIRONMENT", "LIBRARY")
    try:
        if index >= len(shots):
            log("STAGE01B_KS_SHOTS_OK")
            try:
                bpy.ops.wm.quit_blender()
            except Exception:  # noqa: BLE001
                pass
            return
        shot = shots[index]
        if shot == "SCENE":
            select_part()
            set_tab("SCENE")
            filename = "KS-scene.png"
        elif shot == "LIGHTING":
            apply_preset()
            set_tab("LIGHTING")
            filename = "KS-lighting.png"
        elif shot == "ENVIRONMENT":
            apply_preset()
            set_tab("ENVIRONMENT")
            filename = "KS-environment.png"
        else:
            # Library: back to the Scene tab, Materials category with the catalog tree open.
            # Set the category property too so the labelled category grid highlights Materials.
            asset_browser = importlib.import_module(MODULE + ".ui.asset_browser")
            contract = importlib.import_module(MODULE + ".ui.screen_contract")
            set_tab("SCENE")
            try:
                bpy.context.window_manager.plinth_ui.library_category = "MATERIALS"
            except Exception:  # noqa: BLE001
                pass
            asset_browser.apply_category(bpy.context, "MATERIALS")
            contract.apply(studio_screen())
            filename = "KS-library.png"

        def finish_round() -> None:
            try:
                log_column(shot)
                screenshot(filename)
            except Exception:  # noqa: BLE001
                traceback.print_exc()
            bpy.app.timers.register(
                lambda: take_next(index + 1), first_interval=0.4, persistent=True
            )

        redraw_rounds(12, finish_round)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        log("STAGE01B_KS_SHOTS_FAIL")
        try:
            bpy.ops.wm.quit_blender()
        except Exception:  # noqa: BLE001
            pass


def phase_shots() -> None:
    try:
        log("START")
        take_next(0)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        log("STAGE01B_KS_SHOTS_FAIL")


def main() -> None:
    LOG.write_text("", encoding="utf-8")
    bpy.context.preferences.view.show_splash = False
    if MODULE not in bpy.context.preferences.addons:
        result = bpy.ops.preferences.addon_enable(module=MODULE)
        log("ENABLE", MODULE, result)
    result = bpy.ops.wm.read_homefile(app_template=TEMPLATE_ID, load_ui=True)
    log("LOAD_TEMPLATE", TEMPLATE_ID, result)
    bpy.app.timers.register(phase_shots, first_interval=WAIT, persistent=True)


if __name__ == "__main__":
    if bpy.app.background:
        raise SystemExit("take_stage01b_ks_shots.py must run in the Blender GUI (no -b)")
    main()
