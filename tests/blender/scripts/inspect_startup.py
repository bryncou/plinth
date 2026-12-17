# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Print a JSON layout snapshot of the currently opened startup.blend.

Run as: blender -b --factory-startup <startup.blend> --python inspect_startup.py
The JSON is printed between PLINTH_STARTUP_JSON_BEGIN / END markers.
"""

from __future__ import annotations

import json

import bpy

BEGIN = "PLINTH_STARTUP_JSON_BEGIN"
END = "PLINTH_STARTUP_JSON_END"


def snapshot() -> dict:
    scene = bpy.context.scene
    return {
        "objects": sorted([obj.name, obj.type] for obj in bpy.data.objects),
        "scene": {
            "unit_system": scene.unit_settings.system,
            "scale_length": scene.unit_settings.scale_length,
            "length_unit": scene.unit_settings.length_unit,
            "render_engine": scene.render.engine,
        },
        "active_screen": bpy.context.screen.name if bpy.context.screen else None,
        "workspaces": [
            {"name": workspace.name, "screens": [screen.name for screen in workspace.screens]}
            for workspace in bpy.data.workspaces
        ],
        "screens": sorted(
            [
                {
                    "name": screen.name,
                    "show_fullscreen": screen.show_fullscreen,
                    "areas": [
                        {
                            "type": area.type,
                            "x": area.x,
                            "y": area.y,
                            "width": area.width,
                            "height": area.height,
                        }
                        for area in screen.areas
                    ],
                }
                for screen in bpy.data.screens
            ],
            key=lambda item: item["name"],
        ),
    }


def main() -> None:
    print(BEGIN, flush=True)
    print(json.dumps(snapshot(), sort_keys=True), flush=True)
    print(END, flush=True)


if __name__ == "__main__":
    main()
