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

    # Scene tab: Part panel first, then Blender's own Transform shown as "Position".
    scene_tab = importlib.import_module(f"{module_name}.ui.scene_tab")
    camera_tab = importlib.import_module(f"{module_name}.ui.camera_tab")
    transform = bpy.types.OBJECT_PT_transform
    assert transform.bl_label == "Position", transform.bl_label
    assert scene_tab.PLINTH_PT_scene_part.bl_order < transform.bl_order
    assert transform.bl_order < bpy.types.OBJECT_PT_visibility.bl_order
    # Camera tab: Cameras first, then Lens, DOF, Camera, Safe areas, then Position and
    # orientation.
    assert camera_tab.PLINTH_PT_cameras.bl_order < bpy.types.DATA_PT_lens.bl_order
    assert bpy.types.DATA_PT_lens.bl_order < bpy.types.DATA_PT_camera_dof.bl_order
    assert bpy.types.DATA_PT_camera_dof.bl_order < bpy.types.DATA_PT_camera.bl_order
    assert bpy.types.DATA_PT_camera.bl_order < bpy.types.DATA_PT_camera_safe_areas.bl_order
    assert (
        bpy.types.DATA_PT_camera_safe_areas.bl_order
        < camera_tab.PLINTH_PT_camera_position.bl_order
    )
    cycles_dof = getattr(bpy.types, "CYCLES_CAMERA_PT_dof", None)
    if cycles_dof is not None:
        assert cycles_dof.is_registered
        assert cycles_dof.bl_order < bpy.types.DATA_PT_camera.bl_order

    # Material tab: every Finish control row is a real proxy property with the finish's
    # value (never a bare button); a custom finish with no Plinth group shows the note.
    material_tab = importlib.import_module(f"{module_name}.ui.material_tab")
    assert material_tab.PLINTH_PT_part.bl_order < material_tab.PLINTH_PT_finish.bl_order
    assert (
        material_tab.PLINTH_PT_finish.bl_order
        < material_tab.PLINTH_PT_finish_settings.bl_order
    )
    assert (
        material_tab.PLINTH_PT_finish_settings.bl_order
        < material_tab.PLINTH_PT_finish_advanced.bl_order
    )
    assert (
        material_tab.PLINTH_PT_finish_advanced.bl_order
        < material_tab.PLINTH_PT_in_this_scene.bl_order
    )
    finish_inspector = importlib.import_module(f"{module_name}.ui.finish_inspector")
    finishes = importlib.import_module(f"{module_name}.core.finishes")
    finish_builder = importlib.import_module(f"{module_name}.ui.finish_builder")
    compat = importlib.import_module(f"{module_name}.core.compat")
    spec = finishes.library_spec("anodised_black")
    assert spec is not None
    finish_material = finish_builder.create_finish_material(spec)
    proxy = wm.plinth_ui.finish_proxy
    model = finish_inspector.build_model(bpy.context, finish_material)
    assert model.has_finish is True
    assert model.controls, "no finish controls"
    material_tab._sync_proxy(proxy, finish_material, model)
    for control in (*model.controls, *model.advanced):
        if control.read_only or control.kind == "choice":
            continue
        attr = material_tab._control_attr(finish_material, control)
        assert attr is not None, (control.key, control.kind)
        assert attr in material_tab.PLINTH_PG_finish_proxy.bl_rna.properties, attr
        value = getattr(proxy, attr)
        if control.kind == "colour":
            assert abs(float(value[0]) - float(control.value[0])) < 1e-3
        elif control.kind == "toggle":
            assert bool(value) == bool(control.value), (control.key, value, control.value)
        else:
            assert abs(float(value) - float(control.value)) < 1e-3, (control.key, value)
    plain = bpy.data.materials.get("Speaker Shell")
    if plain is not None and finish_inspector.finish_type_of(plain) is None:
        plain_model = finish_inspector.build_model(bpy.context, plain)
        assert plain_model.has_finish is False
        assert plain_model.note == compat.CUSTOM_FINISH_LABEL

    # The Scene Part panel's Edit / Unlink operators exist.
    assert hasattr(bpy.types, "PLINTH_OT_part_edit_finish")
    assert hasattr(bpy.types, "PLINTH_OT_part_finish_unlink")

    # Open in Blender puts Blender's own label and orders back; Back to Studio retunes.
    assert bpy.ops.plinth.open_in_blender() == {"FINISHED"}
    assert transform.bl_label == "Transform", transform.bl_label
    assert "bl_order" not in transform.__dict__
    assert bpy.types.DATA_PT_lens.is_registered
    assert bpy.types.OBJECT_PT_visibility.is_registered
    assert bpy.ops.plinth.back_to_studio() == {"FINISHED"}
    assert transform.bl_label == "Position", transform.bl_label
    assert transform.bl_order > scene_tab.PLINTH_PT_scene_part.bl_order

    print("PROJECT_TABS_OK", flush=True)


if __name__ == "__main__":
    main()
