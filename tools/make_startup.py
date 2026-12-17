#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate the Plinth Studio app template's ``startup.blend`` headlessly.

Run inside headless Blender::

    blender -b --factory-startup --python tools/make_startup.py
    blender -b --factory-startup --python tools/make_startup.py -- --output /tmp/x.blend --no-mirror

The generated file contains an empty scene, metric units displayed in millimetres,
Cycles as the render engine and a single workspace/screen named "Plinth" with one
normal (non-fullscreen, ``show_fullscreen == False``) 3D Viewport area whose header
is visible. The generated layout is deterministic across runs.

Why a seed file: in Blender 5.2.6 ``screen.area_close`` and ``screen.area_join``
recurse forever in background mode (``-b``; the hidden window is 0x0).
``screen.screen_full_area`` can make a single-area screen headlessly, but it is a
maximised fullscreen screen: a GUI check showed it opens as a blank grey window
with no visible Viewport and a "Back to Previous" button whose operator fails
with "Error: No fullscreen areas were found". Building the normal screen in a real
GUI window works on macOS/Linux, but the Windows CI runner has no usable
WGL/OpenGL context, so GUI Blender stalls there. ``tools/startup_seed.blend`` is
therefore a minimal normal single-viewport screen created once with Blender 5.2.6
in the GUI and committed. This script opens it headlessly, empties the scene,
applies the unit/render settings and names, validates the normal screen, and saves
the addon copy and app_template mirror.

Never hand-edit a committed ``startup.blend``. Change this script or the seed and
run ``make startup``.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ADDON_TEMPLATE_DIR = REPO_ROOT / "addon" / "plinth" / "app_template" / "plinth_studio"
MIRROR_TEMPLATE_DIR = REPO_ROOT / "app_template" / "plinth_studio"
DEFAULT_OUTPUT = ADDON_TEMPLATE_DIR / "startup.blend"
SEED_FILE = Path(__file__).resolve().parent / "startup_seed.blend"
TEMPLATE_NAME = "Plinth"


def build_startup(output: Path) -> None:
    """Build and save the startup file. Must be called inside Blender."""
    try:
        import bpy
    except ModuleNotFoundError as exc:  # pragma: no cover - exercised inside Blender only
        raise SystemExit(
            "tools/make_startup.py must run inside Blender, e.g. "
            "blender -b --factory-startup --python tools/make_startup.py"
        ) from exc

    if not SEED_FILE.is_file():
        raise RuntimeError(f"missing startup seed template: {SEED_FILE}")
    result = bpy.ops.wm.open_mainfile(filepath=str(SEED_FILE), load_ui=True)
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not open seed template {SEED_FILE}: {result}")

    if bpy.data.objects:
        bpy.data.batch_remove(ids=list(bpy.data.objects))

    scene = bpy.context.scene
    # Millimetres in the UI, metres internally (docs/CONVENTIONS.md).
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    scene.unit_settings.length_unit = "MILLIMETERS"
    scene.render.engine = "CYCLES"

    workspaces = list(bpy.data.workspaces)
    screens = list(bpy.data.screens)
    if len(workspaces) != 1 or len(screens) != 1:
        raise RuntimeError(
            f"seed must have one workspace and one screen, got {len(workspaces)}/{len(screens)}"
        )
    workspace = workspaces[0]
    screen = screens[0]
    if screen.show_fullscreen or screen.is_temporary:
        raise RuntimeError("seed screen must be a normal (non-fullscreen) screen")
    if [area.type for area in screen.areas] != ["VIEW_3D"]:
        raise RuntimeError("seed screen must contain exactly one 3D Viewport area")
    if not any(region.type == "HEADER" for region in screen.areas[0].regions):
        raise RuntimeError("seed 3D Viewport must have a visible header")

    screen.name = TEMPLATE_NAME
    workspace.name = TEMPLATE_NAME
    if [s.name for s in workspace.screens] != [TEMPLATE_NAME]:
        raise RuntimeError("seed workspace must reference only the Plinth screen")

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

    output = args.output.resolve()
    build_startup(output)
    print(f"Wrote {output}")
    if not args.no_mirror:
        mirror_template(output, args.template_dir, args.mirror_dir)
        print(f"Mirrored template to {args.mirror_dir.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

