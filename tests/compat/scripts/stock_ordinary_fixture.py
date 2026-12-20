# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stock-Blender helper: ordinary file with simple/Python drivers and an absolute image."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, drivers_snapshot, emit, images_snapshot


def main() -> int:
    args = cli_args()
    if len(args) < 3:
        raise SystemExit("usage: stock_ordinary_fixture.py -- <in.blend> <out.blend> <image.png>")
    source, target, image_path = args[0], args[1], Path(args[2]).resolve()

    import bpy

    if bpy.ops.wm.open_mainfile(filepath=source, load_ui=True) != {"FINISHED"}:
        raise RuntimeError(f"could not open {source}")
    obj = bpy.data.objects.get("Stock Plate")
    if obj is None:
        obj = next((item for item in bpy.data.objects if item.type == "MESH"), None)
    if obj is None:
        obj = next(iter(bpy.data.objects), None)
    if obj is None:
        raise RuntimeError("source has no object for drivers")
    for index, expression in ((0, "sin(frame)*0.1"), (1, 'len("ab")')):
        fcurve = obj.driver_add("location", index)
        fcurve.driver.type = "SCRIPTED"
        fcurve.driver.expression = expression
        fcurve.driver.use_self = False
    bpy.context.view_layer.update()

    image_path.parent.mkdir(parents=True, exist_ok=True)
    source_image = bpy.data.images.new("External Label Source", width=8, height=8, alpha=True)
    source_image.filepath_raw = str(image_path)
    source_image.file_format = "PNG"
    source_image.save()
    external = bpy.data.images.load(str(image_path), check_existing=False)
    external.use_fake_user = True
    bpy.data.images.remove(source_image)

    bpy.context.preferences.filepaths.save_version = 0
    bpy.context.preferences.filepaths.use_relative_paths = False
    result = bpy.ops.wm.save_as_mainfile(
        filepath=target, copy=False, relative_remap=False
    )
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not save {target}")
    emit(
        {
            "source": source,
            "target": target,
            "image_path": str(image_path),
            "drivers": drivers_snapshot(),
            "images": images_snapshot(),
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
