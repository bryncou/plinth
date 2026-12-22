#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""GUI check for the Stage 01b Studio screen contract (Blender 5.2.2, not ``-b``).

Run inside a visible Blender GUI with a throw-away user folder that has the extension
installed (see the repository README/tests/blender/run.py for the build/install commands)::

    BLENDER_USER_RESOURCES=<temp user dir> \\
        /Applications/Blender.app/Contents/MacOS/Blender --factory-startup \\
        --python tools/check_screen_gui.py

The script enables the Plinth extension, loads the Plinth Studio app template, waits 3 seconds
for the Window/timers to settle, saves ``/tmp/a1.blend`` and quits. Before quitting it reopens
that file with ``-b`` in a child Blender (the same script with ``-- --inspect``) and prints each
area's ``ui_type``; the leftmost full-height Studio area (the Library) must be ``ASSETS``.
"""

from __future__ import annotations

import os
import subprocess
import sys
import traceback
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
MODULE = os.environ.get("PLINTH_EXTENSION_MODULE", "bl_ext.user_default.plinth")
SAVE_PATH = Path(os.environ.get("PLINTH_SCREEN_BLEND", "/tmp/a1.blend"))
WAIT_SECONDS = float(os.environ.get("PLINTH_SCREEN_WAIT", "3.0"))
TEMPLATE_ID = "plinth_studio"
STUDIO_NAME = "Studio"


def _script_args() -> list[str]:
    raw = sys.argv
    return raw[raw.index("--") + 1 :] if "--" in raw else []


def _library_area(screen):
    areas = [
        area
        for area in screen.areas
        if getattr(area, "type", None) not in {"TOPBAR", "STATUSBAR"}
    ]
    if not areas:
        return None
    max_height = max(area.height for area in areas)
    if max_height <= 1:
        return None
    full_height = [area for area in areas if area.height >= max_height - 1]
    return min(full_height, key=lambda area: (area.x, area.y)) if full_height else None


def _inspect_saved_file() -> int:
    """``-b`` child: print every Studio area's ui_type and check the Library is ASSETS."""
    import bpy

    print(f"CHECK_SCREEN_FILE {bpy.data.filepath}", flush=True)
    workspace = bpy.data.workspaces.get(STUDIO_NAME)
    screens = list(workspace.screens) if workspace is not None else []
    if not screens:
        print("CHECK_SCREEN_FAIL no Studio workspace", flush=True)
        return 1
    ok = True
    library_type = None
    for screen in screens:
        print(f"SCREEN {screen.name}", flush=True)
        for index, area in enumerate(screen.areas):
            space = area.spaces.active
            params = getattr(space, "params", None) if space is not None else None
            reference = getattr(params, "asset_library_reference", None) if params else None
            display = getattr(params, "display_type", None) if params else None
            print(
                f"AREA {index} type={area.type} ui_type={area.ui_type} "
                f"x={area.x} y={area.y} w={area.width} h={area.height} "
                f"library={reference!r} display={display!r}",
                flush=True,
            )
        library = _library_area(screen)
        if library is None:
            print("CHECK_SCREEN_FAIL no leftmost full-height area", flush=True)
            return 1
        library_type = library.ui_type
        print(f"LIBRARY_UI_TYPE {library_type}", flush=True)
        if library_type != "ASSETS":
            ok = False
    print("CHECK_SCREEN_OK" if ok else "CHECK_SCREEN_FAIL", flush=True)
    return 0 if ok else 1


def _run_gui() -> None:
    import bpy

    bpy.context.preferences.view.show_splash = False
    if MODULE not in bpy.context.preferences.addons:
        result = bpy.ops.preferences.addon_enable(module=MODULE)
        print(f"ENABLE {MODULE} {result}", flush=True)
    result = bpy.ops.wm.read_homefile(app_template=TEMPLATE_ID, load_ui=True)
    print(f"LOAD_TEMPLATE {TEMPLATE_ID} {result}", flush=True)

    def finish():
        failure = False
        try:
            window = bpy.context.window_manager.windows[0]
            screen = window.screen
            area_info = []
            for area in screen.areas:
                space = area.spaces.active
                params = getattr(space, "params", None) if space is not None else None
                area_info.append(
                    (
                        area.type,
                        area.ui_type,
                        getattr(params, "asset_library_reference", None) if params else None,
                        getattr(params, "display_type", None) if params else None,
                    )
                )
            print("PRE_SAVE", screen.name, area_info, flush=True)
            bpy.context.preferences.filepaths.save_version = 0
            bpy.ops.wm.save_as_mainfile(filepath=str(SAVE_PATH), check_existing=False)
            print(f"SAVED {SAVE_PATH}", flush=True)
            command = [
                bpy.app.binary_path,
                "-b",
                "--factory-startup",
                str(SAVE_PATH),
                "--python",
                str(Path(__file__).resolve()),
                "--",
                "--inspect",
            ]
            proc = subprocess.run(command, capture_output=True, text=True, check=False)
            output = (proc.stdout or "") + (proc.stderr or "")
            print(output, flush=True)
            print(f"INSPECT_RC {proc.returncode}", flush=True)
            if proc.returncode != 0 or "CHECK_SCREEN_OK" not in output:
                failure = True
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            failure = True
        print("CHECK_SCREEN_FAIL" if failure else "CHECK_SCREEN_OK", flush=True)
        try:
            bpy.ops.wm.quit_blender()
        except Exception:  # noqa: BLE001
            pass
        return None

    bpy.app.timers.register(finish, first_interval=WAIT_SECONDS, persistent=True)
    print(f"WAITING {WAIT_SECONDS}s before saving {SAVE_PATH}", flush=True)


def main() -> int:
    import bpy

    if "--inspect" in _script_args():
        return _inspect_saved_file()
    if bpy.app.background:
        print("check_screen_gui.py must run in the Blender GUI (remove -b)", flush=True)
        return 2
    _run_gui()
    return 0


if __name__ == "__main__":
    _code = main()
    # In the GUI keep Blender alive so the save timer can run; only exit on errors / inspect.
    if _code:
        raise SystemExit(_code)
