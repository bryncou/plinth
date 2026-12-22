# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Render Lighting preset thumbnails, the 6x3 product contact sheet and exposure metrics.

Run inside the pinned Blender::

    blender -b --factory-startup --python tools/render_lighting.py [-- options]

For every studio preset the tool applies the preset (through the same runtime code the
operator uses) to generated earbud-size (30 mm), speaker-size (200 mm) and chair-size (2 m)
products, renders each combination with Cycles, stores the design-size renders as the asset
previews in ``addon/plinth/assets/lighting.blend`` and composes the 6x3 contact sheet for
``handback/img/STAGE-05c/presets_sheet.png``. A JSON report of clipped-pixel percentages and
render times is written next to the sheet.
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _path in (str(ROOT / "addon"), str(Path(__file__).resolve().parent)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

PRODUCT_SIZES = {
    "earbud": (0.015, "30 mm earbud"),
    "speaker": (0.10, "200 mm speaker"),
    "chair": (1.0, "2 m chair"),
}


def _cli_args() -> list[str]:
    raw = sys.argv
    return raw[raw.index("--") + 1 :] if "--" in raw else []


def _option(args: list[str], name: str, default: str) -> str:
    if name in args:
        index = args.index(name)
        if index + 1 < len(args):
            return args[index + 1]
    return default


def _material(name: str, rgba, roughness: float, metallic: float = 0.0):
    import bpy

    material = bpy.data.materials.get(name)
    if material is None:
        material = bpy.data.materials.new(name)
    material.use_nodes = True
    principled = material.node_tree.nodes.get("Principled BSDF")
    if principled is not None:
        principled.inputs["Base Color"].default_value = (
            rgba[0],
            rgba[1],
            rgba[2],
            1.0,
        )
        principled.inputs["Roughness"].default_value = roughness
        principled.inputs["Metallic"].default_value = metallic
    return material


def _finish_mesh(obj, material) -> None:
    obj.data.materials.clear()
    obj.data.materials.append(material)
    for polygon in obj.data.polygons:
        polygon.use_smooth = True
    obj.data.update()


def build_product(scene, kind: str, *, half: float):
    """Generate a small product model whose longest dimension is ``2 * half`` metres."""
    import bmesh
    import bpy
    from mathutils import Matrix

    bm = bmesh.new()

    def add_geom(create, matrix, **kwargs):
        result = create(bm, **kwargs)
        verts = result["verts"] if isinstance(result, dict) else result
        bmesh.ops.transform(bm, matrix=matrix, verts=list(verts))

    unit = half / 0.1  # everything below is authored for a 200 mm product (half = 0.1)
    if kind == "earbud":
        add_geom(
            bmesh.ops.create_uvsphere,
            Matrix.Translation((0.0, 0.0, 0.055 * unit)) @ Matrix.Scale(unit, 4),
            u_segments=32,
            v_segments=16,
            radius=0.045,
        )
        add_geom(
            bmesh.ops.create_cone,
            Matrix.Translation((0.0, 0.0, 0.0)) @ Matrix.Scale(unit, 4),
            cap_ends=True,
            segments=24,
            radius1=0.018,
            radius2=0.022,
            depth=0.07,
        )
    elif kind == "speaker":
        add_geom(
            bmesh.ops.create_cone,
            Matrix.Translation((0.0, 0.0, 0.055 * unit)) @ Matrix.Scale(unit, 4),
            cap_ends=True,
            segments=48,
            radius1=0.075,
            radius2=0.075,
            depth=0.11,
        )
        add_geom(
            bmesh.ops.create_uvsphere,
            Matrix.Translation((0.0, -0.07 * unit, 0.055 * unit))
            @ Matrix.Diagonal((1.0, 0.35, 1.0, 1.0))
            @ Matrix.Scale(unit, 4),
            u_segments=32,
            v_segments=16,
            radius=0.06,
        )
    else:  # chair
        add_geom(
            bmesh.ops.create_cube,
            Matrix.Translation((0.0, 0.0, 0.47 * unit))
            @ Matrix.Diagonal((0.22, 0.22, 0.025, 1.0))
            @ Matrix.Scale(unit, 4),
            size=2.0,
        )
        add_geom(
            bmesh.ops.create_cube,
            Matrix.Translation((0.0, 0.21 * unit, 0.72 * unit))
            @ Matrix.Diagonal((0.22, 0.025, 0.24, 1.0))
            @ Matrix.Scale(unit, 4),
            size=2.0,
        )
        for x in (-1.0, 1.0):
            for y in (-1.0, 1.0):
                add_geom(
                    bmesh.ops.create_cone,
                    Matrix.Translation((x * 0.19 * unit, y * 0.19 * unit, 0.225 * unit))
                    @ Matrix.Scale(unit, 4),
                    cap_ends=True,
                    segments=16,
                    radius1=0.012,
                    radius2=0.012,
                    depth=0.45,
                )
    mesh = bpy.data.meshes.new(f"Product {kind}")
    bm.to_mesh(mesh)
    bm.free()
    # Normalise: exact longest dimension 2 * half, seated on z = 0.
    xs = [vertex.co.x for vertex in mesh.vertices]
    ys = [vertex.co.y for vertex in mesh.vertices]
    zs = [vertex.co.z for vertex in mesh.vertices]
    longest = max(max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs))
    factor = (2.0 * half) / max(longest, 1.0e-9)
    floor_z = min(zs)
    for vertex in mesh.vertices:
        vertex.co.x *= factor
        vertex.co.y *= factor
        vertex.co.z = (vertex.co.z - floor_z) * factor
    mesh.update()
    obj = bpy.data.objects.new(f"Product {kind}", mesh)
    scene.collection.objects.link(obj)
    material = (
        _material("Product Gloss", (0.55, 0.57, 0.60), 0.38)
        if kind == "earbud"
        else _material("Product Satin", (0.22, 0.24, 0.28), 0.30)
        if kind == "speaker"
        else _material("Product Chair", (0.38, 0.30, 0.22), 0.42)
    )
    _finish_mesh(obj, material)
    bpy.context.view_layer.update()
    return obj


def setup_camera(scene, centre, size: float) -> None:
    import bpy
    from mathutils import Vector

    camera_data = bpy.data.cameras.get("Studio Camera") or bpy.data.cameras.new("Studio Camera")
    camera_data.lens = 55.0
    camera_data.clip_start = max(size * 0.005, 0.0005)
    camera_data.clip_end = max(size * 200.0, 100.0)
    camera = bpy.data.objects.get("Studio Camera")
    if camera is None:
        camera = bpy.data.objects.new("Studio Camera", camera_data)
        scene.collection.objects.link(camera)
    direction = Vector((1.0, -1.25, 0.62)).normalized()
    distance = max(size, 1.0e-3) * 2.45
    camera.location = Vector(centre) + direction * distance
    camera.rotation_euler = (Vector(centre) - camera.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = camera


def render_scene(scene, path: Path, *, size: int, samples: int, device: str) -> float:
    import bpy

    scene.render.engine = "CYCLES"
    scene.cycles.samples = int(samples)
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    try:
        scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
        scene.cycles.denoising_prefilter = "ACCURATE"
    except Exception:  # noqa: BLE001
        pass
    scene.cycles.device = device
    scene.render.resolution_x = int(size)
    scene.render.resolution_y = int(size)
    scene.render.resolution_percentage = 100
    scene.render.image_settings.media_type = "IMAGE"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.filepath = str(path)
    started = time.monotonic()
    result = bpy.ops.render.render(write_still=True)
    elapsed = time.monotonic() - started
    if result != {"FINISHED"} or not Path(path).is_file():
        raise RuntimeError(f"render failed for {path}: {result}")
    return elapsed


def clipped_fraction(png_path: Path) -> float:
    """Fraction of opaque pixels whose brightest channel is at or above 254/255."""
    import bpy

    image = bpy.data.images.load(str(png_path), check_existing=False)
    try:
        width, height = int(image.size[0]), int(image.size[1])
        pixels = list(image.pixels)
    finally:
        bpy.data.images.remove(image)
    total = 0
    clipped = 0
    stride = width * height
    for index in range(0, min(len(pixels), stride * 4), 4):
        if pixels[index + 3] <= 0.01:
            continue
        total += 1
        if max(pixels[index], pixels[index + 1], pixels[index + 2]) >= 254.0 / 255.0:
            clipped += 1
    return (clipped / total) if total else 0.0


def background_stats(png_path: Path) -> dict[str, float]:
    """Measure the mean sRGB luminance and clipped fraction of the backdrop corners."""
    import bpy

    image = bpy.data.images.load(str(png_path), check_existing=False)
    try:
        width, height = int(image.size[0]), int(image.size[1])
        pixels = list(image.pixels)
    finally:
        bpy.data.images.remove(image)
    x_edge = max(1, int(width * 0.30))
    y_edge = max(1, int(height * 0.30))
    columns = list(range(0, x_edge)) + list(range(max(0, width - x_edge), width))
    top_luma = 0.0
    bottom_luma = 0.0
    total = 0
    clipped = 0
    for y in range(max(0, height - y_edge), height):
        row = y * width * 4
        for x in columns:
            offset = row + x * 4
            red, green, blue = pixels[offset], pixels[offset + 1], pixels[offset + 2]
            top_luma += 0.2126 * red + 0.7152 * green + 0.0722 * blue
            if max(red, green, blue) >= 254.0 / 255.0:
                clipped += 1
            total += 1
    for y in range(0, min(height, y_edge)):
        row = y * width * 4
        for x in columns:
            offset = row + x * 4
            bottom_luma += (
                0.2126 * pixels[offset]
                + 0.7152 * pixels[offset + 1]
                + 0.0722 * pixels[offset + 2]
            )
    return {
        "background_luma": round(top_luma / max(total, 1), 4),
        "background_bottom_luma": round(bottom_luma / max(total, 1), 4),
        "background_clipped_fraction": round(clipped / max(total, 1), 6),
    }


def set_collection_preview(collection, png_path: Path) -> tuple[int, int]:
    """Store a rendered PNG as the collection asset's preview (standard ID preview data)."""
    import bpy

    image = bpy.data.images.load(str(png_path), check_existing=False)
    try:
        image.colorspace_settings.name = "Non-Color"
        width, height = int(image.size[0]), int(image.size[1])
        pixels = list(image.pixels)
    finally:
        bpy.data.images.remove(image)
    preview = collection.preview_ensure()
    preview.image_size = (width, height)
    preview.image_pixels_float = pixels
    return width, height


def clear_products(scene) -> None:
    import bpy

    for obj in list(scene.objects):
        if getattr(obj, "type", "") == "MESH" and not obj.get("plinth_rig_object"):
            bpy.data.objects.remove(obj, do_unlink=True)
    for mesh in list(bpy.data.meshes):
        if mesh.users == 0:
            bpy.data.meshes.remove(mesh)


def main() -> int:
    import bpy
    import make_finish_sheets
    from plinth.core import lighting as core
    from plinth.ui import lighting_builder as builder

    args = _cli_args()
    tile_size = int(_option(args, "--tile-size", "384"))
    tile_samples = int(_option(args, "--tile-samples", "128"))
    device = _option(args, "--device", "CPU").upper()
    only = {item.strip() for item in _option(args, "--only", "").split(",") if item.strip()}
    thumbnails_dir = Path(
        _option(
            args,
            "--thumbnails-dir",
            str(ROOT / "addon" / "plinth" / "assets" / "thumbnails" / "lighting"),
        )
    )
    sheets_dir = Path(
        _option(args, "--sheets-dir", str(ROOT / "handback" / "img" / "STAGE-05c"))
    )
    thumbnails_dir.mkdir(parents=True, exist_ok=True)
    sheets_dir.mkdir(parents=True, exist_ok=True)
    tiles_dir = Path(tempfile.mkdtemp(prefix="plinth-lighting-tiles-"))
    tiles: list[tuple[str, str]] = []
    metrics: list[dict] = []

    for kind, (half, size_label) in PRODUCT_SIZES.items():
        for preset in core.PRESETS:
            if only and preset.id not in only:
                continue
            bpy.ops.wm.read_factory_settings(use_empty=True)
            scene = bpy.context.scene
            build_product(scene, kind, half=half)
            builder.apply_studio_preset(bpy.context, preset.id)
            bounds = builder.model_bounds(scene)
            setup_camera(scene, bounds["centre"], max(bounds["dims"]))
            if kind == "speaker":
                output = thumbnails_dir / f"{preset.id}.png"
            else:
                output = tiles_dir / f"{preset.id}_{kind}.png"
            elapsed = render_scene(
                scene, output, size=tile_size, samples=tile_samples, device=device
            )
            clipped = clipped_fraction(output)
            background = background_stats(output)
            metrics.append(
                {
                    "preset": preset.id,
                    "preset_name": preset.name,
                    "product": kind,
                    "size_label": size_label,
                    "bbox_dims_m": [round(value, 5) for value in bounds["dims"]],
                    "rig_scale": round(bounds["scale"], 4),
                    "clipped_fraction": round(clipped, 6),
                    "background_luma": background["background_luma"],
                    "background_bottom_luma": background["background_bottom_luma"],
                    "background_clipped_fraction": background["background_clipped_fraction"],
                    "seconds": round(elapsed, 2),
                    "device": device,
                }
            )
            tiles.append((f"{preset.name} · {size_label}", str(output)))
            print(
                f"[render_lighting] {preset.id} x {kind}: {elapsed:.2f}s, "
                f"clipped {clipped * 100.0:.3f}%",
                flush=True,
            )

    if tiles:
        sheet = make_finish_sheets.contact_sheet(
            tiles,
            sheets_dir / "presets_sheet.png",
            columns=len(PRODUCT_SIZES),
            tile_size=tile_size,
            label_height=28,
        )
        print(f"[render_lighting] sheet {sheet}", flush=True)
    report = {
        "device": device,
        "samples": tile_samples,
        "tile_size": tile_size,
        "denoiser": "OPENIMAGEDENOISE",
        "metrics": metrics,
    }
    (sheets_dir / "presets_metrics.json").write_text(
        json.dumps(report, indent=1, sort_keys=True), encoding="utf-8"
    )

    library_path = builder.lighting_library_path()
    if library_path.is_file() and "--no-previews" not in args and any(
        (thumbnails_dir / f"{preset.id}.png").is_file() for preset in core.PRESETS
    ):
        opened = bpy.ops.wm.open_mainfile(filepath=str(library_path))
        if opened != {"FINISHED"}:
            raise RuntimeError(f"could not reopen {library_path}: {opened}")
        stored = 0
        for preset in core.PRESETS:
            thumb = thumbnails_dir / f"{preset.id}.png"
            collection = bpy.data.collections.get(preset.collection_name)
            if collection is None or not thumb.is_file():
                continue
            set_collection_preview(collection, thumb)
            stored += 1
        bpy.context.preferences.filepaths.save_version = 0
        result = bpy.ops.wm.save_as_mainfile(filepath=str(library_path), check_existing=False)
        if result != {"FINISHED"}:
            raise RuntimeError(f"could not save previews into {library_path}: {result}")
        print(f"[render_lighting] stored {stored} previews in {library_path}", flush=True)
    print(
        f"[render_lighting] rendered {len(metrics)} images for {len(core.PRESETS)} presets",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
