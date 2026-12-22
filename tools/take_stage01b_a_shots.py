#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""GUI gate screenshots for Stage 01b Step A (Blender 5.2.2 GUI, not ``-b``).

Run with the extension installed in a throw-away ``BLENDER_USER_RESOURCES`` folder::

    BLENDER_USER_RESOURCES=<temp user dir> \\
        /Applications/Blender.app/Contents/MacOS/Blender --factory-startup \\
        --window-geometry 20 40 1440 900 --python tools/take_stage01b_a_shots.py

(The macOS window manager clamps a 1440x900 window to the display's usable height, so the
window is 1440x829 points on a 1512x982 display; the saved PNGs are 2880x1658 pixels,
larger than 1440x900.)

The script turns the splash off, opens the Plinth Studio template, waits for the screen
contract's timer steps to turn the Library into the Plinth Asset Browser, resizes the window
to 1440x900, saves ``handback/img/STAGE-01b/A-screen.png``, then sends real N, T and Ctrl+]
key presses to the centre viewport through macOS CoreGraphics events (the same path as the
keyboard) and saves ``handback/img/STAGE-01b/A-keys.png``. All Blender work runs from
``bpy.app.timers`` callbacks; progress goes to ``/tmp/stage01b_a_shots.log``, ending in
``STAGE01B_A_SHOTS_OK`` on success.
"""

from __future__ import annotations

import os
import subprocess
import traceback
from pathlib import Path

import bpy

MODULE = os.environ.get("PLINTH_EXTENSION_MODULE", "bl_ext.user_default.plinth")
REPO = Path(__file__).resolve().parents[1]
SHOTS = Path(
    os.environ.get("PLINTH_A_SHOTS", str(REPO / "handback" / "img" / "STAGE-01b"))
)
LOG = Path(os.environ.get("PLINTH_A_SHOTS_LOG", "/tmp/stage01b_a_shots.log"))
WAIT = float(os.environ.get("PLINTH_SCREEN_WAIT", "6.0"))
WIDTH = int(os.environ.get("PLINTH_SHOT_WIDTH", "1440"))
HEIGHT = int(os.environ.get("PLINTH_SHOT_HEIGHT", "900"))
TEMPLATE_ID = "plinth_studio"

_WARP_SCRIPT = r"""
ObjC.import('AppKit');
ObjC.import('CoreGraphics');
function run(argv) {
  var pid = parseInt(argv[0], 10);
  var x = parseFloat(argv[1]);
  var y = parseFloat(argv[2]);
  var app = $.NSRunningApplication.runningApplicationWithProcessIdentifier(pid);
  for (var i = 0; i < 40; i++) {
    var name = ObjC.unwrap($.NSWorkspace.sharedWorkspace.frontmostApplication.localizedName) || '';
    if (name.indexOf('Blender') === 0) { break; }
    app.activateWithOptions(3);
    $.NSThread.sleepForTimeInterval(0.15);
  }
  var warp = $.CGWarpMouseCursorPosition($.CGPointMake(x, y));
  $.NSThread.sleepForTimeInterval(0.3);
  var p = $.NSEvent.mouseLocation;
  console.log('WARP ' + warp + ' to=' + x + ',' + y + ' mouse=' + p.x + ',' + p.y);
  return 'WARPED';
}
"""

# One macOS virtual keycode: 45 = N, 17 = T, 30 = ] (British layout, same as US).
# The script activates Blender first and reports the frontmost application so the log proves
# the key went to Blender, not to the terminal that launched it.
_KEY_SCRIPT = r"""
ObjC.import('AppKit');
ObjC.import('CoreGraphics');
function frontName() {
  return ObjC.unwrap($.NSWorkspace.sharedWorkspace.frontmostApplication.localizedName) || '';
}
function activate(app) {
  for (var i = 0; i < 40; i++) {
    if (frontName().indexOf('Blender') === 0) { return true; }
    app.activateWithOptions(3);
    $.NSThread.sleepForTimeInterval(0.15);
  }
  return frontName().indexOf('Blender') === 0;
}
function run(argv) {
  var pid = parseInt(argv[0], 10);
  var code = parseInt(argv[1], 10);
  var ctrl = argv[2] === '1';
  var app = $.NSRunningApplication.runningApplicationWithProcessIdentifier(pid);
  if (!activate(app)) {
    return 'NOT_FRONT front=' + frontName();
  }
  var before = frontName();
  var src = $.CGEventSourceCreate($.kCGEventSourceStateHIDSystemState);
  var down = $.CGEventCreateKeyboardEvent(src, code, true);
  var up = $.CGEventCreateKeyboardEvent(src, code, false);
  if (ctrl) {
    $.CGEventSetFlags(down, $.kCGEventFlagMaskControl);
    $.CGEventSetFlags(up, $.kCGEventFlagMaskControl);
  }
  $.CGEventPost($.kCGHIDEventTap, down);
  $.NSThread.sleepForTimeInterval(0.1);
  $.CGEventPost($.kCGHIDEventTap, up);
  $.NSThread.sleepForTimeInterval(0.2);
  return 'KEY_SENT front=' + before + ' after=' + frontName();
}
"""

# The N, T and Ctrl+] presses the gate asks for, in order.
_GATE_KEYS = (("N", 45, False), ("T", 17, False), ("Ctrl+]", 30, True))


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


def area_dump(screen) -> None:
    for area in screen.areas:
        space = area.spaces.active
        params = getattr(space, "params", None) if space is not None else None
        log(
            "AREA",
            area.type,
            area.ui_type,
            "x", area.x,
            "y", area.y,
            "w", area.width,
            "h", area.height,
            "library", getattr(params, "asset_library_reference", None) if params else None,
            "display", getattr(params, "display_type", None) if params else None,
            "display_size", getattr(params, "display_size", None) if params else None,
            "show_ui", getattr(space, "show_region_ui", None) if space else None,
            "show_toolbar", getattr(space, "show_region_toolbar", None) if space else None,
            "show_asset_shelf", getattr(space, "show_region_asset_shelf", None) if space else None,
            "shading", getattr(getattr(space, "shading", None), "type", None),
            "perspective", getattr(getattr(space, "region_3d", None), "view_perspective", None),
            "overlays", getattr(getattr(space, "overlay", None), "show_overlays", None),
            "regions", [(region.type, region.width, region.height) for region in area.regions],
        )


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

    tick.__name__ = "stage01b_redraw"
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


def centre_area(screen):
    matches = [area for area in screen.areas if area.type == "VIEW_3D"]
    return matches[0] if matches else None


def send_keys() -> None:
    win = window()
    area = centre_area(win.screen) or centre_area(studio_screen())
    if area is None:
        raise RuntimeError("no VIEW_3D area in the Studio screen")
    # CGWindowList gives the window's top-left-origin bounds on the primary display.
    script = Path("/tmp/stage01b_window_bounds.js")
    script.write_text(
        "ObjC.import('CoreGraphics');\n"
        "function run(argv) {\n"
        "  var pid = parseInt(argv[0], 10);\n"
        "  var list = ObjC.deepUnwrap(ObjC.castRefToObject(\n"
        "    $.CGWindowListCopyWindowInfo($.kCGWindowListOptionOnScreenOnly,\n"
        "      $.kCGNullWindowID)));\n"
        "  for (var i = 0; i < list.length; i++) {\n"
        "    var w = list[i];\n"
        "    if (w.kCGWindowOwnerPID === pid && w.kCGWindowLayer === 0) {\n"
        "      var b = w.kCGWindowBounds;\n"
        "      return [b.X, b.Y, b.Width, b.Height].join(' ');\n"
        "    }\n"
        "  }\n"
        "  return '0 0 0 0';\n"
        "}\n",
        encoding="utf-8",
    )
    pid = os.getpid()
    bounds = subprocess.run(
        ["osascript", "-l", "JavaScript", str(script), str(pid)],
        capture_output=True, text=True, check=False,
    )
    log("WINDOW_BOUNDS", bounds.stdout.strip(), bounds.stderr.strip())
    try:
        bx, by, bw, bh = (float(v) for v in bounds.stdout.strip().split())
    except Exception:  # noqa: BLE001
        bx = by = bw = bh = 0.0
    if bw <= 0:
        # Fall back to the Blender window position read from RNA.
        bx, by, bw, bh = float(win.x), 0.0, float(win.width), float(win.height)
    # On a Retina display Blender's area coordinates are in backing pixels while the OS
    # window bounds and the mouse position are in points. Derive the backing scale from
    # the screen's area extents.
    screen = studio_screen()
    max_right = max(item.x + item.width for item in screen.areas)
    max_top = max(item.y + item.height for item in screen.areas)
    scale_x = (max_right + 4.0) / float(win.width)
    scale_y = (max_top + 4.0) / float(win.height)
    # Area coordinates are relative to the window content (bottom-left origin); the OS
    # window bounds are top-left origin and include the title bar. The content's bottom
    # edge is the bottom of the OS window bounds.
    cx_pt = (area.x + area.width * 0.5) / scale_x
    cy_pt_from_bottom = (area.y + area.height * 0.5) / scale_y
    gx = bx + cx_pt
    gy = by + bh - cy_pt_from_bottom
    log("VIEW3D_CENTRE", "area", area.x, area.y, area.width, area.height,
        "win", win.x, win.y, win.width, win.height,
        "scale", round(scale_x, 3), round(scale_y, 3), "global", gx, gy)
    warp = Path("/tmp/stage01b_warp.js")
    warp.write_text(_WARP_SCRIPT, encoding="utf-8")
    result = subprocess.run(
        ["osascript", "-l", "JavaScript", str(warp), str(pid), str(gx), str(gy)],
        capture_output=True, text=True, check=False,
    )
    log("WARP_FOCUS", result.returncode, result.stdout.strip(), result.stderr.strip())


def log_centre_state(label: str) -> None:
    screen = studio_screen()
    centre = centre_area(screen)
    if centre is None:
        log(label, "NO_VIEW3D")
        return
    space = centre.spaces.active
    log(
        label,
        "ui", bool(space.show_region_ui),
        "toolbar", bool(space.show_region_toolbar),
        "tool_header", bool(space.show_region_tool_header),
        "asset_shelf", bool(space.show_region_asset_shelf),
        "shading", space.shading.type,
        "perspective", space.region_3d.view_perspective,
        "regions", [(r.type, r.width, r.height) for r in centre.regions],
    )


def press_next_key(index: int = 0) -> None:
    try:
        log_centre_state(f"BEFORE_KEY_{index}")
        if index >= len(_GATE_KEYS):
            log("AFTER_KEYS")
            area_dump(studio_screen())
            log_centre_state("AFTER_KEYS")
            redraw_rounds(4, lambda: _finish())
            return
        name, code, ctrl = _GATE_KEYS[index]
        keys = Path("/tmp/stage01b_send_key.js")
        keys.write_text(_KEY_SCRIPT, encoding="utf-8")
        result = subprocess.run(
            ["osascript", "-l", "JavaScript", str(keys), str(os.getpid()),
             str(code), "1" if ctrl else "0"],
            capture_output=True, text=True, check=False,
        )
        log("KEY", name, result.returncode, result.stdout.strip(), result.stderr.strip())

        def next_round():
            press_next_key(index + 1)
            return None

        bpy.app.timers.register(next_round, first_interval=1.0, persistent=True)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        _finish()


def phase_after_keys() -> None:
    press_next_key(0)


def _finish() -> None:
    try:
        screenshot("A-keys.png")
        log("STAGE01B_A_SHOTS_OK")
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        log("STAGE01B_A_SHOTS_FAIL")
    try:
        bpy.ops.wm.quit_blender()
    except Exception:  # noqa: BLE001
        pass


def phase_screen() -> None:
    try:
        win = window()
        # Window.width/height are read-only in RNA, so the launch uses --window-geometry.
        log("WINDOW", win.x, win.y, win.width, win.height)
        try:
            for entry in bpy.context.preferences.filepaths.asset_libraries:
                log(
                    "ASSET_LIBRARY",
                    repr(entry.name),
                    repr(entry.path),
                    "exists", os.path.exists(entry.path),
                    "enabled", getattr(entry, "enabled", None),
                )
        except Exception as exc:  # noqa: BLE001
            log("ASSET_LIBRARY_ERR", repr(exc))
        try:
            import importlib

            lib_mod = importlib.import_module(MODULE + ".ui.library")
            log(
                "PLINTH_LIBRARY_FILE",
                lib_mod.finishes_library_file(),
                os.path.exists(str(lib_mod.finishes_library_file())),
            )
        except Exception as exc:  # noqa: BLE001
            log("PLINTH_LIBRARY_FILE_ERR", repr(exc))
        screen = studio_screen()
        log("SCREEN", screen.name)
        area_dump(screen)

        def take_screen():
            try:
                path = screenshot("A-screen.png")
                log("A_SCREEN", path, path.stat().st_size if path.is_file() else None)
            except Exception:  # noqa: BLE001
                traceback.print_exc()
            try:
                send_keys()
            except Exception:  # noqa: BLE001
                traceback.print_exc()
            bpy.app.timers.register(phase_after_keys, first_interval=1.5, persistent=True)

        redraw_rounds(5, take_screen)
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
    bpy.app.timers.register(phase_screen, first_interval=WAIT, persistent=True)


if __name__ == "__main__":
    if bpy.app.background:
        raise SystemExit("take_stage01b_a_shots.py must run in the Blender GUI (no -b)")
    main()
