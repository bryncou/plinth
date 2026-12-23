# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Author the Library's Environments: ``addon/plinth/assets/environments.blend``.

Run inside the pinned Blender::

    blender -b --factory-startup --python tools/build_environments.py

Every entry of ``library_content.ENVIRONMENTS`` becomes a World asset with one packed HDRI:

* studio rooms are calculated here: light panels in a plain room, seen from the product;
* skies come from Blender's Sky Texture, above an open, flat ground;
* the photographed ones are the CC0 HDRIs that ship with Blender.

All are scaled to light a grey card equally, so swapping one for another keeps the exposure.
The world is the node set the Environment tab edits, and works in Blender without Plinth.
"""

from __future__ import annotations

import math
import sys
import tempfile
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
for folder in (str(ROOT / "addon"), str(Path(__file__).resolve().parent)):
    if folder not in sys.path:
        sys.path.insert(0, folder)

import library_content as content  # noqa: E402

WIDTH, HEIGHT = 2048, 1024
# What a white, matte card would show, averaged over the directions it can face.
TARGET_LEVEL = 0.8
# Half floats stop at 65504.
MAX_VALUE = 30000.0
SUN_SIZE = 2.0  # degrees
LUMINANCE = np.array((0.2126, 0.7152, 0.0722), dtype=np.float32)
# Points per panel side when its light on the walls is added up.
PANEL_SAMPLES = 4
PREVIEW_SIZE = 256


def _directions(width: int, height: int) -> np.ndarray:
    """Unit direction of every pixel, bottom row first, as Blender maps an equirect image."""
    azimuth = -2.0 * np.pi * ((np.arange(width) + 0.5) / width - 0.5)
    elevation = (np.pi * ((np.arange(height) + 0.5) / height - 0.5))[:, None]
    flat = np.cos(elevation)
    result = np.empty((height, width, 3), dtype=np.float32)
    result[:, :, 0] = flat * np.cos(azimuth)
    result[:, :, 1] = flat * np.sin(azimuth)
    result[:, :, 2] = np.sin(elevation)
    return result


def _panel_frame(panel: content.Panel) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Centre, right, up and facing direction of a panel."""
    centre = np.array(panel.position, dtype=np.float32)
    normal = np.array(panel.faces, dtype=np.float32) - centre
    normal /= np.linalg.norm(normal)
    # A panel that faces straight down keeps its height along the room's depth.
    up_hint = np.array((0.0, 1.0, 0.0) if abs(normal[2]) > 0.95 else (0.0, 0.0, 1.0))
    right = np.cross(up_hint, normal)
    right /= np.linalg.norm(right)
    return centre, right.astype(np.float32), np.cross(normal, right).astype(np.float32), normal


def _smooth(value: np.ndarray) -> np.ndarray:
    value = value.clip(0.0, 1.0)
    return value * value * (3.0 - 2.0 * value)


def _panel_mask(panel: content.Panel, u: np.ndarray, v: np.ndarray) -> np.ndarray:
    """How much of the panel shows at ``u``, ``v`` (both -1 to 1 across it)."""
    soft = max(panel.softness, 0.004)
    if panel.shape == "ring":
        radius = np.sqrt(u * u + v * v)
        return _smooth((1.0 - radius) / soft) * _smooth((radius - 0.62) / soft)
    mask = _smooth((1.0 - np.abs(u)) / soft) * _smooth((1.0 - np.abs(v)) / soft)
    if panel.shape == "window":
        for value, count, size in ((u, panel.panes[0], panel.size[0]),
                                   (v, panel.panes[1], panel.size[1])):
            # Bars 4 cm wide between the panes.
            bar = 0.04 / size
            for index in range(1, count):
                centre = 2.0 * index / count - 1.0
                mask = mask * _smooth((np.abs(value - centre) - bar) / soft)
    return mask


def _room_radiance(spec: content.Environment, view: np.ndarray) -> np.ndarray:
    """The room seen from the product: walls lit by the panels, then the panels themselves."""
    room = spec.room
    low = np.array((-room.half_width, -room.half_depth, room.floor), dtype=np.float32)
    high = np.array((room.half_width, room.half_depth, room.ceiling), dtype=np.float32)
    with np.errstate(divide="ignore"):
        reach = np.where(view > 0.0, high / view, low / view)
    axis = reach.argmin(axis=2)
    distance = np.take_along_axis(reach, axis[:, :, None], axis=2)
    point = view * distance
    normal = np.zeros_like(view)
    sign = -np.sign(np.take_along_axis(view, axis[:, :, None], axis=2))
    np.put_along_axis(normal, axis[:, :, None], sign, axis=2)
    albedo = np.empty_like(view)
    albedo[:] = room.walls
    albedo[(axis == 2) & (view[:, :, 2] < 0.0)] = room.ground
    albedo[(axis == 2) & (view[:, :, 2] > 0.0)] = room.top

    light = np.full_like(view, room.ambient)
    steps = (np.arange(PANEL_SAMPLES) + 0.5) / PANEL_SAMPLES * 2.0 - 1.0
    for panel in spec.panels:
        if panel.brightness <= 0.0:
            continue
        centre, right, up, facing = _panel_frame(panel)
        area = panel.size[0] * panel.size[1] / PANEL_SAMPLES**2
        for u in steps:
            for v in steps:
                spot = centre + right * (u * panel.size[0] / 2.0) + up * (v * panel.size[1] / 2.0)
                to_light = spot - point
                square = (to_light**2).sum(axis=2) + 0.05
                leaving = (-(to_light @ facing)).clip(0.0)
                arriving = (to_light * normal).sum(axis=2).clip(0.0)
                amount = panel.brightness * area / math.pi * leaving * arriving / square**2
                light += amount[:, :, None] * np.array(panel.colour, dtype=np.float32)
    result = albedo * light
    # Takes the stairs out of the lines where walls meet.
    for axis_index in (0, 1):
        for _pass in range(2):
            result = (
                np.roll(result, 1, axis_index) + 2.0 * result + np.roll(result, -1, axis_index)
            ) / 4.0
    for panel in spec.panels:
        centre, right, up, facing = _panel_frame(panel)
        toward = view @ facing
        with np.errstate(divide="ignore", invalid="ignore"):
            hit = float(centre @ facing) / toward
            place = view * hit[:, :, None] - centre
        u = np.nan_to_num(place @ right) / (panel.size[0] / 2.0)
        v = np.nan_to_num(place @ up) / (panel.size[1] / 2.0)
        mask = _panel_mask(panel, u, v) * ((toward < -1.0e-4) & (hit > 0.0))
        glow = panel.brightness * (1.0 + panel.hotspot * (1.0 - (u * u + v * v)).clip(-1.0, 1.0))
        colour = glow[:, :, None] * np.array(panel.colour, dtype=np.float32)
        result = result * (1.0 - mask[:, :, None]) + colour * mask[:, :, None]
    return result


def _gradient_radiance(spec: content.Environment, view: np.ndarray) -> np.ndarray:
    heights, levels = zip(*spec.gradient, strict=True)
    elevation = np.degrees(np.arcsin(view[:, :, 2].clip(-1.0, 1.0)))
    # Interpolated in stops, which looks even to the eye.
    level = np.exp(np.interp(elevation, heights, np.log(levels)))
    return np.repeat(level[:, :, None], 3, axis=2).astype(np.float32)


def _sky_pixels(bpy: Any, spec: content.Environment, folder: Path) -> np.ndarray:
    """Blender's Sky Texture above an open, flat ground in the light it gives.

    The sun is drawn again at ``SUN_SIZE``, as strong as ``spec.sky`` asks for: the real half
    degree would be three pixels, brighter than the file can hold.
    """
    from build_finish_types import clear_file

    clear_file(bpy)
    scene = bpy.context.scene
    height, turn, dust, strength = spec.sky or (45.0, 0.0, 1.0, 5.0)
    world = bpy.data.worlds.new("Sky")
    scene.world = world
    tree = world.node_tree
    sky = tree.nodes.new("ShaderNodeTexSky")
    sky.sky_type = "MULTIPLE_SCATTERING"
    sky.sun_elevation = math.radians(height)
    # The Sky Texture turns clockwise from +Y; ours is 0 at the camera side, + to the right.
    sky.sun_rotation = math.radians(180.0 - turn)
    sky.aerosol_density = dust
    sky.sun_size = math.radians(SUN_SIZE)
    background = next(node for node in tree.nodes if node.bl_idname == "ShaderNodeBackground")
    tree.links.new(sky.outputs["Color"], background.inputs["Color"])
    camera_data = bpy.data.cameras.new("Panorama")
    camera_data.type = "PANO"
    camera_data.panorama_type = "EQUIRECTANGULAR"
    camera = bpy.data.objects.new("Panorama", camera_data)
    # The middle of the picture looks along +X, like an Environment Texture.
    camera.rotation_euler = (math.radians(90.0), 0.0, math.radians(-90.0))
    scene.collection.objects.link(camera)
    scene.camera = camera
    path = folder / "sky.exr"
    _render(bpy, scene, (WIDTH, HEIGHT), 8, path, "OPEN_EXR", denoise=False)
    pixels = _read(bpy, path).copy()

    view = _directions(WIDTH, HEIGHT)
    brightness = pixels.sum(axis=2)
    sun = view[np.unravel_index(int(brightness.argmax()), brightness.shape)]
    angle = np.degrees(np.arccos((view @ sun).clip(-1.0, 1.0)))
    colour = pixels[angle < SUN_SIZE * 0.3].mean(axis=0)
    colour /= colour @ LUMINANCE
    pixels[angle < SUN_SIZE] = pixels[(angle > SUN_SIZE) & (angle < SUN_SIZE * 1.5)].mean(axis=0)

    pixel = 180.0 / HEIGHT
    solid = np.sqrt((1.0 - view[:, :, 2:] ** 2).clip(0.0)) * math.radians(pixel) ** 2
    floor_light = (pixels * view[:, :, 2:].clip(0.0) * solid).sum(axis=(0, 1))
    if strength > 0.0:
        disc = _smooth((SUN_SIZE / 2.0 - angle) / pixel + 0.5)[:, :, None]
        amount = strength * float(floor_light @ LUMINANCE)
        pixels += disc * colour * amount / float((disc * view[:, :, 2:].clip(0.0) * solid).sum())
        floor_light = floor_light + colour * amount
    ground = np.array((0.24, 0.225, 0.2), dtype=np.float32) * floor_light / math.pi
    # The ground fades into the haze of the horizon over a few degrees.
    horizon = pixels[np.abs(view[:, :, 2] - 0.01) < 0.01].mean(axis=0) * 0.6
    below = np.degrees(np.arcsin(-view[:, :, 2:].clip(-1.0, 1.0)))
    haze = np.exp(-below.clip(0.0) / 2.0)
    pixels = np.where(below > 0.0, ground * (1.0 - haze) + horizon * haze, pixels)
    if strength <= 0.0:
        # Shade is very blue; a camera would correct most of that.
        average = pixels.reshape(-1, 3).mean(axis=0)
        pixels = pixels * (average.mean() / average) ** 0.7
    return pixels


def _render(
    bpy: Any,
    scene: Any,
    size: tuple[int, int],
    samples: int,
    path: Path,
    file_format: str,
    denoise: bool = True,
) -> None:
    render = scene.render
    render.engine = "CYCLES"
    render.resolution_x, render.resolution_y = size
    render.resolution_percentage = 100
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.02
    scene.cycles.use_denoising = denoise
    scene.view_settings.view_transform = "Standard"
    settings = render.image_settings
    settings.file_format = file_format
    settings.color_mode = "RGB"
    settings.color_depth = "32" if file_format == "OPEN_EXR" else "8"
    if file_format == "OPEN_EXR":
        settings.exr_codec = "ZIP"  # DWAA turns values as bright as the sun into garbage.
    render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def _read(bpy: Any, path: Path) -> np.ndarray:
    image = bpy.data.images.load(str(path), check_existing=False)
    width, height = image.size
    channels = image.channels
    buffer = np.empty(width * height * channels, dtype=np.float32)
    image.pixels.foreach_get(buffer)
    bpy.data.images.remove(image)
    return buffer.reshape(height, width, channels)[:, :, :3]


def _light_level(pixels: np.ndarray) -> float:
    """What a white, matte card shows facing the camera, up, left and right.

    Halfway between the mean and the brightest, so light from one side does not burn out.
    """
    height, width = pixels.shape[:2]
    step = max(1, width // 512)
    view = _directions(width, height)[::step, ::step]
    colours = pixels[::step, ::step] @ LUMINANCE
    solid = np.sqrt((1.0 - view[:, :, 2] ** 2).clip(0.0)) * 2.0 * np.pi**2 / view[:, :, 0].size
    levels = []
    for facing in ((0.0, -1.0, 0.0), (0.0, 0.0, 1.0), (-1.0, 0.0, 0.0), (1.0, 0.0, 0.0)):
        cosine = (view @ np.array(facing, dtype=np.float32)).clip(0.0)
        levels.append(float((colours * cosine * solid).sum()) / math.pi)
    return (sum(levels) / len(levels) + max(levels)) / 2.0


def environment_pixels(bpy: Any, spec: content.Environment, folder: Path) -> np.ndarray:
    """The finished HDRI of one entry: rows from the bottom, linear RGB, exposure matched."""
    if spec.bundled:
        source = Path(bpy.utils.system_resource("DATAFILES", path="studiolights/world"))
        pixels = _read(bpy, source / spec.bundled)
    elif spec.sky is not None:
        pixels = _sky_pixels(bpy, spec, folder)
    elif spec.gradient:
        pixels = _gradient_radiance(spec, _directions(WIDTH, HEIGHT))
    else:
        pixels = _room_radiance(spec, _directions(WIDTH, HEIGHT))
    pixels = np.nan_to_num(pixels).clip(0.0)
    return (pixels * (TARGET_LEVEL / max(_light_level(pixels), 1.0e-6))).clip(0.0, MAX_VALUE)


def write_exr(bpy: Any, pixels: np.ndarray, path: Path) -> None:
    height, width = pixels.shape[:2]
    image = bpy.data.images.new("HDRI", width, height, float_buffer=True, is_data=False)
    buffer = np.ones((height, width, 4), dtype=np.float32)
    buffer[:, :, :3] = pixels
    image.pixels.foreach_set(buffer.ravel())
    settings = bpy.context.scene.render.image_settings
    settings.file_format = "OPEN_EXR"
    settings.color_mode = "RGB"
    settings.color_depth = "16"
    settings.exr_codec = "DWAA"
    image.save_render(str(path), scene=bpy.context.scene)
    bpy.data.images.remove(image)


def file_stem(name: str) -> str:
    return "_".join(name.lower().replace("-", " ").replace("&", "and").split())


def mark_asset(block: Any, item: content.Item, catalog_id: str, tags: tuple[str, ...]) -> None:
    """Mark ``block`` as an asset that carries its own source and licence."""
    block.asset_mark()
    data = block.asset_data
    data.description = item.description
    data.author = item.author
    data.copyright = item.source
    data.license = item.licence
    data.catalog_id = catalog_id
    for tag in ("plinth", *tags):
        data.tags.new(tag, skip_if_exists=True)


def render_preview(bpy: Any, world: Any, path: Path) -> None:
    """A mirror ball and a matte ball standing in the environment."""
    scene = bpy.context.scene
    scene.world = world
    if scene.camera is None or scene.camera.name != "Preview Camera":
        for name, x, metallic, roughness, colour in (
            ("Mirror", -0.56, 1.0, 0.03, (0.9, 0.9, 0.9, 1.0)),
            ("Matte", 0.56, 0.0, 0.55, (0.6, 0.6, 0.6, 1.0)),
        ):
            bpy.ops.mesh.primitive_uv_sphere_add(
                segments=64, ring_count=32, radius=0.5, location=(x, 0.0, 0.0)
            )
            ball = bpy.context.object
            ball.name = name
            ball.data.shade_smooth()
            material = bpy.data.materials.new(f"Preview {name}")
            shader = next(
                node
                for node in material.node_tree.nodes
                if node.bl_idname == "ShaderNodeBsdfPrincipled"
            )
            shader.inputs["Base Color"].default_value = colour
            shader.inputs["Metallic"].default_value = metallic
            shader.inputs["Roughness"].default_value = roughness
            ball.data.materials.append(material)
        camera_data = bpy.data.cameras.new("Preview Camera")
        camera_data.lens = 40.0
        camera = bpy.data.objects.new("Preview Camera", camera_data)
        camera.location = (0.0, -2.9, 0.25)
        camera.rotation_euler = (math.radians(85.0), 0.0, 0.0)
        scene.collection.objects.link(camera)
        scene.camera = camera
    _render(bpy, scene, (PREVIEW_SIZE, PREVIEW_SIZE), 64, path, "PNG")


def set_preview(bpy: Any, block: Any, path: Path) -> None:
    """Store ``path`` as the asset's thumbnail."""
    image = bpy.data.images.load(str(path), check_existing=False)
    width, height = image.size
    buffer = np.empty(width * height * 4, dtype=np.float32)
    image.pixels.foreach_get(buffer)
    bpy.data.images.remove(image)
    preview = block.preview_ensure()
    preview.image_size = (width, height)
    preview.image_pixels_float.foreach_set(buffer)


def build(bpy: Any, output_dir: Path, thumbnails: Path) -> None:
    from build_finish_types import clear_file, save_clean
    from plinth.core import catalog
    from plinth.ui import environment_rig as rig

    thumbnails.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        folder = Path(temporary)
        for spec in content.ENVIRONMENTS:
            pixels = environment_pixels(bpy, spec, folder)
            write_exr(bpy, pixels, folder / f"{file_stem(spec.name)}.exr")
            print(f"[build_environments] {spec.name}: brightest {pixels.max():.0f}", flush=True)
        clear_file(bpy)
        worlds = []
        for spec in content.ENVIRONMENTS:
            image = bpy.data.images.load(str(folder / f"{file_stem(spec.name)}.exr"))
            image.pack()
            # The path inside the file must not name a folder of the computer it was built on.
            image.filepath_raw = f"//{image.name}"
            world = rig.new_environment(spec.name, image)
            world[catalog.KEY_ASSET_KIND] = catalog.KIND_ENVIRONMENT
            mark_asset(
                world,
                spec,
                catalog.ENVIRONMENT_UUIDS[spec.family],
                ("environment", "hdri", spec.family.lower()),
            )
            worlds.append((world, thumbnails / f"{file_stem(spec.name)}.png"))
        for world, path in worlds:
            render_preview(bpy, world, path)
        for world, path in worlds:
            set_preview(bpy, world, path)
        for blocks in (bpy.data.objects, bpy.data.meshes, bpy.data.cameras, bpy.data.materials):
            for block in list(blocks):
                blocks.remove(block)
        for world, _path in worlds:
            world.use_fake_user = True
        bpy.context.scene.world = None
        save_clean(bpy, output_dir / "environments.blend")


def main() -> int:
    import bpy
    from build_finish_types import _cli_args, _option

    output_dir = Path(
        _option(_cli_args(), "--output-dir", str(ROOT / "addon" / "plinth" / "assets"))
    )
    with tempfile.TemporaryDirectory() as folder:
        build(bpy, output_dir, Path(_option(_cli_args(), "--preview-dir", folder)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
