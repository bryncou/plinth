# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stock-Blender check: read ``bl_system_properties_get()`` and report ``scene.plinth``."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, emit


def main() -> int:
    args = cli_args()
    if not args:
        raise SystemExit("usage: stock_plinth_system_property.py -- <file.blend>")
    filepath = args[0]

    import bpy

    result = bpy.ops.wm.open_mainfile(filepath=filepath, load_ui=True)
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not open {filepath}: {result}")
    scenes: dict[str, dict[str, object]] = {}
    for scene in sorted(bpy.data.scenes, key=lambda item: item.name):
        system_props = scene.bl_system_properties_get()
        keys = sorted(str(key) for key in system_props.keys()) if system_props is not None else []
        has_plinth = "plinth" in keys
        plinth_keys: list[str] = []
        if has_plinth:
            try:
                plinth_keys = sorted(str(key) for key in system_props["plinth"].keys())
            except Exception:  # noqa: BLE001
                plinth_keys = []
        scenes[str(scene.name)] = {
            "system_property_keys": keys,
            "has_plinth_system_property": has_plinth,
            "plinth_property_keys": plinth_keys,
        }
    emit(
        {
            "file": filepath,
            "scenes": scenes,
            "any_plinth": any(item["has_plinth_system_property"] for item in scenes.values()),
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
