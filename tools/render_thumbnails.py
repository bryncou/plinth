# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Render Finish thumbnails on Plinth's own shader ball and store them as previews.

Run inside the pinned Blender::

    blender -b --factory-startup --python tools/render_thumbnails.py [-- options]

The shader ball is our own design: a UV sphere seated on a bevelled plinth with a neutral
floor, lit only by Blender's bundled CC0 studio HDRI. Every Finish is rendered at 256x256
with Cycles (denoised), written to ``addon/plinth/assets/thumbnails/<id>.png`` and stored as
the material's asset preview in ``finishes.blend``. The same scene renders the 12 finish
types and the extra check tiles for ``handback/img/STAGE-03/types_sheet.png``; the contact
sheets are composed by ``tools/make_finish_sheets.py``.
"""

from __future__ import annotations

import math
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _path in (str(ROOT / "addon"), str(Path(__file__).resolve().parent)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

BALL_RADIUS = 0.045
PLINTH_RADIUS = 0.058
PLINTH_HEIGHT = 0.020


def _cli_args() -> list[str]:
    raw = sys.argv
    return raw[raw.index("--") + 1 :] if "--" in raw else []


def _option(args: list[str], name: str, default: str | None = None) -> str | None:
    if name in args:
        index = args.index(name)
        if index + 1 < len(args):
            return args[index + 1]
    return default


def _smooth(mesh, *, sharp_angle: float | None = None) -> None:
    values = [True] * len(mesh.polygons)
    mesh.polygons.foreach_set("use_smooth", values)
    if sharp_angle is not None and hasattr(mesh, "set_sharp_from_angle"):
        mesh.set_sharp_from_angle(angle=sharp_angle)
    elif sharp_angle is not None:
        for polygon in mesh.polygons:
            polygon.use_smooth = True
    mesh.update()


def build_shader_ball_scene():
    """Create our own shader-ball scene and return ``(scene, ball_object)``."""
    import bmesh
    import bpy
    from mathutils import Vector

    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for collection in (bpy.data.meshes, bpy.data.cameras, bpy.data.lights, bpy.data.materials):
        for block in list(collection):
            collection.remove(block)
    scene = bpy.context.scene

    # Sphere: UV sphere with UVs so brushed metal has a real UV tangent.
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=96, v_segments=48, radius=BALL_RADIUS)
    mesh = bpy.data.meshes.new("Shader Ball")
    bm.to_mesh(mesh)
    bm.free()
    _smooth(mesh)
    ball = bpy.data.objects.new("Shader Ball", mesh)
    seam = 0.006
    ball.location = (0.0, 0.0, PLINTH_HEIGHT + BALL_RADIUS - seam)
    scene.collection.objects.link(ball)

    # Plinth: bevelled cylinder the sphere sits on.
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=96,
        radius1=PLINTH_RADIUS,
        radius2=PLINTH_RADIUS,
        depth=PLINTH_HEIGHT,
    )
    rim = [edge for edge in bm.edges if all(v.co.z > 0.0 for v in edge.verts)]
    bmesh.ops.bevel(bm, geom=rim, offset=0.003, segments=4, affect="EDGES")
    plinth_mesh = bpy.data.meshes.new("Shader Ball Plinth")
    bm.to_mesh(plinth_mesh)
    bm.free()
    _smooth(plinth_mesh, sharp_angle=math.radians(35.0))
    plinth = bpy.data.objects.new("Shader Ball Plinth", plinth_mesh)
    plinth.location = (0.0, 0.0, PLINTH_HEIGHT * 0.5)
    scene.collection.objects.link(plinth)
    plinth_material = bpy.data.materials.new("Shader Ball Plinth")
    plinth_material.use_nodes = True
    plinth_shader = plinth_material.node_tree.nodes.get("Principled BSDF")
    if plinth_shader is not None:
        plinth_shader.inputs["Base Color"].default_value = (0.055, 0.058, 0.065, 1.0)
        plinth_shader.inputs["Roughness"].default_value = 0.35
    plinth_mesh.materials.append(plinth_material)

    # Floor: neutral studio floor catching the shadow.
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=2.0)
    floor_mesh = bpy.data.meshes.new("Shader Ball Floor")
    bm.to_mesh(floor_mesh)
    bm.free()
    floor = bpy.data.objects.new("Shader Ball Floor", floor_mesh)
    floor.location = (0.0, 0.0, 0.0)
    scene.collection.objects.link(floor)
    floor_material = bpy.data.materials.new("Shader Ball Floor")
    floor_material.use_nodes = True
    floor_shader = floor_material.node_tree.nodes.get("Principled BSDF")
    if floor_shader is not None:
        floor_shader.inputs["Base Color"].default_value = (0.065, 0.068, 0.076, 1.0)
        floor_shader.inputs["Roughness"].default_value = 0.45
    floor_mesh.materials.append(floor_material)

    # Backdrop: vertical sweep so the ball sits against an even neutral grey.
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=2.0)
    backdrop_mesh = bpy.data.meshes.new("Shader Ball Backdrop")
    bm.to_mesh(backdrop_mesh)
    bm.free()
    backdrop = bpy.data.objects.new("Shader Ball Backdrop", backdrop_mesh)
    backdrop.location = (0.0, 1.2, 1.0)
    backdrop.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    scene.collection.objects.link(backdrop)
    backdrop_mesh.materials.append(floor_material)

    # Camera: 85 mm three-quarter product shot framing the ball and plinth.
    camera_data = bpy.data.cameras.new("Shader Ball Camera")
    camera_data.lens = 85.0
    camera = bpy.data.objects.new("Shader Ball Camera", camera_data)
    camera.location = (0.165, -0.258, 0.163)
    target = Vector((0.0, 0.0, 0.048))
    camera.rotation_euler = (target - camera.location).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(camera)
    scene.camera = camera

    # Lighting: Blender's bundled CC0 studio HDRI (never copied into the repo).
    world = bpy.data.worlds.new("Shader Ball Studio")
    world.use_nodes = True
    tree = world.node_tree
    background = tree.nodes.get("Background")
    if background is not None:
        hdri = bpy.utils.system_resource("DATAFILES")
        hdri_path = str(Path(str(hdri)) / "studiolights" / "world" / "studio.exr") if hdri else ""
        if hdri_path and Path(hdri_path).is_file():
            environment = tree.nodes.new("ShaderNodeTexEnvironment")
            environment.image = bpy.data.images.load(hdri_path, check_existing=True)
            # Packed so the saved fixture scene carries its own light and opens without
            # missing-file warnings in stock Blender on any machine.
            environment.image.pack()
            tree.links.new(environment.outputs["Color"], background.inputs["Color"])
        background.inputs["Strength"].default_value = 0.35
    scene.world = world

    # Soft box lights: key, fill and rim, sized like a small product-photo setup.
    def area_light(name, location, size, energy, color=(1.0, 0.98, 0.96)):
        light_data = bpy.data.lights.new(name, "AREA")
        light_data.shape = "DISK"
        light_data.size = size
        light_data.energy = energy
        light_data.color = color
        light = bpy.data.objects.new(name, light_data)
        light.location = location
        aim = Vector((0.0, 0.0, 0.045)) - Vector(location)
        light.rotation_euler = aim.to_track_quat("-Z", "Y").to_euler()
        scene.collection.objects.link(light)
        return light

    area_light("Shader Ball Key", (-0.42, -0.50, 0.55), 0.55, 24.0)
    area_light("Shader Ball Fill", (0.55, -0.40, 0.30), 0.80, 5.0, (0.94, 0.96, 1.0))
    area_light("Shader Ball Rim", (0.10, 0.55, 0.42), 0.35, 55.0)
    # Backlight behind the ball, hidden except for the Translucent backlit check tile.
    backlight = area_light(
        "Shader Ball Backlight", (0.0, 0.20, 0.07), 0.16, 28.0, (1.0, 0.94, 0.86)
    )
    backlight.hide_render = True
    backlight.hide_viewport = True

    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.seed = 0
    scene.cycles.use_animated_seed = False
    scene.cycles.transmission_bounces = 16
    scene.cycles.volume_bounces = 2
    scene.view_settings.view_transform = "Khronos PBR Neutral"
    scene.view_settings.look = "None"
    # The three soft boxes over-expose a bare studio by about 2.3 EV; the view exposure
    # brings the mid-grey plinth and floor back to a product-photo tone.
    scene.view_settings.exposure = -2.3
    scene.render.film_transparent = False
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.image_settings.compression = 60
    return scene, ball


def set_backlight(scene, enabled: bool) -> None:
    """Show or hide the backlight behind the shader ball for the backlit check tile."""
    light = scene.objects.get("Shader Ball Backlight")
    if light is None:
        raise RuntimeError("shader ball scene has no Shader Ball Backlight")
    light.hide_render = not enabled


def render_material(scene, ball, material, path: Path, *, size: int, samples: int) -> None:
    import bpy

    ball.data.materials.clear()
    ball.data.materials.append(material)
    scene.cycles.samples = int(samples)
    scene.render.resolution_x = int(size)
    scene.render.resolution_y = int(size)
    scene.render.filepath = str(path)
    result = bpy.ops.render.render(write_still=True)
    if result != {"FINISHED"} or not Path(path).is_file():
        raise RuntimeError(f"render failed for {material.name}: {result}")


def set_asset_preview(material, png_path: Path) -> tuple[int, int]:
    """Store a rendered PNG as the material's asset preview (standard ID preview data)."""
    import bpy

    image = bpy.data.images.load(str(png_path), check_existing=False)
    try:
        image.colorspace_settings.name = "Non-Color"
        width, height = int(image.size[0]), int(image.size[1])
        pixels = list(image.pixels)
    finally:
        bpy.data.images.remove(image)
    preview = material.preview_ensure()
    preview.image_size = (width, height)
    preview.image_pixels_float = pixels
    return width, height


def _type_tile_specs(core):
    """Return ``(label, FinishSpec)`` for every type plus the physical-sanity checks.

    Every finish type is rendered at its shipped defaults; only the explicit check
    tiles (Gloss 0, Gloss 100, Chrome, Brushed radial, Translucent backlit) vary a
    control or the lighting.
    """
    tiles: list[tuple[str, object]] = []
    for finish_type in core.FINISH_TYPES:
        spec = core.FinishSpec(
            id=f"type_{finish_type.name}",
            name=f"Type {finish_type.label}",
            category="Plastics",
            type=finish_type.name,
        )
        tiles.append((finish_type.label, spec))
    tiles.append(
        (
            "Plastic - Gloss 0 (matte)",
            core.FinishSpec(
                id="check_plastic_gloss0",
                name="Plastic Gloss 0",
                category="Plastics",
                type="plastic",
                params={"colour": (0.36, 0.37, 0.40), "gloss": 0.0},
            ),
        )
    )
    tiles.append(
        (
            "Plastic - Gloss 100",
            core.FinishSpec(
                id="check_plastic_gloss100",
                name="Plastic Gloss 100",
                category="Plastics",
                type="plastic",
                params={"colour": (0.36, 0.37, 0.40), "gloss": 100.0},
            ),
        )
    )
    tiles.append(
        (
            "Metal - Chrome (mirror)",
            core.FinishSpec(
                id="check_chrome",
                name="Chrome",
                category="Metals",
                type="metal",
                params={"preset": "chrome"},
            ),
        )
    )
    tiles.append(
        (
            "Brushed metal - radial",
            core.FinishSpec(
                id="check_brushed_radial",
                name="Brushed Radial",
                category="Metals",
                type="brushed_metal",
                params={"brush_direction": 1.0},
            ),
        )
    )
    tiles.append(
        (
            "Translucent backlit",
            core.FinishSpec(
                id="check_translucent_backlit",
                name="Translucent Backlit",
                category="Plastics",
                type="translucent",
            ),
        )
    )
    return tiles


def save_types_scene(scene, ball, materials, path: Path) -> dict:
    """Save the shader-ball scene with all 12 finish types on their own balls.

    The saved scene (``tests/compat/fixtures/finish_types_sheet.blend``) is the Stage 03
    "all types on the shader ball" scene: one ball per finish type, the same floor, soft
    boxes and studio HDRI, and Plinth project metadata. The compatibility tests open it in
    stock Blender and in Plinth to prove the two-way round trip.
    """
    import bpy
    from mathutils import Vector
    from plinth.ui import plinth_props

    template_mesh = ball.data.copy()
    for obj in list(scene.objects):
        if obj.name in {"Shader Ball", "Shader Ball Plinth", "Shader Ball Backlight"}:
            bpy.data.objects.remove(obj, do_unlink=True)
    # The fixture holds only the twelve type materials and the studio set: drop the library
    # materials appended for the thumbnail renders and their now-unused images/groups.
    keep_materials = {material.name for _label, material in materials}
    keep_materials.add("Shader Ball Floor")
    for material in list(bpy.data.materials):
        if material.name not in keep_materials:
            bpy.data.materials.remove(material)
    for mesh in list(bpy.data.meshes):
        if mesh.users == 0 and mesh != template_mesh:
            bpy.data.meshes.remove(mesh)
    for group in list(bpy.data.node_groups):
        if group.users == 0:
            bpy.data.node_groups.remove(group)
    for image in list(bpy.data.images):
        if image.users == 0:
            bpy.data.images.remove(image)
    for index, (label, material) in enumerate(materials):
        mesh = template_mesh.copy()
        mesh.name = f"Type Ball {label}"
        mesh.materials.clear()
        mesh.materials.append(material)
        obj = bpy.data.objects.new(f"Type Ball {label}", mesh)
        obj.location = (
            (index % 4) * 0.145 - 0.2175,
            (index // 4) * 0.145 - 0.145,
            BALL_RADIUS,
        )
        scene.collection.objects.link(obj)
    bpy.data.meshes.remove(template_mesh)
    camera = scene.camera
    camera.data.lens = 50.0
    camera.location = (0.0, -0.62, 0.36)
    camera.rotation_euler = (
        (Vector((0.0, 0.0, 0.05)) - camera.location).to_track_quat("-Z", "Y").to_euler()
    )
    scene.render.resolution_x = 384
    scene.render.resolution_y = 384
    scene.cycles.samples = 24
    scene.render.filepath = ""
    if not hasattr(bpy.types.Scene, "plinth"):
        # The tool imports the Plinth modules directly (no extension enabled), so the
        # Scene.plinth property group has to be registered before metadata can be written.
        plinth_props.register()
    plinth_props.ensure_scene_metadata(scene)
    path.parent.mkdir(parents=True, exist_ok=True)
    bpy.context.preferences.filepaths.save_version = 0
    result = bpy.ops.wm.save_as_mainfile(filepath=str(path), check_existing=False)
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not save {path}: {result}")
    return {"scene": str(path), "balls": len(materials)}


def main() -> int:
    import bpy
    import make_finish_sheets
    from plinth.core import finishes as core
    from plinth.ui import finish_builder

    args = _cli_args()
    preview_size = int(_option(args, "--preview-size", "256") or 256)
    tile_size = int(_option(args, "--tile-size", "512") or 512)
    preview_samples = int(_option(args, "--preview-samples", "32") or 32)
    tile_samples = int(_option(args, "--tile-samples", "48") or 48)
    thumbnails_dir = Path(
        _option(args, "--thumbnails-dir", str(ROOT / "addon" / "plinth" / "assets" / "thumbnails"))
        or ""
    )
    sheets_dir = Path(
        _option(args, "--sheets-dir", str(ROOT / "handback" / "img" / "STAGE-03")) or ""
    )
    only = _option(args, "--only", "")
    only_ids = {item.strip() for item in (only or "").split(",") if item.strip()}
    skip_sheets = "--skip-sheets" in args
    default_scene = ROOT / "tests" / "compat" / "fixtures" / "finish_types_sheet.blend"
    scene_option = _option(args, "--save-scene", str(default_scene))
    scene_path = Path(scene_option) if scene_option and "--skip-scene" not in args else None
    skip_previews_save = "--skip-previews" in args
    thumbnails_dir.mkdir(parents=True, exist_ok=True)
    sheets_dir.mkdir(parents=True, exist_ok=True)
    tiles_dir = Path(tempfile.mkdtemp(prefix="plinth-finish-tiles-"))

    library_path = finish_builder.finishes_library_path()
    if not library_path.is_file():
        raise RuntimeError(f"{library_path} is missing; run tools/build_finishes.py first")

    scene, ball = build_shader_ball_scene()
    with bpy.data.libraries.load(str(library_path), link=False) as (data_from, data_to):
        data_to.materials = list(data_from.materials)
    rendered: list[tuple[str, str, str]] = []
    for spec in core.FINISH_LIBRARY:
        if only_ids and spec.id not in only_ids:
            continue
        material = bpy.data.materials.get(spec.name)
        if material is None:
            raise RuntimeError(f"library material {spec.name!r} was not appended")
        output = thumbnails_dir / f"{spec.id}.png"
        render_material(
            scene, ball, material, output, size=preview_size, samples=preview_samples
        )
        rendered.append((spec.id, spec.name, str(output)))
        print(f"[render_thumbnails] {spec.id}: {output}", flush=True)

    tiles: list[tuple[str, str]] = []
    type_materials: list[tuple[str, object]] = []
    for label, spec in _type_tile_specs(core):
        material = finish_builder.create_finish_material(spec)
        if spec.id.startswith("type_"):
            # Only the twelve finish types go into the saved types-sheet fixture.
            type_materials.append((label, material))
        if skip_sheets:
            continue
        set_backlight(scene, spec.id == "check_translucent_backlit")
        tile_path = tiles_dir / f"{spec.id}.png"
        render_material(scene, ball, material, tile_path, size=tile_size, samples=tile_samples)
        tiles.append((label, str(tile_path)))
        print(f"[render_thumbnails] tile {spec.id}: {tile_path}", flush=True)
    set_backlight(scene, False)

    if not skip_sheets:
        types_info = make_finish_sheets.contact_sheet(
            tiles, sheets_dir / "types_sheet.png", columns=4, tile_size=tile_size
        )
        print(f"[render_thumbnails] types sheet {types_info}", flush=True)
        library_tiles: list[tuple[str, str]] = []
        for spec in core.FINISH_LIBRARY:
            thumb = thumbnails_dir / f"{spec.id}.png"
            if thumb.is_file():
                library_tiles.append((spec.name, str(thumb)))
        if library_tiles:
            library_info = make_finish_sheets.contact_sheet(
                library_tiles,
                sheets_dir / "library_sheet.png",
                columns=8,
                tile_size=preview_size,
                label_height=26,
            )
            print(f"[render_thumbnails] library sheet {library_info}", flush=True)

    if scene_path is not None and not skip_sheets:
        scene_info = save_types_scene(scene, ball, type_materials, scene_path)
        print(f"[render_thumbnails] types scene {scene_info}", flush=True)

    if not skip_previews_save:
        opened = bpy.ops.wm.open_mainfile(filepath=str(library_path))
        if opened != {"FINISHED"}:
            raise RuntimeError(f"could not reopen {library_path}: {opened}")
        stored = 0
        for spec in core.FINISH_LIBRARY:
            thumb = thumbnails_dir / f"{spec.id}.png"
            material = bpy.data.materials.get(spec.name)
            if material is None or not thumb.is_file():
                continue
            set_asset_preview(material, thumb)
            stored += 1
        bpy.context.preferences.filepaths.save_version = 0
        result = bpy.ops.wm.save_as_mainfile(filepath=str(library_path), check_existing=False)
        if result != {"FINISHED"}:
            raise RuntimeError(f"could not save previews into {library_path}: {result}")
        print(f"[render_thumbnails] stored {stored} asset previews in {library_path}", flush=True)
    print(f"[render_thumbnails] rendered {len(rendered)} thumbnails", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
