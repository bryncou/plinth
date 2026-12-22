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


def _world_image_path(scene: bpy.types.Scene) -> str | None:
    world = scene.world
    if world is None or world.node_tree is None:
        return None
    for node in world.node_tree.nodes:
        if node.type == "TEX_ENVIRONMENT" and node.image is not None:
            return node.image.filepath
    return None


def _area_snapshot(area) -> dict:
    space = area.spaces.active
    data = {
        "type": area.type,
        "ui_type": area.ui_type,
        "x": area.x,
        "y": area.y,
        "width": area.width,
        "height": area.height,
    }
    for flag in (
        "show_region_header",
        "show_region_tool_header",
        "show_region_toolbar",
        "show_region_ui",
        "show_region_tool_props",
        "show_region_asset_shelf",
        "show_region_hud",
    ):
        if space is not None and hasattr(space, flag):
            data[flag] = bool(getattr(space, flag))
    if space is not None and hasattr(space, "display_mode"):
        data["display_mode"] = space.display_mode
    if space is not None and hasattr(space, "context"):
        data["context"] = space.context
        data["use_pin_id"] = bool(getattr(space, "use_pin_id", False))
    if area.type == "VIEW_3D":
        data.update(
            {
                "shading": space.shading.type,
                "show_overlays": space.overlay.show_overlays,
                "show_gizmo": space.show_gizmo,
                "view_perspective": space.region_3d.view_perspective,
            }
        )
    return data


def snapshot() -> dict:
    scene = bpy.context.scene
    cycles = scene.cycles
    return {
        "objects": sorted([obj.name, obj.type] for obj in bpy.data.objects),
        "active_object": (
            bpy.context.view_layer.objects.active.name
            if bpy.context.view_layer.objects.active is not None
            else None
        ),
        "selected_objects": sorted(
            obj.name for obj in bpy.context.view_layer.objects if obj.select_get()
        ),
        "hide_select_objects": sorted(obj.name for obj in bpy.data.objects if obj.hide_select),
        "scene": {
            "unit_system": scene.unit_settings.system,
            "scale_length": scene.unit_settings.scale_length,
            "length_unit": scene.unit_settings.length_unit,
            "render_engine": scene.render.engine,
            "cycles_device": cycles.device,
            "samples": cycles.samples,
            "preview_samples": cycles.preview_samples,
            "use_denoising": cycles.use_denoising,
            "denoiser": cycles.denoiser,
            "use_preview_denoising": cycles.use_preview_denoising,
            "preview_denoiser": cycles.preview_denoiser,
            "use_adaptive_sampling": cycles.use_adaptive_sampling,
            "use_preview_adaptive_sampling": cycles.use_preview_adaptive_sampling,
            "view_transform": scene.view_settings.view_transform,
            "exposure": scene.view_settings.exposure,
            "world": scene.world.name if scene.world else None,
            "world_image": _world_image_path(scene),
            "camera": scene.camera.name if scene.camera else None,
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
                    "show_statusbar": screen.show_statusbar,
                    "areas": [_area_snapshot(area) for area in screen.areas],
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
