# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless probe for the Project tabs (Stage 01b criterion 7) and Render Queue below them.

Run as: blender -b --factory-startup --python probe_project_tabs.py -- <extension module>
For each tab it selects ``wm.plinth_ui.project_tab`` and asserts the Studio Properties
editor's ``space.context`` and ``pin_id`` match layout-spec §2.4, including the Camera pin to
``scene.camera`` (the camera object; the DATA context then edits its camera data) and the
Environment pin to ``scene.world``. Prints ``PROJECT_TABS_OK``.
"""

from __future__ import annotations

import importlib
import json
import math
import sys
from pathlib import Path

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
    stock_format = getattr(bpy.types, "RENDER_PT_format", None)
    stock_format_state = (
        None
        if stock_format is None
        else (
            stock_format.is_registered,
            stock_format.__dict__.get("bl_options"),
            stock_format.__dict__.get("bl_order"),
        )
    )
    result = bpy.ops.preferences.addon_enable(module=module_name)
    assert result == {"FINISHED"}, result
    project_tabs = importlib.import_module(f"{module_name}.ui.project_tabs")
    icons = importlib.import_module(f"{module_name}.ui.icons")
    assert bpy.ops.plinth.open_studio() == {"FINISHED"}

    wm = bpy.context.window_manager
    screen, area, space = _studio_properties_space()

    # All seven tabs exist on wm.plinth_ui.project_tab; Render Queue came last.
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
        "RENDER",
    ], identifiers
    assert [item.value for item in items] == list(range(7))
    tab_icons = {
        "SCENE": icons.TAB_SCENE,
        "MATERIAL": icons.TAB_MATERIAL,
        "CAMERA": icons.TAB_CAMERA,
        "ENVIRONMENT": icons.TAB_ENVIRONMENT,
        "LIGHTING": icons.TAB_LIGHTING,
        "IMAGE": icons.TAB_IMAGE,
        "RENDER": icons.TAB_RENDER,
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

    # Render Queue tab: VIEW_LAYER, unpinned.
    _set_tab(wm, "RENDER")
    assert space.context == "VIEW_LAYER", space.context
    assert space.pin_id is None, space.pin_id
    assert space.use_pin_id is False

    # Scene tab: Part panel first, then Blender's own Transform shown as "Position".
    scene_tab = importlib.import_module(f"{module_name}.ui.scene_tab")
    camera_tab = importlib.import_module(f"{module_name}.ui.camera_tab")
    camera_settings = importlib.import_module(f"{module_name}.ui.camera_settings")
    transform = bpy.types.OBJECT_PT_transform
    assert transform.bl_label == "Position", transform.bl_label
    assert scene_tab.PLINTH_PT_scene_part.bl_order < transform.bl_order
    assert transform.bl_order < bpy.types.OBJECT_PT_visibility.bl_order
    # Camera tab: Cameras -> Position and orientation -> Lens settings -> Stereo -> Blender's
    # Depth of Field -> Camera -> Safe Areas. Plinth's lens and stereo replace Blender's.
    def _options(cls):
        return set(getattr(cls, "bl_options", set()) or set())

    cameras_panel = camera_tab.PLINTH_PT_cameras
    position_panel = camera_settings.PLINTH_PT_camera_position
    assert cameras_panel.bl_order == 0
    assert position_panel.bl_order == 10
    assert "DEFAULT_CLOSED" not in _options(cameras_panel)
    assert "DEFAULT_CLOSED" in _options(position_panel)
    lens_panel = camera_settings.PLINTH_PT_camera_lens
    stereo_panel = camera_settings.PLINTH_PT_camera_stereo
    for name in ("DATA_PT_lens", "DATA_PT_camera_stereoscopy"):
        stock = getattr(bpy.types, name, None)
        assert stock is None or not stock.is_registered, name
    assert [panel.bl_order for panel in (lens_panel, stereo_panel)] == [20, 30]
    assert "DEFAULT_CLOSED" not in _options(lens_panel), lens_panel.bl_options
    assert "DEFAULT_CLOSED" in _options(stereo_panel), stereo_panel.bl_options
    dof_panels = [
        getattr(bpy.types, name, None)
        for name in ("DATA_PT_camera_dof", "CYCLES_CAMERA_PT_dof")
    ]
    dof_panels = [panel for panel in dof_panels if panel is not None and panel.is_registered]
    assert dof_panels, "no Depth of Field panel registered"
    for dof_panel in dof_panels:
        assert stereo_panel.bl_order < dof_panel.bl_order < bpy.types.DATA_PT_camera.bl_order
        assert "DEFAULT_CLOSED" in _options(dof_panel), dof_panel.bl_options
        aperture = getattr(
            bpy.types,
            "CYCLES_CAMERA_PT_dof_aperture"
            if dof_panel.__name__.startswith("CYCLES")
            else "DATA_PT_camera_dof_aperture",
            None,
        )
        if aperture is not None and aperture.is_registered:
            assert dof_panel.bl_order < aperture.bl_order
    assert bpy.types.DATA_PT_camera.bl_order < bpy.types.DATA_PT_camera_safe_areas.bl_order
    assert "DEFAULT_CLOSED" in _options(bpy.types.DATA_PT_camera)
    assert "DEFAULT_CLOSED" in _options(bpy.types.DATA_PT_camera_safe_areas)
    assert position_panel.bl_label == "Position and orientation"
    assert camera_tab.PLINTH_PT_cameras.bl_label == "Cameras"
    assert lens_panel.bl_label == "Lens settings"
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
        rna_prop = material_tab.PLINTH_PG_finish_proxy.bl_rna.properties[attr]
        finish_type = finish_inspector.finish_type_of(finish_material)
        control_spec = finish_type.control(control.key) if finish_type is not None else None
        if control_spec is not None and control_spec.subtype == "PERCENTAGE":
            assert rna_prop.subtype == "PERCENTAGE", (control.key, rna_prop.subtype)
            assert rna_prop.precision == 0, (control.key, rna_prop.precision)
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

    # --- Environment, Lighting and Image tabs (Step C item 4) ---------------
    environment_tab = importlib.import_module(f"{module_name}.ui.environment_tab")
    lighting_tab = importlib.import_module(f"{module_name}.ui.lighting_tab")
    image_tab = importlib.import_module(f"{module_name}.ui.image_tab")
    image_styles = importlib.import_module(f"{module_name}.ui.image_styles")
    light_settings = importlib.import_module(f"{module_name}.ui.light_settings")
    core_lighting = importlib.import_module(f"{module_name}.core.lighting")
    lighting_builder = importlib.import_module(f"{module_name}.ui.lighting_builder")

    # Environment tab (G6): Environments + preview, then Adjustments, Transform, Background
    # and Ground. Blender's raw World Surface node panel and world Settings are not shown
    # in Studio (and come back outside Studio).
    _set_tab(wm, "ENVIRONMENT")
    assert space.context == "WORLD", space.context
    env_panels = [
        environment_tab.PLINTH_PT_environments,
        environment_tab.PLINTH_PT_environment_adjustments,
        environment_tab.PLINTH_PT_environment_transform,
        environment_tab.PLINTH_PT_environment_background,
        environment_tab.PLINTH_PT_environment_ground,
    ]
    env_labels = [
        "Environments",
        "Adjustments",
        "Transform",
        "Background",
        "Ground",
    ]
    assert [panel.bl_label for panel in env_panels] == env_labels, [
        panel.bl_label for panel in env_panels
    ]
    assert [panel.bl_order for panel in env_panels] == [0, 10, 20, 30, 40]
    for panel in env_panels:
        assert panel.bl_context == "world"
        assert panel.is_registered and panel.poll(bpy.context)
    for name in ("CYCLES_WORLD_PT_surface", "CYCLES_WORLD_PT_settings"):
        world_panel = getattr(bpy.types, name, None)
        assert world_panel is None or not world_panel.is_registered, name
    # What each control does is checked in rendered pixels by probe_environment.py.
    assert not hasattr(environment_tab, "PLINTH_PT_environment_settings")

    # Real Stage 05 backdrop data: Brightness (EV) reads/writes the world Background.
    backdrop_world = bpy.data.worlds.new("Probe Backdrop World")
    backdrop_world.use_nodes = True
    backdrop_tree = backdrop_world.node_tree
    backdrop_tree.nodes.clear()
    world_output = backdrop_tree.nodes.new("ShaderNodeOutputWorld")
    background = backdrop_tree.nodes.new("ShaderNodeBackground")
    background.name = environment_tab.BACKDROP_NODE
    background.inputs["Strength"].default_value = 0.25
    backdrop_tree.links.new(background.outputs["Background"], world_output.inputs["Surface"])
    # Real Stage 05 world image + Mapping rotation nodes (what the preview / Transform use).
    env_image = bpy.data.images.new("Probe Environment Image", 8, 8)
    environment = backdrop_tree.nodes.new("ShaderNodeTexEnvironment")
    environment.name = "Backdrop HDRI"
    environment.image = env_image
    mapping = backdrop_tree.nodes.new("ShaderNodeMapping")
    mapping.name = environment_tab.MAPPING_NODE
    mapping.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(35.0))
    scene.world = backdrop_world
    project_tabs.apply(bpy.context)
    assert space.context == "WORLD" and space.pin_id == backdrop_world
    assert environment_tab.is_backdrop_world(backdrop_world) is True
    assert abs(environment_tab.backdrop_ev(backdrop_world) + 2.0) < 1.0e-6
    assert abs(float(wm.plinth_ui.environment_brightness) + 2.0) < 1.0e-4
    wm.plinth_ui.environment_brightness = 0.5
    assert abs(background.inputs["Strength"].default_value - 2.0 ** 0.5) < 1.0e-5
    assert abs(float(backdrop_world[core_lighting.KEY_BACKDROP_EV]) - 0.5) < 1.0e-5
    assert bool(backdrop_world[core_lighting.KEY_BACKDROP_ON]) is True
    assert abs(float(wm.plinth_ui.environment_brightness) - 0.5) < 1.0e-4
    # Preview thumbnail source: the world's Environment Texture node image.
    assert environment_tab.environment_image(backdrop_world) == env_image
    assert hasattr(env_image, "preview_ensure")
    environment_tab.preview_icon_id(env_image)
    # Transform: Rotation reads/writes the real Mapping node Z rotation.
    assert environment_tab.mapping_node(backdrop_world) == mapping
    assert abs(environment_tab.rotation_radians(backdrop_world) - math.radians(35.0)) < 1e-5
    env_proxy = wm.plinth_env
    assert abs(float(env_proxy.rotation) - math.radians(35.0)) < 1e-5
    env_proxy.rotation = math.radians(60.0)
    assert abs(mapping.inputs["Rotation"].default_value[2] - math.radians(60.0)) < 1e-5
    env_proxy.rotation = math.radians(35.0)
    # Background: the real Stage 05 backdrop on/off switch.
    assert env_proxy.background_on is True
    env_proxy.background_on = False
    assert abs(background.inputs["Strength"].default_value) < 1e-9
    assert bool(backdrop_world[core_lighting.KEY_BACKDROP_ON]) is False
    env_proxy.background_on = True
    assert background.inputs["Strength"].default_value > 1.0e-5
    assert bool(backdrop_world[core_lighting.KEY_BACKDROP_ON]) is True
    # Ground: real Stage 05 Ground object settings through the proxy properties.
    ground = lighting_builder.apply_ground_settings(
        scene,
        core_lighting.GroundSpec(
            enabled=True,
            transparent=False,
            roughness=0.35,
            reflections=0.35,
            shadows=True,
            shadow_strength=1.0,
        ),
    )
    assert environment_tab.ground_object(scene) == ground
    ground_spec = environment_tab.ground_spec(scene)
    assert ground_spec is not None and ground_spec.shadows is True
    assert env_proxy.ground_shadows is True
    assert abs(float(env_proxy.ground_reflections) - 35.0) < 1e-4
    env_proxy.ground_shadows = False
    assert environment_tab.ground_spec(scene).shadows is False
    env_proxy.ground_reflections = 60.0
    assert abs(environment_tab.ground_spec(scene).reflections - 0.6) < 1e-5
    env_proxy.ground_roughness = 0.2
    assert abs(environment_tab.ground_spec(scene).roughness - 0.2) < 1e-5
    env_proxy.ground_shadow_strength = 0.4
    assert abs(environment_tab.ground_spec(scene).shadow_strength - 0.4) < 1e-5
    env_proxy.ground_transparent = True
    assert environment_tab.ground_spec(scene).transparent is True
    assert scene.render.film_transparent is True
    env_proxy.ground_transparent = False
    assert scene.render.film_transparent is False
    env_proxy.ground_enabled = False
    assert ground.hide_render is True
    env_proxy.ground_enabled = True
    assert ground.hide_render is False
    env_proxy.ground_shadows = True

    # Environments list: index mirrors and sets scene.world; New / Duplicate / Remove.
    other_world = bpy.data.worlds.new("Probe Other World")
    wm.plinth_ui.environment_index = list(bpy.data.worlds).index(other_world)
    assert scene.world == other_world, scene.world
    scene.world = backdrop_world
    environment_tab.sync_index(bpy.context)
    assert int(wm.plinth_ui.environment_index) == list(bpy.data.worlds).index(backdrop_world)
    world_count = len(bpy.data.worlds)
    assert bpy.ops.plinth.env_add() == {"FINISHED"}
    assert len(bpy.data.worlds) == world_count + 1
    assert scene.world.name == "Environment"
    assert bpy.ops.plinth.env_duplicate() == {"FINISHED"}
    assert scene.world.name.endswith(" Copy"), scene.world.name
    assert len(bpy.data.worlds) == world_count + 2
    assert bpy.ops.plinth.env_remove() == {"FINISHED"}
    assert len(bpy.data.worlds) == world_count + 1
    scene.world = backdrop_world
    project_tabs.apply(bpy.context)
    assert space.pin_id == backdrop_world

    # --- Lighting tab (Step C item 4) --------------------------------------
    _set_tab(wm, "LIGHTING")
    assert space.context == "RENDER", space.context
    assert lighting_tab.PLINTH_PT_studio.bl_context == "render"
    assert lighting_tab.PLINTH_PT_lights.bl_context == "render"
    assert lighting_tab.PLINTH_PT_lightmix.bl_context == "render"
    settings_panels = [
        light_settings.PLINTH_PT_light_presets,
        light_settings.PLINTH_PT_light_environment,
        light_settings.PLINTH_PT_light_general,
        light_settings.PLINTH_PT_light_technique,
    ]
    assert [panel.bl_order for panel in settings_panels] == [0, 2, 4, 6]
    assert all(panel.poll(bpy.context) for panel in settings_panels)
    assert settings_panels[-1].bl_order < lighting_tab.PLINTH_PT_studio.bl_order
    assert lighting_tab.PLINTH_PT_studio.bl_order < lighting_tab.PLINTH_PT_lights.bl_order
    assert lighting_tab.PLINTH_PT_lights.bl_order < lighting_tab.PLINTH_PT_lightmix.bl_order
    light_paths = getattr(bpy.types, "CYCLES_RENDER_PT_light_paths", None)
    if light_paths is not None and light_paths.is_registered:
        assert lighting_tab.PLINTH_PT_lightmix.bl_order < light_paths.bl_order
    for panel in (
        lighting_tab.PLINTH_PT_studio,
        lighting_tab.PLINTH_PT_lights,
        lighting_tab.PLINTH_PT_lightmix,
    ):
        assert panel.is_registered and panel.poll(bpy.context)
    preset_rna = wm.plinth_ui.bl_rna.properties["lighting_preset"]
    assert [item.identifier for item in preset_rna.enum_items] == list(
        core_lighting.preset_names()
    )

    # Per-light proxy reads and writes the real Blender light data.
    light_data = bpy.data.lights.new("Probe Key", "AREA")
    light_data.shape = "RECTANGLE"
    light_data.size = 0.5
    light_data.energy = core_lighting.energy_from_ev(3.0, 1.0)
    light_data.spread = core_lighting.spread_radians(120.0)
    light = bpy.data.objects.new("Probe Key", light_data)
    scene.collection.objects.link(light)
    light.visible_camera = True
    light[core_lighting.KEY_RIG_SCALE] = 1.0
    light[core_lighting.KEY_ASPECT] = 1.15
    light[core_lighting.KEY_SOFTBOX] = True
    light[core_lighting.KEY_PRESET_ID] = "soft_grey"
    light_proxy = light.plinth_light
    assert abs(light_proxy.ev - 3.0) < 1.0e-4
    assert light_proxy.on is True
    assert abs(light_proxy.size_mm - 500.0) < 1.0
    assert abs(light_proxy.kelvin - core_lighting.TEMPERATURE_DEFAULT) < 1.0e-3
    assert abs(light_proxy.spread_deg - 120.0) < 1.0e-3
    assert light_proxy.reflections_only is False
    light_proxy.ev = 4.0
    assert abs(light_data.energy - core_lighting.energy_from_ev(4.0, 1.0)) < 1.0e-6
    light_proxy.on = False
    assert light.hide_render is True and light.hide_viewport is True
    assert light[core_lighting.KEY_LIGHT_ON] is False
    assert light_proxy.on is False
    light_proxy.on = True
    assert light.hide_render is False and light_proxy.on is True
    light_proxy.size_mm = 760.0
    assert abs(light_data.size - 0.76) < 1.0e-5
    assert abs(light_data.size_y - 0.76 * 1.15) < 1.0e-5
    light_proxy.kelvin = 5700.0
    assert light_data.use_temperature is True
    assert abs(light_data.temperature - 5700.0) < 1.0e-3
    light_proxy.spread_deg = 140.0
    assert abs(math.degrees(light_data.spread) - 140.0) < 1.0e-3
    light_proxy.reflections_only = True
    assert light.visible_camera is False and light_proxy.reflections_only is True
    light_proxy.reflections_only = False
    assert light.visible_camera is True and light_proxy.reflections_only is False
    assert abs(light_proxy.ev - 4.0) < 1.0e-4
    assert abs(light_proxy.size_mm - 760.0) < 1.0
    assert abs(light_proxy.kelvin - 5700.0) < 1.0e-3
    assert abs(light_proxy.spread_deg - 140.0) < 1.0e-3
    # The Studio dropdown mirrors the active rig's plinth_preset_id.
    lighting_tab.sync_preset(bpy.context)
    assert wm.plinth_ui.lighting_preset == "soft_grey", wm.plinth_ui.lighting_preset

    # LightMix proxy reads/writes the real PLINTH LightMix compositor gains.
    existing_tree = bpy.data.node_groups.get(lighting_builder.LIGHTMIX_TREE_NAME)
    if existing_tree is not None:
        bpy.data.node_groups.remove(existing_tree)
    lightmix_tree = bpy.data.node_groups.new(
        lighting_builder.LIGHTMIX_TREE_NAME, "CompositorNodeTree"
    )
    for group in ("Key", "Fill"):
        node = lightmix_tree.nodes.new("ShaderNodeMix")
        node.data_type = "RGBA"
        node.name = f"Gain {group}"
        node.label = f"Gain {group}"
    lightmix_tree["plinth_lightmix_gains"] = json.dumps({"Key": 1.0, "Fill": 2.0})
    scene[core_lighting.KEY_LIGHTMIX_GROUPS] = json.dumps(["Key", "Fill"])
    lighting_tab.sync_lightmix(bpy.context)
    lightmix_items = list(wm.plinth_ui.lightmix_proxy)
    assert [item.group for item in lightmix_items] == ["Key", "Fill"]
    assert abs(lightmix_items[0].mix_ev) < 1.0e-4
    assert abs(lightmix_items[1].mix_ev - 1.0) < 1.0e-4
    lightmix_items[1].mix_ev = -0.5
    gains = json.loads(str(lightmix_tree["plinth_lightmix_gains"]))
    assert abs(gains["Fill"] - 2.0 ** -0.5) < 1.0e-5
    assert abs(gains["Key"] - 1.0) < 1.0e-5
    assert abs(lightmix_items[1].mix_ev + 0.5) < 1.0e-4
    gain_socket = lightmix_tree.nodes["Gain Fill"].inputs["B"]
    assert abs(gain_socket.default_value[0] - 2.0 ** -0.5) < 1.0e-5

    # Image tab: Resolution, Image styles, the settings of the style, Region render, then
    # Blender's Format and Output collapsed at the end.
    _set_tab(wm, "IMAGE")
    assert space.context == "OUTPUT", space.context
    image_panels = [
        image_tab.PLINTH_PT_image_resolution,
        image_styles.PLINTH_PT_image_styles,
        image_tab.PLINTH_PT_image_tone,
        image_tab.PLINTH_PT_image_curves,
        image_tab.PLINTH_PT_image_look,
        image_tab.PLINTH_PT_image_denoise,
        image_tab.PLINTH_PT_image_bloom,
        image_tab.PLINTH_PT_image_vignette,
        image_tab.PLINTH_PT_image_aberration,
        image_tab.PLINTH_PT_region_render,
    ]
    assert [panel.bl_label for panel in image_panels] == [
        "Resolution",
        "Image styles",
        "Adjustments",
        "Curves",
        "Look",
        "Denoise",
        "Bloom",
        "Vignette",
        "Chromatic aberration",
        "Region render",
    ], [panel.bl_label for panel in image_panels]
    assert [panel.bl_order for panel in image_panels] == [
        0, 5, 10, 20, 22, 23, 24, 26, 28, 40
    ]
    for panel in image_panels:
        assert panel.bl_context == "output"
        assert panel.is_registered and panel.poll(bpy.context)
    assert "DEFAULT_CLOSED" not in _options(image_tab.PLINTH_PT_image_resolution)
    assert "DEFAULT_CLOSED" in _options(image_tab.PLINTH_PT_image_curves)
    assert "DEFAULT_CLOSED" in _options(image_tab.PLINTH_PT_image_denoise)
    # The Studio centre view runs the compositor, limited to the camera frame so the vignette
    # corners land on the image corners. Other workspaces keep their own setting.
    centre = next(area for area in screen.areas if area.type == "VIEW_3D")
    assert centre.spaces.active.shading.use_compositor == "CAMERA"
    layout_workspace = bpy.data.workspaces.get("Layout")
    if layout_workspace is not None:
        for layout_screen in layout_workspace.screens:
            for area in layout_screen.areas:
                if area.type == "VIEW_3D":
                    assert area.spaces.active.shading.use_compositor == "DISABLED"
    # Blender's own render presets menu is available for the Resolution header.
    assert getattr(bpy.types, "RENDER_PT_format_presets", None) is not None
    panel_whitelist = importlib.import_module(f"{module_name}.ui.panel_whitelist")
    assert "RENDER_PT_format" not in panel_whitelist.WHITELIST["output"]
    assert "RENDER_PT_output" in panel_whitelist.WHITELIST["output"]
    assert "RENDER_PT_format" not in dict(image_tab.STOCK_PANEL_ORDER)
    # Blender's Format panel is gone in Studio; Output stays last and collapsed.
    format_panel = getattr(bpy.types, "RENDER_PT_format", None)
    assert format_panel is None or not format_panel.is_registered
    output_panel = getattr(bpy.types, "RENDER_PT_output", None)
    assert output_panel is not None and output_panel.is_registered
    assert image_panels[-1].bl_order < output_panel.bl_order
    assert "DEFAULT_CLOSED" in _options(output_panel)
    # Curves / Denoise are Blender's real colour-management and Cycles denoise data.
    assert hasattr(scene.view_settings, "use_curve_mapping")
    assert hasattr(scene.view_settings, "curve_mapping")
    assert hasattr(scene.cycles, "use_denoising")
    saved_denoise = bool(scene.cycles.use_denoising)
    scene.cycles.use_denoising = not saved_denoise
    assert bool(scene.cycles.use_denoising) is (not saved_denoise)
    scene.cycles.use_denoising = saved_denoise
    render = scene.render
    saved_render = (
        render.resolution_x,
        render.resolution_y,
        render.resolution_percentage,
        render.use_border,
        render.use_crop_to_border,
        render.border_min_x,
        render.border_max_x,
        render.border_min_y,
        render.border_max_y,
    )
    render.resolution_x = 1920
    render.resolution_y = 1080
    render.resolution_percentage = 100
    render.border_min_x = 0.25
    render.border_max_x = 0.75
    render.border_min_y = 0.25
    render.border_max_y = 0.75
    assert image_tab.region_pixels(scene) == (480, 270, 960, 540)
    render.border_min_x = 0.75
    render.border_max_x = 0.25
    assert image_tab.region_pixels(scene) == (480, 270, 960, 540)
    render.resolution_percentage = 50
    assert image_tab.region_pixels(scene) == (240, 135, 480, 270)
    render.use_border = True
    render.use_crop_to_border = True
    assert hasattr(bpy.types, "PLINTH_OT_region_draw")
    assert bpy.ops.plinth.region_clear() == {"FINISHED"}
    assert render.use_border is False
    assert image_tab.region_pixels(scene) == (0, 0, 960, 540)
    assert (
        render.border_min_x,
        render.border_max_x,
        render.border_min_y,
        render.border_max_y,
    ) == (0.0, 1.0, 0.0, 1.0)
    # The new tabs store no placeholder properties anywhere.
    for holder in (scene, backdrop_world, light, light_data):
        assert not [
            key for key in holder.keys() if str(key).startswith("plinth_staging_")
        ], holder.name
    (
        render.resolution_x,
        render.resolution_y,
        render.resolution_percentage,
        render.use_border,
        render.use_crop_to_border,
        render.border_min_x,
        render.border_max_x,
        render.border_min_y,
        render.border_max_y,
    ) = saved_render

    # Open in Blender puts Blender's own label, orders, panel options and hidden panels
    # back; Back to Studio retunes them.
    assert bpy.ops.plinth.open_in_blender() == {"FINISHED"}
    assert transform.bl_label == "Transform", transform.bl_label
    assert "bl_order" not in transform.__dict__
    assert bpy.types.DATA_PT_lens.is_registered
    assert bpy.types.OBJECT_PT_visibility.is_registered
    # Blender's raw world Surface / Settings and stock panel defaults are restored outside
    # Studio (nothing Studio-only leaks into plain Blender).
    for name in ("CYCLES_WORLD_PT_surface", "CYCLES_WORLD_PT_settings"):
        world_panel = getattr(bpy.types, name, None)
        assert world_panel is not None and world_panel.is_registered, name
    assert "DEFAULT_CLOSED" not in _options(bpy.types.DATA_PT_lens)
    assert "bl_order" not in bpy.types.DATA_PT_lens.__dict__
    # Safe Areas is DEFAULT_CLOSED in stock Blender too; only the Studio order is removed.
    assert "bl_order" not in bpy.types.DATA_PT_camera_safe_areas.__dict__
    assert "bl_order" not in bpy.types.DATA_PT_camera.__dict__
    for name in ("RENDER_PT_format", "RENDER_PT_output"):
        stock_panel = getattr(bpy.types, name, None)
        assert stock_panel is not None and stock_panel.is_registered, name
        assert "DEFAULT_CLOSED" not in _options(stock_panel), name
        assert "bl_order" not in stock_panel.__dict__, name
    assert (
        bpy.types.RENDER_PT_format.is_registered,
        bpy.types.RENDER_PT_format.__dict__.get("bl_options"),
        bpy.types.RENDER_PT_format.__dict__.get("bl_order"),
    ) == stock_format_state, "Format must come back with its stock options"
    # Plinth's Environment / Lighting / Image panels are hidden outside Studio.
    assert environment_tab.PLINTH_PT_environments.poll(bpy.context) is False
    assert environment_tab.PLINTH_PT_environment_ground.poll(bpy.context) is False
    assert lighting_tab.PLINTH_PT_studio.poll(bpy.context) is False
    assert image_tab.PLINTH_PT_image_tone.poll(bpy.context) is False
    assert image_tab.PLINTH_PT_image_resolution.poll(bpy.context) is False
    assert bpy.ops.plinth.back_to_studio() == {"FINISHED"}
    assert transform.bl_label == "Position", transform.bl_label
    assert transform.bl_order > scene_tab.PLINTH_PT_scene_part.bl_order
    assert environment_tab.PLINTH_PT_environments.poll(bpy.context) is True
    assert environment_tab.PLINTH_PT_environment_ground.poll(bpy.context) is True
    assert lighting_tab.PLINTH_PT_studio.poll(bpy.context) is True
    assert image_tab.PLINTH_PT_image_tone.poll(bpy.context) is True
    assert image_tab.PLINTH_PT_image_resolution.poll(bpy.context) is True
    # Back to Studio reapplies the G5-G7 panel order and collapsed defaults.
    assert lens_panel.bl_order < bpy.types.DATA_PT_camera.bl_order
    lens = getattr(bpy.types, "DATA_PT_lens", None)
    assert lens is None or not lens.is_registered
    format_after = getattr(bpy.types, "RENDER_PT_format", None)
    assert format_after is None or not format_after.is_registered
    assert bpy.types.RENDER_PT_output.is_registered
    assert image_tab.PLINTH_PT_region_render.bl_order < bpy.types.RENDER_PT_output.bl_order
    assert "DEFAULT_CLOSED" in _options(bpy.types.RENDER_PT_output)
    for name in ("CYCLES_WORLD_PT_surface", "CYCLES_WORLD_PT_settings"):
        world_panel = getattr(bpy.types, name, None)
        assert world_panel is None or not world_panel.is_registered, name

    # --- ui-v3 fixed Project layout: Outliner 30% on every tab, tabs under it ----------- #
    from types import SimpleNamespace

    shell = importlib.import_module(f"{module_name}.ui.studio_shell")
    contract = importlib.import_module(f"{module_name}.ui.screen_contract")
    assert "RENDER_PT_format" not in [name for name, _label, _order in shell._STOCK_PANEL_TUNING]
    outliner = next(
        area for area in screen.areas if project_tabs.is_scene_outliner(screen, area)
    )
    properties = next(
        area for area in screen.areas if project_tabs.is_project_area(screen, area)
    )
    assert outliner is not None and properties is not None, (outliner, properties)
    assert outliner.type == "OUTLINER" and properties.type == "PROPERTIES"
    assert project_tabs.is_scene_outliner(screen, properties) is False
    assert project_tabs.is_project_area(screen, outliner) is False
    # The Library placeholder on the same Studio screen (an OUTLINER in the headless startup
    # file) is never mistaken for the Project column's Outliner.
    library = contract.library_area(screen)
    assert library is not None
    assert project_tabs.is_scene_outliner(screen, library) is False
    # Outliners outside Studio (the stock Layout workspace) are not the Project Outliner.
    layout_screen = bpy.data.screens.get("Layout")
    if layout_screen is not None:
        for area in layout_screen.areas:
            assert project_tabs.is_scene_outliner(layout_screen, area) is False

    # Fixed layout: the Outliner keeps ~30% of the right column on every Project tab; it is
    # never collapsed or resized (no screen.area_move anywhere in the module).
    total = int(outliner.height) + int(properties.height)
    assert total > 0
    share = float(outliner.height) / float(total)
    assert abs(share - 0.30) < 0.03, share
    baseline = (int(outliner.height), int(properties.height), int(outliner.y))
    for tab in project_tabs.TAB_ORDER:
        _set_tab(wm, tab)
        project_tabs.apply(bpy.context, tab)
        assert (int(outliner.height), int(properties.height), int(outliner.y)) == baseline, tab
    source = Path(project_tabs.__file__).read_text(encoding="utf-8")
    for removed in (
        "area_move",
        "apply_outliner_size",
        "outliner_target_height",
        "_request_outliner_resize",
        "draw_outliner_header",
    ):
        assert removed not in source, removed

    # Studio hides Blender's Properties navigation/search row (header + vertical tab bar);
    # the stock headers are not patched at all (plain Blender and Open in Blender keep them).
    patched = [cls for cls, _original in shell._PATCHED_HEADERS]
    assert not [
        cls for cls in patched if getattr(cls, "bl_space_type", "") in {"PROPERTIES", "OUTLINER"}
    ], "stock Properties/Outliner headers must not be patched"
    table = contract.AREA_TABLE[contract.ROLE_PROJECT]
    assert table["regions"]["HEADER"] is False
    assert table["regions"]["NAVIGATION_BAR"] is False
    assert table["space_flags"]["show_region_header"] is False
    assert properties.spaces.active.show_region_header is False
    visibility = contract.region_visibility(properties)
    assert visibility.get("HEADER") is False, visibility
    assert visibility.get("NAVIGATION_BAR") is False, visibility

    # Eight Studio-only headerless first panels draw the tabs for every Properties context.
    expected_contexts = {
        "object",
        "scene",
        "material",
        "data",
        "world",
        "render",
        "output",
        "view_layer",
    }
    panel_contexts = set()
    for panel in project_tabs.PROJECT_TAB_PANELS:
        assert getattr(bpy.types, panel.__name__, None) is panel, panel
        assert panel.is_registered, panel
        assert issubclass(panel, bpy.types.Panel)
        assert panel.bl_space_type == "PROPERTIES"
        assert panel.bl_region_type == "WINDOW"
        assert "HIDE_HEADER" in panel.bl_options
        assert panel.bl_order < 0, panel.bl_order
        panel_contexts.add(panel.bl_context)
        assert panel.poll(bpy.context) is True, panel
    assert panel_contexts == expected_contexts, panel_contexts

    class _FakeRow:
        def __init__(self) -> None:
            self.calls: list[tuple[tuple, dict]] = []
            self.scale_y = 1.0

        def prop(self, *args, **kwargs) -> None:
            self.calls.append((args, kwargs))

        prop_enum = prop

    class _FakeFlow(_FakeRow):
        pass

    class _FakeLayout:
        def __init__(self) -> None:
            self.rows: list[_FakeRow] = []
            self.flow_obj = _FakeFlow()
            self.grid_kwargs: dict | None = None
            self.scale_y = 1.0

        def row(self, align: bool = False) -> _FakeRow:
            self.rows.append(_FakeRow())
            return self.rows[-1]

        def grid_flow(self, **kwargs) -> _FakeFlow:
            self.grid_kwargs = kwargs
            return self.flow_obj

    scale = project_tabs._backing_scale(bpy.context)
    context = SimpleNamespace(
        screen=screen,
        area=properties,
        region=SimpleNamespace(width=int(340 * scale), height=800),
        window_manager=wm,
    )
    layout = _FakeLayout()
    project_tabs.draw_tab_row(layout, context)
    assert layout.grid_kwargs is not None, "narrow column must use the two-row grid"
    assert layout.grid_kwargs.get("columns") == 3, layout.grid_kwargs
    assert layout.grid_kwargs.get("even_columns") is True, layout.grid_kwargs
    assert layout.flow_obj.scale_y == project_tabs.TAB_ROW_SCALE_Y > 1.2
    # Six enum buttons in the grid, with Blender's own text and icon for each.
    six = [((wm.plinth_ui, "project_tab", tab), {}) for tab in project_tabs.TAB_ORDER[:6]]
    assert layout.flow_obj.calls == six, layout.flow_obj.calls
    # Render Queue: one row under them, full width, same height; its text tells the state.
    queue_button = [((wm.plinth_ui, "project_tab", "RENDER"), {"text": "Render Queue"})]
    assert [row.calls for row in layout.rows] == [queue_button], layout.rows
    assert layout.rows[0].scale_y == project_tabs.TAB_ROW_SCALE_Y
    # Every enum item carries both a text label and an icon; none is truncated or icon-only.
    expected_labels = {
        "SCENE": "Scene",
        "MATERIAL": "Material",
        "CAMERA": "Camera",
        "ENVIRONMENT": "Environment",
        "LIGHTING": "Lighting",
        "IMAGE": "Image",
        "RENDER": "Render Queue",
    }
    assert project_tabs._TAB_LABELS == expected_labels
    for tab, label in expected_labels.items():
        assert label in [item[1] for item in project_tabs._TAB_ITEMS]
        assert project_tabs._TAB_ICONS[tab] in valid_icons, tab
    # A wide column gets one full-width row of six tabs, and Render Queue under it.
    wide_context = SimpleNamespace(
        screen=screen,
        area=properties,
        region=SimpleNamespace(width=int(700 * scale), height=800),
        window_manager=wm,
    )
    wide = _FakeLayout()
    project_tabs.draw_tab_row(wide, wide_context)
    assert wide.grid_kwargs is None
    assert [row.calls for row in wide.rows] == [six, queue_button], wide.rows
    assert all(row.scale_y == project_tabs.TAB_ROW_SCALE_Y > 1.2 for row in wide.rows)

    # --- ui-v3 Library category grid: big labelled buttons in the catalog (TOOLS) region -- #
    asset_browser = importlib.import_module(f"{module_name}.ui.asset_browser")
    library_panel = asset_browser.PLINTH_PT_library_categories
    assert getattr(bpy.types, library_panel.__name__, None) is library_panel
    assert library_panel.is_registered
    assert issubclass(library_panel, bpy.types.Panel)
    assert library_panel.bl_space_type == "FILE_BROWSER"
    assert library_panel.bl_region_type == "TOOLS"
    assert "HIDE_HEADER" in library_panel.bl_options
    assert library_panel.bl_order < 0, library_panel.bl_order
    # Studio-only poll: a Plinth Asset Browser in Studio draws the grid; a stock Asset
    # Browser outside Studio and a non-asset File Browser draw nothing from Plinth.
    studio_asset_ctx = SimpleNamespace(
        space_data=SimpleNamespace(type="FILE_BROWSER", browse_mode="ASSETS"),
        screen=screen,
    )
    assert library_panel.poll(studio_asset_ctx) is True
    stock_screen = SimpleNamespace(areas=[SimpleNamespace(type="VIEW_3D")])
    stock_asset_ctx = SimpleNamespace(
        space_data=SimpleNamespace(type="FILE_BROWSER", browse_mode="ASSETS"),
        screen=stock_screen,
    )
    assert library_panel.poll(stock_asset_ctx) is False
    files_ctx = SimpleNamespace(
        space_data=SimpleNamespace(type="FILE_BROWSER", browse_mode="FILES"),
        screen=screen,
    )
    assert library_panel.poll(files_ctx) is False
    # The grid is wm.plinth_ui.library_category (All + seven categories) as an expanded enum
    # in a grid_flow of two or three equal buttons per row, taller (scale_y 1.3).
    category_items = list(wm.plinth_ui.bl_rna.properties["library_category"].enum_items)
    category_labels = [(item.identifier, item.name, item.icon) for item in category_items]
    assert [item.identifier for item in category_items] == [
        "ALL",
        "MATERIALS",
        "COLOURS",
        "ENVIRONMENTS",
        "LIGHTING",
        "BACKPLATES",
        "MODELS",
        "FAVOURITES",
    ], category_items
    assert [item.name for item in category_items] == [
        "All",
        "Materials",
        "Colours",
        "Environments",
        "Lighting",
        "Backplates",
        "Models",
        "Favourites",
    ], category_labels
    for _identifier, _label, icon in category_labels:
        assert icon in valid_icons, icon
    grid_layout = _FakeLayout()
    asset_browser.draw_category_grid(
        grid_layout, SimpleNamespace(window_manager=wm)
    )
    assert grid_layout.grid_kwargs is not None, "category grid must use grid_flow"
    assert grid_layout.grid_kwargs.get("columns") in (2, 3), grid_layout.grid_kwargs
    assert grid_layout.grid_kwargs.get("even_columns") is True, grid_layout.grid_kwargs
    assert grid_layout.flow_obj.scale_y == asset_browser.CATEGORY_GRID_SCALE_Y > 1.2
    assert grid_layout.flow_obj.calls, "category grid did not draw library_category"
    expected_grid = [
        ((wm.plinth_ui, "library_category", key), {})
        for key in ("ALL", "MATERIALS", "COLOURS", "ENVIRONMENTS", "LIGHTING", "BACKPLATES",
                    "MODELS", "FAVOURITES")
    ]
    assert grid_layout.flow_obj.calls == expected_grid, grid_layout.flow_obj.calls
    assert not grid_layout.rows
    # The one-row Library header no longer draws the old category buttons; search, Display
    # and Import stay.
    header_source = Path(asset_browser.__file__).read_text(encoding="utf-8")
    header_draw = header_source.split("def draw_asset_header", 1)[1].split(
        "def draw_display_popover_extra", 1
    )[0]
    assert "CATEGORY_OPERATOR_CLASSES" not in header_draw
    assert "categories.operator" not in header_draw
    assert 'search.prop(params, "filter_search"' in header_draw
    assert 'row.popover(panel="FILEBROWSER_PT_display"' in header_draw
    assert 'row.operator("plinth.import_cad"' in header_draw
    # Studio-only: Open in Blender restores the stock Properties header/nav row and hides
    # the Plinth tab panels; Back to Studio hides them again and brings the tabs back.
    assert bpy.ops.plinth.open_in_blender() == {"FINISHED"}
    assert properties.spaces.active.show_region_header is True
    assert contract.region_visibility(properties).get("HEADER") is True
    for panel in project_tabs.PROJECT_TAB_PANELS:
        assert panel.poll(bpy.context) is False, panel
    assert library_panel.poll(studio_asset_ctx) is False
    assert bpy.ops.plinth.back_to_studio() == {"FINISHED"}
    assert properties.spaces.active.show_region_header is False
    assert contract.region_visibility(properties).get("HEADER") is False
    for panel in project_tabs.PROJECT_TAB_PANELS:
        assert panel.poll(bpy.context) is True, panel
    assert library_panel.poll(studio_asset_ctx) is True

    print("PROJECT_TABS_OK", flush=True)


if __name__ == "__main__":
    main()
