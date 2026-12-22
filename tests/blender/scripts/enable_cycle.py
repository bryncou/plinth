# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Enable -> disable -> enable the Plinth extension in a fresh headless Blender.

Run as: blender -b --factory-startup --python enable_cycle.py -- <extension module>
Prints PHASE marker lines and CYCLE_OK. The parent test asserts the console has
no errors or warnings.
"""

from __future__ import annotations

import sys

import bpy

PHASES = ("enable-1", "disable", "enable-2")


def _module_arg() -> str:
    raw = sys.argv
    values = raw[raw.index("--") + 1 :] if "--" in raw else []
    if not values:
        raise SystemExit("usage: ... -- <extension module>")
    return values[0]


def _phase(name: str, result: set[str]) -> None:
    print(f"PHASE {name} {sorted(result)}", flush=True)


def _view_spaces() -> list:
    return [
        area.spaces.active
        for window in bpy.context.window_manager.windows
        for area in window.screen.areas
        if area.type == "VIEW_3D"
    ]


def main() -> None:
    module = _module_arg()
    views = _view_spaces()
    if not views:
        raise RuntimeError("no 3D view to check")
    for space in views:
        space.overlay.show_floor = False

    result = bpy.ops.preferences.addon_enable(module=module)
    if result != {"FINISHED"}:
        raise RuntimeError(f"first enable failed: {result}")
    _phase(PHASES[0], result)
    if module not in bpy.context.preferences.addons:
        raise RuntimeError("extension not enabled after first enable")
    if not hasattr(bpy.types, "PLINTH_OT_hello"):
        raise RuntimeError("operator class missing after first enable")
    if hasattr(bpy.types, "PLINTH_PT_hello"):
        raise RuntimeError("removed placeholder panel is still registered")

    result = bpy.ops.preferences.addon_disable(module=module)
    if result != {"FINISHED"}:
        raise RuntimeError(f"disable failed: {result}")
    _phase(PHASES[1], result)
    if module in bpy.context.preferences.addons:
        raise RuntimeError("extension still enabled after disable")
    if hasattr(bpy.types, "PLINTH_OT_hello"):
        raise RuntimeError("operator class still registered after disable")
    if any(space.overlay.show_floor for space in _view_spaces()):
        raise RuntimeError("disabling changed the user's own viewport overlays")

    result = bpy.ops.preferences.addon_enable(module=module)
    if result != {"FINISHED"}:
        raise RuntimeError(f"second enable failed: {result}")
    _phase(PHASES[2], result)
    if module not in bpy.context.preferences.addons:
        raise RuntimeError("extension not enabled after second enable")
    if not hasattr(bpy.types, "PLINTH_OT_hello"):
        raise RuntimeError("operator class missing after second enable")
    if "hello" not in dir(bpy.ops.plinth):
        raise RuntimeError("operator missing after second enable")
    print("CYCLE_OK", flush=True)


if __name__ == "__main__":
    main()
