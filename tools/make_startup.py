#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate the Plinth Studio app template's ``startup.blend`` headlessly.

Run inside Blender::

    blender -b --factory-startup --python tools/make_startup.py
    blender -b --factory-startup --python tools/make_startup.py -- --output /tmp/x.blend --no-mirror

The file contains an empty scene, metric units displayed in millimetres, Cycles
as the render engine and a single workspace/screen with one full-window 3D
Viewport area. The generated file is deterministic: two runs produce the same
object list, workspace, screen and area layout.

Blender 5.2 bug workaround: ``screen.area_close`` and ``screen.area_join``
recurse forever in background mode (the hidden window is 0x0), so instead of
closing the factory Outliner/Properties/Timeline we call ``screen_full_area``
on the 3D Viewport. That creates a dedicated single-area screen; we keep it,
delete every other screen and workspace, and rename the survivors.

Never hand-edit a committed ``startup.blend``. Change this script and run
``make startup``; ``app_template/plinth_studio/`` is a development mirror copied
from the addon by this script.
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

    bpy.ops.wm.read_factory_settings(use_empty=True)

    scene = bpy.context.scene
    # Millimetres in the UI, metres internally (docs/CONVENTIONS.md).
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    scene.unit_settings.length_unit = "MILLIMETERS"
    scene.render.engine = "CYCLES"

    window = bpy.context.window
    screen = window.screen
    area = next((a for a in screen.areas if a.type == "VIEW_3D"), None)
    if area is None:
        raise RuntimeError("factory startup has no 3D Viewport area")
    region = next((r for r in area.regions if r.type == "WINDOW"), None)
    with bpy.context.temp_override(window=window, screen=screen, area=area, region=region):
        result = bpy.ops.screen.screen_full_area()
    if result != {"FINISHED"}:
        raise RuntimeError(f"screen_full_area failed: {result}")

    # Drop every workspace except Layout, then keep only the single-area screen
    # that screen_full_area created for the maximised 3D Viewport.
    bpy.data.batch_remove(ids=[w for w in bpy.data.workspaces if w.name != "Layout"])

    keep = next(
        (
            s
            for s in bpy.data.screens
            if s.name.startswith("Layout") and [a.type for a in s.areas] == ["VIEW_3D"]
        ),
        None,
    )
    if keep is None:
        raise RuntimeError("screen_full_area did not produce a single 3D Viewport screen")
    bpy.data.batch_remove(ids=[s for s in bpy.data.screens if s != keep])

    keep.name = TEMPLATE_NAME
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

    output = args.output.resolve()
    build_startup(output)
    print(f"Wrote {output}")
    if not args.no_mirror:
        mirror_template(output, args.template_dir, args.mirror_dir)
        print(f"Mirrored template to {args.mirror_dir.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
