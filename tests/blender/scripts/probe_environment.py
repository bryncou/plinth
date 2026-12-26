# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless probe for the Environment tab controls: each one is checked in rendered pixels.

Run as: blender -b --factory-startup --python probe_environment.py -- <module> <output .blend>

Prints ENVIRONMENT_PROBE_OK and saves a file that uses the controls for the stock check.
"""

from __future__ import annotations

import importlib
import math
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

MODULE, OUTPUT = sys.argv[sys.argv.index("--") + 1 :][:2]
WORK = Path(tempfile.mkdtemp(prefix="plinth-environment-"))
SIZE = 72


def modules() -> tuple:
    names = ("ui.environment_rig", "ui.environment_tab", "ui.lighting_builder", "core.lighting")
    return tuple(importlib.import_module(f"{MODULE}.{name}") for name in names)


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    assert bpy.ops.preferences.addon_enable(module=MODULE) == {"FINISHED"}
    scene = bpy.context.scene
    scene.world = bpy.data.worlds.new("World")
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 16
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.cycles.seed = 0
    scene.render.use_compositing = False
    scene.render.resolution_x = scene.render.resolution_y = SIZE
    scene.render.resolution_percentage = 100
    scene.view_settings.view_transform = "Standard"
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.5))
    material = bpy.data.materials.new("Part")
    bpy.context.object.data.materials.append(material)
    camera = bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera"))
    scene.collection.objects.link(camera)
    scene.camera = camera
    aim(camera, (3.0, -4.0, 2.0), (0.0, 0.0, 0.4))
    return scene


def aim(camera, position, target) -> None:
    camera.location = position
    direction = Vector(target) - Vector(position)
    camera.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    bpy.context.view_layer.update()


def image_from(name: str, pixels: np.ndarray):
    """A packed float image; ``pixels`` is (height, width, 3), bottom row first."""
    height, width = pixels.shape[:2]
    image = bpy.data.images.new(name, width, height, float_buffer=True)
    image.colorspace_settings.name = "Linear Rec.709"
    rgba = np.ones((height, width, 4), dtype=np.float32)
    rgba[:, :, :3] = pixels
    image.pixels.foreach_set(rgba.ravel())
    image.pack()
    return image


def directions(width: int, height: int) -> np.ndarray:
    """Blender's equirectangular direction of each pixel centre."""
    azimuth = -math.pi * 2.0 * ((np.arange(width) + 0.5) / width - 0.5)
    elevation = math.pi * ((np.arange(height) + 0.5) / height - 0.5)
    azimuth, elevation = np.meshgrid(azimuth, elevation)
    # The image centre looks along +X in Blender's equirectangular mapping.
    return np.stack(
        [
            np.cos(elevation) * np.cos(azimuth),
            np.cos(elevation) * np.sin(azimuth),
            np.sin(elevation),
        ],
        axis=2,
    )


def render(scene, name: str) -> np.ndarray:
    """Linear scene pixels (height, width, 4), bottom row first."""
    settings = scene.render.image_settings
    settings.media_type = "IMAGE"
    settings.file_format = "OPEN_EXR"
    settings.color_mode = "RGBA"
    settings.color_depth = "32"
    path = WORK / f"{name}.exr"
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    image = bpy.data.images.load(str(path))
    image.colorspace_settings.name = "Non-Color"
    width, height = image.size
    pixels = np.empty(width * height * 4, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    bpy.data.images.remove(image)
    return pixels.reshape(height, width, 4)


def luminance(pixels: np.ndarray) -> np.ndarray:
    return pixels[:, :, :3] @ np.array((0.2126, 0.7152, 0.0722))


def product_mask(scene) -> np.ndarray:
    """Pixels fully covered by the cube."""
    transparent = scene.render.film_transparent
    grounds = [obj for obj in scene.objects if obj.get("plinth_ground")]
    hidden = [obj.hide_render for obj in grounds]
    scene.render.film_transparent = True
    for obj in grounds:
        obj.hide_render = True
    mask = render(scene, "mask")[:, :, 3] > 0.999
    for obj, value in zip(grounds, hidden, strict=True):
        obj.hide_render = value
    scene.render.film_transparent = transparent
    assert 200 < mask.sum() < SIZE * SIZE * 0.6, mask.sum()
    return mask


def check_contrast_and_rotation() -> None:
    scene = reset()
    rig, _tab, _builder, _core = modules()
    yy, xx = np.mgrid[0:256, 0:512]
    rng = np.random.default_rng(3)
    pixels = 0.2 + rng.random((256, 512, 3)) * 0.4
    pixels[(yy > 176) & (yy < 200) & (xx > 80) & (xx < 120)] = 30.0  # A softbox.
    rig.set_hdri(scene, image_from("Contrast HDRI", pixels))
    world = scene.world
    assert rig.contrast(world) == 1.0 and rig.background_mode(world) == "LIGHTING"
    # See the whole HDRI at once.
    scene.camera.data.type = "PANO"
    scene.camera.data.panorama_type = "EQUIRECTANGULAR"
    scene.camera.rotation_euler = (math.pi / 2.0, 0.0, 0.0)
    scene.objects["Cube"].hide_render = True
    scene.render.resolution_x = SIZE * 2
    weight = np.sin((np.arange(SIZE) + 0.5) / SIZE * math.pi)[:, None] * np.ones(SIZE * 2)

    def stats(name: str) -> tuple[float, float]:
        values = luminance(render(scene, name))
        mean = float(np.average(values, weights=weight))
        return mean, float(np.average((values - mean) ** 2, weights=weight)) ** 0.5

    base_mean, base_std = stats("contrast_1")
    for value, raises in ((1.6, True), (0.6, False)):
        rig.set_contrast(world, value)
        mean, std = stats(f"contrast_{value}")
        assert abs(mean / base_mean - 1.0) < 0.05, (value, mean, base_mean)
        assert (std > base_std * 1.1) if raises else (std < base_std * 0.9), (value, std, base_std)
    rig.set_contrast(world, 1.0)
    before = render(scene, "rotation_0")
    rig.ensure_mapping(world)
    bpy.context.window_manager.plinth_env.rotation = math.pi
    after = render(scene, "rotation_180")
    turned = np.roll(before, SIZE, axis=1)
    assert np.abs(after - turned).mean() < 0.25 * np.abs(after - before).mean()
    print(f"ENVIRONMENT_CONTRAST_OK mean {base_mean:.4f} std {base_std:.4f}")


def check_background_modes() -> None:
    scene = reset()
    rig, _tab, _builder, _core = modules()
    env = bpy.context.window_manager.plinth_env
    rig.set_hdri(scene, image_from("Grey HDRI", np.full((8, 16, 3), 0.4)))
    world = scene.world
    product = product_mask(scene)
    edge = np.zeros_like(product)
    edge[:4] = edge[-4:] = True
    lit = render(scene, "mode_lighting")
    assert np.allclose(lit[edge][:, :3], 0.4, atol=0.01)

    env.hdri_lights = True  # Colour and Gradient are only a backdrop for the camera.
    env.background_mode = "COLOUR"
    env.background_colour = (0.8, 0.1, 0.05)
    colour = render(scene, "mode_colour")
    assert np.allclose(colour[edge][:, :3], (0.8, 0.1, 0.05), atol=0.01), colour[0, 0]

    env.background_mode = "GRADIENT"
    env.gradient_bottom = (0.1, 0.1, 0.1)
    env.gradient_top = (0.9, 0.9, 0.9)
    gradient = render(scene, "mode_gradient")
    assert gradient[0, 0, 0] < 0.13 and gradient[-1, 0, 0] > 0.87, gradient[:, 0, 0]

    # A 3:1 picture whose red says "how far across": a square frame shows its middle third.
    across = np.zeros((60, 180, 3), dtype=np.float32)
    across[:, :, 0] = (np.arange(180) + 0.5) / 180.0
    across[:, :, 1] = ((np.arange(60) + 0.5) / 60.0)[:, None]
    env.background_mode = "BACKPLATE"
    assert env.background_mode == "BACKPLATE"  # Holds before a picture is chosen.
    rig.set_backplate_image(scene, world, image_from("Backplate", across))
    plate = render(scene, "mode_backplate")
    assert abs(plate[0, 0, 0] - 1.0 / 3.0) < 0.02 and abs(plate[0, -1, 0] - 2.0 / 3.0) < 0.02
    assert plate[0, 0, 1] < 0.03 and plate[-1, 0, 1] > 0.97
    # Another frame shape crops again; the picture is not stretched.
    scene.render.resolution_x = SIZE * 2
    assert rig.fit_backplate(scene, world) is True
    assert rig.fit_backplate(scene, world) is False
    wide = render(scene, "mode_backplate_wide")
    assert abs(wide[0, 0, 0] - 1.0 / 6.0) < 0.02 and abs(wide[0, -1, 0] - 5.0 / 6.0) < 0.02
    scene.render.resolution_x = SIZE

    # The product is lit the same in every mode.
    for name, pixels in (("colour", colour), ("gradient", gradient), ("backplate", plate)):
        change = np.abs(pixels[product] - lit[product]).mean()
        assert change < 0.002, (name, change)
    for mode in ("COLOUR", "GRADIENT", "BACKPLATE", "LIGHTING"):
        env.background_mode = mode
        assert env.background_mode == mode
    assert np.abs(render(scene, "mode_back") - lit).max() < 1.0e-4
    print("ENVIRONMENT_BACKGROUND_OK")


def expected_projection(scene, floor, size: float, eye: float) -> np.ndarray:
    """Where the camera's rays meet the floor or dome, seen from the projection point."""
    camera = scene.camera
    frame = [camera.matrix_world @ v for v in camera.data.view_frame(scene=scene)]
    top_right, bottom_right, bottom_left, _top_left = (np.array(v) for v in frame)
    position = np.array(camera.matrix_world.translation)
    result = np.empty((SIZE, SIZE, 3))
    for y in range(SIZE):
        for x in range(SIZE):
            point = (
                bottom_left
                + (bottom_right - bottom_left) * (x + 0.5) / SIZE
                + (top_right - bottom_right) * (y + 0.5) / SIZE
            )
            ray = (point - position) / np.linalg.norm(point - position)
            origin = position - floor
            along = origin @ ray
            distance = -along + math.sqrt(along * along - origin @ origin + size * size)
            if ray[2] < 0.0:
                distance = min(distance, -origin[2] / ray[2])
            hit = origin + ray * distance - np.array((0.0, 0.0, eye))
            result[y, x] = hit / np.linalg.norm(hit)
    return result


def check_flatten_ground() -> None:
    scene = reset()
    rig, _tab, builder, core = modules()
    env = bpy.context.window_manager.plinth_env
    # An HDRI whose colour is its own direction, so a render shows which way it was looked up.
    rig.set_hdri(scene, image_from("Direction HDRI", directions(512, 256) * 0.5 + 0.5))
    world = scene.world
    product = product_mask(scene)
    builder.apply_ground_settings(
        scene, core.GroundSpec(shadows=False, occlusion=False, reflections=0.0)
    )
    plain = render(scene, "flatten_off")
    env.flatten_ground = True
    assert env.flatten_ground is True and abs(env.size - 10.0) < 1.0e-4, env.size
    assert abs(env.height) < 1.0e-5, env.height
    size, floor = 6.0, np.zeros(3)
    env.size = size
    worst = 0.0
    for height in (0.0, 1.0):
        env.height = height
        assert abs(env.height - height) < 1.0e-5
        flat = render(scene, f"flatten_{height}")
        looked_up = flat[:, :, :3] * 2.0 - 1.0
        looked_up /= np.linalg.norm(looked_up, axis=2, keepdims=True)
        wanted = expected_projection(scene, floor, size, 0.15 * size + height)
        # Skip the product, its antialiased rim, and the crease where floor meets dome.
        near = product.copy()
        for axis in (0, 1):
            for step in (-2, -1, 1, 2):
                near |= np.roll(near, step, axis=axis)
        angle = np.degrees(np.arccos(np.clip((looked_up * wanted).sum(axis=2), -1.0, 1.0)))
        off = float(np.percentile(angle[~near], 99))
        worst = max(worst, off)
        assert off < 2.0, (height, off)
        assert np.abs(flat[product] - plain[product]).mean() < 0.003  # Lighting is unchanged.
    # Shadows land on the projected floor.
    env.ground_shadows = True
    sun = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", "SUN"))
    sun.data.energy = 5.0
    sun.rotation_euler = (0.7, 0.0, 2.2)
    scene.collection.objects.link(sun)
    shadowed = render(scene, "flatten_shadow")
    darker = (luminance(shadowed) < luminance(flat) * 0.8) & ~near
    assert darker.sum() > 60, darker.sum()
    # The flat floor follows the model.
    for name in ("Cube", builder.GROUND_OBJECT_NAME):
        scene.objects[name].location.z += 0.25
    bpy.context.view_layer.update()
    assert rig.place_floor(scene, world) is True and rig.place_floor(scene, world) is False
    env.flatten_ground = False
    scene.objects["Cube"].location.z -= 0.25
    scene.objects[builder.GROUND_OBJECT_NAME].location.z -= 0.25
    sun.hide_render = True
    env.ground_shadows = False
    assert np.abs(render(scene, "flatten_back") - plain).max() < 1.0e-4
    print(f"ENVIRONMENT_FLATTEN_OK worst direction error {worst:.2f} deg")


def check_ground() -> None:
    scene = reset()
    rig, tab, builder, core = modules()
    env = bpy.context.window_manager.plinth_env
    rig.set_hdri(scene, image_from("Ground HDRI", np.full((8, 16, 3), 0.5)))
    part = scene.objects["Cube"].data.materials[0].node_tree.nodes["Principled BSDF"]
    part.inputs["Base Color"].default_value = (0.9, 0.02, 0.02, 1.0)
    collection = bpy.data.collections.new("Studio")
    scene.collection.children.link(collection)
    ground = builder.apply_ground_settings(
        scene, core.GroundSpec(occlusion=False, reflections=0.0), collection=collection
    )
    builder.ensure_floor_reflection_mask(scene.world)
    near = product_mask(scene)
    for axis in (0, 1):
        near |= np.roll(near, 1, axis=axis) | np.roll(near, -1, axis=axis)
    base = render(scene, "ground_base")

    env.ground_occlusion = True
    env.ground_occlusion_strength = 1.0
    occluded = render(scene, "ground_occlusion")
    fall = (luminance(base) - luminance(occluded))[~near]
    assert fall.max() > 0.05 and np.median(fall) < 0.01, (fall.max(), np.median(fall))
    env.ground_occlusion = False

    env.ground_reflections = 80.0
    env.ground_roughness = 0.0
    mirrored = render(scene, "ground_reflections")
    red = (mirrored[:, :, 0] - mirrored[:, :, 1])[~near]
    assert red.max() > 0.05, red.max()
    env.ground_reflections_on = False
    assert env.ground_reflections == 0.0
    assert np.abs(render(scene, "ground_reflections_off") - base).max() < 1.0e-3
    env.ground_reflections_on = True
    assert abs(env.ground_reflections - 80.0) < 1.0e-3

    env.ground_size = 4.0
    assert abs(env.ground_size - 4.0) < 1.0e-5
    bpy.context.view_layer.update()
    planes = builder.ground_objects(scene)
    assert all(abs(obj.dimensions.x - 4.0) < 1.0e-4 for obj in planes.values())
    # Editing leaves the planes in the collection they are in.
    for obj in planes.values():
        assert [c.name for c in obj.users_collection] == ["Studio"], obj.name
    # With the ground off, the live view (hide_viewport) hides all of it too.
    env.ground_enabled = False
    assert all(obj.hide_viewport and obj.hide_render for obj in planes.values())
    env.ground_enabled = True
    assert tab.ground_object(scene) == ground
    print("ENVIRONMENT_GROUND_OK")


def check_ground_from_below() -> None:
    """Below the Ground the camera sees the product as if there were none, lit from below too."""
    scene = reset()
    rig, _tab, builder, core = modules()
    rig.set_hdri(scene, image_from("Below HDRI", np.full((8, 16, 3), 0.5)))
    spec = core.GroundSpec(occlusion_strength=1.0, reflections=0.5)
    builder.apply_ground_settings(scene, spec)
    builder.ensure_floor_reflection_mask(scene.world)
    planes = builder.ground_objects(scene)
    view = importlib.import_module(f"{MODULE}.ui.ground_view")
    low = bpy.data.objects.new("Low camera", bpy.data.cameras.new("Low camera"))
    scene.collection.objects.link(low)
    aim(low, (2.0, -3.0, -2.5), (0.0, 0.0, 0.4))
    high = scene.camera

    def switch_off(off: bool) -> None:
        for obj in planes.values():
            obj.modifiers[view.NAME].show_render = not off

    # From above nothing changes.
    above = render(scene, "above")
    switch_off(True)
    assert np.abs(render(scene, "above_plain") - above).max() < 1.0e-5
    # From below the plain Ground hides the product; now it is as if it were not there.
    scene.camera = low
    blocked = render(scene, "below_plain")
    switch_off(False)
    below = render(scene, "below")
    for obj in planes.values():
        obj.hide_render = True
    bare = render(scene, "below_bare")
    for obj in planes.values():
        obj.hide_render = False
    assert np.abs(below - bare).max() < 1.0e-5
    assert np.abs(below - blocked).max() > 0.1
    # The underside is lit, and the Ground's own settings are as they were.
    scene.view_layers[0].update()
    middle = below[SIZE // 2 - 4 : SIZE // 2 + 4, SIZE // 2 - 4 : SIZE // 2 + 4]
    assert luminance(middle).min() > 0.05, luminance(middle).min()
    stored = builder.ground_spec_from_object(planes[core.GROUND_ROLE_SHADOW])
    assert stored.enabled and stored.shadows and stored.occlusion
    # Switching back to a camera above brings it back, and so does having no camera.
    scene.camera = high
    assert np.abs(render(scene, "above_again") - above).max() < 1.0e-5
    scene.camera = None
    ground = planes[core.GROUND_ROLE_SHADOW]
    ground.location.z += 0.1
    graph = bpy.context.evaluated_depsgraph_get()
    graph.update()
    assert len(ground.evaluated_get(graph).data.polygons) == 1
    # A Ground saved before this existed gets it when the file opens, once.
    for obj in planes.values():
        obj.modifiers.clear()
    scene.camera = low
    old = str(WORK / "old_ground.blend")
    bpy.ops.wm.save_as_mainfile(filepath=old)
    for _open in range(2):
        bpy.ops.wm.open_mainfile(filepath=old)
        for obj in builder.ground_objects(bpy.context.scene).values():
            assert [modifier.name for modifier in obj.modifiers] == [view.NAME], obj.name
        bpy.ops.wm.save_mainfile()
    print("ENVIRONMENT_BELOW_OK")


def check_worlds_and_preview() -> None:
    scene = reset()
    rig, tab, _builder, core = modules()
    # Blender's default world: reading does not touch it, editing keeps its nodes.
    world = scene.world
    names = sorted(node.name for node in world.node_tree.nodes)
    env = bpy.context.window_manager.plinth_env
    assert env.background_mode == "LIGHTING" and env.contrast == 1.0
    assert env.flatten_ground is False
    assert sorted(node.name for node in world.node_tree.nodes) == names
    env.contrast = 2.0  # No HDRI: nothing to change.
    assert sorted(node.name for node in world.node_tree.nodes) == names
    # A world whose output comes from other nodes is left alone.
    custom = bpy.data.worlds.new("Custom")
    tree = custom.node_tree
    add = tree.nodes.new("ShaderNodeAddShader")
    tree.links.new(add.outputs[0], tree.nodes["World Output"].inputs["Surface"])
    scene.world = custom
    count = len(tree.nodes)
    env.background_mode = "COLOUR"
    env.background_colour = (1.0, 0.0, 0.0)
    assert len(tree.nodes) == count and not tab.is_backdrop_world(custom)
    # Opening an HDRI from there makes a new environment; the custom world is kept.
    image = image_from("Preview HDRI", directions(64, 32) * 0.5 + 0.5)
    layer_groups = bpy.context.view_layer.lightgroups
    layer_groups.add(name=core.BACKDROP_GROUP)
    rig.set_hdri(scene, image)
    assert scene.world != custom and custom.use_fake_user
    assert scene.world.lightgroup == core.BACKDROP_GROUP
    tab.build_preview(scene.world)  # Icon ids are 0 without a window, so look at the pixels.
    preview = tab._PREVIEWS[tab._preview_name(image)]
    assert tuple(preview.image_size) == rig.THUMB_SIZE
    assert np.ptp(np.array(preview.image_pixels_float[:4000])) > 0.1
    pixels = rig.thumbnail(image)
    assert pixels.shape == (128, 256, 4) and pixels[..., :3].std() > 0.1
    print("ENVIRONMENT_WORLDS_OK")


def check_lock() -> None:
    """A locked environment is not changed, replaced or removed."""
    scene = reset()
    rig, tab, builder, _core = modules()
    tab._studio_poll = lambda: True  # The operators only run in the Studio.
    builder.apply_studio_preset(bpy.context, "clean_white")
    world = scene.world
    name, image = world.name, rig.hdri_image(world)
    assert bpy.ops.plinth.env_lock(world_name=name) == {"FINISHED"}
    assert rig.is_locked(world)
    bpy.data.worlds.new("Another environment")
    assert not bpy.ops.plinth.env_remove.poll()
    assert not bpy.ops.plinth.env_open_backplate.poll()
    # A new HDRI gets its own environment.
    other = image_from("Lock HDRI", directions(64, 32) * 0.5 + 0.5)
    assert rig.set_hdri(scene, other) != world and rig.hdri_image(world) == image
    # Applying a preset, the same one included, makes a new world and keeps the locked one.
    for preset in ("clean_white", "soft_grey"):
        scene.world = world
        builder.apply_studio_preset(bpy.context, preset)
        assert scene.world != world and not rig.is_locked(scene.world)
        assert bpy.data.worlds.get(name) == world and rig.hdri_image(world) == image
    # A copy can be edited.
    scene.world = world
    assert bpy.ops.plinth.env_duplicate() == {"FINISHED"}
    assert scene.world != world and not rig.is_locked(scene.world) and rig.is_locked(world)
    assert bpy.ops.plinth.env_lock(world_name=name) == {"FINISHED"}
    assert not rig.is_locked(world)
    print("ENVIRONMENT_LOCK_OK")


def pin_radiance(world, vectors: np.ndarray) -> np.ndarray:
    """What the pins of ``world`` add in each HDRI direction, worked out independently."""
    rig = modules()[0]
    total = np.zeros(vectors.shape)
    for node in rig.light_pins(world):
        if node.mute:
            continue
        azimuth, elevation, size, softness, brightness = (
            node.inputs[name].default_value
            for name in ("Azimuth", "Elevation", "Size", "Softness", "Brightness")
        )
        centre = np.array(
            (
                math.cos(elevation) * math.cos(azimuth),
                math.cos(elevation) * math.sin(azimuth),
                math.sin(elevation),
            )
        )
        # A stretched pin is every direction near a line: try many points of that line.
        stretch, turn = (node.inputs[name].default_value for name in ("Stretch", "Angle"))
        right = np.array((math.sin(azimuth), -math.cos(azimuth), 0.0))
        along = math.cos(turn) * right + math.sin(turn) * np.cross(right, centre)
        half = min(math.pi, size / 2.0 * (stretch - 1.0))
        steps = np.linspace(-half, half, 201 if half > 0.0 else 1)
        points = np.cos(steps)[:, None] * centre + np.sin(steps)[:, None] * along
        angle = np.arccos((vectors @ points.T).max(axis=-1).clip(-1.0, 1.0))
        shape = node.inputs["Shape"].default_value
        if shape == "Ring":
            angle = np.abs(angle - 0.8 * size / 2.0) / 0.2
        elif shape != "Round":
            # Longitude and latitude, with the line as the equator.
            side = np.abs(np.degrees(np.arctan2(vectors @ along, vectors @ centre)))
            past = np.radians((side - math.degrees(half)).clip(0.0, None))
            high = np.abs(np.arcsin((vectors @ np.cross(along, centre)).clip(-1.0, 1.0)))
            angle = np.maximum(past, high)
        step = ((size / 2.0 - angle) / (size / 2.0 * max(softness, 0.01))).clip(0.0, 1.0)
        colour = np.array(node.inputs["Light Colour"].default_value[:3])
        total += (step * step * (3.0 - 2.0 * step) * brightness)[..., None] * colour
    return total


def check_older_pins() -> None:
    """Pins from a build without Stretch keep their settings and look, and get Stretch."""
    scene = reset()
    rig, tab, _builder, _core = modules()
    tab._studio_poll = lambda: False
    rig.set_hdri(scene, image_from("Old HDRI", np.full((32, 64, 3), 0.1)))
    world = scene.world
    pin = rig.add_pin(scene, world)
    pin.inputs["Size"].default_value = 1.0
    pin.inputs["Brightness"].default_value = 3.0
    before = render(scene, "older_before")
    group = pin.node_tree
    for name in ("Stretch", "Angle", "Shape"):
        group.interface.remove(group.interface.items_tree[name])
    assert "Stretch" not in pin.inputs and rig.pin_values(pin)["Stretch"] == 1.0
    assert rig.thumbnail_with_pins(world) is not None
    tab.follow_scene(scene)
    assert pin.node_tree == group and not rig.update_pin_groups()
    assert pin.inputs["Stretch"].default_value == 1.0 and pin.inputs["Angle"].default_value == 0.0
    assert pin.inputs["Size"].default_value == 1.0 and pin.inputs["Brightness"].default_value == 3.0
    assert pin.inputs["Shape"].default_value == "Round"
    assert np.abs(render(scene, "older_after") - before).max() < 1.0e-3
    print("ENVIRONMENT_OLDER_PINS_OK")


def check_light_pins() -> None:
    """Pins add the light their settings say, turn with the HDRI and leave no trace."""
    scene = reset()
    rig, tab, _builder, core = modules()
    tab._studio_poll = lambda: True
    env = bpy.context.window_manager.plinth_env
    rig.set_hdri(scene, image_from("Pin HDRI", directions(256, 128) * 0.2 + 0.3))
    world = scene.world
    env.contrast = 1.5
    before = sorted(node.name for node in world.node_tree.nodes)
    assert bpy.ops.plinth.env_pin_add() == {"FINISHED"}
    pin = tab.active_pin(world)
    # A new pin is on the camera's side, above it and to its left.
    direction = Vector(
        rig.core.pin_direction(*(pin.inputs[n].default_value for n in rig.PIN_FLOATS[:2]))
    )
    seen = scene.camera.matrix_world.to_3x3().transposed() @ direction
    assert seen.x < -0.3 and seen.y > 0.3 and seen.z > 0.3, seen
    pin.inputs["Azimuth"].default_value = 0.9
    pin.inputs["Elevation"].default_value = 0.5
    pin.inputs["Size"].default_value = 0.8
    pin.inputs["Light Colour"].default_value = (1.0, 0.5, 0.2, 1.0)
    assert bpy.ops.plinth.env_pin_duplicate() == {"FINISHED"}
    second = tab.active_pin(world)
    assert second != pin and second.label == "Pin 2"
    assert abs(second.inputs["Size"].default_value - 0.8) < 1.0e-6
    second.inputs["Azimuth"].default_value = -2.0
    second.inputs["Elevation"].default_value = -0.4
    second.inputs["Softness"].default_value = 0.0
    second.inputs["Size"].default_value = 0.3
    second.inputs["Stretch"].default_value = 7.0
    second.inputs["Angle"].default_value = 0.6
    second.inputs["Shape"].default_value = "Box"
    assert bpy.ops.plinth.env_pin_duplicate() == {"FINISHED"}  # Copies the shape as well.
    third = tab.active_pin(world)
    assert abs(third.inputs["Stretch"].default_value - 7.0) < 1.0e-6
    assert abs(third.inputs["Angle"].default_value - 0.6) < 1.0e-6
    assert third.inputs["Shape"].default_value == "Box"
    assert bpy.ops.plinth.env_pin_remove() == {"FINISHED"}
    # Pins stay when Contrast changes, and the HDRI is still found behind them.
    env.contrast = 1.0
    assert rig.hdri_image(world).name == "Pin HDRI"

    # Look at the whole world from inside, through a panoramic camera.
    for obj in [obj for obj in scene.objects if obj.type == "MESH"]:
        bpy.data.objects.remove(obj)
    camera = scene.camera
    camera.data.type = "PANO"
    camera.data.panorama_type = "EQUIRECTANGULAR"
    scene.render.resolution_x, scene.render.resolution_y = 256, 128
    camera.location = (0.0, 0.0, 0.0)
    camera.rotation_euler = (math.pi / 2.0, 0.0, -math.pi / 2.0)  # Centre looks along +X.
    vectors = directions(256, 128)
    plain = vectors * 0.2 + 0.3
    for turn in (0.0, 0.7):
        env.rotation = turn
        cos, sin = math.cos(turn), math.sin(turn)
        turned = vectors @ np.array(((cos, sin, 0.0), (-sin, cos, 0.0), (0.0, 0.0, 1.0)))
        wanted = turned * 0.2 + 0.3 + pin_radiance(world, turned)
        got = render(scene, f"pins_{turn}")[:, :, :3]
        error = float(np.abs(got - wanted).mean() / wanted.mean())
        assert error < 0.02, (turn, error)
    env.rotation = 0.0
    core_env = rig.core
    # The preview draws them where they are: the pin's centre is brighter than without it.
    with_pins = rig.thumbnail_with_pins(world, pin)
    column = int((0.5 - 0.9 / (2.0 * math.pi)) * 256)
    row = int((0.5 + 0.5 / math.pi) * 128)
    gain = with_pins[row, column] - rig.thumbnail(rig.hdri_image(world))[row, column]
    assert gain[0] > 0.05, gain
    # It shows the strip where the camera sees it, and a press on the strip grabs that pin.
    pin.mute = True
    second.inputs["Size"].default_value = 0.6
    for shape in rig.core.PIN_SHAPES:
        second.inputs["Shape"].default_value = shape
        for stretch in (1.0, 3.0):
            second.inputs["Stretch"].default_value = stretch
            added = pin_radiance(world, vectors)
            got = render(scene, f"pin_{shape}_{stretch}")[:, :, :3]
            wanted = plain + added
            error = float(np.abs(got - wanted).mean() / wanted.mean())
            # A pixel is wide next to the soft edge of a ring, which the maths doesn't average.
            assert error < 0.06, (shape, stretch, error)
            drawn = rig.thumbnail_with_pins(world)[:, :, 0]
            drawn = drawn - rig.thumbnail(rig.hdri_image(world))[:, :, 0]
            seen = added[:, :, 0] > 0.5
            wrong = ((drawn > 0.02) != seen).mean()
            assert seen.sum() > 100 and wrong < 0.01, (shape, stretch, seen.sum(), wrong)
    second.inputs["Size"].default_value = 0.3
    second.inputs["Stretch"].default_value = 7.0
    pin.mute = False
    ends = []
    for way in (-1.0, 1.0):
        reach = way * 0.8  # The line is 0.9 long each way.
        along = np.array(core_env.pin_axes(-2.0, -0.4, 0.6)[0])
        point = np.cos(reach) * np.array(core_env.pin_direction(-2.0, -0.4))
        ends.append(tuple(point + np.sin(reach) * along))
    assert all(rig.pin_covers(second, end) and not rig.pin_covers(pin, end) for end in ends)
    assert not rig.pin_covers(second, core_env.pin_direction(-2.0, 0.3))
    # Switched off, a pin does nothing; removed, the world is as it was.
    pin.mute = second.mute = True
    muted = render(scene, "pins_muted")[:, :, :3]
    assert np.abs(muted - plain).mean() < 0.005
    pin.mute = second.mute = False
    assert bpy.ops.plinth.env_pin_remove() == {"FINISHED"}
    assert tab.active_pin(world) == pin
    assert bpy.ops.plinth.env_pin_remove() == {"FINISHED"}
    assert sorted(node.name for node in world.node_tree.nodes) == before
    removed = render(scene, "pins_removed")[:, :, :3]
    assert np.abs(removed - plain).mean() < 0.005

    # Without an HDRI the pins light a plain colour, and an HDRI goes in behind them.
    bare = bpy.data.worlds.new("Bare")
    rig.background_node(bare).inputs["Color"].default_value = (0.1, 0.1, 0.1, 1.0)
    scene.world = bare
    assert bpy.ops.plinth.env_pin_add() == {"FINISHED"}
    wanted = 0.1 + pin_radiance(bare, vectors)
    got = render(scene, "pins_bare")[:, :, :3]
    assert np.abs(got - wanted).mean() / wanted.mean() < 0.02
    rig.set_hdri(scene, bpy.data.images["Pin HDRI"])
    wanted = plain + pin_radiance(bare, vectors)
    got = render(scene, "pins_then_hdri")[:, :, :3]
    assert scene.world == bare and np.abs(got - wanted).mean() / wanted.mean() < 0.02
    print("ENVIRONMENT_PINS_OK")


def check_colour_environment() -> None:
    """Colour and Gradient can take the HDRI's place: light, reflections, picture and pins."""
    scene = reset()
    rig, tab, builder, core = modules()
    tab._studio_poll = lambda: True
    ui = bpy.context.window_manager.plinth_ui
    env = bpy.context.window_manager.plinth_env
    rig.set_hdri(scene, image_from("Red HDRI", np.full((32, 64, 3), 0.5) * (1.0, 0.1, 0.1)))
    world = scene.world
    ui.environment_brightness = -1.0
    red = render(scene, "env_red")[:, :, :3]
    product = product_mask(scene)

    # Removing the HDRI gives white: behind the product, on it and in the picture.
    assert bpy.ops.plinth.env_remove_hdri() == {"FINISHED"}
    assert rig.designed_lights(world) and not env.hdri_lights
    assert env.background_mode == "COLOUR" and ui.environment_brightness == 0.0
    white = render(scene, "env_white")[:, :, :3]
    assert np.abs(white[0, 0] - 1.0).max() < 0.01, white[0, 0]
    lit = white[product].mean(axis=0)
    assert np.ptp(lit) < 0.01 and lit[1] > 0.5, lit
    assert rig.thumbnail_with_pins(world)[:, :, :3].min() > 0.99
    # The picture doesn't wait for a hidden HDRI, for example in a file that was just opened.
    tab._forget_preview(rig.hdri_image(world))
    tab.preview_icon_id(world)
    assert world.name not in tab._PENDING

    # Brightness belongs to the colour now; the HDRI keeps its own.
    ui.environment_brightness = -2.0
    dim = render(scene, "env_dim")[:, :, :3]
    assert np.abs(dim[0, 0] - 0.25).max() < 0.01, dim[0, 0]
    assert np.allclose(dim[product].mean(axis=0), lit / 4.0, atol=0.02)
    ui.environment_brightness = -10.0

    # A pin sits on top of the colour, in light and for the camera, and leaves again.
    assert bpy.ops.plinth.env_pin_add() == {"FINISHED"}
    tab.active_pin(world).inputs["Brightness"].default_value = 20.0
    pinned = render(scene, "env_pin")[:, :, :3]
    assert pinned[product].mean() > 0.1, pinned[product].mean()
    env.background_mode = "GRADIENT"
    env.background_mode = "COLOUR"
    assert rig.designed_lights(world)
    again = render(scene, "env_pin_again")[:, :, :3]
    assert np.abs(again - pinned).max() < 1.0e-3
    assert bpy.ops.plinth.env_pin_remove() == {"FINISHED"}
    assert rig.designed_lights(world) and env.background_mode == "COLOUR"

    # A gradient lights from its own top and bottom; the camera sees it over the frame.
    ui.environment_brightness = 0.0
    env.background_mode = "GRADIENT"
    env.gradient_bottom = (0.0, 0.0, 1.0)
    env.gradient_top = (1.0, 0.0, 0.0)
    shown = render(scene, "env_gradient")[:, :, :3]
    assert shown[0, 0, 2] > 0.9 and shown[-1, 0, 0] > 0.9, (shown[0, 0], shown[-1, 0])
    rows = np.nonzero(product.any(axis=1))[0]
    top = shown[rows[-1] - 2][product[rows[-1] - 2]].mean(axis=0)
    assert top[0] > 2.0 * top[2], top  # The top of the box faces the red half.
    picture = rig.thumbnail_with_pins(world)
    assert picture[-1, 0, 0] > 0.98 and picture[0, 0, 2] > 0.98

    # Ticked, the HDRI lights the product again and the camera keeps the gradient.
    env.hdri_lights = True
    assert env.background_mode == "GRADIENT" and not rig.designed_lights(world)
    kept = render(scene, "env_kept")[:, :, :3]
    assert np.abs(kept[0, 0] - shown[0, 0]).max() < 0.01
    assert np.abs(kept[product] - red[product]).mean() < 0.005
    env.hdri_lights = False
    assert rig.designed_lights(world)

    # Back to the HDRI: as it was. A new HDRI takes over from a colour too.
    env.background_mode = "LIGHTING"
    assert ui.environment_brightness == -1.0
    assert np.abs(render(scene, "env_back")[:, :, :3] - red).max() < 1.0e-3
    env.background_mode = "COLOUR"
    rig.set_hdri(scene, image_from("Next HDRI", np.full((32, 64, 3), 0.5)))
    assert env.background_mode == "LIGHTING" and not rig.designed_lights(world)

    # A studio preset keeps its backdrop and HDRI light until a mode is picked.
    scene.world = world = builder.ensure_preset_world(core.PRESETS[0])
    assert env.background_mode in ("COLOUR", "GRADIENT") and env.hdri_lights
    assert bpy.ops.plinth.env_remove_hdri() == {"FINISHED"}
    assert rig.designed_lights(world) and env.background_mode == "COLOUR"
    print("ENVIRONMENT_COLOUR_OK")


def check_only_a_pin() -> None:
    """A pin lights the product by itself, whatever the HDRI's Brightness is."""
    scene = reset()
    rig, tab, builder, _core = modules()
    tab._studio_poll = lambda: True
    ui = bpy.context.window_manager.plinth_ui
    env = bpy.context.window_manager.plinth_env
    rig.set_hdri(scene, image_from("Dark HDRI", np.full((32, 64, 3), 0.5)))
    world = scene.world
    env.hdri_lights = True
    env.background_mode = "COLOUR"
    env.background_colour = (0.0, 0.0, 0.0)
    assert not [obj for obj in scene.objects if obj.type == "LIGHT"]

    def product(name: str) -> float:
        pixels = render(scene, name)[:, :, :3]
        middle = SIZE // 4
        return float(pixels[middle:-middle, middle:-middle].mean())

    ui.environment_brightness = -10.0
    assert product("pin_none") < 0.005
    assert bpy.ops.plinth.env_pin_add() == {"FINISHED"}
    pin = tab.active_pin(world)
    pin.inputs["Brightness"].default_value = 20.0
    dark = product("pin_dark_hdri")
    assert dark > 0.1, dark
    # Each setting of the pin changes the light on the product, not only the picture.
    scene.cycles.samples = 64
    pin.inputs["Shape"].default_value = "Box"
    pin.inputs["Stretch"].default_value = 3.0

    part = product_mask(scene)

    def lit() -> np.ndarray:
        return render(scene, "pin_setting")[:, :, :3][part]

    start = lit()
    noise_seed, scene.cycles.seed = scene.cycles.seed, 7
    noise = float(np.abs(lit() - start).mean())
    scene.cycles.seed = noise_seed
    for name, value in (
        ("Azimuth", pin.inputs["Azimuth"].default_value + 0.6),
        ("Elevation", 0.1),
        ("Size", 0.3),
        ("Stretch", 1.0),
        ("Angle", 1.4),
        ("Shape", "Ring"),
        ("Softness", 1.0),
        ("Brightness", 5.0),
        ("Light Colour", (1.0, 0.2, 0.1, 1.0)),
    ):
        socket = pin.inputs[name]
        old = (
            socket.default_value if isinstance(value, (str, float)) else tuple(socket.default_value)
        )
        socket.default_value = value
        change = float(np.abs(lit() - start).mean())
        socket.default_value = old
        print("ENVIRONMENT_PIN_LIGHT", name, round(change, 4), "noise", round(noise, 4))
        assert change > 2.0 * noise, (name, change, noise)
    scene.cycles.samples = 16
    pin.inputs["Shape"].default_value = "Round"
    pin.inputs["Stretch"].default_value = 1.0
    env.background_on = False
    off = product("pin_hdri_off")
    assert abs(off - dark) < 0.02, (off, dark)
    pin.mute = True
    assert product("pin_off") < 0.001
    pin.mute = False

    # A file from build v11 or older has the pins in the HDRI's own Background.
    tree = world.node_tree
    env.background_on = True
    tab._studio_poll = lambda: False  # Or the Studio repairs it before the render.
    background = rig.background_node(world)
    source = background.inputs["Color"].links[0].from_socket
    rig._remove_pin_background(world)
    tree.links.new(source, pin.inputs["Color"])
    tree.links.new(pin.outputs["Color"], background.inputs["Color"])
    old = product("pin_old_file")
    strength = background.inputs["Strength"].default_value
    assert old < 0.1 * dark, (old, dark, strength)
    tab._studio_poll = lambda: True
    tab.follow_scene(scene)
    assert background.inputs["Color"].links[0].from_socket == source
    assert not pin.inputs["Color"].is_linked and rig.light_pins(world) == [pin]
    fixed = product("pin_old_file_fixed")
    assert abs(fixed - dark) < 0.02, (fixed, dark)
    assert not rig.separate_pins(world)

    # The camera sees pin and HDRI together again, and a preset's world works the same.
    env.background_mode = "LIGHTING"
    mix = tree.nodes[rig.CAMERA_MIX_NODE]
    assert {mix.inputs[1].links[0].from_node, mix.inputs[2].links[0].from_node} == {
        tree.nodes[rig.PIN_ADD_NODE]
    }
    scene.world = builder.ensure_preset_world(_core.PRESETS[0])
    env.hdri_lights = True
    ui.environment_brightness = -10.0
    env.background_mode = "COLOUR"
    env.background_colour = (0.0, 0.0, 0.0)
    assert bpy.ops.plinth.env_pin_add() == {"FINISHED"}
    tab.active_pin(scene.world).inputs["Brightness"].default_value = 20.0
    preset = product("pin_preset")
    assert preset > 0.1, preset
    print("ENVIRONMENT_ONLY_A_PIN_OK")


def check_live_thumbnail() -> None:
    """Every HDRI and pin setting changes the picture and makes the tab redraw it."""
    scene = reset()
    rig, tab, _builder, _core = modules()
    tab._studio_poll = lambda: True
    ui = bpy.context.window_manager.plinth_ui
    env = bpy.context.window_manager.plinth_env
    rig.set_hdri(scene, image_from("Live HDRI", directions(256, 128) * 0.25 + 0.35))
    world = scene.world
    assert bpy.ops.plinth.env_pin_add() == {"FINISHED"}
    pin = tab.active_pin(world)
    pin.inputs["Azimuth"].default_value = 0.8
    pin.inputs["Elevation"].default_value = 0.4
    pin.inputs["Size"].default_value = 1.0
    pin.inputs["Softness"].default_value = 0.3
    pin.inputs["Brightness"].default_value = 10.0
    pin.inputs["Light Colour"].default_value = (1.0, 0.6, 0.3, 1.0)

    def snap() -> tuple[np.ndarray, tuple]:
        pixels = rig.thumbnail_with_pins(world, pin, tab.get_brightness(world))
        return pixels.copy(), tab._pins_shown(world)

    def check(name: str, apply, revert) -> None:
        before_pixels, before_shown = snap()
        apply()
        tab.build_preview(world)
        after_pixels, after_shown = snap()
        difference = float(np.abs(after_pixels[..., :3] - before_pixels[..., :3]).max())
        assert difference > 0.01, (name, difference)
        assert after_shown != before_shown, f"{name} did not change _pins_shown"
        shown = tab._SHOWN.get(tab._preview_name(rig.hdri_image(world)))
        assert shown == after_shown, f"{name} did not redraw the preview"
        revert()

    def set_input(name: str, value) -> None:
        pin.inputs[name].default_value = value

    check(
        "HDRI Brightness",
        lambda: setattr(ui, "environment_brightness", 1.0),
        lambda: setattr(ui, "environment_brightness", 0.0),
    )
    check(
        "Contrast",
        lambda: setattr(env, "contrast", 2.0),
        lambda: setattr(env, "contrast", 1.0),
    )
    check(
        "Rotation",
        lambda: setattr(env, "rotation", math.pi / 2.0),
        lambda: setattr(env, "rotation", 0.0),
    )
    check(
        "Light the scene",
        lambda: setattr(env, "background_on", False),
        lambda: setattr(env, "background_on", True),
    )
    check(
        "Pin Azimuth",
        lambda: set_input("Azimuth", 1.6),
        lambda: set_input("Azimuth", 0.8),
    )
    check(
        "Pin Elevation",
        lambda: set_input("Elevation", -0.5),
        lambda: set_input("Elevation", 0.4),
    )
    check("Pin Size", lambda: set_input("Size", 0.5), lambda: set_input("Size", 1.0))
    check("Pin Stretch", lambda: set_input("Stretch", 2.0), lambda: set_input("Stretch", 1.0))
    set_input("Stretch", 2.0)
    check("Pin Angle", lambda: set_input("Angle", 1.0), lambda: set_input("Angle", 0.0))
    set_input("Stretch", 1.0)
    for shape in ("Box", "Ring"):
        check(
            f"Pin {shape}",
            lambda shape=shape: set_input("Shape", shape),
            lambda: set_input("Shape", "Round"),
        )
    check(
        "Pin Softness",
        lambda: set_input("Softness", 1.0),
        lambda: set_input("Softness", 0.3),
    )
    check(
        "Pin Brightness",
        lambda: set_input("Brightness", 1.0),
        lambda: set_input("Brightness", 10.0),
    )
    check(
        "Pin Colour",
        lambda: set_input("Light Colour", (0.2, 0.4, 1.0, 1.0)),
        lambda: set_input("Light Colour", (1.0, 0.6, 0.3, 1.0)),
    )
    check(
        "Pin on/off",
        lambda: setattr(pin, "mute", True),
        lambda: setattr(pin, "mute", False),
    )
    # The selected pin's outline has the theme's selection colour, not a white one.
    chosen = np.array(bpy.context.preferences.themes[0].view_3d.object_selected[:3])
    with_outline = rig.thumbnail_with_pins(world, pin)[:, :, :3]
    without = rig.thumbnail_with_pins(world)[:, :, :3]
    assert (np.abs(with_outline - chosen).max(axis=2) < 0.02).sum() > 50
    assert (np.abs(without - chosen).max(axis=2) < 0.02).sum() == 0
    # A dark HDRI looks dark and one brighter than white still shows its detail.
    for value, low, high in ((0.05, 0.2, 0.3), (0.5, 0.68, 0.78), (8.0, 0.99, 1.0)):
        image = image_from(f"Even {value}", np.full((64, 128, 3), value))
        image.pack()
        shown = rig.thumbnail(image)[:, :, :3]
        assert low <= shown.min() and shown.max() <= high, (value, shown.min(), shown.max())
    print("ENVIRONMENT_THUMBNAIL_OK")


def check_picture_rotation() -> None:
    """A quarter turn rolls the picture the same way as an equirectangular render."""
    scene = reset()
    rig, _tab, _builder, _core = modules()
    env = bpy.context.window_manager.plinth_env
    rig.set_hdri(scene, image_from("Turn HDRI", directions(256, 128) * 0.25 + 0.35))
    world = scene.world
    for obj in [obj for obj in scene.objects if obj.type == "MESH"]:
        bpy.data.objects.remove(obj)
    camera = scene.camera
    camera.data.type = "PANO"
    camera.data.panorama_type = "EQUIRECTANGULAR"
    scene.render.resolution_x, scene.render.resolution_y = 256, 128
    camera.location = (0.0, 0.0, 0.0)
    camera.rotation_euler = (math.pi / 2.0, 0.0, -math.pi / 2.0)  # Centre looks along +X.

    def roll_sign(before: np.ndarray, after: np.ndarray, name: str) -> int:
        quarter = before.shape[1] // 4
        plus = float(np.abs(after - np.roll(before, quarter, axis=1)).mean())
        minus = float(np.abs(after - np.roll(before, -quarter, axis=1)).mean())
        assert min(plus, minus) < 0.5 * float(np.abs(after - before).mean()), (name, plus, minus)
        return 1 if plus < minus else -1

    env.rotation = 0.0
    flat = rig.thumbnail_with_pins(world, None, 0.0)[..., :3]
    plain = render(scene, "turn_0")[..., :3]
    env.rotation = math.pi / 2.0
    turned_flat = rig.thumbnail_with_pins(world, None, 0.0)[..., :3]
    turned = render(scene, "turn_90")[..., :3]
    assert roll_sign(plain, turned, "render") == roll_sign(flat, turned_flat, "picture")
    env.rotation = 0.0
    print("ENVIRONMENT_PICTURE_OK")


def check_studio_defaults_keep_preset_world() -> None:
    """Starting the Studio must not replace a preset's designed background."""
    scene = reset()
    rig, _tab, builder, _core = modules()
    builder.apply_studio_preset(bpy.context, "clean_white")
    world = scene.world
    names = sorted(node.name for node in world.node_tree.nodes)
    importlib.import_module(f"{MODULE}.ui.defaults").apply_studio_defaults(scene)
    assert scene.world == world and rig.background_mode(world) == "COLOUR"
    assert sorted(node.name for node in world.node_tree.nodes) == names


def save_fixture() -> None:
    scene = reset()
    rig, _tab, builder, core = modules()
    env = bpy.context.window_manager.plinth_env
    rig.set_hdri(scene, image_from("Fixture HDRI", directions(128, 64) * 0.5 + 0.5))
    builder.apply_ground_settings(scene, core.GroundSpec(reflections=0.5, occlusion_strength=1.0))
    builder.ensure_floor_reflection_mask(scene.world)
    env.contrast = 1.5
    env.rotation = 1.0
    env.flatten_ground = True
    env.height = 0.5
    pin = rig.add_pin(scene, scene.world)
    pin.inputs["Light Colour"].default_value = (1.0, 0.6, 0.3, 1.0)
    settings = scene.render.image_settings
    settings.media_type = "IMAGE"
    settings.file_format = "PNG"
    settings.color_mode = "RGBA"
    settings.color_depth = "8"
    for data in (*bpy.data.worlds, *bpy.data.materials, *bpy.data.objects, *bpy.data.node_groups):
        for owner in (data, getattr(data, "node_tree", None)):
            animation = getattr(owner, "animation_data", None)
            assert animation is None or not animation.drivers, data.name
    bpy.ops.wm.save_as_mainfile(filepath=OUTPUT)


check_contrast_and_rotation()
check_background_modes()
check_flatten_ground()
check_ground()
check_ground_from_below()
check_worlds_and_preview()
check_lock()
check_light_pins()
check_older_pins()
check_colour_environment()
check_only_a_pin()
check_live_thumbnail()
check_picture_rotation()
check_studio_defaults_keep_preset_world()
save_fixture()
print("ENVIRONMENT_PROBE_OK")
