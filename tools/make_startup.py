#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate the Plinth Studio app template's ``startup.blend`` in a real window.

Run inside Blender with a GUI window (do not pass ``-b``)::

    blender --factory-startup --window-geometry 0 0 1440 900 \
        --python tools/make_startup.py
    blender --factory-startup --window-geometry 0 0 1440 900 \
        --python tools/make_startup.py -- --output /tmp/x.blend --no-mirror

The file contains an empty scene, metric units displayed in millimetres, Cycles
as the render engine and a single workspace/screen named "Plinth" with one normal
(non-fullscreen) 3D Viewport area whose header is visible.

Why a real window: in Blender 5.2.6 ``screen.area_close`` and ``screen.area_join``
recurse forever in background mode (``-b``; the hidden window is 0x0). The script
therefore runs with a GUI window, closes the factory Outliner/Properties/Timeline
with ``screen.area_close``, keeps the 3D Viewport as a normal screen
(``show_fullscreen == False``), saves, and quits Blender when done. On headless
Linux CI the Blender tests run under ``xvfb-run``.

Never hand-edit a committed ``startup.blend``. Change this script and run
``make startup``; ``app_template/plinth_studio/`` is a development mirror copied
from the addon by this script.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import traceback
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ADDON_TEMPLATE_DIR = REPO_ROOT / "addon" / "plinth" / "app_template" / "plinth_studio"
MIRROR_TEMPLATE_DIR = REPO_ROOT / "app_template" / "plinth_studio"
DEFAULT_OUTPUT = ADDON_TEMPLATE_DIR / "startup.blend"
TEMPLATE_NAME = "Plinth"


def _close_extra_areas(window: object, screen: object) -> None:
    """Close every area except one 3D Viewport using the GUI operator."""
    import bpy

    for _ in range(16):
        areas = screen.areas  # type: ignore[attr-defined]
        if len(areas) == 1 and areas[0].type == "VIEW_3D":
            return
        targets = [area for area in areas if area.type != "VIEW_3D"]
        target = targets[0] if targets else areas[-1]
        target_type = target.type
        region = next((r for r in target.regions if r.type == "WINDOW"), None)
        print(f"[make_startup] closing {target_type}", flush=True)
        with bpy.context.temp_override(window=window, screen=screen, area=target, region=region):
            result = bpy.ops.screen.area_close()
        print(f"[make_startup] closed {target_type}: {result}", flush=True)
        if result != {"FINISHED"}:
            raise RuntimeError(f"screen.area_close failed: {result}")
    raise RuntimeError("could not reduce the layout to one 3D Viewport area")


def build_startup(output: Path) -> None:
    """Build and save the startup file. Must be called in a Blender GUI window."""
    try:
        import bpy
    except ModuleNotFoundError as exc:  # pragma: no cover - exercised inside Blender only
        raise SystemExit(
            "tools/make_startup.py must run inside Blender with a GUI window, e.g. "
            "blender --factory-startup --window-geometry 0 0 1440 900 "
            "--python tools/make_startup.py"
        ) from exc

    if bpy.app.background:
        raise RuntimeError(
            "make_startup.py needs a real Blender window (do not pass -b); "
            "on headless Linux run it under xvfb-run"
        )

    print("[make_startup] resetting to empty factory settings", flush=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    print("[make_startup] reset done", flush=True)

    scene = bpy.context.scene
    # Millimetres in the UI, metres internally (docs/CONVENTIONS.md).
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    scene.unit_settings.length_unit = "MILLIMETERS"
    scene.render.engine = "CYCLES"

    window = bpy.context.window_manager.windows[0]
    screen = window.screen
    print(
        "[make_startup] closing factory areas, have",
        [(a.type, a.width, a.height) for a in screen.areas],
        flush=True,
    )
    _close_extra_areas(window, screen)

    if len(screen.areas) != 1 or screen.areas[0].type != "VIEW_3D":
        raise RuntimeError("expected exactly one 3D Viewport area")
    if screen.show_fullscreen or screen.is_temporary:
        raise RuntimeError("expected a normal (non-fullscreen) screen")

    # Keep only the Layout workspace and its normal screen; rename both to Plinth.
    bpy.data.batch_remove(ids=[w for w in bpy.data.workspaces if w.name != "Layout"])
    bpy.data.batch_remove(ids=[s for s in bpy.data.screens if s != screen])
    screen.name = TEMPLATE_NAME
    bpy.data.workspaces["Layout"].name = TEMPLATE_NAME

    # Deterministic output: no .blend1 backup files when regenerating in place.
    bpy.context.preferences.filepaths.save_version = 0
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(output), check_existing=False)
    backup = output.with_suffix(output.suffix + "1")
    if backup.exists():
        backup.unlink()


def mirror_template(output: Path, template_dir: Path, mirror_dir: Path) -> None:
    """Copy the template source and generated startup.blend to the dev mirror."""
    mirror_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(template_dir / "__init__.py", mirror_dir / "__init__.py")
    shutil.copyfile(output, mirror_dir / "startup.blend")


def script_args(argv: list[str] | None = None) -> list[str]:
    if argv is not None:
        return argv
    raw = sys.argv
    return raw[raw.index("--") + 1 :] if "--" in raw else []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--template-dir", type=Path, default=ADDON_TEMPLATE_DIR)
    parser.add_argument("--mirror-dir", type=Path, default=MIRROR_TEMPLATE_DIR)
    parser.add_argument("--no-mirror", action="store_true", help="do not update app_template/")
    args = parser.parse_args(script_args(argv))

    try:
        import bpy
    except ModuleNotFoundError as exc:  # pragma: no cover - exercised inside Blender only
        raise SystemExit(
            "tools/make_startup.py must run inside Blender with a GUI window, e.g. "
            "blender --factory-startup --window-geometry 0 0 1440 900 "
            "--python tools/make_startup.py"
        ) from exc

    if bpy.app.background:
        print(
            "tools/make_startup.py must run in a Blender window (without -b); "
            "on headless Linux use xvfb-run",
            file=sys.stderr,
            flush=True,
        )
        os._exit(2)

    output = args.output.resolve()
    template_dir = args.template_dir.resolve()
    mirror_dir = args.mirror_dir.resolve()
    no_mirror = args.no_mirror

    def _finish() -> None:
        try:
            print("[make_startup] window ready", flush=True)
            build_startup(output)
            print(f"Wrote {output}", flush=True)
            if not no_mirror:
                mirror_template(output, template_dir, mirror_dir)
                print(f"Mirrored template to {mirror_dir}", flush=True)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            sys.stdout.flush()
            sys.stderr.flush()
            os._exit(1)
        bpy.ops.wm.quit_blender()

    print("[make_startup] scheduling build in the Blender window", flush=True)
    bpy.app.timers.register(_finish, first_interval=1.5)
    return 0


if __name__ == "__main__":
    main()
