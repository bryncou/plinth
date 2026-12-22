#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""GUI screenshots for the Studio camera frame and its Surround choices (Blender 5.2.2 GUI).

Run with the extension installed in a throw-away ``BLENDER_USER_RESOURCES`` folder::

    BLENDER_USER_RESOURCES=<temp user dir> \\
        /Applications/Blender.app/Contents/MacOS/Blender --factory-startup \\
        --window-geometry 20 40 1440 900 --python tools/take_camera_frame_shots.py

Saves, in ``handback/img/STAGE-01b/`` (or ``PLINTH_A_SHOTS``):
- ``A-screen.png``: the default surround (Dark grey);
- ``A-surround-white.png``: ``scene.plinth.surround = 'WHITE'``;
- ``A-surround-black.png``: ``scene.plinth.surround = 'BLACK'``.

Progress goes to ``/tmp/stage01b_camera_frame_shots.log`` and ends in
``CAMERA_FRAME_SHOTS_OK`` on success.
"""

from __future__ import annotations

import os
import traceback
from pathlib import Path

import bpy

MODULE = os.environ.get("PLINTH_EXTENSION_MODULE", "bl_ext.user_default.plinth")
REPO = Path(__file__).resolve().parents[1]
SHOTS = Path(
    os.environ.get("PLINTH_A_SHOTS", str(REPO / "handback" / "img" / "STAGE-01b"))
)
LOG = Path(os.environ.get("PLINTH_CAMERA_SHOTS_LOG", "/tmp/stage01b_camera_frame_shots.log"))
WAIT = float(os.environ.get("PLINTH_SCREEN_WAIT", "6.0"))
TEMPLATE_ID = "plinth_studio"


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


def centre_area(screen):
    matches = [area for area in screen.areas if area.type == "VIEW_3D"]
    return matches[0] if matches else None


def log_state(label: str) -> None:
    screen = studio_screen()
    centre = centre_area(screen)
    space = centre.spaces.active if centre is not None else None
    scene = bpy.context.scene
    camera = scene.camera
    theme = bpy.context.preferences.themes[0].view_3d
    log(
        label,
        "workspace", bpy.context.window.workspace.name,
        "area", (centre.x, centre.y, centre.width, centre.height) if centre is not None else None,
        "perspective", getattr(getattr(space, "region_3d", None), "view_perspective", None),
        "camera_zoom", getattr(getattr(space, "region_3d", None), "view_camera_zoom", None),
        "show_passepartout", getattr(getattr(camera, "data", None), "show_passepartout", None),
        "passepartout_alpha", getattr(getattr(camera, "data", None), "passepartout_alpha", None),
        "surround", getattr(getattr(scene, "plinth", None), "surround", None),
        "theme_camera_passepartout", tuple(theme.camera_passepartout),
        "resolution", (scene.render.resolution_x, scene.render.resolution_y),
    )


def _after(delay: float, callback) -> None:
    """Run ``callback`` on a later timer tick, after Blender has repainted the window."""

    def tick():
        try:
            callback()
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        return None

    tick.__name__ = "camera_frame_step"
    bpy.app.timers.register(tick, first_interval=delay, persistent=True)


def screenshot(name: str) -> Path:
    path = SHOTS / name
    SHOTS.mkdir(parents=True, exist_ok=True)
    win = window()
    screen = studio_screen()
    for area in screen.areas:
        try:
            area.tag_redraw()
        except Exception:  # noqa: BLE001
            pass
    with bpy.context.temp_override(window=win, screen=screen):
        result = bpy.ops.screen.screenshot(filepath=str(path))
    log("SHOT", name, result, path.stat().st_size if path.is_file() else None)
    return path


def _finish() -> None:
    try:
        log_state("FINAL")
        log("CAMERA_FRAME_SHOTS_OK")
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        log("CAMERA_FRAME_SHOTS_FAIL")
    try:
        bpy.ops.wm.quit_blender()
    except Exception:  # noqa: BLE001
        pass

# (surround ident, screenshot file name); the first shot is the default surround.
SHOT_STEPS: tuple[tuple[str, str], ...] = (
    ("DARK_GREY", "A-screen.png"),
    ("WHITE", "A-surround-white.png"),
    ("BLACK", "A-surround-black.png"),
)
SETTLE = 2.0


def phase_shots() -> None:
    try:
        log("WINDOW", window().x, window().y, window().width, window().height)
        log("SCREEN", studio_screen().name)
        scene = bpy.context.scene
        log_state("START")

        def step(index: int) -> None:
            if index >= len(SHOT_STEPS):
                scene.plinth.surround = "DARK_GREY"
                _after(1.5, _finish)
                return
            ident, name = SHOT_STEPS[index]
            scene.plinth.surround = ident

            def capture() -> None:
                log_state(ident)
                screenshot(name)
                _after(SETTLE, lambda: step(index + 1))

            # Wait for Blender's event loop to repaint with the new surround colour.
            _after(SETTLE, capture)

        _after(SETTLE, lambda: step(0))
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        _finish()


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
        raise SystemExit("take_camera_frame_shots.py must run in the Blender GUI (no -b)")
    main()

