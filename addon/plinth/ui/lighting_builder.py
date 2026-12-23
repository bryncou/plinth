# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build, apply and edit Studio lighting rigs as ordinary Blender data (Stage 05).

``tools/build_lighting.py`` uses this module to author ``assets/lighting.blend``
(the six presets as collection assets with packed CC0 Backdrop HDRIs, Softbox
area lights, a Ground plane, catalogs and previews). At runtime
``apply_studio_preset`` appends the preset collection, scales it to the model's
bounding box (positions, sizes and ordinary light power), builds the Backdrop
world, the Ground plane with its material or Shadow Catcher, the Cycles light
groups and the LightMix compositor tree.

Everything written here is native Blender data: area lights (with native
temperature and spread), world environment nodes, Cycles light groups, a
Principled ground material or a Shadow Catcher plane, and a compositor node
group. Nothing needs Plinth at render time, so a lit project renders the same in
stock Blender.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import bpy
from mathutils import Vector

from ..core import highlight as highlight_core
from ..core import lighting as core
from ..core import studio as studio_core
from ..core.environment import KEY_LOCKED
from . import (
    finish_builder,
    ground_lock,
    ground_view,
    plinth_props,
    sample_scene,
    scene_collections,
)

LIGHTING_FILE = "lighting.blend"
THUMBNAILS_SUBDIR = ("thumbnails", "lighting")
ASSET_LIBRARY_NAME = "Plinth Lighting"
LIGHTMIX_TREE_NAME = "PLINTH LightMix"
GROUND_MATERIAL_NAME = "Plinth Ground"
GROUND_REFLECTION_MATERIAL_NAME = "Plinth Ground Reflection"
GROUND_OCCLUSION_MATERIAL_NAME = "Plinth Ground Occlusion"
GROUND_OBJECT_NAME = "Plinth Ground"
GROUND_REFLECTION_OBJECT_NAME = "Plinth Ground Reflection"
GROUND_OCCLUSION_OBJECT_NAME = "Plinth Ground Occlusion"
GROUND_MESH_NAME = "Plinth Ground Plane"
GROUND_OBJECT_NAMES: dict[str, str] = {
    core.GROUND_ROLE_SHADOW: GROUND_OBJECT_NAME,
    core.GROUND_ROLE_REFLECTION: GROUND_REFLECTION_OBJECT_NAME,
    core.GROUND_ROLE_OCCLUSION: GROUND_OCCLUSION_OBJECT_NAME,
}
GROUND_MATERIAL_NAMES: dict[str, str] = {
    core.GROUND_ROLE_SHADOW: GROUND_MATERIAL_NAME,
    core.GROUND_ROLE_REFLECTION: GROUND_REFLECTION_MATERIAL_NAME,
    core.GROUND_ROLE_OCCLUSION: GROUND_OCCLUSION_MATERIAL_NAME,
}
FLOOR_REFLECTION_MASK_NODE = "Plinth Floor Reflection Mask"
GROUND_SHADOW_LIFT_NODE = "Plinth Shadow Lift"
GROUND_OCCLUSION_STRENGTH_NODE = "Plinth Occlusion Strength"
GROUND_AO_NODE = "Plinth Ground AO"
LEGACY_CYCLORAMA_MESH_NAME = "Cyclorama"
LEGACY_GROUND_OBJECT_NAME = "Ground"
# Legacy Stage 05 keys the migration reads once to carry ground settings over.
LEGACY_GROUND_CYCLORAMA_KEY = "plinth_ground_cyclorama"
LEGACY_GROUND_COLOUR_KEY = "plinth_ground_colour"
# The sample startup scene ships with a 5 m studio floor mesh. It is scenery, not a
# product part: framing and rig scaling must never measure it as part of the model.
BACKDROP_FLOOR_NAME = "Backdrop Floor"
# How far the model may outgrow or undershoot its rig before an import re-fits the studio.
REFIT_TOLERANCE = 1.25
LIGHTMIX_OUTPUT_DIR = "//lightmix/"
LIGHTMIX_WRITER_NAME = "LightMix passes"


def assets_dir() -> Path:
    """Return the bundled ``addon/plinth/assets`` directory."""
    return finish_builder.assets_dir()


def lighting_library_path() -> Path:
    return assets_dir() / LIGHTING_FILE


def thumbnails_dir() -> Path:
    directory = assets_dir().joinpath(*THUMBNAILS_SUBDIR)
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def thumbnail_path(preset_id: str) -> Path:
    return thumbnails_dir() / f"{preset_id}.png"


def hdri_path(filename: str) -> str:
    """Resolve one of Blender's bundled CC0 studio HDRIs at runtime."""
    try:
        root = bpy.utils.system_resource("DATAFILES")
    except Exception:  # noqa: BLE001
        return ""
    if not root:
        return ""
    return str(Path(str(root)) / core.BACKDROP_DIR / filename)


def load_hdri_image(filename: str, *, pack: bool = True):
    """Load a bundled studio HDRI as a Blender image (packed into the file by default)."""
    path = hdri_path(filename)
    if not path or not Path(path).is_file():
        return None
    image = bpy.data.images.load(path, check_existing=True)
    if pack and image.packed_file is None:
        try:
            image.pack()
        except Exception:  # noqa: BLE001
            pass
    return image


# ---------------------------------------------------------------------------
# Model bounding box


def _is_rig_object(obj) -> bool:
    try:
        return bool(obj.get(core.KEY_RIG_OBJECT))
    except Exception:  # noqa: BLE001
        return False


def is_model_mesh(obj) -> bool:
    """True for a visible product mesh: never rig, ground planes, backdrop floor or lights."""
    if getattr(obj, "type", "") != "MESH":
        return False
    try:
        if _is_rig_object(obj):
            return False
    except Exception:  # noqa: BLE001
        pass
    return getattr(obj, "name", "") not in {GROUND_OBJECT_NAME, BACKDROP_FLOOR_NAME}


def model_mesh_objects(scene) -> list:
    """Return the product mesh objects of a scene (everything except the rig)."""
    objects = []
    try:
        candidates = list(scene.objects)
    except Exception:  # noqa: BLE001
        candidates = []
    for obj in candidates:
        if is_model_mesh(obj):
            objects.append(obj)
    return objects


def _shown_mesh_objects(scene) -> list:
    """The product meshes that render; all of them when every model set is hidden."""
    objects = model_mesh_objects(scene)
    try:
        hidden = {
            obj
            for collection in scene.collection.children
            if collection.hide_render
            for obj in collection.all_objects
        }
    except Exception:  # noqa: BLE001
        return objects
    return [obj for obj in objects if obj not in hidden] or objects


def model_bounds(scene) -> dict[str, Any]:
    """Return ``centre``, ``dims``, ``min_z`` and sampled world points for the model.

    Only the model sets that show count, so a hidden version never moves the ground.
    """
    try:
        bpy.context.view_layer.update()
    except Exception:  # noqa: BLE001
        pass
    points: list[tuple[float, float, float]] = []
    for obj in _shown_mesh_objects(scene):
        try:
            matrix = obj.matrix_world
            for corner in obj.bound_box:
                point = matrix @ Vector(corner)
                points.append((float(point.x), float(point.y), float(point.z)))
        except Exception:  # noqa: BLE001
            continue
    centre, dims = core.bbox_extents(points)
    scale = core.rig_scale(dims)
    return {
        "points": points,
        "centre": centre,
        "dims": dims,
        "min_z": core.ground_min_z(points),
        "scale": scale,
        "size": max(max(dims), 1.0e-4) if points else core.DESIGN_SIZE,
        "object_count": len(_shown_mesh_objects(scene)),
    }


def _frame_viewport_area(areas):
    """Return the centre Studio viewport (or the largest VIEW_3D area)."""
    if len(areas) == 4:
        rects = [(area.x, area.y, area.width, area.height) for area in areas]
        roles = studio_core.assign_viewport_roles(rects)
        for index, role in enumerate(roles):
            if role == studio_core.ROLE_CENTER:
                return areas[index]
    return max(areas, key=lambda area: area.width * area.height)


def frame_model_in_viewports(context=None) -> dict[str, Any]:
    """Frame the product in the Studio viewport so it fills a sensible part of the view.

    Called after a studio preset is applied: the new rig (softboxes and flat Ground planes) must
    not shrink the product to a speck. Uses the model's own bounds, not every scene object,
    and is a no-op headlessly (background Blender has no windows).
    """
    result: dict[str, Any] = {}
    try:
        windows = list(bpy.context.window_manager.windows)
    except Exception:  # noqa: BLE001
        return result
    scene = getattr(context, "scene", None) if context is not None else None
    for window in windows:
        try:
            screen = window.screen
            if screen is None:
                continue
            areas = [area for area in screen.areas if area.type == "VIEW_3D"]
            if not areas:
                continue
            area = _frame_viewport_area(areas)
            space = area.spaces.active
            rv3d = getattr(space, "region_3d", None) if space is not None else None
            if rv3d is None:
                continue
            bounds = model_bounds(scene if scene is not None else window.scene)
            if not bounds["points"]:
                continue
            distance = core.frame_view_distance(bounds["dims"])
            rv3d.view_location = Vector(bounds["centre"])
            rv3d.view_distance = distance
            if rv3d.view_perspective != "CAMERA":
                rv3d.view_perspective = "PERSP"
            try:
                area.tag_redraw()
            except Exception:  # noqa: BLE001
                pass
            result = {
                "view_location": tuple(float(value) for value in bounds["centre"]),
                "view_distance": float(distance),
            }
        except Exception:  # noqa: BLE001 - framing must never fail a preset apply
            continue
    return result


# ---------------------------------------------------------------------------
# Backdrop world


def _backdrop_world_name(preset: core.StudioPreset) -> str:
    return f"Backdrop – {preset.name}"


def ensure_floor_reflection_mask(world) -> bool:
    """Append the floor reflection mask just before the World Output (idempotent).

    A Mix Shader outputs a black Background when ``Is Glossy Ray x
    (Transparent Depth > 0.5)``. The reflection overlay's Transparent BSDF adds a
    transparent bounce before its mirror ray leaves the floor, so floor
    reflections see only the product (black world), while the product's own
    reflections and all lighting still see the HDRI.
    """
    if world is None or getattr(world, "node_tree", None) is None:
        return False
    tree = world.node_tree
    if tree.nodes.get(FLOOR_REFLECTION_MASK_NODE) is not None:
        return False
    output = next(
        (node for node in tree.nodes if node.bl_idname == "ShaderNodeOutputWorld"), None
    )
    if output is None:
        return False
    surface = [
        link
        for link in tree.links
        if link.to_node == output and link.to_socket.name == "Surface"
    ]
    if not surface:
        return False
    source_socket = surface[0].from_socket
    tree.links.remove(surface[0])
    light_path = tree.nodes.get("Camera Ray")
    if light_path is None:
        light_path = tree.nodes.new("ShaderNodeLightPath")
        light_path.name = "Camera Ray"
        light_path.location = (-360.0, -620.0)
    black = tree.nodes.new("ShaderNodeBackground")
    black.name = "Plinth Floor Reflection Black"
    black.label = "Floor reflection black"
    black.location = (380.0, -360.0)
    black.inputs["Color"].default_value = core.SHADER_BLACK
    black.inputs["Strength"].default_value = 1.0
    depth_greater = tree.nodes.new("ShaderNodeMath")
    depth_greater.operation = "GREATER_THAN"
    depth_greater.name = "Plinth Floor Glossy Depth"
    depth_greater.location = (-160.0, -460.0)
    depth_greater.inputs[1].default_value = 0.5
    tree.links.new(light_path.outputs["Transparent Depth"], depth_greater.inputs[0])
    multiply = tree.nodes.new("ShaderNodeMath")
    multiply.operation = "MULTIPLY"
    multiply.name = "Plinth Floor Glossy Mask"
    multiply.location = (100.0, -460.0)
    tree.links.new(light_path.outputs["Is Glossy Ray"], multiply.inputs[0])
    tree.links.new(depth_greater.outputs[0], multiply.inputs[1])
    mask = tree.nodes.new("ShaderNodeMixShader")
    mask.name = FLOOR_REFLECTION_MASK_NODE
    mask.label = "Floor reflections see only the product"
    mask.location = (620.0, 0.0)
    output.location = (880.0, 0.0)
    tree.links.new(multiply.outputs[0], mask.inputs[0])
    tree.links.new(source_socket, mask.inputs[1])
    tree.links.new(black.outputs["Background"], mask.inputs[2])
    tree.links.new(mask.outputs["Shader"], output.inputs["Surface"])
    return True


def ensure_preset_world(preset: core.StudioPreset, *, pack: bool = True):
    """Create or reuse the Backdrop world for ``preset`` (native world node tree).

    The camera sees the preset's designed backdrop (a camera-visible colour or
    smooth vertical gradient) while the low-resolution HDRI only lights the scene
    and appears in reflections (mixed with Light Path "Is Camera Ray").
    """
    name = _backdrop_world_name(preset)
    world = bpy.data.worlds.get(name)
    if world is None or world.get(KEY_LOCKED):
        world = bpy.data.worlds.new(name)
    world.use_nodes = True
    tree = world.node_tree
    if tree is None:
        return world
    tree.nodes.clear()
    output = tree.nodes.new("ShaderNodeOutputWorld")
    output.location = (620.0, 0.0)
    background = tree.nodes.new("ShaderNodeBackground")
    background.name = "Backdrop Background"
    background.label = "Backdrop"
    background.location = (140.0, 140.0)
    background.inputs["Strength"].default_value = float(preset.backdrop_strength)
    image = load_hdri_image(preset.backdrop, pack=pack)
    coords = tree.nodes.new("ShaderNodeTexCoord")
    coords.name = "Backdrop Coordinates"
    coords.location = (-900.0, 160.0)
    if image is not None:
        environment = tree.nodes.new("ShaderNodeTexEnvironment")
        environment.name = "Backdrop HDRI"
        environment.label = "Backdrop"
        environment.image = image
        environment.location = (-260.0, 140.0)
        mapping = tree.nodes.new("ShaderNodeMapping")
        mapping.name = "Backdrop Rotation"
        mapping.location = (-580.0, 160.0)
        mapping.inputs["Rotation"].default_value = (
            0.0,
            0.0,
            math.radians(float(preset.backdrop_rotation_deg)),
        )
        tree.links.new(coords.outputs["Generated"], mapping.inputs["Vector"])
        tree.links.new(mapping.outputs["Vector"], environment.inputs["Vector"])
        tree.links.new(environment.outputs["Color"], background.inputs["Color"])
    designed = tree.nodes.new("ShaderNodeBackground")
    designed.name = "Designed Backdrop"
    designed.label = "Designed backdrop (camera)"
    designed.location = (140.0, -180.0)
    designed.inputs["Strength"].default_value = 1.0
    if preset.camera_backdrop_top is not None:
        # Smooth vertical gradient in screen space (Window Y: 0 bottom, 1 top).
        separate = tree.nodes.new("ShaderNodeSeparateXYZ")
        separate.name = "Backdrop Window"
        separate.location = (-620.0, -320.0)
        ramp = tree.nodes.new("ShaderNodeValToRGB")
        ramp.name = "Backdrop Gradient"
        ramp.location = (-360.0, -320.0)
        elements = ramp.color_ramp.elements
        elements[0].position = 0.0
        elements[0].color = (*[float(c) for c in preset.camera_backdrop_colour], 1.0)
        elements[1].position = 1.0
        elements[1].color = (*[float(c) for c in preset.camera_backdrop_top], 1.0)
        tree.links.new(coords.outputs["Window"], separate.inputs["Vector"])
        tree.links.new(separate.outputs["Y"], ramp.inputs["Fac"])
        tree.links.new(ramp.outputs["Color"], designed.inputs["Color"])
    else:
        designed.inputs["Color"].default_value = (
            *[float(c) for c in preset.camera_backdrop_colour],
            1.0,
        )
    light_path = tree.nodes.new("ShaderNodeLightPath")
    light_path.name = "Camera Ray"
    light_path.location = (-360.0, -620.0)
    mix = tree.nodes.new("ShaderNodeMixShader")
    mix.name = "Camera Backdrop Mix"
    mix.label = "Camera rays see the designed backdrop"
    mix.location = (380.0, 0.0)
    tree.links.new(light_path.outputs["Is Camera Ray"], mix.inputs["Fac"])
    tree.links.new(background.outputs["Background"], mix.inputs[1])
    tree.links.new(designed.outputs["Background"], mix.inputs[2])
    tree.links.new(mix.outputs["Shader"], output.inputs["Surface"])
    ensure_floor_reflection_mask(world)
    try:
        world.lightgroup = core.BACKDROP_GROUP
    except Exception:  # noqa: BLE001
        pass
    world[core.KEY_BACKDROP] = True
    world[core.KEY_BACKDROP_PRESET] = preset.id
    world[core.KEY_BACKDROP_FILE] = preset.backdrop
    world[core.KEY_BACKDROP_EV] = core.backdrop_ev(preset.backdrop_strength)
    world[core.KEY_BACKDROP_ON] = True
    world.use_fake_user = True
    return world


# ---------------------------------------------------------------------------
# Ground: three flat planes (shadow catcher, reflection overlay, occlusion overlay)


def _ground_plane_mesh(name: str):
    """Return a flat design-size quad mesh (4 vertices, 1 face)."""
    mesh = bpy.data.meshes.get(name)
    if mesh is None:
        mesh = bpy.data.meshes.new(name)
        half = core.ground_plane_design_size() * 0.5
        mesh.from_pydata(
            [
                (-half, -half, 0.0),
                (half, -half, 0.0),
                (half, half, 0.0),
                (-half, half, 0.0),
            ],
            [],
            [(0, 1, 2, 3)],
        )
        mesh.update()
    return mesh


def _shadow_catcher_material(ground: core.GroundSpec, name: str):
    """White Principled + Emission(lift x Is Camera Ray) via an Add Shader."""
    material = bpy.data.materials.get(name)
    if material is None:
        material = bpy.data.materials.new(name)
    material.use_nodes = True
    tree = material.node_tree
    if tree is None:
        return material
    tree.nodes.clear()
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    output.name = "Plinth Ground Output"
    output.location = (620.0, 0.0)
    principled = tree.nodes.new("ShaderNodeBsdfPrincipled")
    principled.name = "Plinth Ground Principled"
    principled.location = (-160.0, 80.0)
    principled.inputs["Base Color"].default_value = core.SHADER_WHITE
    principled.inputs["Roughness"].default_value = 0.5
    emission = tree.nodes.new("ShaderNodeEmission")
    emission.name = "Plinth Ground Emission"
    emission.location = (-160.0, -240.0)
    emission.inputs["Color"].default_value = core.SHADER_WHITE
    emission.inputs["Strength"].default_value = 0.0
    light_path = tree.nodes.new("ShaderNodeLightPath")
    light_path.name = "Plinth Ground Camera Ray"
    light_path.location = (-680.0, -240.0)
    lift = tree.nodes.new("ShaderNodeMath")
    lift.operation = "MULTIPLY"
    lift.name = GROUND_SHADOW_LIFT_NODE
    lift.label = "Shadow lift x Is Camera Ray"
    lift.location = (-440.0, -240.0)
    lift.inputs[1].default_value = core.shadow_lift(ground.shadow_strength)
    tree.links.new(light_path.outputs["Is Camera Ray"], lift.inputs[0])
    tree.links.new(lift.outputs[0], emission.inputs["Strength"])
    add = tree.nodes.new("ShaderNodeAddShader")
    add.name = "Plinth Ground Add"
    add.location = (240.0, 0.0)
    tree.links.new(principled.outputs["BSDF"], add.inputs[0])
    tree.links.new(emission.outputs["Emission"], add.inputs[1])
    tree.links.new(add.outputs["Shader"], output.inputs["Surface"])
    return material


def _reflection_overlay_material(ground: core.GroundSpec, name: str):
    """Add Shader(Transparent BSDF, Glossy BSDF colour=amount, roughness)."""
    material = bpy.data.materials.get(name)
    if material is None:
        material = bpy.data.materials.new(name)
    material.use_nodes = True
    tree = material.node_tree
    if tree is None:
        return material
    tree.nodes.clear()
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    output.name = "Plinth Ground Reflection Output"
    output.location = (420.0, 0.0)
    transparent = tree.nodes.new("ShaderNodeBsdfTransparent")
    transparent.name = "Plinth Ground Reflection Transparent"
    transparent.location = (-160.0, 120.0)
    glossy = tree.nodes.new("ShaderNodeBsdfGlossy")
    glossy.name = "Plinth Ground Glossy"
    glossy.location = (-160.0, -120.0)
    amount = max(0.0, min(1.0, float(ground.reflections)))
    glossy.inputs["Color"].default_value = (amount, amount, amount, 1.0)
    glossy.inputs["Roughness"].default_value = max(0.0, min(1.0, float(ground.roughness)))
    add = tree.nodes.new("ShaderNodeAddShader")
    add.name = "Plinth Ground Reflection Add"
    add.location = (160.0, 0.0)
    tree.links.new(transparent.outputs["BSDF"], add.inputs[0])
    tree.links.new(glossy.outputs["BSDF"], add.inputs[1])
    tree.links.new(add.outputs["Shader"], output.inputs["Surface"])
    return material


def _occlusion_overlay_material(ground: core.GroundSpec, model_height: float, name: str):
    """Mix Shader(Transparent, black Emission) with factor = strength x (1 - AO)."""
    material = bpy.data.materials.get(name)
    if material is None:
        material = bpy.data.materials.new(name)
    material.use_nodes = True
    tree = material.node_tree
    if tree is None:
        return material
    tree.nodes.clear()
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    output.name = "Plinth Ground Occlusion Output"
    output.location = (560.0, 0.0)
    transparent = tree.nodes.new("ShaderNodeBsdfTransparent")
    transparent.name = "Plinth Ground Occlusion Transparent"
    transparent.location = (60.0, 140.0)
    emission = tree.nodes.new("ShaderNodeEmission")
    emission.name = "Plinth Ground Occlusion Black"
    emission.location = (60.0, -120.0)
    emission.inputs["Color"].default_value = core.SHADER_BLACK
    emission.inputs["Strength"].default_value = 0.0
    ao = tree.nodes.new("ShaderNodeAmbientOcclusion")
    ao.name = GROUND_AO_NODE
    ao.location = (-680.0, -100.0)
    ao.inputs["Distance"].default_value = core.ground_occlusion_distance(model_height)
    try:
        ao.samples = core.GROUND_OCCLUSION_SAMPLES
    except Exception:  # noqa: BLE001
        pass
    invert = tree.nodes.new("ShaderNodeMath")
    invert.operation = "SUBTRACT"
    invert.name = "Plinth Ground 1 - AO"
    invert.location = (-420.0, -100.0)
    invert.inputs[0].default_value = 1.0
    tree.links.new(ao.outputs["AO"], invert.inputs[1])
    strength = tree.nodes.new("ShaderNodeMath")
    strength.operation = "MULTIPLY"
    strength.name = GROUND_OCCLUSION_STRENGTH_NODE
    strength.label = "Occlusion strength x (1 - AO)"
    strength.location = (-180.0, -100.0)
    # With occlusion off the plane may still stay in the render as a fully
    # transparent pass above the reflection overlay (see apply_ground_settings),
    # so the mix factor itself has to be zero.
    strength.inputs[1].default_value = (
        max(0.0, min(1.0, float(ground.occlusion_strength))) if ground.occlusion else 0.0
    )
    tree.links.new(invert.outputs[0], strength.inputs[0])
    mix = tree.nodes.new("ShaderNodeMixShader")
    mix.name = "Plinth Ground Occlusion Mix"
    mix.location = (300.0, 0.0)
    tree.links.new(strength.outputs[0], mix.inputs[0])
    tree.links.new(transparent.outputs["BSDF"], mix.inputs[1])
    tree.links.new(emission.outputs["Emission"], mix.inputs[2])
    tree.links.new(mix.outputs["Shader"], output.inputs["Surface"])
    return material


def _ground_camera_only(obj) -> None:
    """Make an overlay plane visible to camera rays only."""
    obj.visible_camera = True
    obj.visible_diffuse = False
    obj.visible_glossy = False
    obj.visible_transmission = False
    obj.visible_volume_scatter = False
    obj.visible_shadow = False


def ground_size_m(ground: core.GroundSpec, bounds: dict[str, Any]) -> float:
    """Return the Ground edge length: the stored size or 12x the model bbox."""
    if ground.size_m is not None:
        return max(float(ground.size_m), 1.0e-4)
    return core.ground_plane_size_m(tuple(bounds["dims"]))


def ensure_ground_objects(
    scene,
    ground: core.GroundSpec,
    bounds: dict[str, Any],
    *,
    collection=None,
    preset_id: str = "",
    object_names: dict[str, str] | None = None,
    material_names: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Create or update the three flat Ground planes and link them to ``collection``."""
    names = {**GROUND_OBJECT_NAMES, **(object_names or {})}
    mat_names = {**GROUND_MATERIAL_NAMES, **(material_names or {})}
    size = ground_size_m(ground, bounds)
    factor = size / core.ground_plane_design_size()
    centre = bounds["centre"]
    min_z = float(bounds["min_z"])
    height = max(float(bounds["dims"][2]), 1.0e-4)
    offsets = {
        core.GROUND_ROLE_SHADOW: 0.0,
        core.GROUND_ROLE_REFLECTION: core.GROUND_REFLECTION_OFFSET * size,
        core.GROUND_ROLE_OCCLUSION: core.GROUND_OCCLUSION_OFFSET * size,
    }
    result: dict[str, Any] = {}
    for role in core.GROUND_ROLES:
        name = names[role]
        mesh_name = f"{name} {GROUND_MESH_NAME}"
        obj = bpy.data.objects.get(name)
        if obj is not None and not _is_rig_object(obj):
            obj = None
        mesh = _ground_plane_mesh(mesh_name)
        if obj is None:
            obj = bpy.data.objects.new(name, mesh)
        else:
            obj.data = mesh
        if collection is not None:
            if obj.name not in collection.objects:
                collection.objects.link(obj)
        elif scene is not None and scene.objects.get(obj.name) is None:
            # Editing a ground that is already in the scene leaves it in its collection.
            scene.collection.objects.link(obj)
        obj.location = (float(centre[0]), float(centre[1]), min_z + offsets[role])
        obj.scale = (factor, factor, factor)
        obj.rotation_euler = (0.0, 0.0, 0.0)
        obj.parent = None
        obj[core.KEY_RIG_OBJECT] = True
        obj[core.KEY_GROUND] = True
        obj[core.KEY_GROUND_ROLE] = role
        obj[core.KEY_RIG_SCALE] = factor
        if preset_id:
            obj[core.KEY_PRESET_ID] = preset_id
        if role == core.GROUND_ROLE_SHADOW:
            material = _shadow_catcher_material(ground, mat_names[role])
            obj.is_shadow_catcher = True
        elif role == core.GROUND_ROLE_REFLECTION:
            material = _reflection_overlay_material(ground, mat_names[role])
            obj.is_shadow_catcher = False
            _ground_camera_only(obj)
        else:
            material = _occlusion_overlay_material(ground, height, mat_names[role])
            obj.is_shadow_catcher = False
            _ground_camera_only(obj)
        obj.data.materials.clear()
        obj.data.materials.append(material)
        ground_view.ensure(obj)
        result[role] = obj
    ground_lock.refresh()
    return result


def ground_objects(scene) -> dict[str, Any]:
    """Return the three Ground planes of the scene keyed by role (missing ones omitted)."""
    found: dict[str, Any] = {}
    try:
        objects = list(scene.objects)
    except Exception:  # noqa: BLE001
        objects = list(bpy.data.objects)
    for obj in objects:
        role = obj.get(core.KEY_GROUND_ROLE)
        if obj.get(core.KEY_GROUND) and role in core.GROUND_ROLES:
            found[str(role)] = obj
    return found


def apply_ground_settings(
    scene,
    ground: core.GroundSpec,
    *,
    bounds: dict[str, Any] | None = None,
    preset: core.StudioPreset | None = None,
    collection=None,
    object_names: dict[str, str] | None = None,
    material_names: dict[str, str] | None = None,
) -> Any:
    """Write Ground settings onto the three Ground planes, their materials and the scene."""
    if bounds is None:
        bounds = model_bounds(scene)
    if collection is None and preset is not None:
        candidate = bpy.data.collections.get(preset.collection_name)
        if candidate is not None:
            collection = candidate
    objects = ensure_ground_objects(
        scene,
        ground,
        bounds,
        collection=collection,
        preset_id=preset.id if preset is not None else "",
        object_names=object_names,
        material_names=material_names,
    )
    shadow = objects[core.GROUND_ROLE_SHADOW]
    reflection = objects[core.GROUND_ROLE_REFLECTION]
    occlusion = objects[core.GROUND_ROLE_OCCLUSION]
    size = ground_size_m(ground, bounds)
    shadow[core.KEY_GROUND_TRANSPARENT] = bool(ground.transparent)
    shadow[core.KEY_GROUND_ROUGHNESS] = float(ground.roughness)
    shadow[core.KEY_GROUND_REFLECTIONS] = float(ground.reflections)
    shadow[core.KEY_GROUND_SHADOWS] = bool(ground.shadows)
    shadow[core.KEY_GROUND_SHADOW_STRENGTH] = float(ground.shadow_strength)
    shadow[core.KEY_GROUND_OCCLUSION] = bool(ground.occlusion)
    shadow[core.KEY_GROUND_OCCLUSION_STRENGTH] = float(ground.occlusion_strength)
    shadow[core.KEY_GROUND_SIZE] = float(size)
    if preset is not None:
        shadow[core.KEY_PRESET_ID] = preset.id
    # Shadow catcher: visible to the camera unless Ground shadows is off; when off
    # the product still reflects and bounces off the white floor.
    shadow.visible_camera = bool(ground.shadows)
    shadow.hide_render = not bool(ground.enabled)
    shadow.hide_viewport = not bool(ground.enabled)
    reflection.hide_render = (not bool(ground.enabled)) or bool(ground.transparent)
    reflection.hide_viewport = reflection.hide_render
    # The floor reflection mask needs one transparent bounce above the reflection
    # overlay: the occlusion overlay supplies it. With Ground occlusion off but
    # reflections on, keep the occlusion overlay in the render as a pure
    # transparent pass (its strength is written as 0), so the floor still hides
    # the HDRI; with reflections off there is nothing to mask, so hide it.
    needs_transparent_pass = bool(ground.reflections) > 0.0
    occlusion.hide_render = (
        (not bool(ground.enabled))
        or bool(ground.transparent)
        or ((not bool(ground.occlusion)) and not needs_transparent_pass)
    )
    occlusion.hide_viewport = occlusion.hide_render
    scene.render.film_transparent = bool(ground.transparent)
    try:
        scene[core.KEY_SHADOW_STRENGTH_APPLIED] = (
            float(ground.shadow_strength) if ground.transparent else 1.0
        )
    except Exception:  # noqa: BLE001
        pass
    return shadow


def ground_spec_from_object(obj) -> core.GroundSpec:
    """Read the Ground settings stored on the shadow-catcher Ground plane."""
    size_value = obj.get(core.KEY_GROUND_SIZE)
    size_m = float(size_value) if size_value is not None else None
    return core.GroundSpec(
        enabled=not bool(obj.hide_render),
        transparent=bool(obj.get(core.KEY_GROUND_TRANSPARENT, False)),
        shadows=bool(obj.get(core.KEY_GROUND_SHADOWS, True)),
        shadow_strength=float(obj.get(core.KEY_GROUND_SHADOW_STRENGTH, 1.0)),
        occlusion=bool(obj.get(core.KEY_GROUND_OCCLUSION, True)),
        occlusion_strength=float(obj.get(core.KEY_GROUND_OCCLUSION_STRENGTH, 0.5)),
        roughness=float(obj.get(core.KEY_GROUND_ROUGHNESS, 0.35)),
        reflections=float(obj.get(core.KEY_GROUND_REFLECTIONS, 0.35)),
        size_m=size_m,
    )


def migrate_stage05_backdrop(scene) -> dict[str, Any]:
    """Upgrade a Stage 05 cyclorama file to the Stage 05c world + flat Ground.

    Deletes the ``Cyclorama`` mesh when only the old rig uses it, replaces the old
    Ground object with the three flat Ground planes, adds the world floor
    reflection mask, and leaves the preset's designed backdrop colours untouched.
    Idempotent: a file without legacy ground/cyclorama is left alone.
    """
    result: dict[str, Any] = {"migrated": False, "preset_id": ""}
    old_objects = [
        obj
        for obj in bpy.data.objects
        if _is_rig_object(obj)
        and (
            (
                obj.get(core.KEY_GROUND)
                and obj.get(core.KEY_GROUND_ROLE) not in core.GROUND_ROLES
            )
            or obj.name == LEGACY_GROUND_OBJECT_NAME
            or bool(obj.get(LEGACY_GROUND_CYCLORAMA_KEY))
        )
    ]
    legacy_mesh = bpy.data.meshes.get(LEGACY_CYCLORAMA_MESH_NAME)
    world = getattr(scene, "world", None)
    if not old_objects and (legacy_mesh is None or int(legacy_mesh.users) > 0):
        # Nothing legacy is left: a remaining Cyclorama mesh belongs to a stock object,
        # and already role-tagged Ground planes are the current Stage 05c rig.
        if world is not None and world.get(core.KEY_BACKDROP):
            ensure_floor_reflection_mask(world)
        return result
    old_shadow = None
    for obj in old_objects:
        if obj.get(core.KEY_GROUND) and obj.get(core.KEY_GROUND_ROLE) not in core.GROUND_ROLES:
            old_shadow = obj
            break
    if old_shadow is None and old_objects:
        old_shadow = old_objects[0]
    preset_id = ""
    for obj in old_objects:
        value = str(obj.get(core.KEY_PRESET_ID, "") or "")
        if value:
            preset_id = value
            break
    if not preset_id and world is not None:
        preset_id = str(world.get(core.KEY_BACKDROP_PRESET, "") or "")
    if not preset_id:
        for collection in bpy.data.collections:
            if collection.get("plinth_rig_collection") and collection.get(core.KEY_PRESET_ID):
                preset_id = str(collection.get(core.KEY_PRESET_ID))
                break
    preset = core.PRESETS_BY_ID.get(preset_id)
    legacy_spec = None
    if old_shadow is not None:
        legacy_spec = type(
            "LegacyGround",
            (),
            {
                "enabled": not bool(old_shadow.hide_render),
                "transparent": bool(old_shadow.get(core.KEY_GROUND_TRANSPARENT, False)),
                "shadows": bool(old_shadow.get(core.KEY_GROUND_SHADOWS, True)),
                "shadow_strength": float(
                    old_shadow.get(core.KEY_GROUND_SHADOW_STRENGTH, 1.0)
                ),
                "roughness": float(old_shadow.get(core.KEY_GROUND_ROUGHNESS, 0.35)),
                "reflections": float(old_shadow.get(core.KEY_GROUND_REFLECTIONS, 0.35)),
            },
        )()
    old_meshes = []
    for obj in old_objects:
        data = getattr(obj, "data", None)
        if isinstance(data, bpy.types.Mesh) and data is not legacy_mesh:
            old_meshes.append(data)
    for obj in old_objects:
        try:
            bpy.data.objects.remove(obj, do_unlink=True)
        except Exception:  # noqa: BLE001
            pass
    if legacy_mesh is not None:
        users = [
            obj
            for obj in bpy.data.objects
            if getattr(obj, "data", None) is legacy_mesh
        ]
        if not users:
            try:
                bpy.data.meshes.remove(legacy_mesh)
            except Exception:  # noqa: BLE001
                pass
    for mesh in old_meshes:
        try:
            if mesh.users == 0:
                bpy.data.meshes.remove(mesh)
        except Exception:  # noqa: BLE001
            pass
    base_ground = preset.ground if preset is not None else core.GroundSpec()
    if legacy_spec is not None:
        ground = core.GroundSpec(
            enabled=legacy_spec.enabled,
            transparent=legacy_spec.transparent,
            shadows=legacy_spec.shadows,
            shadow_strength=legacy_spec.shadow_strength,
            occlusion=base_ground.occlusion,
            occlusion_strength=base_ground.occlusion_strength,
            roughness=legacy_spec.roughness,
            reflections=legacy_spec.reflections,
            size_m=None,
        )
    else:
        ground = base_ground
    collection = None
    if preset is not None:
        collection = bpy.data.collections.get(preset.collection_name)
    if collection is None:
        for candidate in bpy.data.collections:
            if candidate.get("plinth_rig_collection") and (
                not preset_id or candidate.get(core.KEY_PRESET_ID) == preset_id
            ):
                collection = candidate
                break
    apply_ground_settings(
        scene,
        ground,
        bounds=model_bounds(scene),
        preset=preset,
        collection=collection,
    )
    if world is not None and world.get(core.KEY_BACKDROP):
        ensure_floor_reflection_mask(world)
    legacy_material = bpy.data.materials.get("Ground")
    if legacy_material is not None and legacy_material.users == 0:
        try:
            bpy.data.materials.remove(legacy_material)
        except Exception:  # noqa: BLE001
            pass
    result.update({"migrated": True, "preset_id": preset_id})
    return result


# ---------------------------------------------------------------------------
# Softbox objects


def aim_euler(position, target) -> tuple[float, float, float]:
    """Return the Euler rotation that aims an area light's -Z at ``target``."""
    direction = Vector(target) - Vector(position)
    if direction.length <= 1.0e-9:
        return (0.0, 0.0, 0.0)
    return tuple(direction.to_track_quat("-Z", "Y").to_euler())


def configure_softbox_object(
    obj,
    spec: core.SoftboxSpec,
    preset: core.StudioPreset,
    *,
    scale: float,
    centre: tuple[float, float, float],
    name: str | None = None,
) -> Any:
    """Place a Light object for ``spec`` at the model's bounding box and ``scale``."""
    light = obj.data
    light.type = "AREA"
    light.shape = core.blender_shape(spec)
    light.size = core.scaled_size_m(spec, scale)
    light.size_y = core.scaled_size_y_m(spec, scale)
    light.energy = core.energy_from_ev(spec.brightness_ev, scale)
    try:
        light.use_temperature = True
        light.temperature = core.clamp_temperature(spec.kelvin)
    except Exception:  # noqa: BLE001
        pass
    try:
        light.spread = core.spread_radians(spec.spread_deg)
    except Exception:  # noqa: BLE001
        pass
    light.use_shadow = True
    position = core.scaled_position(spec.position, centre, scale)
    target = core.scaled_position(spec.target, centre, scale)
    obj.location = position
    obj.rotation_euler = aim_euler(position, target)
    obj.scale = (1.0, 1.0, 1.0)
    obj.parent = None
    obj.hide_render = False
    obj.hide_viewport = False
    obj.visible_camera = not bool(spec.reflections_only)
    obj.visible_glossy = True
    obj.visible_diffuse = True
    obj.lightgroup = spec.group
    obj[core.KEY_RIG_OBJECT] = True
    obj[core.KEY_PRESET_ID] = preset.id
    obj[core.KEY_SOFTBOX] = True
    obj[core.KEY_SOFTBOX_KEY] = spec.key
    obj[core.KEY_GROUP] = spec.group
    obj[core.KEY_RIG_SCALE] = float(scale)
    obj[core.KEY_LIGHT_ON] = True
    obj[core.KEY_ASPECT] = float(spec.aspect)
    obj[core.KEY_SHAPE] = spec.shape
    obj[core.KEY_BASE_EV] = float(spec.brightness_ev)
    if name:
        obj.name = name
        light.name = name
    return obj


def create_softbox_object(
    spec: core.SoftboxSpec,
    preset: core.StudioPreset,
    *,
    scale: float = 1.0,
    centre: tuple[float, float, float] = (0.0, 0.0, 0.0),
    collection=None,
    name: str | None = None,
):
    """Create a new area-light Softbox object from a preset spec."""
    display = name or f"Softbox {spec.label}"
    light = bpy.data.lights.new(display, "AREA")
    obj = bpy.data.objects.new(display, light)
    configure_softbox_object(
        obj, spec, preset, scale=scale, centre=centre, name=display
    )
    if collection is not None:
        collection.objects.link(obj)
    return obj


# ---------------------------------------------------------------------------
# LightMix compositor tree


def _rgba_mix_sockets(node):
    factor = next(s for s in node.inputs if s.name == "Factor" and s.type == "VALUE")
    a_socket = next(s for s in node.inputs if s.name == "A" and s.type == "RGBA")
    b_socket = next(s for s in node.inputs if s.name == "B" and s.type == "RGBA")
    out_socket = next(o for o in node.outputs if o.name == "Result" and o.type == "RGBA")
    return factor, a_socket, b_socket, out_socket


def _rgba_mix(tree, blend_type: str, a_socket, b_value, *, factor: float = 1.0):
    node = tree.nodes.new("ShaderNodeMix")
    node.data_type = "RGBA"
    node.blend_type = blend_type
    node.label = blend_type.title()
    try:
        node.clamp_result = False
        node.clamp_factor = True
    except Exception:  # noqa: BLE001
        pass
    factor_socket, a_input, b_input, out_socket = _rgba_mix_sockets(node)
    factor_socket.default_value = float(factor)
    if isinstance(a_socket, (tuple, list)):
        a_input.default_value = tuple(a_socket)
    else:
        tree.links.new(a_socket, a_input)
    if isinstance(b_value, (tuple, list)):
        b_input.default_value = tuple(b_value)
    else:
        tree.links.new(b_value, b_input)
    return node, out_socket


def _light_group_pass_socket(render_layers, group: str):
    """Return the Render Layers output socket for a light group pass."""
    return render_layers.outputs.get(core.pass_name(group))


def _warmup_render_layers(scene):
    """Populate the Render Layers node's light-group outputs.

    Blender 5.2 only declares the dynamic ``Combined_<Group>`` outputs on a
    Compositor Render Layers node while the compositor is evaluated with Cycles,
    so a tiny 8x8 one-sample Cycles render is run before the LightMix gains are
    linked. The previous engine is returned so the caller can restore it after
    the links are made (the sockets are only present while Cycles is active).
    """
    render = scene.render
    saved = {
        "engine": render.engine,
        "rx": render.resolution_x,
        "ry": render.resolution_y,
        "pct": render.resolution_percentage,
        "compositing": bool(render.use_compositing),
    }
    cycles = getattr(scene, "cycles", None)
    if cycles is not None:
        saved["samples"] = cycles.samples
        saved["denoise"] = cycles.use_denoising
        saved["device"] = cycles.device
    camera = scene.camera
    created_camera = None
    result = None
    try:
        if camera is None:
            camera_data = bpy.data.cameras.new("Plinth LightMix warmup")
            created_camera = bpy.data.objects.new("Plinth LightMix warmup", camera_data)
            scene.collection.objects.link(created_camera)
            created_camera.location = (0.0, -1.0, 0.5)
            scene.camera = created_camera
        render.engine = "CYCLES"
        # The LightMix tree is only a Render Layers node at this point; never let the
        # compositor evaluate it semi-built (a GPU compositor on headless Windows crashes).
        # A Cycles render still populates the dynamic Combined_<group> sockets.
        render.use_compositing = False
        render.resolution_x = 8
        render.resolution_y = 8
        render.resolution_percentage = 100
        if cycles is not None:
            cycles.samples = 1
            cycles.use_denoising = False
            try:
                cycles.device = "CPU"
            except Exception:  # noqa: BLE001
                pass
        bpy.ops.render.render(write_still=False)
        result = saved["engine"]
    except Exception:  # noqa: BLE001 - e.g. no Cycles on a stripped build
        result = None
    finally:
        render.resolution_x = saved["rx"]
        render.resolution_y = saved["ry"]
        render.resolution_percentage = saved["pct"]
        render.use_compositing = saved["compositing"]
        if cycles is not None:
            cycles.samples = saved.get("samples", cycles.samples)
            cycles.use_denoising = saved.get("denoise", cycles.use_denoising)
            try:
                cycles.device = saved.get("device", cycles.device)
            except Exception:  # noqa: BLE001
                pass
        if created_camera is not None:
            scene.camera = camera
            try:
                data = created_camera.data
                bpy.data.objects.remove(created_camera, do_unlink=True)
                bpy.data.cameras.remove(data)
            except Exception:  # noqa: BLE001
                pass
    return result



def lightmix_output_dir() -> str:
    """Folder for the pass EXRs: beside the project, or a temp folder until it is saved.

    ``//`` means nothing in an unsaved file: Blender would write to its working folder, which
    on macOS is the read-only ``/``, and every render would report an error.
    """
    if bpy.data.filepath:
        return LIGHTMIX_OUTPUT_DIR
    return str(Path(bpy.app.tempdir) / "lightmix") + "/"


def _lightmix_writer():
    tree = bpy.data.node_groups.get(LIGHTMIX_TREE_NAME)
    return tree.nodes.get(LIGHTMIX_WRITER_NAME) if tree is not None else None


def use_unsaved_lightmix_dir() -> None:
    """Point the startup file's pass writer at the temp folder until the project is saved."""
    writer = _lightmix_writer()
    if writer is not None and str(writer.directory) == LIGHTMIX_OUTPUT_DIR:
        writer.directory = lightmix_output_dir()


def use_project_lightmix_dir() -> None:
    """Point the pass writer beside the project file; run when a file is saved."""
    writer = _lightmix_writer()
    if writer is not None and str(writer.directory) == lightmix_output_dir():
        writer.directory = LIGHTMIX_OUTPUT_DIR


def _chained_image_controls(scene) -> dict[str, float] | None:
    """Return the ``Plinth Image`` settings in the scene's compositor, if it has that node."""
    from . import image_rig

    if not image_rig.has_plinth_image(scene):
        return None
    return image_rig.image_controls(scene)


def _restore_image_controls(scene, values: dict[str, float] | None) -> None:
    if values is None:
        return
    from . import image_rig

    image_rig.ensure_plinth_image(scene)
    for key, value in values.items():
        image_rig.set_image_control(scene, key, value=value)


def build_lightmix_tree(
    scene,
    groups: list[str] | tuple[str, ...] | None = None,
    *,
    gains: dict[str, float] | None = None,
    shadow_strength: float = 1.0,
    output_directory: str | None = None,
):
    """Build the compositor tree that re-mixes the Cycles light-group passes.

    The tree sums ``Combined_<group>`` outputs of the Render Layers node with a
    per-group linear gain (``2 ** EV delta``) and keeps the original alpha. It
    also carries an Output File node that writes every light-group pass as an
    EXR so a later re-mix needs no re-render (Stage 06). The scene's compositor
    uses this node group, so it works identically in stock Blender. A ``Plinth Image`` node
    already chained after the mix is chained again with the same settings.
    """
    image_values = _chained_image_controls(scene)
    if groups is None:
        groups = light_group_names(scene)
    groups = [core.sanitize_group_name(name) for name in groups]
    gains = dict(gains or {})
    tree = bpy.data.node_groups.get(LIGHTMIX_TREE_NAME)
    if tree is None:
        tree = bpy.data.node_groups.new(LIGHTMIX_TREE_NAME, "CompositorNodeTree")
    tree.nodes.clear()
    for link in list(tree.links):
        tree.links.remove(link)
    for item in list(tree.interface.items_tree):
        tree.interface.remove(item)
    tree.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    # The Render Layers node gets its light-group outputs from the scene it is
    # attached to, so attach the tree before creating the node.
    scene.compositing_node_group = tree
    render_layers = tree.nodes.new("CompositorNodeRLayers")
    render_layers.name = "Render Layers"
    render_layers.label = "LightMix passes"
    render_layers.location = (-720.0, 0.0)
    try:
        render_layers.scene = scene
    except Exception:  # noqa: BLE001
        pass
    previous_engine = None
    if groups and any(_light_group_pass_socket(render_layers, group) is None for group in groups):
        previous_engine = _warmup_render_layers(scene)
        if previous_engine:
            try:
                render_layers.scene = scene
            except Exception:  # noqa: BLE001
                pass
    accumulator = None
    raw_accumulator = None
    image_socket = render_layers.outputs.get("Image")
    for index, group in enumerate(groups):
        pass_socket = _light_group_pass_socket(render_layers, group)
        if pass_socket is None:
            continue
        if image_socket is not None:
            if raw_accumulator is None:
                raw_accumulator = pass_socket
            else:
                node, raw_accumulator = _rgba_mix(
                    tree, "ADD", raw_accumulator, pass_socket, factor=1.0
                )
                node.name = f"Raw {group}"
                node.label = f"Raw {group}"
                node.location = (-440.0 + index * 150.0, -220.0)
        gain = float(gains.get(group, 1.0))
        scaled = pass_socket
        if abs(gain - 1.0) > 1.0e-9:
            node, scaled = _rgba_mix(
                tree,
                "MULTIPLY",
                pass_socket,
                (gain, gain, gain, 1.0),
                factor=1.0,
            )
            node.name = f"Gain {group}"
            node.label = f"Gain {group}"
            node.location = (-440.0, 140.0 - index * 180.0)
        if accumulator is None:
            accumulator = scaled
        else:
            node, accumulator = _rgba_mix(
                tree, "ADD", accumulator, scaled, factor=1.0
            )
            node.name = f"Add {group}"
            node.label = f"Add {group}"
            node.location = (-140.0 + index * 150.0, 0.0)
    # The light-group passes carry the softboxes and HDRI lighting, while the
    # combined Image output also holds what Cycles composites outside the light
    # groups: the designed camera backdrop and the shadow-catcher floor over it.
    # Keep that residual from Image so the LightMix mix equals a direct render at
    # zero gain, and only the group contributions change when a gain changes.
    if (
        accumulator is not None
        and raw_accumulator is not None
        and image_socket is not None
    ):
        node, residual = _rgba_mix(
            tree, "SUBTRACT", image_socket, raw_accumulator, factor=1.0
        )
        node.name = "Image minus light groups"
        node.label = "Image minus light groups"
        node.location = (-140.0, -360.0)
        node, accumulator = _rgba_mix(tree, "ADD", residual, accumulator, factor=1.0)
        node.name = "Add image residual"
        node.label = "Add image residual"
        node.location = (140.0, 0.0)
    alpha_socket = render_layers.outputs.get("Alpha")
    if alpha_socket is not None and shadow_strength < 0.999:
        math_node = tree.nodes.new("ShaderNodeMath")
        math_node.operation = "MULTIPLY"
        math_node.name = "Shadow strength"
        math_node.label = "Shadow strength"
        math_node.location = (-140.0, -200.0)
        math_node.inputs[1].default_value = max(0.0, min(1.0, float(shadow_strength)))
        tree.links.new(alpha_socket, math_node.inputs[0])
        alpha_socket = math_node.outputs[0]
    output = tree.nodes.new("NodeGroupOutput")
    output.name = "Composite"
    output.location = (520.0, 0.0)
    if accumulator is not None:
        if alpha_socket is not None:
            set_alpha = tree.nodes.new("CompositorNodeSetAlpha")
            set_alpha.name = "Keep alpha"
            set_alpha.location = (280.0, 0.0)
            tree.links.new(accumulator, set_alpha.inputs["Image"])
            tree.links.new(alpha_socket, set_alpha.inputs["Alpha"])
            tree.links.new(set_alpha.outputs[0], output.inputs[0])
        else:
            tree.links.new(accumulator, output.inputs[0])
    # Output File node: write each light-group pass as a linear EXR for re-mixing.
    writer = tree.nodes.new("CompositorNodeOutputFile")
    writer.name = LIGHTMIX_WRITER_NAME
    writer.label = "LightMix passes (EXR)"
    writer.location = (280.0, -360.0)
    try:
        writer.format.media_type = "IMAGE"
    except Exception:  # noqa: BLE001
        pass
    try:
        writer.format.file_format = "OPEN_EXR"
        writer.format.color_depth = "16"
    except Exception:  # noqa: BLE001
        pass
    writer.file_name = "lightmix_"
    try:
        writer.directory = output_directory or lightmix_output_dir()
    except Exception:  # noqa: BLE001
        pass
    for group in groups:
        pass_socket = _light_group_pass_socket(render_layers, group)
        if pass_socket is None:
            continue
        item_name = core.pass_name(group)
        try:
            writer.file_output_items.new("RGBA", item_name)
        except Exception:  # noqa: BLE001
            continue
        socket = writer.inputs.get(item_name)
        if socket is not None:
            tree.links.new(pass_socket, socket)
    tree[core.KEY_LIGHTMIX_GROUPS] = json.dumps(groups)
    tree["plinth_lightmix_gains"] = json.dumps(
        {group: float(gains.get(group, 1.0)) for group in groups}
    )
    tree.use_fake_user = True
    scene.compositing_node_group = tree
    # The LightMix mix IS the final image (and writes the pass EXRs), so make sure the
    # compositor runs on F12 even if the project had it switched off.
    try:
        scene.render.use_compositing = True
    except Exception:  # noqa: BLE001
        pass
    # Run the (small) LightMix composite on the CPU so a headless machine without a
    # working GPU compositor (e.g. Windows CI) renders the same result without crashing.
    try:
        scene.render.compositor_device = "CPU"
    except Exception:  # noqa: BLE001
        pass
    if previous_engine and previous_engine != "CYCLES":
        try:
            scene.render.engine = previous_engine
        except Exception:  # noqa: BLE001
            pass
    _restore_image_controls(scene, image_values)
    return tree


def softbox_objects(scene) -> list:
    """Return the Softbox light objects of the active rig, sorted by key."""
    result = []
    try:
        objects = list(scene.objects)
    except Exception:  # noqa: BLE001
        objects = []
    for obj in objects:
        if getattr(obj, "type", "") == "LIGHT" and obj.get(core.KEY_SOFTBOX):
            result.append(obj)
    result.sort(key=lambda obj: str(obj.get(core.KEY_SOFTBOX_KEY, obj.name)))
    return result


def light_group_names(scene) -> list[str]:
    """Return the light group names recorded for the active rig, in order."""
    raw = ""
    try:
        raw = str(scene.get(core.KEY_LIGHTMIX_GROUPS, "") or "")
    except Exception:  # noqa: BLE001
        raw = ""
    if raw:
        try:
            values = json.loads(raw)
            if isinstance(values, list):
                return [str(item) for item in values]
        except Exception:  # noqa: BLE001
            pass
    names: list[str] = []
    for obj in softbox_objects(scene):
        name = str(obj.get(core.KEY_GROUP, "") or getattr(obj, "lightgroup", "") or "")
        if name and name not in names:
            names.append(name)
    world = getattr(scene, "world", None)
    if world is not None and world.get(core.KEY_BACKDROP) and core.BACKDROP_GROUP not in names:
        names.append(core.BACKDROP_GROUP)
    return names


def stored_lightmix_gains(tree) -> dict[str, float]:
    """Return the linear gain per light group recorded on the LightMix tree."""
    if tree is None:
        return {}
    try:
        stored = json.loads(str(tree.get("plinth_lightmix_gains", "{}")))
    except ValueError:
        return {}
    return {str(group): float(gain) for group, gain in stored.items()}


def set_lightmix_gains(scene, gains: dict[str, float]):
    """Update the LightMix gain constants (2 ** EV delta) without re-rendering."""
    tree = bpy.data.node_groups.get(LIGHTMIX_TREE_NAME)
    if tree is None or any(tree.nodes.get(f"Gain {group}") is None for group in gains):
        # Rebuild with every group's gain: only non-zero groups have a Gain node.
        return build_lightmix_tree(
            scene,
            groups=light_group_names(scene),
            gains={**stored_lightmix_gains(tree), **gains},
            shadow_strength=float(scene.get(core.KEY_SHADOW_STRENGTH_APPLIED, 1.0)),
        )
    for group, gain in gains.items():
        node = tree.nodes[f"Gain {group}"]
        _factor, _a, b_socket, _out = _rgba_mix_sockets(node)
        b_socket.default_value = (float(gain), float(gain), float(gain), 1.0)
    existing = stored_lightmix_gains(tree)
    existing.update({group: float(gain) for group, gain in gains.items()})
    tree["plinth_lightmix_gains"] = json.dumps(existing)
    return tree


# ---------------------------------------------------------------------------
# Replacing and applying a rig


def remove_light_groups(scene) -> None:
    """Remove the light groups of the active rig from the scene's view layers."""
    names = light_group_names(scene)
    if not names:
        return
    for view_layer in scene.view_layers:
        try:
            groups = list(view_layer.lightgroups)
        except Exception:  # noqa: BLE001
            continue
        for group in groups:
            if group.name in names:
                try:
                    view_layer.lightgroups.remove(group)
                except Exception:  # noqa: BLE001
                    pass


def remove_existing_rig(scene) -> None:
    """Remove the previous Plinth rig (Softboxes, Ground, rig collection, LightMix)."""
    remove_light_groups(scene)
    tree = bpy.data.node_groups.get(LIGHTMIX_TREE_NAME)
    try:
        if scene.compositing_node_group is tree:
            scene.compositing_node_group = None
    except Exception:  # noqa: BLE001
        pass
    for obj in list(bpy.data.objects):
        if _is_rig_object(obj):
            try:
                bpy.data.objects.remove(obj, do_unlink=True)
            except Exception:  # noqa: BLE001
                pass
    for collection in list(bpy.data.collections):
        if collection.get("plinth_rig_collection"):
            try:
                bpy.data.collections.remove(collection)
            except Exception:  # noqa: BLE001
                pass
    if tree is not None:
        try:
            if tree.users == 0:
                bpy.data.node_groups.remove(tree)
        except Exception:  # noqa: BLE001
            pass
    old_world = getattr(scene, "world", None)
    if old_world is not None and old_world.get(core.KEY_BACKDROP):
        try:
            scene.world = None
            if old_world.users <= 1 and not old_world.get(KEY_LOCKED):
                bpy.data.worlds.remove(old_world)
        except Exception:  # noqa: BLE001
            pass
    try:
        if core.KEY_LIGHTMIX_GROUPS in scene:
            del scene[core.KEY_LIGHTMIX_GROUPS]
    except Exception:  # noqa: BLE001
        pass


def _append_preset_collection(preset: core.StudioPreset):
    path = lighting_library_path()
    if not path.is_file():
        return None
    try:
        with bpy.data.libraries.load(str(path), link=False) as (data_from, data_to):
            available = [str(name) for name in data_from.collections]
            if preset.collection_name not in available:
                return None
            data_to.collections = [preset.collection_name]
    except Exception:  # noqa: BLE001
        return None
    collection = bpy.data.collections.get(preset.collection_name)
    if collection is None:
        return None
    collection[core.KEY_PRESET_ID] = preset.id
    collection[core.KEY_ASSSET_KIND] = core.ASSET_KIND
    collection["plinth_rig_collection"] = True
    return collection


def _build_preset_collection_in_scene(scene, preset: core.StudioPreset):
    collection = bpy.data.collections.new(preset.collection_name)
    collection[core.KEY_PRESET_ID] = preset.id
    collection[core.KEY_ASSSET_KIND] = core.ASSET_KIND
    collection["plinth_rig_collection"] = True
    scene.collection.children.link(collection)
    for spec in preset.softboxes:
        create_softbox_object(
            spec,
            preset,
            scale=1.0,
            centre=(0.0, 0.0, 0.0),
            collection=collection,
            name=f"Softbox {spec.label}",
        )
    return collection


def ensure_light_groups(scene, groups: list[str] | tuple[str, ...]) -> None:
    """Ensure every softbox and the Backdrop have their own Cycles light group."""
    for view_layer in scene.view_layers:
        for group_name in groups:
            if view_layer.lightgroups.get(group_name) is None:
                view_layer.lightgroups.add(name=group_name)
    try:
        scene[core.KEY_LIGHTMIX_GROUPS] = json.dumps(list(groups))
    except Exception:  # noqa: BLE001
        pass


def apply_tone(scene, preset: core.StudioPreset) -> None:
    """Write exposure, white balance and the view transform (native scene data)."""
    view = scene.view_settings
    view.view_transform = preset.view_transform
    view.exposure = core.clamp_exposure(preset.exposure_ev)
    view.use_white_balance = True
    view.white_balance_temperature = core.clamp_white_balance(preset.white_balance_kelvin)
    try:
        view.white_balance_tint = core.WHITE_BALANCE_TINT
    except Exception:  # noqa: BLE001
        pass


def picked_parts(context) -> tuple[str, list[str]]:
    """Names of the active and selected product parts (names outlive removed rig objects)."""
    layer = getattr(context, "view_layer", None) or bpy.context.view_layer
    active = layer.objects.active
    selected = [obj.name for obj in layer.objects.selected if is_model_mesh(obj)]
    return (active.name if active is not None and is_model_mesh(active) else ""), selected


def restore_picked_parts(context, active: str, selected: list[str]) -> None:
    """Pick the same parts again: appending the preset's collection clears the selection."""
    layer = getattr(context, "view_layer", None) or bpy.context.view_layer
    for name in selected:
        obj = layer.objects.get(name)
        if obj is not None:
            obj.select_set(True)
    if active and active in layer.objects:
        layer.objects.active = layer.objects[active]


def apply_studio_preset(context, preset_id: str) -> dict[str, Any]:
    """Replace the current lighting rig with a studio preset, auto-scaled to the model.

    One undoable operation (the operator has UNDO): the old rig is removed, the
    preset collection is appended from ``assets/lighting.blend``, Softboxes are
    placed/sized/powered for the model's bounding box, the Backdrop world, the
    Ground plane, Cycles light groups and the LightMix compositor tree are set.
    """
    scene = getattr(context, "scene", None) if context is not None else None
    if scene is None:
        scene = bpy.context.scene
    preset = core.preset(preset_id)
    bounds = model_bounds(scene)
    centre = bounds["centre"]
    dims = bounds["dims"]
    scale = bounds["scale"]
    image_values = _chained_image_controls(scene)
    picked = picked_parts(context)
    remove_existing_rig(scene)
    # The preset brings its own ground; the sample floor lies in the same plane.
    sample_scene.remove_floor(scene)
    collection = _append_preset_collection(preset)
    if collection is None:
        collection = _build_preset_collection_in_scene(scene, preset)
    # Layout-spec §2.3: the Stage 05 rig lives in the scene's Studio collection, created
    # on the first preset apply (never on open).
    scene_collections.place_rig_in_studio(scene, collection)
    for obj in list(collection.objects):
        if obj.get(core.KEY_SOFTBOX):
            key = str(obj.get(core.KEY_SOFTBOX_KEY, "") or "")
            spec = preset.softbox(key)
            if spec is None:
                continue
            configure_softbox_object(
                obj,
                spec,
                preset,
                scale=scale,
                centre=centre,
                name=f"Softbox {spec.label}",
            )
    # The three flat Ground planes are built in place (the library copies exist
    # only so the preset collection asset is self-contained in Blender).
    for obj in list(collection.objects):
        if obj.get(core.KEY_GROUND):
            data = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            if data is not None and data.users == 0:
                try:
                    bpy.data.meshes.remove(data)
                except Exception:  # noqa: BLE001
                    pass
    apply_ground_settings(
        scene, preset.ground, bounds=bounds, preset=preset, collection=collection
    )
    world = ensure_preset_world(preset, pack=True)
    scene.world = world
    apply_tone(scene, preset)
    ensure_light_groups(scene, preset.groups)
    build_lightmix_tree(
        scene,
        preset.groups,
        shadow_strength=float(preset.ground.shadow_strength)
        if preset.ground.transparent
        else 1.0,
    )
    _restore_image_controls(scene, image_values)
    restore_picked_parts(context, *picked)
    try:
        plinth_props.ensure_scene_metadata(scene)
    except Exception:  # noqa: BLE001
        pass
    try:
        from . import camera_builder

        camera_builder.ensure_free_camera(scene, context=context)
    except Exception:  # noqa: BLE001
        pass
    frame = frame_model_in_viewports(context)
    return {
        "preset_id": preset.id,
        "preset_name": preset.name,
        "scale": scale,
        "centre": list(centre),
        "dims": list(dims),
        "softbox_count": len(softbox_objects(scene)),
        "groups": list(preset.groups),
        "backdrop": preset.backdrop,
        "exposure_ev": preset.exposure_ev,
        "frame": frame,
    }


def refit_studio(context, scene) -> bool:
    """Apply the scene's studio preset again when the model's size no longer fits its rig.

    The view settings (exposure, view transform, look) do not depend on size and are kept.
    """
    preset_id = str((scene.world or {}).get(core.KEY_BACKDROP_PRESET, "") or "")
    softboxes = softbox_objects(scene)
    if not preset_id or not softboxes:
        return False
    rig_scale = float(softboxes[0].get(core.KEY_RIG_SCALE, 1.0) or 1.0)
    ratio = float(model_bounds(scene)["scale"]) / rig_scale
    if REFIT_TOLERANCE >= ratio >= 1.0 / REFIT_TOLERANCE:
        return False
    view = scene.view_settings
    tone = (str(view.view_transform), str(view.look), float(view.exposure))
    try:
        apply_studio_preset(context, preset_id)
    except (KeyError, ValueError):
        return False
    view.view_transform, view.look, view.exposure = tone
    return True


# ---------------------------------------------------------------------------
# Editing Softboxes, Ground, Backdrop and tone


def softbox_ev(obj) -> float:
    """Derive the Softbox EV from its ordinary light power and rig scale."""
    scale = float(obj.get(core.KEY_RIG_SCALE, 1.0) or 1.0)
    return core.ev_from_energy(float(obj.data.energy), scale)


def set_softbox_control(
    obj,
    key: str,
    *,
    value: float | None = None,
    choice: str = "",
) -> None:
    """Write one Softbox control onto ordinary Blender light data / metadata."""
    light = obj.data
    scale = float(obj.get(core.KEY_RIG_SCALE, 1.0) or 1.0)
    if key == "size":
        if value is None:
            raise ValueError("size needs a value in millimetres")
        size_mm = core.clamp_size_mm(float(value))
        aspect = float(obj.get(core.KEY_ASPECT, 1.0) or 1.0)
        light.size = core.units.mm_to_m(size_mm)
        if light.shape != "DISK":
            light.size_y = core.units.mm_to_m(size_mm * aspect)
        return
    if key == "ev":
        if value is None:
            raise ValueError("ev needs a value")
        ev = core.clamp_ev(float(value))
        light.energy = core.energy_from_ev(ev, scale)
        return
    if key == "kelvin":
        if value is None:
            raise ValueError("kelvin needs a value")
        light.use_temperature = True
        light.temperature = core.clamp_temperature(float(value))
        return
    if key == "spread":
        if value is None:
            raise ValueError("spread needs an angle in degrees")
        light.spread = core.spread_radians(float(value))
        return
    if key == "reflections_only":
        on = bool(value) if value is not None else False
        obj.visible_camera = not on
        obj.visible_glossy = True
        obj.visible_diffuse = True
        obj["plinth_reflections_only"] = on
        return
    if key == "shape":
        shape = str(choice or "").strip()
        if shape not in core.SHAPES:
            raise ValueError(f"unknown Softbox shape {shape!r}")
        current_aspect = float(obj.get(core.KEY_ASPECT, 1.0) or 1.0)
        if shape == core.SHAPE_DISK:
            light.shape = "DISK"
        else:
            light.shape = "RECTANGLE"
            if shape == core.SHAPE_STRIP:
                aspect = current_aspect if current_aspect >= 2.0 else core.STRIP_ASPECT
            else:
                aspect = current_aspect if 0.2 <= current_aspect <= 2.5 else 1.0
            obj[core.KEY_ASPECT] = aspect
            light.size_y = light.size * aspect
        obj[core.KEY_SHAPE] = shape
        return
    if key == "on":
        on = bool(value)
        obj[core.KEY_LIGHT_ON] = on
        obj.hide_render = not on
        obj.hide_viewport = not on
        return
    if key == "aim":
        raise ValueError("use Place Highlight or the aim gizmo to aim a Softbox")
    raise KeyError(f"unknown Softbox control {key!r}")


def set_backdrop_control(scene, key: str, *, value: float | None = None) -> None:
    """Edit the Backdrop world Background strength (EV) or its on/off toggle."""
    world = getattr(scene, "world", None)
    if world is None or world.node_tree is None:
        raise KeyError("scene has no Backdrop world")
    background = world.node_tree.nodes.get("Backdrop Background")
    if background is None:
        raise KeyError("Backdrop world has no Background node")
    if key == "ev":
        if value is None:
            raise ValueError("backdrop ev needs a value")
        strength = core.backdrop_strength_from_ev(core.clamp_ev(float(value)))
        background.inputs["Strength"].default_value = strength
        world[core.KEY_BACKDROP_EV] = core.backdrop_ev(strength)
        world[core.KEY_BACKDROP_ON] = True
    elif key == "on":
        on = bool(value)
        if on:
            strength_ev = float(world.get(core.KEY_BACKDROP_EV, 0.0) or 0.0)
            background.inputs["Strength"].default_value = max(
                1.0e-4, core.backdrop_strength_from_ev(strength_ev)
            )
        else:
            world[core.KEY_BACKDROP_EV] = core.backdrop_ev(
                float(background.inputs["Strength"].default_value)
            )
            background.inputs["Strength"].default_value = 0.0
        world[core.KEY_BACKDROP_ON] = on
    else:
        raise KeyError(f"unknown Backdrop control {key!r}")


def backdrop_on(scene) -> bool:
    world = getattr(scene, "world", None)
    if world is None or world.node_tree is None:
        return False
    background = world.node_tree.nodes.get("Backdrop Background")
    if background is None:
        return False
    return float(background.inputs["Strength"].default_value) > 1.0e-5


def set_scene_control(
    scene,
    key: str,
    *,
    value: float | None = None,
    choice: str = "",
) -> None:
    """Edit Exposure (EV), white balance (Kelvin) or the view transform."""
    view = scene.view_settings
    if key == "exposure":
        if value is None:
            raise ValueError("exposure needs a value in EV")
        view.exposure = core.clamp_exposure(float(value))
        return
    if key == "white_balance_kelvin":
        if value is None:
            raise ValueError("white balance needs a Kelvin value")
        view.use_white_balance = True
        view.white_balance_temperature = core.clamp_white_balance(float(value))
        return
    if key == "view_transform":
        transform = str(choice or "").strip()
        if transform not in core.VIEW_TRANSFORMS:
            raise ValueError(f"unknown view transform {transform!r}")
        view.view_transform = transform
        return
    raise KeyError(f"unknown Scene / Output control {key!r}")


def apply_inspector_key(
    context,
    key: str,
    *,
    value: float | None = None,
    choice: str = "",
) -> bool:
    """Apply a Lights/Scene key from the Inspector or an operator; True when handled."""
    scene = getattr(context, "scene", None) if context is not None else None
    if scene is None:
        scene = bpy.context.scene
    if key.startswith("light:"):
        remainder = key[len("light:") :]
        for separator in (":", "|"):
            if separator in remainder:
                name, control = remainder.rsplit(separator, 1)
                break
        else:
            return False
        obj = bpy.data.objects.get(name) or scene.objects.get(name)
        if obj is None or not obj.get(core.KEY_SOFTBOX):
            return False
        set_softbox_control(obj, control, value=value, choice=choice)
        return True
    if key.startswith("backdrop:"):
        control = key[len("backdrop:") :]
        if control == "on":
            set_backdrop_control(scene, "on", value=bool(value))
        else:
            set_backdrop_control(scene, control, value=value)
        return True
    if key.startswith("ground:"):
        control = key[len("ground:") :]
        set_ground_control(scene, control, value=value, choice=choice)
        return True
    if key in {"exposure", "white_balance_kelvin", "view_transform"}:
        set_scene_control(scene, key, value=value, choice=choice)
        return True
    return False


def set_ground_control(
    scene,
    key: str,
    *,
    value: float | None = None,
    choice: str = "",
) -> None:
    """Edit one Ground setting (shadows, occlusion, reflections, size, transparent)."""
    obj = bpy.data.objects.get(GROUND_OBJECT_NAME)
    if obj is None or not _is_rig_object(obj):
        obj = apply_ground_settings(scene, core.GroundSpec())
    ground = ground_spec_from_object(obj)
    changes: dict[str, Any] = {}
    if key == "enabled":
        changes["enabled"] = bool(value)
    elif key == "transparent":
        changes["transparent"] = bool(value)
    elif key == "shadows":
        changes["shadows"] = bool(value)
    elif key == "shadow_strength":
        changes["shadow_strength"] = max(0.0, min(1.0, float(value or 0.0)))
    elif key == "occlusion":
        changes["occlusion"] = bool(value)
    elif key == "occlusion_strength":
        changes["occlusion_strength"] = max(0.0, min(1.0, float(value or 0.0)))
    elif key == "roughness":
        changes["roughness"] = max(0.0, min(1.0, float(value or 0.0)))
    elif key == "reflections":
        changes["reflections"] = max(0.0, min(1.0, float(value or 0.0) / 100.0))
    elif key == "size":
        changes["size_m"] = core.units.mm_to_m(core.clamp_ground_size_mm(float(value or 0.0)))
    else:
        raise KeyError(f"unknown Ground control {key!r}")
    updated = core.GroundSpec(**{**ground.__dict__, **changes})
    apply_ground_settings(scene, updated)
    if key == "shadow_strength" or key == "shadows" or key == "transparent":
        try:
            groups = light_group_names(scene)
            if groups:
                build_lightmix_tree(
                    scene,
                    groups,
                    shadow_strength=float(updated.shadow_strength)
                    if updated.transparent
                    else 1.0,
                )
        except Exception:  # noqa: BLE001
            pass

# ---------------------------------------------------------------------------
# Place Highlight (bpy side: ray cast + interpolated normals)


# A view ray passes through the three Ground planes at most; the rest is room for other
# helper meshes in front of the product.
_MAX_RAY_STEPS = 64


def _smooth_normal(mesh, face_index: int, location) -> Any:
    """Blend the corner (smooth/custom split) normals of the face at a local hit point."""
    from mathutils.interpolate import poly_3d_calc

    polygon = mesh.polygons[face_index]
    corners = [mesh.vertices[index].co for index in polygon.vertices]
    if len(corners) == 3:
        weights = highlight_core.barycentric(
            tuple(location), tuple(corners[0]), tuple(corners[1]), tuple(corners[2])
        )
    else:
        weights = poly_3d_calc(corners, location)
    normals = [tuple(mesh.corner_normals[loop].vector) for loop in polygon.loop_indices]
    return Vector(highlight_core.blend_normals(normals, weights))


def raycast_model(
    context,
    origin,
    direction,
    *,
    max_distance: float = 1.0e6,
    interpolate: bool = True,
):
    """Raycast the shown product parts; return the nearest hit with its surface normal.

    Blender's own scene ray cast finds the face, so hidden parts and hidden model sets are
    skipped and a drag stays fluid on a large assembly. The corner normals of that face are
    blended at the hit point (smooth/custom split normals). ``face_normal`` is the flat face
    normal baseline.
    """
    scene = getattr(context, "scene", None) if context is not None else bpy.context.scene
    if scene is None:
        return None
    try:
        depsgraph = context.evaluated_depsgraph_get()
    except Exception:  # noqa: BLE001
        depsgraph = bpy.context.evaluated_depsgraph_get()
    ray_origin = Vector(origin)
    ray_direction = Vector(direction).normalized()
    start = ray_origin.copy()
    for _step in range(_MAX_RAY_STEPS):
        remaining = max_distance - (start - ray_origin).length
        if remaining <= 0.0:
            return None
        hit, location, normal, face_index, obj, matrix = scene.ray_cast(
            depsgraph, start, ray_direction, distance=remaining
        )
        if not hit:
            return None
        if is_model_mesh(obj):
            break
        # Carry on just behind the Ground or whatever helper mesh is in the way.
        travelled = (location - ray_origin).length
        start = ray_origin + ray_direction * (travelled + max(1.0e-6, travelled * 1.0e-6))
    else:
        return None
    face_normal = normal.normalized()
    smooth_normal = face_normal
    mesh = obj.evaluated_get(depsgraph).data
    if interpolate and 0 <= face_index < len(mesh.polygons):
        inverse = matrix.inverted()
        blended = _smooth_normal(mesh, face_index, inverse @ location)
        smooth_normal = (inverse.to_3x3().transposed() @ blended).normalized()
    return {
        "object": obj,
        "object_name": obj.name,
        "point": tuple(location),
        "normal": tuple(smooth_normal),
        "face_normal": tuple(face_normal),
        "distance": float((location - ray_origin).length),
        "polygon_index": int(face_index),
    }


def active_softbox(context):
    """Return the active Softbox light, or the first Softbox of the rig."""
    try:
        obj = context.view_layer.objects.active
    except Exception:  # noqa: BLE001
        obj = None
    if obj is not None and obj.get(core.KEY_SOFTBOX):
        return obj
    try:
        selected = [item for item in context.selected_objects if item.get(core.KEY_SOFTBOX)]
    except Exception:  # noqa: BLE001
        selected = []
    if selected:
        return selected[0]
    scene = getattr(context, "scene", None)
    boxes = softbox_objects(scene) if scene is not None else []
    return boxes[0] if boxes else None


def _ground_height(scene) -> float | None:
    """World height of the Ground, or ``None`` when there is none or it is switched off."""
    ground = ground_objects(scene).get(core.GROUND_ROLE_SHADOW)
    if ground is None or ground.hide_render:
        return None
    return float(ground.matrix_world.translation.z)


def place_highlight_ray(
    context,
    origin,
    direction,
    *,
    illuminate: bool = False,
    light=None,
    interpolate: bool = True,
    distance: float | None = None,
    clear_ground: bool = False,
):
    """Place ``light`` so a specular highlight (or diffuse light) lands at the ray hit.

    ``clear_ground`` lifts a light that would end up under the Ground, which swallows it.
    """
    scene = getattr(context, "scene", None) if context is not None else bpy.context.scene
    if scene is None:
        return None
    target = light or active_softbox(context)
    if target is None:
        return None
    hit = raycast_model(context, origin, direction, interpolate=interpolate)
    if hit is None:
        return None
    point = hit["point"]
    normal = hit["normal"] if interpolate else hit["face_normal"]
    view_origin = (float(origin[0]), float(origin[1]), float(origin[2]))
    if illuminate:
        ray_dir = highlight_core.illuminate_direction(point, view_origin, normal)
    else:
        ray_dir = highlight_core.reflection_direction(point, view_origin, normal)
    bounds = model_bounds(scene)
    model_size = max(float(value) for value in bounds["dims"])
    current = (Vector(target.location) - Vector(point)).length
    if distance is not None:
        chosen = float(distance)
    elif current > 1.0e-6:
        chosen = current
    else:
        chosen = highlight_core.default_distance(model_size)
    chosen = highlight_core.clamp_distance(chosen, model_size)
    position = highlight_core.place_light_position(point, ray_dir, chosen)
    ground_z = _ground_height(scene) if clear_ground else None
    if ground_z is not None and position[2] <= ground_z:
        data = target.data
        height = data.size if data.shape in {"SQUARE", "DISK"} else data.size_y
        position = highlight_core.lift_above(position, point, ground_z + height / 2.0)
    target.location = position
    target.rotation_euler = aim_euler(position, point)
    target[core.KEY_HIGHLIGHT_POINT] = [float(value) for value in point]
    target[core.KEY_HIGHLIGHT_MODE] = "illuminate" if illuminate else "highlight"
    return {
        "light": target.name,
        "object": hit["object_name"],
        "point": [float(value) for value in point],
        "normal": [float(value) for value in normal],
        "face_normal": [float(value) for value in hit["face_normal"]],
        "direction": [float(value) for value in ray_dir],
        "position": [float(value) for value in position],
        "distance": float(chosen),
        "illuminate": bool(illuminate),
    }


def view3d_under_pointer(context, x: float | None = None, y: float | None = None):
    """Return ``(window, area, region, rv3d)`` of the 3D Viewport at window point ``(x, y)``.

    Without a point, the first 3D Viewport of the window.
    """
    window = getattr(context, "window", None)
    if window is None:
        try:
            window = bpy.context.window_manager.windows[0]
        except Exception:  # noqa: BLE001
            return None
    screen = getattr(window, "screen", None)
    if screen is None:
        return None
    for area in screen.areas:
        if area.type != "VIEW_3D":
            continue
        region = next((item for item in area.regions if item.type == "WINDOW"), None)
        if region is None:
            continue
        if x is not None and y is not None and not (
            region.x <= x < region.x + region.width and region.y <= y < region.y + region.height
        ):
            continue
        space = area.spaces.active
        rv3d = getattr(space, "region_3d", None)
        if rv3d is None:
            continue
        return window, area, region, rv3d
    return None


def place_highlight_at(
    context,
    x: float,
    y: float,
    *,
    illuminate: bool = False,
    light=None,
    distance: float | None = None,
):
    """Cast the view ray through window point ``(x, y)`` and place the light there."""
    from bpy_extras import view3d_utils

    found = view3d_under_pointer(context, x, y)
    if found is None:
        return None
    _window, _area, region, rv3d = found
    try:
        coordinate = (float(x) - region.x, float(y) - region.y)
        origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, coordinate)
        direction = view3d_utils.region_2d_to_vector_3d(region, rv3d, coordinate)
    except Exception:  # noqa: BLE001
        return None
    return place_highlight_ray(
        context,
        tuple(origin),
        tuple(direction),
        illuminate=illuminate,
        light=light,
        distance=distance,
        clear_ground=True,
    )


def ensure_asset_library() -> bool:
    """Register the bundled ``Plinth Lighting`` folder as a Blender asset library."""
    path = lighting_library_path()
    if not path.is_file():
        return False
    try:
        libraries = bpy.context.preferences.filepaths.asset_libraries
        for library in libraries:
            if library.name == ASSET_LIBRARY_NAME:
                return True
        for library in libraries:
            if Path(bpy.path.abspath(library.path)) == path.parent:
                return True
        libraries.new(name=ASSET_LIBRARY_NAME, directory=str(path.parent))
        return True
    except Exception:  # noqa: BLE001
        return False

