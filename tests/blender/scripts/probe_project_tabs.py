# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless probe for the six Project tabs (Stage 01b criterion 7).

Run as: blender -b --factory-startup --python probe_project_tabs.py -- <extension module>
For each tab it selects ``wm.plinth_ui.project_tab`` and asserts the Studio Properties
editor's ``space.context`` and ``pin_id`` match layout-spec §2.4, including the Camera pin to
``scene.camera`` (the camera object; the DATA context then edits its camera data) and the
Environment pin to ``scene.world``. Prints ``PROJECT_TABS_OK``.
"""

from __future__ import annotations

import importlib
import sys

import bpy


def _module_arg() -> str:
    raw = sys.argv
    values = raw[raw.index("--") + 1 :] if "--" in raw else []
    if not values:
        raise SystemExit("usage: ... -- <extension module>")
    return values[0]


def _studio_properties_space():
    workspace = bpy.data.workspaces.get("Studio")
    assert workspace is not None, "missing Studio workspace"
    for screen in workspace.screens:
        for area in screen.areas:
            if area.type == "PROPERTIES":
                space = area.spaces.active
                if space is not None and space.type == "PROPERTIES":
                    return screen, area, space
    raise AssertionError("no PROPERTIES area in the Studio workspace")


def _set_tab(wm, tab: str) -> None:
    # Bounce through another tab when the target is already selected so the update callback
    # runs and the pin is re-applied.
    other = "MATERIAL" if tab != "MATERIAL" else "IMAGE"
    if wm.plinth_ui.project_tab == tab:
        wm.plinth_ui.project_tab = other
    wm.plinth_ui.project_tab = tab


def main() -> None:
    module_name = _module_arg()
    result = bpy.ops.preferences.addon_enable(module=module_name)
    assert result == {"FINISHED"}, result
    project_tabs = importlib.import_module(f"{module_name}.ui.project_tabs")
    icons = importlib.import_module(f"{module_name}.ui.icons")
    assert bpy.ops.plinth.open_studio() == {"FINISHED"}

    wm = bpy.context.window_manager
    screen, area, space = _studio_properties_space()

    # All six tabs exist on wm.plinth_ui.project_tab.
    items = list(wm.plinth_ui.bl_rna.properties["project_tab"].enum_items)
    identifiers = [item.identifier for item in items]
    assert identifiers == list(project_tabs.TAB_ORDER), identifiers
    assert identifiers == [
        "SCENE",
        "MATERIAL",
        "CAMERA",
        "ENVIRONMENT",
        "LIGHTING",
        "IMAGE",
    ], identifiers
    tab_icons = {
        "SCENE": icons.TAB_SCENE,
        "MATERIAL": icons.TAB_MATERIAL,
        "CAMERA": icons.TAB_CAMERA,
        "ENVIRONMENT": icons.TAB_ENVIRONMENT,
        "LIGHTING": icons.TAB_LIGHTING,
        "IMAGE": icons.TAB_IMAGE,
    }
    valid_icons = set(
        bpy.types.UILayout.bl_rna.functions["prop"].parameters["icon"].enum_items.keys()
    )
    for tab, icon in tab_icons.items():
        assert icon in valid_icons, (tab, icon)

    scene = bpy.context.scene
    view_layer = bpy.context.view_layer

    # Make sure there is an active part, a camera and a world to pin.
    mesh = next((obj for obj in scene.objects if obj.type == "MESH"), None)
    if mesh is None:
        mesh_data = bpy.data.meshes.new("Part")
        mesh = bpy.data.objects.new("Part", mesh_data)
        scene.collection.objects.link(mesh)
    view_layer.objects.active = mesh
    mesh.select_set(True)

    camera = scene.camera
    if camera is None or camera.type != "CAMERA":
        camera_data = bpy.data.cameras.new("Camera")
        camera = bpy.data.objects.new("Camera", camera_data)
        scene.collection.objects.link(camera)
        scene.camera = camera
    if scene.world is None:
        scene.world = bpy.data.worlds.new("World")

    # Scene tab: OBJECT when a part is active, unpinned.
    _set_tab(wm, "SCENE")
    assert space.context == "OBJECT", space.context
    assert space.pin_id is None, space.pin_id
    assert space.use_pin_id is False, space.use_pin_id

    # Scene tab: SCENE when nothing is active.
    view_layer.objects.active = None
    _set_tab(wm, "SCENE")
    assert space.context == "SCENE", space.context
    assert space.pin_id is None
    view_layer.objects.active = mesh
    _set_tab(wm, "SCENE")
    assert space.context == "OBJECT", space.context

    # Material tab: MATERIAL, unpinned.
    _set_tab(wm, "MATERIAL")
    assert space.context == "MATERIAL", space.context
    assert space.pin_id is None, space.pin_id
    assert space.use_pin_id is False

    # Camera tab: DATA, pinned to the scene camera object (whose camera data is shown).
    _set_tab(wm, "CAMERA")
    assert space.context == "DATA", space.context
    assert space.pin_id == scene.camera, (space.pin_id, scene.camera)
    assert space.use_pin_id is True
    # A new scene.camera re-pins on the next apply.
    second_data = bpy.data.cameras.new("Camera 2")
    second = bpy.data.objects.new("Camera 2", second_data)
    scene.collection.objects.link(second)
    scene.camera = second
    project_tabs.apply(bpy.context)
    assert space.pin_id == second, (space.pin_id, second)

    # Environment tab: WORLD, pinned to scene.world.
    _set_tab(wm, "ENVIRONMENT")
    assert space.context == "WORLD", space.context
    assert space.pin_id == scene.world, (space.pin_id, scene.world)
    assert space.use_pin_id is True

    # Lighting tab: RENDER, unpinned.
    _set_tab(wm, "LIGHTING")
    assert space.context == "RENDER", space.context
    assert space.pin_id is None, space.pin_id
    assert space.use_pin_id is False

    # Image tab: OUTPUT, unpinned.
    _set_tab(wm, "IMAGE")
    assert space.context == "OUTPUT", space.context
    assert space.pin_id is None, space.pin_id
    assert space.use_pin_id is False

    print("PROJECT_TABS_OK", flush=True)


if __name__ == "__main__":
    main()
