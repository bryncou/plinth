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
from . import finish_builder, plinth_props, scene_collections

LIGHTING_FILE = "lighting.blend"
THUMBNAILS_SUBDIR = ("thumbnails", "lighting")
ASSET_LIBRARY_NAME = "Plinth Lighting"
LIGHTMIX_TREE_NAME = "PLINTH LightMix"
GROUND_MATERIAL_NAME = "Ground"
GROUND_OBJECT_NAME = "Ground"
GROUND_MESH_NAME = "Ground Plane"
CYCLORAMA_MESH_NAME = "Cyclorama"
# Script-generated cyclorama profile at design scale (metres): flat floor out to
# the cove radius, a quarter-circle cove, then a vertical wall. A full 360°
# revolve gives a seamless infinity backdrop from any horizontal camera angle.
CYCLORAMA_FLOOR_RADIUS = 0.72
CYCLORAMA_COVE_RADIUS = 0.30
CYCLORAMA_WALL_HEIGHT = 0.90
CYCLORAMA_SEGMENTS = 96
CYCLORAMA_COVE_STEPS = 10
# Ground gradient (light -> dark on the cyclorama) ends at this fraction of the
# cyclorama's generated Z height, so the visible cove carries the full gradient.
GROUND_GRADIENT_TOP = 0.30
LIGHTMIX_OUTPUT_DIR = "//lightmix/"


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


def model_mesh_objects(scene) -> list:
    """Return the product mesh objects of a scene (everything except the rig)."""
    objects = []
    try:
        candidates = list(scene.objects)
    except Exception:  # noqa: BLE001
        candidates = []
    for obj in candidates:
        if getattr(obj, "type", "") != "MESH":
            continue
        if _is_rig_object(obj) or obj.name == GROUND_OBJECT_NAME:
            continue
        objects.append(obj)
    return objects


def model_bounds(scene) -> dict[str, Any]:
    """Return ``centre``, ``dims``, ``min_z`` and sampled world points for the model."""
    try:
        bpy.context.view_layer.update()
    except Exception:  # noqa: BLE001
        pass
    points: list[tuple[float, float, float]] = []
    for obj in model_mesh_objects(scene):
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
        "object_count": len(model_mesh_objects(scene)),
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

    Called after a studio preset is applied: the new rig (large cyclorama, softboxes) must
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


def ensure_preset_world(preset: core.StudioPreset, *, pack: bool = True):
    """Create or reuse the Backdrop world for ``preset`` (native world node tree).

    The camera sees the preset's designed backdrop (a camera-visible colour or
    smooth vertical gradient) while the low-resolution HDRI only lights the scene
    and appears in reflections (mixed with Light Path "Is Camera Ray").
    """
    name = _backdrop_world_name(preset)
    world = bpy.data.worlds.get(name)
    if world is None:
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
# Ground


def _ground_material(ground: core.GroundSpec, name: str = GROUND_MATERIAL_NAME):
    """Build the ordinary Principled ground material with shadow strength control.

    A presets with ``gradient_colours`` gets a smooth vertical gradient on the
    cyclorama (generated Z: floor light -> cove/wall dark) instead of a flat colour.
    """
    material = bpy.data.materials.get(name)
    if material is None:
        material = bpy.data.materials.new(name)
    material.use_nodes = True
    tree = material.node_tree
    if tree is None:
        return material
    tree.nodes.clear()
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    output.location = (520.0, 0.0)
    principled = tree.nodes.new("ShaderNodeBsdfPrincipled")
    principled.name = "Ground Principled"
    principled.location = (0.0, 0.0)
    red, green, blue = (float(component) for component in ground.colour[:3])
    principled.inputs["Base Color"].default_value = (red, green, blue, 1.0)
    if ground.gradient_colours is not None:
        bottom, top = ground.gradient_colours
        coords = tree.nodes.new("ShaderNodeTexCoord")
        coords.name = "Ground Coordinates"
        coords.location = (-740.0, 220.0)
        separate = tree.nodes.new("ShaderNodeSeparateXYZ")
        separate.location = (-520.0, 220.0)
        ramp = tree.nodes.new("ShaderNodeValToRGB")
        ramp.name = "Ground Gradient"
        ramp.location = (-300.0, 220.0)
        elements = ramp.color_ramp.elements
        elements[0].position = 0.0
        elements[0].color = (*[float(c) for c in bottom], 1.0)
        elements[1].position = float(GROUND_GRADIENT_TOP)
        elements[1].color = (*[float(c) for c in top], 1.0)
        tree.links.new(coords.outputs["Generated"], separate.inputs["Vector"])
        tree.links.new(separate.outputs["Z"], ramp.inputs["Fac"])
        tree.links.new(ramp.outputs["Color"], principled.inputs["Base Color"])
    principled.inputs["Roughness"].default_value = max(0.0, min(1.0, float(ground.roughness)))
    principled.inputs["Specular IOR Level"].default_value = max(
        0.0, min(1.0, float(ground.reflections))
    )
    strength = float(ground.shadow_strength) if ground.shadows else 0.0
    if strength >= 0.999:
        tree.links.new(principled.outputs["BSDF"], output.inputs["Surface"])
        return material
    # Shadow strength: shadow rays pass through the ground by (1 - strength), so
    # the ground receives proportionally lighter shadows (0 = no shadows).
    transparent = tree.nodes.new("ShaderNodeBsdfTransparent")
    transparent.location = (0.0, -260.0)
    light_path = tree.nodes.new("ShaderNodeLightPath")
    light_path.location = (-420.0, -300.0)
    multiply = tree.nodes.new("ShaderNodeMath")
    multiply.operation = "MULTIPLY"
    multiply.name = "Shadow strength"
    multiply.location = (-160.0, -320.0)
    multiply.inputs[1].default_value = max(0.0, min(1.0, 1.0 - strength))
    tree.links.new(light_path.outputs["Is Shadow Ray"], multiply.inputs[0])
    mix = tree.nodes.new("ShaderNodeMixShader")
    mix.location = (260.0, -80.0)
    tree.links.new(multiply.outputs[0], mix.inputs["Fac"])
    tree.links.new(principled.outputs["BSDF"], mix.inputs[1])
    tree.links.new(transparent.outputs["BSDF"], mix.inputs[2])
    tree.links.new(mix.outputs["Shader"], output.inputs["Surface"])
    return material


def _cyclorama_mesh():
    """Build the script-generated 360° cyclorama (floor + cove + wall) mesh."""
    mesh = bpy.data.meshes.get(CYCLORAMA_MESH_NAME)
    if mesh is not None:
        return mesh
    profile: list[tuple[float, float]] = [(CYCLORAMA_FLOOR_RADIUS, 0.0)]
    for step in range(1, CYCLORAMA_COVE_STEPS + 1):
        angle = (math.pi * 0.5) * step / CYCLORAMA_COVE_STEPS
        profile.append(
            (
                CYCLORAMA_FLOOR_RADIUS + CYCLORAMA_COVE_RADIUS * math.sin(angle),
                CYCLORAMA_COVE_RADIUS * (1.0 - math.cos(angle)),
            )
        )
    if CYCLORAMA_WALL_HEIGHT > CYCLORAMA_COVE_RADIUS:
        profile.append(
            (CYCLORAMA_FLOOR_RADIUS + CYCLORAMA_COVE_RADIUS, CYCLORAMA_WALL_HEIGHT)
        )
    segments = CYCLORAMA_SEGMENTS
    vertices: list[tuple[float, float, float]] = [(0.0, 0.0, 0.0)]
    for radius, height in profile:
        for index in range(segments):
            angle = 2.0 * math.pi * index / segments
            vertices.append((radius * math.cos(angle), radius * math.sin(angle), height))
    faces: list[tuple[int, ...]] = []

    def ring(ring_index: int, segment: int) -> int:
        return 1 + ring_index * segments + (segment % segments)

    for index in range(segments):
        faces.append((0, ring(0, index), ring(0, index + 1)))
    for ring_index in range(len(profile) - 1):
        for index in range(segments):
            faces.append(
                (
                    ring(ring_index, index),
                    ring(ring_index + 1, index),
                    ring(ring_index + 1, index + 1),
                    ring(ring_index, index + 1),
                )
            )
    mesh = bpy.data.meshes.new(CYCLORAMA_MESH_NAME)
    mesh.from_pydata(vertices, [], faces)
    for polygon in mesh.polygons:
        polygon.use_smooth = True
    mesh.validate()
    mesh.update()
    return mesh


def _ground_mesh(cyclorama: bool):
    """Return the Ground mesh: the script-generated cyclorama or a flat plane."""
    if cyclorama:
        return _cyclorama_mesh()
    mesh = bpy.data.meshes.get(GROUND_MESH_NAME)
    if mesh is None:
        mesh = bpy.data.meshes.new(GROUND_MESH_NAME)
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


def ensure_ground_object(
    scene, preset: core.StudioPreset | None = None, *, cyclorama: bool | None = None
):
    """Create or reuse the auto-placed Ground object and link it to ``scene``."""
    obj = bpy.data.objects.get(GROUND_OBJECT_NAME)
    if obj is not None and not _is_rig_object(obj):
        obj = None
    if cyclorama is None and preset is not None:
        cyclorama = bool(preset.ground.cyclorama)
    if cyclorama is None:
        cyclorama = bool(obj.get(core.KEY_GROUND_CYCLORAMA, False)) if obj else False
    mesh = _ground_mesh(bool(cyclorama))
    if obj is None:
        obj = bpy.data.objects.new(GROUND_OBJECT_NAME, mesh)
    else:
        obj.data = mesh
    collection = None
    if preset is not None:
        collection = bpy.data.collections.get(preset.collection_name)
    if collection is not None:
        if obj.name not in collection.objects:
            collection.objects.link(obj)
    elif scene is not None and obj.name not in scene.collection.objects:
        # Link a newly created Ground to the scene master collection only. A Ground that
        # already lives in the preset's rig collection (appended from lighting.blend, or
        # linked by _build_preset_collection_in_scene) must not be linked a second time:
        # the same object would otherwise show twice in the Outliner (rig collection and
        # scene root) after every preset apply.
        in_scene = False
        candidates = [scene.collection]
        try:
            candidates.extend(scene.collection.children_recursive)
        except Exception:  # noqa: BLE001
            pass
        for candidate in candidates:
            try:
                if obj.name in candidate.objects:
                    in_scene = True
                    break
            except Exception:  # noqa: BLE001
                continue
        if not in_scene:
            scene.collection.objects.link(obj)
    obj[core.KEY_RIG_OBJECT] = True
    obj[core.KEY_GROUND] = True
    obj[core.KEY_GROUND_CYCLORAMA] = bool(cyclorama)
    return obj


def apply_ground_settings(scene, ground: core.GroundSpec) -> Any:
    """Write Ground settings onto the Ground, its material and the scene."""
    # Transparent ground is the flat Shadow Catcher plane; the cyclorama sweep is
    # used for the opaque ground material.
    obj = ensure_ground_object(
        scene, cyclorama=bool(ground.cyclorama) and not bool(ground.transparent)
    )
    obj[core.KEY_GROUND_TRANSPARENT] = bool(ground.transparent)
    obj[core.KEY_GROUND_COLOUR] = [float(c) for c in ground.colour[:3]]
    obj[core.KEY_GROUND_ROUGHNESS] = float(ground.roughness)
    obj[core.KEY_GROUND_REFLECTIONS] = float(ground.reflections)
    obj[core.KEY_GROUND_SHADOWS] = bool(ground.shadows)
    obj[core.KEY_GROUND_SHADOW_STRENGTH] = float(ground.shadow_strength)
    obj[core.KEY_GROUND_CYCLORAMA] = bool(ground.cyclorama)
    obj[core.KEY_GROUND_GRADIENT] = (
        [float(c) for pair in ground.gradient_colours for c in pair]
        if ground.gradient_colours is not None
        else []
    )
    obj.hide_render = not bool(ground.enabled)
    obj.hide_viewport = not bool(ground.enabled)
    if ground.transparent:
        obj.is_shadow_catcher = True
        obj.data.materials.clear()
        scene.render.film_transparent = True
    else:
        obj.is_shadow_catcher = False
        scene.render.film_transparent = False
        material = _ground_material(ground)
        if not obj.data.materials:
            obj.data.materials.append(material)
        else:
            obj.data.materials[0] = material
    try:
        scene[core.KEY_SHADOW_STRENGTH_APPLIED] = (
            float(ground.shadow_strength) if ground.transparent else 1.0
        )
    except Exception:  # noqa: BLE001
        pass
    return obj


def ground_spec_from_object(obj) -> core.GroundSpec:
    """Read the Ground settings stored on the Ground plane object."""
    raw_colour = list(obj.get(core.KEY_GROUND_COLOUR) or [0.8, 0.8, 0.8])
    while len(raw_colour) < 3:
        raw_colour.append(0.8)
    colour = (float(raw_colour[0]), float(raw_colour[1]), float(raw_colour[2]))
    raw_gradient = list(obj.get(core.KEY_GROUND_GRADIENT) or [])
    gradient_colours = None
    if len(raw_gradient) >= 6:
        values = [float(value) for value in raw_gradient[:6]]
        gradient_colours = (
            (values[0], values[1], values[2]),
            (values[3], values[4], values[5]),
        )
    return core.GroundSpec(
        enabled=not bool(obj.hide_render),
        transparent=bool(obj.get(core.KEY_GROUND_TRANSPARENT, False)),
        colour=colour,
        roughness=float(obj.get(core.KEY_GROUND_ROUGHNESS, 0.35)),
        reflections=float(obj.get(core.KEY_GROUND_REFLECTIONS, 0.35)),
        shadows=bool(obj.get(core.KEY_GROUND_SHADOWS, True)),
        shadow_strength=float(obj.get(core.KEY_GROUND_SHADOW_STRENGTH, 1.0)),
        cyclorama=bool(obj.get(core.KEY_GROUND_CYCLORAMA, False)),
        gradient_colours=gradient_colours,
    )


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



def build_lightmix_tree(
    scene,
    groups: list[str] | tuple[str, ...] | None = None,
    *,
    gains: dict[str, float] | None = None,
    shadow_strength: float = 1.0,
    output_directory: str = LIGHTMIX_OUTPUT_DIR,
):
    """Build the compositor tree that re-mixes the Cycles light-group passes.

    The tree sums ``Combined_<group>`` outputs of the Render Layers node with a
    per-group linear gain (``2 ** EV delta``) and keeps the original alpha. It
    also carries an Output File node that writes every light-group pass as an
    EXR so a later re-mix needs no re-render (Stage 06). The scene's compositor
    uses this node group, so it works identically in stock Blender.
    """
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
    for index, group in enumerate(groups):
        pass_socket = _light_group_pass_socket(render_layers, group)
        if pass_socket is None:
            continue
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
    writer.name = "LightMix passes"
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
        writer.directory = output_directory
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


def set_lightmix_gains(scene, gains: dict[str, float]):
    """Update the LightMix gain constants (2 ** EV delta) without re-rendering."""
    tree = bpy.data.node_groups.get(LIGHTMIX_TREE_NAME)
    if tree is None:
        return build_lightmix_tree(scene, gains=gains)
    if any(tree.nodes.get(f"Gain {group}") is None for group in gains):
        return build_lightmix_tree(scene, groups=light_group_names(scene), gains=gains)
    for group, gain in gains.items():
        node = tree.nodes[f"Gain {group}"]
        _factor, _a, b_socket, _out = _rgba_mix_sockets(node)
        b_socket.default_value = (float(gain), float(gain), float(gain), 1.0)
    try:
        existing = json.loads(str(tree.get("plinth_lightmix_gains", "{}")))
    except Exception:  # noqa: BLE001
        existing = {}
    existing.update({group: float(gain) for group, gain in gains.items()})
    tree["plinth_lightmix_gains"] = json.dumps(existing)
    return tree


# ---------------------------------------------------------------------------
# Replacing and applying a rig


def _remove_old_light_groups(scene) -> None:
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
    _remove_old_light_groups(scene)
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
            if old_world.users <= 1:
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
    ground = ensure_ground_object(scene, preset)
    if ground.name not in collection.objects:
        collection.objects.link(ground)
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
    remove_existing_rig(scene)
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
        elif obj.get(core.KEY_GROUND):
            ground_factor = core.ground_plane_size_m(dims) / core.ground_plane_design_size()
            obj.location = (centre[0], centre[1], bounds["min_z"])
            # Uniform scale keeps the cyclorama cove and wall self-similar too.
            obj.scale = (ground_factor, ground_factor, ground_factor)
            obj.rotation_euler = (0.0, 0.0, 0.0)
            obj.parent = None
            obj.name = GROUND_OBJECT_NAME
            obj[core.KEY_RIG_OBJECT] = True
            obj[core.KEY_PRESET_ID] = preset.id
            obj[core.KEY_RIG_SCALE] = float(scale)
    apply_ground_settings(scene, preset.ground)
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
    try:
        plinth_props.ensure_scene_metadata(scene)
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
        if control == "colour":
            set_ground_control(scene, "colour", choice=choice)
        else:
            set_ground_control(scene, control, value=value)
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
    """Edit one Ground setting (colour, transparent, roughness, reflections, shadows)."""
    obj = bpy.data.objects.get(GROUND_OBJECT_NAME)
    if obj is None or not _is_rig_object(obj):
        obj = ensure_ground_object(scene)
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
    elif key == "roughness":
        changes["roughness"] = max(0.0, min(1.0, float(value or 0.0)))
    elif key == "reflections":
        changes["reflections"] = max(0.0, min(1.0, float(value or 0.0) / 100.0))
    elif key == "colour":
        from ..core import colour as colour_core

        raw = (choice or "").strip()
        if raw:
            rgb_values = colour_core.hex_to_rgb(raw)
        else:
            rgb_values = colour_core.NEUTRAL_SRGB
        changes["colour"] = tuple(colour_core.srgb_to_linear(c) for c in rgb_values[:3])
        changes["transparent"] = False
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
# Place Highlight (bpy side: BVH raycast + interpolated normals)


def _normal_matrix(obj):
    return obj.matrix_world.to_3x3().inverted().transposed()


def _corner_normal(mesh, loop_index) -> tuple[float, float, float]:
    """Return one evaluated mesh corner (split) normal as a plain 3-tuple."""
    vector = mesh.corner_normals[loop_index].vector
    return (float(vector[0]), float(vector[1]), float(vector[2]))


def raycast_model(
    context,
    origin,
    direction,
    *,
    max_distance: float = 1.0e6,
    interpolate: bool = True,
):
    """Raycast the product meshes; return the nearest hit with its surface normal.

    The triangle index from the world-space ray is resolved against the evaluated
    mesh's loop triangles and the three corner normals are blended with the
    barycentric weights of the hit inside that triangle (smooth/custom split
    normals). ``face_normal`` is the flat triangle normal baseline.
    """
    from mathutils.bvhtree import BVHTree

    scene = getattr(context, "scene", None) if context is not None else bpy.context.scene
    if scene is None:
        return None
    try:
        depsgraph = context.evaluated_depsgraph_get()
    except Exception:  # noqa: BLE001
        depsgraph = bpy.context.evaluated_depsgraph_get()
    ray_origin = Vector(origin)
    ray_direction = Vector(direction).normalized()
    best = None
    for obj in model_mesh_objects(scene):
        try:
            evaluated = obj.evaluated_get(depsgraph)
            mesh = evaluated.to_mesh()
        except Exception:  # noqa: BLE001
            continue
        if mesh is None:
            continue
        try:
            mesh.calc_loop_triangles()
            bvh = BVHTree.FromPolygons(
                [tuple(vertex.co) for vertex in mesh.vertices],
                [tuple(tri.vertices) for tri in mesh.loop_triangles],
                all_triangles=True,
                epsilon=0.0,
            )
            inverse = obj.matrix_world.inverted()
            local_origin = inverse @ ray_origin
            local_direction = (inverse.to_3x3() @ ray_direction).normalized()
            location, hit_normal, tri_index, _distance = bvh.ray_cast(
                local_origin, local_direction, max_distance
            )
            if location is None:
                continue
            world_point = obj.matrix_world @ location
            world_distance = (world_point - ray_origin).length
            if best is not None and world_distance >= best["distance"]:
                continue
            normal_matrix = _normal_matrix(obj)
            face_normal = (normal_matrix @ hit_normal).normalized()
            smooth_normal = face_normal
            if interpolate and 0 <= tri_index < len(mesh.loop_triangles):
                tri = mesh.loop_triangles[tri_index]
                corners = [tuple(mesh.vertices[index].co) for index in tri.vertices]
                weights = highlight_core.barycentric(
                    tuple(location), corners[0], corners[1], corners[2]
                )
                local_normals = (
                    _corner_normal(mesh, tri.loops[0]),
                    _corner_normal(mesh, tri.loops[1]),
                    _corner_normal(mesh, tri.loops[2]),
                )
                blended = highlight_core.blend_normals(local_normals, weights)
                smooth_normal = (normal_matrix @ Vector(blended)).normalized()
            best = {
                "object": obj,
                "object_name": obj.name,
                "point": tuple(world_point),
                "normal": tuple(smooth_normal),
                "face_normal": tuple(face_normal),
                "distance": float(world_distance),
                "polygon_index": int(tri_index),
            }
        except Exception:  # noqa: BLE001
            continue
        finally:
            try:
                evaluated.to_mesh_clear()
            except Exception:  # noqa: BLE001
                pass
    return best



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


def place_highlight_ray(
    context,
    origin,
    direction,
    *,
    illuminate: bool = False,
    light=None,
    interpolate: bool = True,
    distance: float | None = None,
):
    """Place ``light`` so a specular highlight (or diffuse light) lands at the ray hit."""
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


def view3d_under_pointer(context):
    """Return ``(window, area, region, rv3d)`` of the 3D Viewport under the mouse."""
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
        space = area.spaces.active
        rv3d = getattr(space, "region_3d", None)
        if rv3d is None:
            continue
        return window, area, region, rv3d
    return None


def place_highlight_at(context, x: float, y: float, *, illuminate: bool = False, light=None):
    """Cast the view ray through screen point ``(x, y)`` and place the light there."""
    from bpy_extras import view3d_utils

    found = view3d_under_pointer(context)
    if found is None:
        return None
    _window, _area, region, rv3d = found
    try:
        coordinate = (float(x), float(y))
        origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, coordinate)
        direction = view3d_utils.region_2d_to_vector_3d(region, rv3d, coordinate)
    except Exception:  # noqa: BLE001
        return None
    return place_highlight_ray(
        context, tuple(origin), tuple(direction), illuminate=illuminate, light=light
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

