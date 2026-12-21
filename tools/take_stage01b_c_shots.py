#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""GUI gate screenshots for Stage 01b Step C (Blender 5.2.2 GUI, not ``-b``).

Run with the extension installed in a throw-away ``BLENDER_USER_RESOURCES`` folder::

    BLENDER_USER_RESOURCES=<temp user dir> \\
        /Applications/Blender.app/Contents/MacOS/Blender --factory-startup \\
        --window-geometry 20 40 1440 900 --python tools/take_stage01b_c_shots.py

Turns the splash off, opens the Plinth Studio template, selects the sample part
``Speaker Body``, then for each of the Scene, Material and Camera tabs sets
``wm.plinth_ui.project_tab``, waits for redraws and saves
``handback/img/STAGE-01b/C-tab-<tab>.png``. Logs the Properties ``space.context`` and
``pin_id`` for every tab and ends with ``STAGE01B_C_SHOTS_OK`` in
``/tmp/stage01b_c_shots.log``.
"""

from __future__ import annotations

import os
import traceback
from pathlib import Path

import bpy

MODULE = os.environ.get("PLINTH_EXTENSION_MODULE", "bl_ext.user_default.plinth")
REPO = Path(__file__).resolve().parents[1]
SHOTS = Path(
    os.environ.get("PLINTH_C_SHOTS", str(REPO / "handback" / "img" / "STAGE-01b"))
)
LOG = Path(os.environ.get("PLINTH_C_SHOTS_LOG", "/tmp/stage01b_c_shots.log"))
WAIT = float(os.environ.get("PLINTH_SCREEN_WAIT", "6.0"))
TEMPLATE_ID = "plinth_studio"

SHOTS_TO_TAKE = (
    ("SCENE", "C-tab-scene.png"),
    ("MATERIAL", "C-tab-material.png"),
    ("CAMERA", "C-tab-camera.png"),
)
_ONLY = os.environ.get("PLINTH_C_ONLY", "").strip()
if _ONLY:
    SHOTS_TO_TAKE = tuple(item for item in SHOTS_TO_TAKE if item[0] in _ONLY.split(","))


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


def project_area(screen):
    for area in screen.areas:
        if area.type == "PROPERTIES":
            return area
    return None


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

    tick.__name__ = "stage01b_c_redraw"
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


def visible_panels(space) -> list[str]:
    """Registered Properties panels whose context and poll match the current space."""
    try:
        import bl_app_override
    except Exception:  # noqa: BLE001
        return []
    current = str(space.context).lower()
    names: list[str] = []
    for cls in bl_app_override.class_filter(bpy.types.Panel):
        if getattr(cls, "bl_space_type", "") != "PROPERTIES":
            continue
        if getattr(cls, "bl_region_type", "") != "WINDOW":
            continue
        raw = getattr(cls, "bl_context", "") or ""
        contexts = [raw] if isinstance(raw, str) else list(raw)
        if current not in [str(item).lower() for item in contexts]:
            continue
        try:
            if not cls.poll(bpy.context):
                continue
        except Exception:  # noqa: BLE001
            continue
        names.append(cls.__name__)
    return sorted(names)


def log_space(tab: str) -> None:
    screen = studio_screen()
    area = project_area(screen)
    if area is None:
        log("SPACE", tab, "no PROPERTIES area")
        return
    space = area.spaces.active
    log(
        "SPACE",
        tab,
        "context",
        space.context,
        "pin_id",
        getattr(space.pin_id, "name", None) if space.pin_id is not None else None,
        "use_pin_id",
        space.use_pin_id,
        "region_w",
        area.width,
    )
    log("PANELS", tab, ",".join(visible_panels(space)))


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
    active = bpy.context.view_layer.objects.active
    log("ACTIVE", active.name if active is not None else None)
    import importlib

    project_tabs = importlib.import_module(MODULE + ".ui.project_tabs")
    project_tabs.apply(bpy.context)


def take_next(index: int = 0) -> None:
    try:
        if index >= len(SHOTS_TO_TAKE):
            log("STAGE01B_C_SHOTS_OK")
            try:
                bpy.ops.wm.quit_blender()
            except Exception:  # noqa: BLE001
                pass
            return
        tab, filename = SHOTS_TO_TAKE[index]
        import importlib

        project_tabs = importlib.import_module(MODULE + ".ui.project_tabs")
        project_tabs.set_tab(bpy.context, tab)
        project_tabs.apply(bpy.context, tab)
        log("TAB", bpy.context.window_manager.plinth_ui.project_tab)

        def finish_round() -> None:
            try:
                log_space(tab)
                screenshot(filename)
            except Exception:  # noqa: BLE001
                traceback.print_exc()
            # Let Blender settle the captured frame before switching to the next tab.
            bpy.app.timers.register(
                lambda: take_next(index + 1), first_interval=0.4, persistent=True
            )

        redraw_rounds(10, finish_round)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        log("STAGE01B_C_SHOTS_FAIL")
        try:
            bpy.ops.wm.quit_blender()
        except Exception:  # noqa: BLE001
            pass


def phase_tabs() -> None:
    try:
        win = window()
        log("WINDOW", win.x, win.y, win.width, win.height)
        screen = studio_screen()
        log("SCREEN", screen.name)
        select_part()
        take_next(0)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        log("STAGE01B_C_SHOTS_FAIL")


def main() -> None:
    LOG.write_text("", encoding="utf-8")
    bpy.context.preferences.view.show_splash = False
    if MODULE not in bpy.context.preferences.addons:
        result = bpy.ops.preferences.addon_enable(module=MODULE)
        log("ENABLE", MODULE, result)
    result = bpy.ops.wm.read_homefile(app_template=TEMPLATE_ID, load_ui=True)
    log("LOAD_TEMPLATE", TEMPLATE_ID, result)
    bpy.app.timers.register(phase_tabs, first_interval=WAIT, persistent=True)


if __name__ == "__main__":
    if bpy.app.background:
        raise SystemExit("take_stage01b_c_shots.py must run in the Blender GUI (no -b)")
    main()
