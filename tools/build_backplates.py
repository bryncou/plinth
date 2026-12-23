# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Author the Library's Backplates: ``addon/plinth/assets/backplates.blend``.

Run inside the pinned Blender::

    blender -b --factory-startup --python tools/build_backplates.py

Every entry of ``library_content.BACKPLATES`` is a small set modelled and rendered here, seen
by a camera just above the table. Each becomes a World asset that shows the picture behind the
model and lights it with a plain studio HDRI, so it works in Blender without Plinth. In the
Studio a drop changes only the picture.
"""

from __future__ import annotations

import math
import random
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for folder in (str(ROOT / "addon"), str(Path(__file__).resolve().parent)):
    if folder not in sys.path:
        sys.path.insert(0, folder)

import library_content as content  # noqa: E402

SIZE = (1920, 1200)
SAMPLES = 64
JPEG_QUALITY = 90
# Sets with nothing sharp in them are rendered at half size and enlarged.
SMOOTH = ("sweep", "spot")
TEXTURES = ROOT / "addon" / "plinth" / "assets" / "third_party" / "polyhaven"
Vector3 = tuple[float, float, float]


def linear(hex_colour: str) -> tuple[float, float, float, float]:
    """Linear RGBA of an sRGB hex colour."""
    values = [int(hex_colour[index : index + 2], 16) / 255.0 for index in (1, 3, 5)]
    r, g, b = (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in values)
    return (r, g, b, 1.0)


class Set:
    """A film set: a scene with a camera and helpers for its walls, tables and lamps."""

    def __init__(self, bpy: Any) -> None:
        from build_finish_types import clear_file

        clear_file(bpy)
        self.bpy = bpy
        self.scene = bpy.context.scene
        self.camera()

    def link(self, name: str, data: Any) -> Any:
        item = self.bpy.data.objects.new(name, data)
        self.scene.collection.objects.link(item)
        return item

    def camera(
        self,
        location: Vector3 = (0.0, -4.4, 1.05),
        target: Vector3 = (0.0, 0.0, 0.62),
        lens: float = 50.0,
        blur: float = 0.0,
    ) -> None:
        data = self.bpy.data.cameras.new("Camera")
        data.lens = lens
        data.dof.use_dof = blur > 0.0
        if blur > 0.0:
            data.dof.focus_distance = math.dist(location, (0.0, 0.0, 0.0))
            data.dof.aperture_fstop = blur
        camera = self.link("Camera", data)
        camera.location = location
        self.aim(camera, target)
        self.scene.camera = camera

    @staticmethod
    def aim(item: Any, target: Vector3) -> None:
        from mathutils import Vector

        direction = Vector(target) - Vector(item.location)
        item.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

    def world(self, colour: str, strength: float) -> None:
        world = self.bpy.data.worlds.new("World")
        background = next(
            node for node in world.node_tree.nodes if node.bl_idname == "ShaderNodeBackground"
        )
        background.inputs["Color"].default_value = linear(colour)
        background.inputs["Strength"].default_value = strength
        self.scene.world = world

    def material(
        self,
        colour: str,
        roughness: float = 1.0,
        glow: float = 0.0,
        metres: float = 1.0,
        saturation: float = 1.0,
        value: float = 1.0,
    ) -> Any:
        """A plain material. ``colour`` is a hex colour or the file name of a CC0 texture."""
        material = self.bpy.data.materials.new(colour)
        tree = material.node_tree
        shader = next(n for n in tree.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled")
        shader.inputs["Roughness"].default_value = roughness
        if roughness >= 1.0:
            shader.inputs["Specular IOR Level"].default_value = 0.0
        if colour.endswith(".jpg"):
            texture = tree.nodes.new("ShaderNodeTexImage")
            texture.image = self.bpy.data.images.load(str(TEXTURES / colour))
            texture.projection = "BOX"
            texture.projection_blend = 0.2
            coords = tree.nodes.new("ShaderNodeTexCoord")
            size = tree.nodes.new("ShaderNodeMapping")
            size.inputs["Scale"].default_value = (1.0 / metres,) * 3
            grade = tree.nodes.new("ShaderNodeHueSaturation")
            grade.inputs["Saturation"].default_value = saturation
            grade.inputs["Value"].default_value = value
            tree.links.new(coords.outputs["Object"], size.inputs["Vector"])
            tree.links.new(size.outputs["Vector"], texture.inputs["Vector"])
            tree.links.new(texture.outputs["Color"], grade.inputs["Color"])
            tree.links.new(grade.outputs["Color"], shader.inputs["Base Color"])
        else:
            shader.inputs["Base Color"].default_value = linear(colour)
            if glow > 0.0:
                shader.inputs["Emission Color"].default_value = linear(colour)
                shader.inputs["Emission Strength"].default_value = glow
        return material

    def marble(self) -> Any:
        """White stone with thin grey veins."""
        material = self.material("#EFEEEC", roughness=0.3)
        tree = material.node_tree
        shader = next(n for n in tree.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled")
        coords = tree.nodes.new("ShaderNodeTexCoord")
        noise = tree.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 1.7
        noise.inputs["Detail"].default_value = 9.0
        noise.inputs["Distortion"].default_value = 1.6
        ramp = tree.nodes.new("ShaderNodeValToRGB")
        stops = ramp.color_ramp.elements
        stops[0].position, stops[0].color = 0.44, linear("#EFEEEC")
        stops[1].position, stops[1].color = 0.56, linear("#EFEEEC")
        vein = stops.new(0.495)
        vein.color = linear("#A3A4A6")
        tree.links.new(coords.outputs["Object"], noise.inputs["Vector"])
        tree.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
        tree.links.new(ramp.outputs["Color"], shader.inputs["Base Color"])
        return material

    def mesh(self, name: str, points: list, faces: list, material: Any = None) -> Any:
        mesh = self.bpy.data.meshes.new(name)
        mesh.from_pydata(points, [], faces)
        if material is not None:
            mesh.materials.append(material)
        return self.link(name, mesh)

    def box(self, low: Vector3, high: Vector3, material: Any = None) -> Any:
        xs, ys, zs = zip(low, high, strict=True)
        points = [(x, y, z) for x in xs for y in ys for z in zs]
        faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
        return self.mesh("Box", points, faces, material)

    def sweep(self, material: Any, depth: float = 2.6, radius: float = 1.3) -> None:
        """Paper that runs from the floor up the wall in one curve."""
        profile = [(-9.0, 0.0)]
        for step in range(33):
            angle = math.pi / 2.0 * step / 32.0
            profile.append(
                (depth - radius + radius * math.sin(angle), radius - radius * math.cos(angle))
            )
        profile.append((depth, 9.0))
        points = [(x, y, z) for y, z in profile for x in (-12.0, 12.0)]
        faces = [
            (2 * row, 2 * row + 1, 2 * row + 3, 2 * row + 2) for row in range(len(profile) - 1)
        ]
        self.mesh("Sweep", points, faces, material).data.shade_smooth()

    def lamp(
        self, location: Vector3, target: Vector3, size: float, power: float, colour: str = "#FFFFFF"
    ) -> Any:
        data = self.bpy.data.lights.new("Lamp", "AREA")
        data.size = size
        data.energy = power
        data.color = linear(colour)[:3]
        lamp = self.link("Lamp", data)
        lamp.location = location
        lamp.visible_camera = False
        self.aim(lamp, target)
        return lamp

    def sun(self, location: Vector3, target: Vector3, power: float, spread: float) -> None:
        data = self.bpy.data.lights.new("Sun", "SUN")
        data.energy = power
        data.angle = math.radians(spread)
        data.color = linear("#FFF1DC")[:3]
        lamp = self.link("Sun", data)
        lamp.location = location
        self.aim(lamp, target)


# ---------------------------------------------------------------------------
# The sets


def _sweep(film: Set, spec: content.Backplate) -> None:
    film.sweep(film.material(spec.wall))
    film.world("#FFFFFF", 0.28)
    film.lamp((-2.4, -1.6, 4.0), (0.0, 1.4, 0.8), 2.4, 215.0)
    film.lamp((2.6, -2.8, 2.6), (0.0, 1.8, 1.2), 2.6, 60.0)


def _spot(film: Set, spec: content.Backplate) -> None:
    film.sweep(film.material(spec.wall))
    film.world("#FFFFFF", 0.06)
    film.lamp((0.0, 0.9, 4.2), (0.0, 1.5, 0.0), 0.7, 330.0)
    film.lamp((0.0, -0.5, 3.4), (0.0, 0.0, 0.0), 1.0, 90.0)


def _stage(film: Set, spec: content.Backplate) -> None:
    film.box((-12.0, -9.0, -0.1), (12.0, 3.0, 0.0), film.material("#0F1011", 0.16))
    film.box((-12.0, 3.0, -0.1), (12.0, 3.1, 9.0), film.material(spec.wall))
    film.world("#FFFFFF", 0.015)
    film.lamp((0.0, 1.9, 0.75), (0.0, 3.0, 0.95), 1.0, 85.0, "#E9F1FF")


def _window(film: Set, spec: content.Backplate) -> None:
    film.sweep(film.material(spec.wall), depth=1.9, radius=0.35)
    film.world("#ECEFF3", 0.82)
    film.sun((-3.4, -3.0, 3.6), (0.1, 1.3, 0.7), 1.7, 0.9)
    # The wall with the window stands between the sun and the sweep.
    _shutter(film, (-1.65, -0.85, 2.15), (0.1, 1.3, 0.7), (1.15, 1.7), (2, 3))


def _shutter(
    film: Set, centre: Vector3, target: Vector3, size: tuple[float, float], panes: tuple[int, int]
) -> None:
    """A window opening in a large card: only light through the panes gets past."""
    from mathutils import Matrix

    pieces = []
    half_width, half_height = size[0] / 2.0, size[1] / 2.0
    far, bar = 8.0, 0.035
    pieces += [((-far, -far), (-half_width, far)), ((half_width, -far), (far, far))]
    pieces += [((-far, half_height), (far, far)), ((-far, -far), (far, -half_height))]
    for index in range(1, panes[0]):
        x = -half_width + size[0] * index / panes[0]
        pieces.append(((x - bar, -half_height), (x + bar, half_height)))
    for index in range(1, panes[1]):
        y = -half_height + size[1] * index / panes[1]
        pieces.append(((-half_width, y - bar), (half_width, y + bar)))
    parent = film.link("Window", None)
    parent.location = centre
    film.aim(parent, target)
    for (left, bottom), (right, top) in pieces:
        piece = film.box((left, bottom, -0.01), (right, top, 0.01))
        piece.parent = parent
        piece.matrix_parent_inverse = Matrix.Identity(4)
        piece.visible_camera = False
        piece.visible_diffuse = False
        piece.visible_glossy = False


def _leaves(film: Set, spec: content.Backplate) -> None:
    film.sweep(film.material(spec.wall), depth=1.9, radius=0.35)
    film.world("#EDEFF4", 0.5)
    film.sun((-3.0, -3.2, 3.4), (0.0, 1.9, 0.9), 1.9, 1.1)
    points: list[Vector3] = []
    faces: list[tuple[int, ...]] = []
    rng = random.Random(4)
    # Foot of each frond, which way it leans (0 is up, + is right) and its length.
    for foot_x, foot_z, lean, length in (
        (-1.75, -0.35, 0.42, 2.3),
        (-1.95, 0.75, 1.0, 2.1),
        (-1.2, 2.55, 2.35, 1.7),
        (1.95, 2.35, -2.2, 1.6),
    ):
        x, z, step = foot_x, foot_z, length / 30.0
        for index in range(30):
            along = index / 29.0
            angle = lean + 0.55 * along
            x, z = x + math.sin(angle) * step, z + math.cos(angle) * step
            _leaf(points, faces, (x, z), angle, step * 1.4, 0.012)
            if along < 0.12:
                continue
            reach = length * 0.36 * math.sin(math.pi * (0.16 + 0.8 * along))
            for side in (-1.0, 1.0):
                turn = angle + side * (1.15 - 0.55 * along) * rng.uniform(0.92, 1.08)
                _leaf(points, faces, (x, z), turn, reach * rng.uniform(0.88, 1.08), 0.03)
    palm = film.mesh("Palm", points, faces, film.material("#26352A"))
    palm.location = (-0.75, 1.25, 0.1)
    palm.visible_camera = False
    palm.visible_diffuse = False


def _leaf(
    points: list[Vector3],
    faces: list[tuple[int, ...]],
    foot: tuple[float, float],
    angle: float,
    length: float,
    width: float,
) -> None:
    """A narrow leaf from ``foot``, widest a third of the way along."""
    start = len(points)
    along, across = (math.sin(angle), math.cos(angle)), (math.cos(angle), -math.sin(angle))
    for reach, side in ((0.0, 0.0), (0.35, 0.5), (1.0, 0.0), (0.35, -0.5)):
        points.append(
            (
                foot[0] + along[0] * reach * length + across[0] * side * width,
                0.0,
                foot[1] + along[1] * reach * length + across[1] * side * width,
            )
        )
    faces.append((start, start + 1, start + 2, start + 3))


def _ledge(film: Set, spec: content.Backplate) -> None:
    film.box((-12.0, 1.1, -0.5), (12.0, 1.2, 9.0), film.material(spec.wall))
    film.box((-12.0, -9.0, -0.1), (12.0, 1.1, 0.0), film.material(spec.floor))
    film.world("#FFFFFF", 0.4)
    film.lamp((-3.0, -2.2, 3.6), (0.4, 0.8, 0.5), 0.9, 135.0, "#FFF6EA")


def _terrazzo(film: Set, _spec: content.Backplate) -> None:
    texture = film.material("concrete_floor_01_diff_1k.jpg", 0.85, metres=3.2, saturation=0.35)
    film.box((-12.0, 2.3, -0.1), (12.0, 2.4, 9.0), texture)
    film.box((-12.0, -9.0, -0.1), (12.0, 2.3, 0.0), texture)
    film.world("#E8EEF5", 0.32)
    film.lamp((-4.2, 0.3, 3.4), (0.4, 1.9, 0.6), 1.5, 520.0, "#FFF6EA")


def _room_behind(film: Set, wall: str, window: str, window_glow: float) -> None:
    """A room five metres deep with windows; the lens throws it out of focus."""
    film.box((-9.0, 5.2, -1.2), (9.0, 5.3, 5.0), film.material(wall))
    glass = film.material(window, glow=window_glow)
    for left in (-3.2, 1.35):
        for column in range(2):
            for row in range(3):
                x, z = left + column * 0.72, 0.1 + row * 0.86
                film.box((x, 5.1, z), (x + 0.66, 5.15, z + 0.8), glass)
    film.box((-9.0, 4.4, -1.2), (9.0, 5.2, -0.2), film.material("#A89A87"))
    film.box((-1.35, 4.6, -0.2), (-0.95, 4.9, 0.75), film.material("#4F6A4C"))
    film.box((-0.75, 4.7, -0.2), (-0.45, 4.9, 0.3), film.material("#C08A5A"))
    film.box((0.2, 5.05, 0.75), (1.0, 5.15, 1.75), film.material("#8E9AA6"))
    film.box((3.3, 4.5, -0.2), (4.6, 4.9, 1.9), film.material("#7D6048"))


def _table(film: Set, spec: content.Backplate) -> None:
    film.camera(blur=0.2)
    wood = film.material(spec.floor, 0.5, saturation=1.5, value=2.6)
    film.box((-9.0, -9.0, -0.1), (9.0, 0.95, 0.0), wood)
    _room_behind(film, "#CFC8BD", "#F6F8FC", 0.62)
    film.world("#F2F5FA", 0.5)
    film.lamp((-3.4, 1.6, 2.8), (0.0, 0.0, 0.0), 1.8, 150.0, "#FFF7EC")


def _table_dark(film: Set, spec: content.Backplate) -> None:
    film.camera(blur=0.2)
    film.box((-9.0, -9.0, -0.1), (9.0, 0.95, 0.0), film.material(spec.floor, 0.3))
    _room_behind(film, "#4C4742", "#FFC48C", 0.7)
    film.world("#C9D4E6", 0.10)
    film.lamp((-2.8, 1.9, 2.6), (0.0, 0.0, 0.0), 1.2, 120.0, "#FFE2BE")


def _marble(film: Set, _spec: content.Backplate) -> None:
    film.camera(blur=0.2)
    film.box((-9.0, -9.0, -0.1), (9.0, 0.95, 0.0), film.marble())
    _room_behind(film, "#D9D6D0", "#FAFBFD", 0.6)
    film.world("#F4F6FA", 0.5)
    film.lamp((2.8, 1.2, 3.0), (0.0, 0.0, 0.0), 2.0, 90.0)


def _lights(film: Set, _spec: content.Backplate) -> None:
    film.camera(lens=70.0, location=(0.0, -4.4, 0.95), target=(0.0, 0.0, 0.42), blur=0.22)
    film.box((-9.0, -9.0, -0.1), (9.0, 0.9, 0.0), film.material("#141313", 0.22))
    film.world("#1B2436", 0.35)
    rng = random.Random(11)
    colours = ("#FFB45E", "#FFD9A0", "#FF8A4A", "#FFE9CC", "#9CC4FF", "#FF6A5A")
    for index in range(70):
        distance = rng.uniform(16.0, 30.0)
        width = distance * 0.34
        x = rng.uniform(-width, width)
        z = rng.uniform(-0.3, 0.34) * distance * 0.42 + 0.6
        size = rng.uniform(0.03, 0.06)
        glow = film.material(colours[index % len(colours)], glow=rng.uniform(40.0, 110.0))
        film.box((x, distance, z), (x + size, distance + size, z + size), glow)


SCENES: dict[str, Callable[[Set, content.Backplate], None]] = {
    "sweep": _sweep,
    "spot": _spot,
    "stage": _stage,
    "window": _window,
    "leaves": _leaves,
    "ledge": _ledge,
    "terrazzo": _terrazzo,
    "table": _table,
    "table_dark": _table_dark,
    "marble": _marble,
    "lights": _lights,
}


def render_backplate(bpy: Any, spec: content.Backplate, path: Path) -> None:
    import numpy as np
    from build_environments import _render

    film = Set(bpy)
    SCENES[spec.scene](film, spec)
    scale = 2 if spec.scene in SMOOTH else 1
    raw = path.with_suffix(".exr")
    _render(bpy, film.scene, (SIZE[0] // scale, SIZE[1] // scale), SAMPLES, raw, "OPEN_EXR")
    image = bpy.data.images.load(str(raw), check_existing=False)
    image.scale(*SIZE)
    buffer = np.empty(SIZE[0] * SIZE[1] * image.channels, dtype=np.float32)
    image.pixels.foreach_get(buffer)
    # A little noise, or the soft gradients would show bands in an 8-bit picture.
    pixels = buffer.reshape(-1, image.channels)[:, :3].clip(0.0, 1.0)
    noise = np.random.default_rng(1).normal(0.0, 0.7 / 255.0, (len(pixels), 1))
    shown = np.where(pixels <= 0.0031308, pixels * 12.92, 1.055 * pixels ** (1 / 2.4) - 0.055)
    result = np.ones((len(pixels), 4), dtype=np.float32)
    result[:, :3] = (shown + noise).clip(0.0, 1.0)
    bpy.data.images.remove(image)
    picture = bpy.data.images.new("Backplate", *SIZE)
    picture.pixels.foreach_set(result.ravel())
    picture.filepath_raw = str(path)
    picture.file_format = "JPEG"
    picture.save(quality=JPEG_QUALITY)
    bpy.data.images.remove(picture)
    raw.unlink()


def crop_preview(bpy: Any, path: Path, target: Path) -> None:
    """The middle of the picture as a square thumbnail."""
    import numpy as np
    from build_environments import PREVIEW_SIZE

    image = bpy.data.images.load(str(path), check_existing=False)
    width, height = image.size
    buffer = np.empty(width * height * 4, dtype=np.float32)
    image.pixels.foreach_get(buffer)
    bpy.data.images.remove(image)
    left = (width - height) // 2
    square = buffer.reshape(height, width, 4)[:, left : left + height]
    block = height // PREVIEW_SIZE
    side = block * PREVIEW_SIZE
    small = square[:side, :side].reshape(PREVIEW_SIZE, block, PREVIEW_SIZE, block, 4)
    result = bpy.data.images.new("Preview", PREVIEW_SIZE, PREVIEW_SIZE)
    result.pixels.foreach_set(small.mean(axis=(1, 3)).ravel())
    result.filepath_raw = str(target)
    result.file_format = "PNG"
    result.save()
    bpy.data.images.remove(result)


def build(bpy: Any, output_dir: Path, thumbnails: Path) -> None:
    from build_environments import file_stem, mark_asset, set_preview
    from build_finish_types import clear_file, save_clean
    from plinth.core import catalog
    from plinth.ui import environment_rig as rig

    thumbnails.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        folder = Path(temporary)
        for spec in content.BACKPLATES:
            render_backplate(bpy, spec, folder / f"{file_stem(spec.name)}.jpg")
            print(f"[build_backplates] {spec.name}", flush=True)
        clear_file(bpy)
        scene = bpy.context.scene
        scene.render.resolution_x, scene.render.resolution_y = SIZE
        for spec in content.BACKPLATES:
            stem = file_stem(spec.name)
            crop_preview(bpy, folder / f"{stem}.jpg", thumbnails / f"{stem}.png")
            image = bpy.data.images.load(str(folder / f"{stem}.jpg"))
            image.pack()
            image.filepath_raw = f"//{image.name}"
            world = rig.new_environment(spec.name)
            rig.set_backplate_image(scene, world, image)
            world[catalog.KEY_ASSET_KIND] = catalog.KIND_BACKPLATE
            world.use_fake_user = True
            mark_asset(
                world,
                spec,
                catalog.BACKPLATE_UUIDS[spec.family],
                ("backplate", "background", spec.family.lower()),
            )
            set_preview(bpy, world, thumbnails / f"{stem}.png")
        for image in bpy.data.images:
            if image.packed_file is not None and not image.filepath_raw.startswith("//"):
                image.filepath_raw = f"//{image.name}"
        save_clean(bpy, output_dir / "backplates.blend")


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
