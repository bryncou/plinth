# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Open Blender Settings from the Plinth menu, in a real Studio window.

Clicks the Plinth menu, opens Blender Settings... from it, and checks that the Studio theme
guard puts the user's own surround colour back while Preferences is open and re-applies the
Studio colour when it closes. It also opens Preferences with Cmd+comma, changes a setting and
clicks Save Preferences while in Studio, then opens the material graph and opens Blender
Settings with it open (the graph must survive and open again). Blender quits by itself.
Run it with the extension installed in a throw-away ``BLENDER_USER_RESOURCES`` directory::

    BLENDER_USER_RESOURCES=<temp user dir> \
        blender --enable-event-simulate --python tests/blender/gui/gui_blender_settings.py

Screenshots go to ``PLINTH_GUI_SHOTS`` (default ``handback/img/cad-import/``). Exit status 0
and ``QUIT_BLENDER {'FINISHED'}`` mean every step held.
"""

import importlib
import json
import os
import tempfile
import traceback
from pathlib import Path

import bpy
import numpy as np

MODULE = os.environ.get("PLINTH_MODULE", "bl_ext.user_default.plinth")
REPO = Path(os.environ.get("PLINTH_REPO_ROOT", Path.cwd())).resolve()
SHOTS = Path(os.environ.get("PLINTH_GUI_SHOTS", str(REPO / "handback" / "img" / "cad-import")))
OUT = Path(tempfile.mkdtemp(prefix="plinth-gui-blender-settings-"))
STEP = 0.25
COUNTS = {"menu": 0}


def log(*args):
    print(*args, flush=True)


def mod(name):
    return importlib.import_module(f"{MODULE}.{name}")


def window():
    return bpy.context.window_manager.windows[0]


def screenshot(path: Path, win=None) -> np.ndarray:
    w = win or window()
    with bpy.context.temp_override(window=w):
        result = bpy.ops.screen.screenshot(filepath=str(path))
    assert result == {"FINISHED"}, result
    image = bpy.data.images.load(str(path), check_existing=False)
    width, height = image.size
    pixels = np.empty(width * height * 4, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    bpy.data.images.remove(image)
    return pixels.reshape(height, width, 4)[..., :3]


def redraw(win=None):
    w = win or window()
    with bpy.context.temp_override(window=w):
        try:
            bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
        except Exception:  # noqa: BLE001
            pass


def wait(n):
    for _ in range(n):
        redraw()
        yield


def send(win, kind, value, x=None, y=None, **mods):
    kwargs = dict(type=kind, value=value, **mods)
    if x is not None:
        kwargs["x"] = x
        kwargs["y"] = y
    win.event_simulate(**kwargs)


def prefs_windows():
    return [
        w
        for w in bpy.context.window_manager.windows
        if w.screen
        and w.screen.is_temporary
        and any(area.type == "PREFERENCES" for area in w.screen.areas)
    ]


def close(colour, expected) -> bool:
    return len(colour) == len(expected) and all(
        abs(a - b) < 1e-4 for a, b in zip(colour, expected, strict=True)
    )


def wait_for_prefs(walk, tries=16):
    for _ in range(tries):
        found = prefs_windows()
        if found:
            return found[0]
        redraw()
        yield
    raise AssertionError("Preferences window did not open")


def steps():
    win = window()
    preferences = bpy.context.preferences
    theme = preferences.themes[0].view_3d
    original_passepartout = ORIGINAL["passepartout"]
    original_tooltips = ORIGINAL["tooltips"]
    preferences.use_preferences_save = False
    SHOTS.mkdir(parents=True, exist_ok=True)

    for _ in range(22):
        redraw()
        yield

    # The Studio keeps its surround grey in the theme while it is active.
    studio_colour = tuple(theme.camera_passepartout)
    log("STUDIO_THEME", studio_colour)
    assert not close(studio_colour, original_passepartout), studio_colour
    surround = mod("ui.surround")
    log("GUARD_TIMER_REGISTERED", bpy.app.timers.is_registered(surround._preferences_guard_timer))

    shell = mod("ui.studio_shell")
    original_draw = shell.PLINTH_MT_app.draw

    def draw(self, context):
        COUNTS["menu"] += 1
        return original_draw(self, context)

    shell.PLINTH_MT_app.draw = draw
    shape = screenshot(OUT / "baseline.png").shape
    height = shape[0]
    x, y = 50, height - 28
    win.event_simulate(type="MOUSEMOVE", value="NOTHING", x=x, y=y)
    yield
    win.event_simulate(type="LEFTMOUSE", value="PRESS", x=x, y=y)
    yield
    win.event_simulate(type="LEFTMOUSE", value="RELEASE", x=x, y=y)
    yield
    redraw()
    yield
    assert COUNTS["menu"] > 0, "clicking Plinth did not open its menu"
    screenshot(SHOTS / "C-blender-settings-menu.png")
    log("MENU_SCREENSHOT_OK")

    # Open Blender Settings... from the open menu: third entry, after the two Studio entries.
    for _ in range(3):
        send(win, "DOWN_ARROW", "PRESS")
        yield
        send(win, "DOWN_ARROW", "RELEASE")
        yield
    send(win, "RET", "PRESS")
    yield
    send(win, "RET", "RELEASE")
    yield
    prefs = yield from wait_for_prefs(None)
    log("MENU_OPENED_PREFS", prefs.screen.name, prefs.screen.is_temporary)
    for _ in range(8):
        redraw(prefs)
        yield
    # Auto-save off: the guard must put the user's own colour back while Preferences is open.
    while prefs_windows():
        if close(tuple(theme.camera_passepartout), original_passepartout):
            break
        redraw()
        yield
    assert close(tuple(theme.camera_passepartout), original_passepartout), (
        "guard did not restore the user's colour while Preferences was open",
        tuple(theme.camera_passepartout),
        original_passepartout,
    )
    log("GUARD_RESTORED_WHILE_PREFS_OPEN")
    screenshot(SHOTS / "C-blender-settings-window.png", prefs)
    log("PREFS_SCREENSHOT_OK")
    with bpy.context.temp_override(window=prefs):
        result = bpy.ops.wm.window_close()
    assert result == {"FINISHED"}, result
    for _ in range(8):
        redraw()
        yield
        if not prefs_windows():
            break
    assert not prefs_windows(), "Preferences window did not close"
    assert close(tuple(theme.camera_passepartout), studio_colour), (
        "Studio colour was not re-applied when Preferences closed",
        tuple(theme.camera_passepartout),
        studio_colour,
    )
    log("STUDIO_COLOUR_REAPPLIED")

    # Cmd+comma (oskey on macOS) opens Preferences too; Studio's filters must not block it.
    send(win, "COMMA", "PRESS", x=300, y=300, oskey=True)
    yield
    send(win, "COMMA", "RELEASE", x=300, y=300, oskey=True)
    yield
    prefs = yield from wait_for_prefs(None)
    log("CMD_COMMA_OPENED_PREFS", prefs.screen.name)
    for _ in range(8):
        redraw(prefs)
        yield
    for _ in range(8):
        if close(tuple(theme.camera_passepartout), original_passepartout):
            break
        redraw(prefs)
        yield
    assert close(tuple(theme.camera_passepartout), original_passepartout), (
        "guard did not restore the user's colour after Cmd+comma",
        tuple(theme.camera_passepartout),
    )
    # Change one setting and click Save Preferences while in Studio with auto-save off.
    preferences.view.show_tooltips = not original_tooltips
    log("SETTING_CHANGED", original_tooltips, bool(preferences.view.show_tooltips))
    with bpy.context.temp_override(window=prefs):
        result = bpy.ops.wm.save_userpref()
    assert result == {"FINISHED"}, result
    log("SAVED_PREFERENCES_WHILE_IN_STUDIO")
    with bpy.context.temp_override(window=prefs):
        result = bpy.ops.wm.window_close()
    assert result == {"FINISHED"}, result
    for _ in range(8):
        redraw()
        yield
        if not prefs_windows():
            break
    assert not prefs_windows(), "Preferences window did not close after save"

    # Material Graph: opening Blender Settings with the graph window open must not break it.
    finish = mod("ui.finish_inspector")
    material = bpy.data.materials.get("Speaker Driver")
    with bpy.context.temp_override(window=win):
        opened = finish.open_graph(bpy.context, material)
    assert opened is True, "material graph did not open"
    for _ in range(6):
        redraw()
        yield
    graph = finish.graph_window()
    assert graph is not None, "material graph window missing"
    send(win, "COMMA", "PRESS", x=300, y=300, oskey=True)
    yield
    send(win, "COMMA", "RELEASE", x=300, y=300, oskey=True)
    yield
    prefs = yield from wait_for_prefs(None)
    for _ in range(8):
        redraw(prefs)
        yield
    assert finish.graph_window() is not None, "Blender Settings broke the material graph window"
    with bpy.context.temp_override(window=prefs):
        result = bpy.ops.wm.window_close()
    assert result == {"FINISHED"}, result
    for _ in range(8):
        redraw()
        yield
        if not prefs_windows():
            break
    assert finish.graph_window() is not None, "the material graph window closed with Preferences"
    with bpy.context.temp_override(window=win):
        opened = finish.open_graph(bpy.context, material)
    assert opened is True, "the material graph could not be opened again"
    for _ in range(6):
        redraw()
        yield
    graph = finish.graph_window()
    assert graph is not None, "the reopened material graph window is missing"
    log("MATERIAL_GRAPH_REOPENED")
    with bpy.context.temp_override(window=graph):
        result = bpy.ops.wm.window_close()
    assert result == {"FINISHED"}, result
    for _ in range(4):
        redraw()
        yield

    log("QUIT_DIRTY", bool(bpy.data.is_dirty))

    def force_exit():
        log("FORCED_EXIT_AFTER_QUIT")
        os._exit(0)

    bpy.app.timers.register(force_exit, first_interval=3.0, persistent=True)
    with bpy.context.temp_override(window=win):
        result = bpy.ops.wm.quit_blender()
    log("QUIT_BLENDER", result)
    os._exit(0)


ORIGINAL = {}


def open_studio():
    if MODULE not in bpy.context.preferences.addons:
        bpy.ops.preferences.addon_enable(module=MODULE)
    preferences = bpy.context.preferences
    theme = preferences.themes[0].view_3d
    ORIGINAL["passepartout"] = tuple(theme.camera_passepartout)
    ORIGINAL["tooltips"] = bool(preferences.view.show_tooltips)
    preferences.use_preferences_save = False
    log("ORIGINAL_PASSEPARTOUT", ORIGINAL["passepartout"])
    log("ORIGINAL_TOOLTIPS", ORIGINAL["tooltips"])
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "original.json").write_text(json.dumps(ORIGINAL), encoding="utf-8")
    preferences.view.show_splash = False
    with bpy.context.temp_override(window=window()):
        bpy.ops.plinth.open_studio()
    bpy.app.timers.register(start, first_interval=5.0, persistent=True)


def run(walk):
    try:
        next(walk)
    except StopIteration:
        log("GUI_DONE")
        os._exit(0)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        os._exit(1)
    return STEP


def start():
    walk = steps()
    bpy.app.timers.register(lambda: run(walk), persistent=True)


bpy.app.timers.register(open_studio, first_interval=1.0, persistent=True)
