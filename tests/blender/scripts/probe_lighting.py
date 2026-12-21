# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless probe for the Stage 05 Lighting studio.

Run as: blender -b --factory-startup --python probe_lighting.py -- <extension module>
Prints LIGHTING_PROBE_OK and a LIGHTING_METRICS json line on success; any failed assertion
exits non-zero.
"""

from __future__ import annotations

import importlib
import json
import math
import statistics
import struct
import sys
import tempfile
from pathlib import Path

import bpy

METRICS: dict = {}
MODULE = ""


def _args() -> list[str]:
    raw = sys.argv
    return raw[raw.index("--") + 1 :] if "--" in raw else []


def _close(value: float, expected: float, *, rel: float = 1e-4) -> None:
    assert abs(float(value) - float(expected)) <= max(abs(expected) * rel, 1e-12), (value, expected)


def _png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()[:24]
    assert data[:8] == b"\x89PNG\r\n\x1a\n", path
    return struct.unpack(">II", data[16:24])


def _reset() -> object:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    assert bpy.ops.preferences.addon_enable(module=MODULE) == {"FINISHED"}
    return bpy.context.scene


def _material(name: str, colour, roughness: float, metallic: float = 0.0):
    material = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    material.use_nodes = True
    principled = material.node_tree.nodes.get("Principled BSDF")
    if principled is not None:
        principled.inputs["Base Color"].default_value = (*colour, 1.0)
        principled.inputs["Roughness"].default_value = roughness
        principled.inputs["Metallic"].default_value = metallic
    return material


def _new_mesh_object(scene, name: str, bm, material) -> object:
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    for polygon in mesh.polygons:
        polygon.use_smooth = True
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    obj.data.materials.append(material)
    return obj


def _sphere(
    scene, radius: float = 0.1, *, segments: int = 48, rings: int = 24, rough: float = 0.25
):
    import bmesh

    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=segments, v_segments=rings, radius=radius)
    obj = _new_mesh_object(scene, "Sphere", bm, _material("Probe Gloss", (0.6, 0.62, 0.65), rough))
    obj.location = (0.0, 0.0, radius)
    bpy.context.view_layer.update()
    return obj


def _box(scene, size: float, *, rough: float = 0.4):
    import bmesh

    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=size)
    half = size * 0.5
    for vertex in bm.verts:
        vertex.co.z += half
    obj = _new_mesh_object(scene, "Box", bm, _material("Probe Satin", (0.35, 0.37, 0.4), rough))
    bpy.context.view_layer.update()
    return obj


def _camera(scene, centre, size: float, direction=(1.0, -1.25, 0.62)):
    from mathutils import Vector

    data = bpy.data.cameras.new("Probe Camera")
    data.lens = 55.0
    data.clip_start = max(size * 0.005, 0.0005)
    data.clip_end = max(size * 200.0, 100.0)
    camera = bpy.data.objects.new("Probe Camera", data)
    scene.collection.objects.link(camera)
    dir_vec = Vector(direction).normalized()
    camera.location = Vector(centre) + dir_vec * max(size, 1e-3) * 2.45
    camera.rotation_euler = (Vector(centre) - camera.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = camera
    bpy.context.view_layer.update()
    return camera


def _render_settings(scene, *, size: int, samples: int, compositing: bool = False) -> None:
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = int(samples)
    scene.cycles.use_denoising = False
    scene.cycles.use_animated_seed = False
    scene.cycles.seed = 0
    scene.render.use_compositing = bool(compositing)
    scene.render.resolution_x = int(size)
    scene.render.resolution_y = int(size)
    scene.render.resolution_percentage = 100
    scene.render.image_settings.media_type = "IMAGE"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"


def _render(
    scene, path: Path, *, size: int = 64, samples: int = 8, compositing: bool = False
) -> list[float]:
    _render_settings(scene, size=size, samples=samples, compositing=compositing)
    scene.render.filepath = str(path)
    result = bpy.ops.render.render(write_still=True)
    assert result == {"FINISHED"} and path.is_file(), f"render failed: {path}"
    image = bpy.data.images.load(str(path), check_existing=False)
    try:
        return list(image.pixels)
    finally:
        bpy.data.images.remove(image)


def _mean_abs_diff(first: list[float], second: list[float], channels: int = 3) -> float:
    total = 0.0
    count = 0
    for index in range(0, min(len(first), len(second)), 4):
        for channel in range(channels):
            total += abs(first[index + channel] - second[index + channel])
            count += 1
    return total / max(count, 1)


def _brightest_pixel(pixels: list[float], width: int, height: int):
    best = (-1.0, 0, 0)
    for index in range(width * height):
        offset = index * 4
        luminance = pixels[offset] + pixels[offset + 1] + pixels[offset + 2]
        if luminance > best[0]:
            best = (luminance, index % width, index // width)
    return best[1], best[2]


def _modules(module_name: str):
    core = importlib.import_module(f"{module_name}.core.lighting")
    highlight = importlib.import_module(f"{module_name}.core.highlight")
    builder = importlib.import_module(f"{module_name}.ui.lighting_builder")
    ops = importlib.import_module(f"{module_name}.ui.lighting_ops")
    inspector = importlib.import_module(f"{module_name}.ui.lighting_inspector")
    return core, highlight, builder, ops, inspector

def check_assets(module_name: str, core, builder) -> None:
    """Criterion: 6 collection assets in lighting.blend with catalogs, previews, thumbnails."""
    library = Path(builder.lighting_library_path())
    assert library.is_file(), library
    catalog_text = (library.parent / "blender_assets.cats.txt").read_text(encoding="utf-8")
    for line in core.catalog_lines():
        assert line in catalog_text, line
    bpy.ops.wm.open_mainfile(filepath=str(library))
    assert bpy.ops.preferences.addon_enable(module=module_name) == {"FINISHED"}
    previews = 0
    for preset in core.PRESETS:
        collection = bpy.data.collections.get(preset.collection_name)
        assert collection is not None, preset.collection_name
        assert collection.asset_data is not None, preset.collection_name
        assert collection.asset_data.catalog_id == core.catalog_uuid(preset.category), preset.id
        assert collection.asset_data.description == preset.description
        assert collection.get(core.KEY_PRESET_ID) == preset.id
        boxes = [
            obj for obj in collection.objects
            if getattr(obj, "type", "") == "LIGHT" and obj.get(core.KEY_SOFTBOX)
        ]
        assert 1 <= len(boxes) <= 4, (preset.id, len(boxes))
        grounds = [obj for obj in collection.objects if obj.get(core.KEY_GROUND)]
        assert len(grounds) == 1, (preset.id, len(grounds))
        preview = collection.preview
        if preview is not None and tuple(preview.image_size)[0] > 0:
            previews += 1
    assert previews == 6, f"only {previews} collection previews stored"
    thumbnails = [Path(builder.thumbnail_path(preset.id)) for preset in core.PRESETS]
    for preset, thumb in zip(core.PRESETS, thumbnails, strict=True):
        assert thumb.is_file(), thumb
        width, height = _png_size(thumb)
        assert width >= 128 and height >= 128, (preset.id, width, height)
    libraries = [lib.name for lib in bpy.context.preferences.filepaths.asset_libraries]
    library_dirs = {
        Path(bpy.path.abspath(lib.path)).resolve()
        for lib in bpy.context.preferences.filepaths.asset_libraries
    }
    # Stage 01b Step B: one Plinth asset library (the bundled assets/ folder, shown as
    # "Plinth Finishes") holds the finishes and the Lighting presets. A separate
    # "Plinth Lighting" entry would list the same folder twice in the Asset Browser.
    assert library.parent.resolve() in library_dirs, (libraries, sorted(map(str, library_dirs)))
    assert builder.ASSET_LIBRARY_NAME not in libraries, libraries
    METRICS["assets"] = {
        "presets": len(core.PRESETS),
        "collection_assets": len(core.PRESETS),
        "previews": previews,
        "thumbnails": len(thumbnails),
    }
    print("LIGHTING_ASSETS_OK", flush=True)


def _rig_snapshot(scene, core):
    boxes = sorted(
        (
            obj for obj in scene.objects
            if getattr(obj, "type", "") == "LIGHT" and obj.get(core.KEY_SOFTBOX)
        ),
        key=lambda obj: obj.name,
    )
    return {
        "boxes": boxes,
        "ground": bpy.data.objects.get("Ground"),
        "tree": bpy.data.node_groups.get("PLINTH LightMix"),
    }


def check_apply_scale_undo(core, builder) -> None:
    """Presets apply as native data, auto-scale and replace the rig in one undo step."""
    scene = _reset()
    _box(scene, 0.2)
    assert bpy.ops.plinth.apply_studio_preset(preset_id="clean_white") == {"FINISHED"}
    preset = core.preset("clean_white")
    snap = _rig_snapshot(scene, core)
    boxes = snap["boxes"]
    assert len(boxes) == len(preset.softboxes) == 3, len(boxes)
    for obj in boxes:
        assert obj.data.type == "AREA", obj.name
        assert obj.data.energy > 0.0
        assert obj.lightgroup in preset.groups, obj.lightgroup
        assert obj.get(core.KEY_PRESET_ID) == "clean_white"
        assert tuple(round(v, 6) for v in obj.scale) == (1.0, 1.0, 1.0)
    ground = snap["ground"]
    assert ground is not None and abs(ground.location.z) < 1e-6, ground
    assert ground.get(core.KEY_GROUND)
    layer_groups = [group.name for group in scene.view_layers[0].lightgroups]
    for group in preset.groups:
        assert group in layer_groups, (group, layer_groups)
    tree = snap["tree"]
    assert tree is not None and scene.compositing_node_group is tree
    assert scene.render.use_compositing is True
    assert scene.render.compositor_device == "CPU", scene.render.compositor_device
    link_names = {(link.from_socket.name, link.to_node.name) for link in tree.links}
    assert ("Combined_Key", "Add Fill") in link_names, link_names
    assert ("Result", "Keep alpha") in link_names, link_names
    assert ("Image", "Composite") in link_names, link_names
    writer = tree.nodes.get("LightMix passes")
    assert writer is not None and len(writer.file_output_items) == len(preset.groups)
    assert scene.view_settings.view_transform == "Khronos PBR Neutral"
    _close(scene.view_settings.exposure, preset.exposure_ev, rel=1e-6)
    assert scene.view_settings.use_white_balance
    _close(scene.view_settings.white_balance_temperature, 6500.0, rel=1e-4)
    world = scene.world
    assert world is not None and world.get(core.KEY_BACKDROP) and world.lightgroup == "Backdrop"
    assert world.node_tree.nodes.get("Backdrop HDRI").image.packed_file is not None

    measurements = {}
    for label, size in (("earbud", 0.03), ("chair", 2.0)):
        scene = _reset()
        _box(scene, size)
        assert bpy.ops.plinth.apply_studio_preset(preset_id="clean_white") == {"FINISHED"}
        bounds = builder.model_bounds(scene)
        snap = _rig_snapshot(scene, core)
        key = snap["boxes"][0]
        spec = preset.softbox(str(key.get(core.KEY_SOFTBOX_KEY)))
        offset = tuple(key.location[i] - bounds["centre"][i] for i in range(3))
        measurements[label] = {
            "scale": bounds["scale"],
            "energy": float(key.data.energy),
            "size_m": float(key.data.size),
            "offset": offset,
        }
        _close(bounds["scale"], size / 0.2, rel=1e-3)
        _close(key.data.energy, core.energy_from_ev(spec.brightness_ev, bounds["scale"]), rel=1e-4)
        _close(key.data.size, core.scaled_size_m(spec, bounds["scale"]), rel=1e-4)
        _close(
            snap["ground"].scale[0],
            core.ground_plane_size_m(bounds["dims"]) / core.ground_plane_design_size(),
            rel=1e-3,
        )
    ratio = 2.0 / 0.03
    for index in range(3):
        _close(
            measurements["chair"]["offset"][index],
            measurements["earbud"]["offset"][index] * ratio,
            rel=1e-2,
        )
    energy_ratio = measurements["chair"]["energy"] / measurements["earbud"]["energy"]
    _close(energy_ratio, ratio**2, rel=1e-2)
    METRICS["autoscale"] = {
        "earbud_scale": round(measurements["earbud"]["scale"], 4),
        "chair_scale": round(measurements["chair"]["scale"], 4),
        "distance_ratio": round(
            measurements["chair"]["offset"][0] / measurements["earbud"]["offset"][0], 2
        ),
        "energy_ratio": round(energy_ratio, 1),
        "expected_energy_ratio": round(ratio**2, 1),
    }

    scene = _reset()
    _box(scene, 0.2)
    assert bpy.ops.plinth.apply_studio_preset(preset_id="clean_white") == {"FINISHED"}
    bpy.ops.ed.undo_push(message="clean_white")
    object_count = len(scene.objects)
    assert bpy.ops.plinth.apply_studio_preset(preset_id="soft_grey") == {"FINISHED"}
    snap = _rig_snapshot(scene, core)
    assert len(snap["boxes"]) == len(core.preset("soft_grey").softboxes)
    assert all(obj.get(core.KEY_PRESET_ID) == "soft_grey" for obj in snap["boxes"])
    # The old rig is gone: only the new Softboxes, one Ground and the product remain.
    expected_count = len(core.preset("soft_grey").softboxes) + 2
    assert len(scene.objects) == expected_count, (len(scene.objects), expected_count)
    assert object_count == len(core.preset("clean_white").softboxes) + 2, object_count
    assert all(
        obj.get(core.KEY_PRESET_ID) in {None, "soft_grey"} for obj in scene.objects
    ), [obj.name for obj in scene.objects]
    rig_collections = [col for col in bpy.data.collections if col.get("plinth_rig_collection")]
    assert len(rig_collections) == 1, [col.name for col in rig_collections]
    operator_cls = bpy.types.PLINTH_OT_apply_studio_preset
    assert "UNDO" in operator_cls.bl_options, operator_cls.bl_options
    undo = "declared-undo"
    if not bpy.app.background:
        preferences = bpy.context.preferences.edit
        previous = preferences.use_global_undo
        preferences.use_global_undo = True
        try:
            undo_result = bpy.ops.ed.undo()
        finally:
            preferences.use_global_undo = previous
        assert undo_result == {"FINISHED"}, undo_result
        scene = bpy.context.scene
        snap = _rig_snapshot(scene, core)
        ids = {obj.get(core.KEY_PRESET_ID) for obj in snap["boxes"]}
        assert ids == {"clean_white"} and len(snap["boxes"]) == 3, ids
        undo = "restored-clean-white"
    METRICS["undo"] = undo


def check_preset_ground_once(core, builder) -> None:
    """Applying a studio preset twice never leaves a second Ground in the Outliner.

    The appended preset collection already holds its Ground; linking that same Ground into
    the scene root as well showed it twice (rig collection + scene root). Each apply must
    leave exactly one Ground object, linked into one scene collection (the rig collection).
    """
    scene = _reset()
    _box(scene, 0.2)
    for _attempt in range(2):
        assert bpy.ops.plinth.apply_studio_preset(preset_id="clean_white") == {"FINISHED"}
        grounds = [obj for obj in bpy.data.objects if obj.name.split(".")[0] == "Ground"]
        assert len(grounds) == 1, [obj.name for obj in grounds]
        ground = grounds[0]
        assert ground.get(core.KEY_GROUND) and ground.get(core.KEY_RIG_OBJECT)
        links = [collection.name for collection in ground.users_collection]
        scene_collections = [scene.collection, *scene.collection.children_recursive]
        in_scene = [name for name in links if name in {c.name for c in scene_collections}]
        assert in_scene == ["Clean white"], links
        assert ground.name not in scene.collection.objects, links
    # Switching preset replaces the rig: still one Ground, now only in the new collection.
    assert bpy.ops.plinth.apply_studio_preset(preset_id="soft_grey") == {"FINISHED"}
    grounds = [obj for obj in bpy.data.objects if obj.get(core.KEY_GROUND)]
    assert len(grounds) == 1, [obj.name for obj in grounds]
    links = [collection.name for collection in grounds[0].users_collection]
    assert links == ["Soft grey"], links
    assert grounds[0].name not in scene.collection.objects, links
    METRICS["preset_ground_once"] = {
        "ground_objects": 1,
        "clean_white_links": ["Clean white"],
        "soft_grey_links": ["Soft grey"],
    }
    print("LIGHTING_GROUND_ONCE_OK", flush=True)
    print("LIGHTING_APPLY_OK", flush=True)

def check_ground_alpha(core, builder) -> None:
    """Transparent ground: background alpha 0, shadow semi-transparent, object opaque."""
    scene = _reset()
    _sphere(scene, 0.1)
    assert bpy.ops.plinth.apply_studio_preset(preset_id="clean_white") == {"FINISHED"}
    builder.set_ground_control(scene, "transparent", value=1.0)
    builder.set_ground_control(scene, "shadow_strength", value=1.0)
    ground = bpy.data.objects.get("Ground")
    assert ground.is_shadow_catcher is True
    assert scene.render.film_transparent is True
    bounds = builder.model_bounds(scene)
    _camera(scene, bounds["centre"], max(bounds["dims"]))
    path = Path(tempfile.mkdtemp(prefix="plinth-ground-")) / "alpha.png"
    pixels = _render(scene, path, size=96, samples=32)
    width = height = 96
    def alpha(x: int, y: int) -> float:
        return pixels[(y * width + x) * 4 + 3]
    # The camera looks down, so the bottom corners hit the ground (and its soft
    # shadow); the background is the top of the frame, which must be fully transparent.
    corners = [alpha(0, height - 1), alpha(width - 1, height - 1)]
    assert all(value == 0.0 for value in corners), corners
    top_row_max = max(alpha(x, height - 1) for x in range(width))
    assert top_row_max == 0.0, top_row_max
    semi = sum(
        1
        for index in range(width * height)
        if 0.02 < pixels[index * 4 + 3] < 0.98
    )
    opaque = sum(1 for index in range(width * height) if pixels[index * 4 + 3] >= 0.98)
    transparent = sum(1 for index in range(width * height) if pixels[index * 4 + 3] <= 0.02)
    assert semi > 30, f"no semi-transparent shadow pixels (semi={semi}, opaque={opaque})"
    assert opaque > 20, f"object not opaque (opaque={opaque})"
    assert transparent > width * height * 0.3, f"background not transparent ({transparent})"
    METRICS["ground_alpha"] = {
        "transparent_pixels": transparent,
        "semi_transparent_shadow_pixels": semi,
        "opaque_pixels": opaque,
        "corner_alpha": corners,
    }
    builder.set_ground_control(scene, "transparent", value=0.0)
    assert ground.is_shadow_catcher is False
    assert scene.render.film_transparent is False
    assert ground.data.materials and ground.data.materials[0] is not None
    print("LIGHTING_GROUND_OK", flush=True)


def check_lightmix(core, builder) -> None:
    """Compositor re-mix matches a render; changing one EV only changes that pass."""
    scene = _reset()
    _sphere(scene, 0.1)
    assert bpy.ops.plinth.apply_studio_preset(preset_id="clean_white") == {"FINISHED"}
    bounds = builder.model_bounds(scene)
    _camera(scene, bounds["centre"], max(bounds["dims"]))
    first_dir = Path(tempfile.mkdtemp(prefix="plinth-lightmix-a-"))
    second_dir = Path(tempfile.mkdtemp(prefix="plinth-lightmix-b-"))
    tree = bpy.data.node_groups["PLINTH LightMix"]
    writer = tree.nodes["LightMix passes"]
    writer.directory = str(first_dir)
    composite = _render(scene, first_dir / "composite.png", size=80, samples=16, compositing=True)
    direct = _render(scene, first_dir / "direct.png", size=80, samples=16)
    mean_error = _mean_abs_diff(composite, direct)
    assert mean_error <= 0.01, f"compositor re-mix error {mean_error:.4f} exceeds 1%"
    first_files = sorted(path.name for path in first_dir.glob("lightmix_*.exr"))
    assert len(first_files) == len(core.preset("clean_white").groups), first_files
    fill = bpy.data.objects["Softbox Fill"]
    old_ev = builder.softbox_ev(fill)
    changed_ev = bpy.ops.plinth.light_set_control(light=fill.name, key="ev", value=old_ev - 1.0)
    assert changed_ev == {"FINISHED"}
    _close(builder.softbox_ev(fill), old_ev - 1.0, rel=1e-4)
    writer.directory = str(second_dir)
    changed = _render(scene, second_dir / "composite.png", size=80, samples=16, compositing=True)
    second_files = sorted(path.name for path in second_dir.glob("lightmix_*.exr"))
    assert first_files == second_files, (first_files, second_files)
    pass_diffs = {}
    pass_ratios = {}
    for name in first_files:
        means = []
        for directory in (first_dir, second_dir):
            image = bpy.data.images.load(str(directory / name), check_existing=False)
            try:
                pixels = list(image.pixels)
            finally:
                bpy.data.images.remove(image)
            means.append(pixels)
        first_px, second_px = means
        pass_diffs[name] = round(_mean_abs_diff(first_px, second_px, channels=4), 6)
        first_mean = sum(first_px[index] for index in range(0, len(first_px), 4))
        first_mean /= max(len(first_px) // 4, 1)
        second_mean = sum(second_px[index] for index in range(0, len(second_px), 4))
        second_mean /= max(len(second_px) // 4, 1)
        assert first_mean > 1e-6, (name, first_mean)
        pass_ratios[name] = round(second_mean / first_mean, 4)
    fill_name = next(name for name in pass_ratios if "Fill" in name)
    _close(pass_ratios[fill_name], 0.5, rel=0.05)
    for name, ratio in pass_ratios.items():
        if name != fill_name:
            _close(ratio, 1.0, rel=0.03)
    assert pass_diffs[fill_name] > max(
        value for name, value in pass_diffs.items() if name != fill_name
    ) * 2.0, pass_diffs
    changed_error = _mean_abs_diff(changed, composite)
    assert changed_error > 0.005, changed_error
    METRICS["lightmix"] = {
        "remix_mean_error": round(mean_error, 6),
        "pass_files": first_files,
        "pass_mean_abs_diff": pass_diffs,
        "pass_mean_ratios_after_fill_minus_1ev": pass_ratios,
    }
    assert bpy.ops.plinth.lightmix_set_gain(group="Fill", ev_delta=1.0) == {"FINISHED"}
    gain_node = tree.nodes.get("Gain Fill")
    assert gain_node is not None, [node.name for node in tree.nodes]
    print("LIGHTING_LIGHTMIX_OK", flush=True)


def _srgb_encode(value: float) -> float:
    value = max(0.0, min(1.0, float(value)))
    if value <= 0.0031308:
        return value * 12.92
    return 1.055 * (value ** (1.0 / 2.4)) - 0.055


def _pixel_at(pixels: list[float], width: int, x: int, y: int) -> tuple[float, float, float]:
    offset = (y * width + x) * 4
    return pixels[offset], pixels[offset + 1], pixels[offset + 2]


def check_camera_backdrop(core, builder) -> None:
    """The camera sees the preset's designed backdrop, never the backdrop HDRI directly."""
    results = {}
    for preset in core.PRESETS:
        scene = _reset()
        assert bpy.ops.plinth.apply_studio_preset(preset_id=preset.id) == {"FINISHED"}
        world = scene.world
        nodes = world.node_tree.nodes
        for name in (
            "Backdrop HDRI",
            "Backdrop Background",
            "Designed Backdrop",
            "Camera Backdrop Mix",
            "Camera Ray",
        ):
            assert name in nodes, (preset.id, name, [node.name for node in nodes])
        links = {
            (link.from_node.name, link.from_socket.name, link.to_node.name, link.to_socket.name)
            for link in world.node_tree.links
        }
        assert ("Camera Ray", "Is Camera Ray", "Camera Backdrop Mix", "Factor") in links, links
        assert ("Designed Backdrop", "Background", "Camera Backdrop Mix", "Shader") in links
        assert ("Backdrop Background", "Background", "Camera Backdrop Mix", "Shader") in links
        assert ("Backdrop HDRI", "Color", "Backdrop Background", "Color") in links, links
        assert nodes["Backdrop HDRI"].image.packed_file is not None
        # Hide every scene object: only the world contributes to the image.
        for obj in scene.objects:
            if obj.type in {"LIGHT", "MESH"}:
                obj.hide_render = True
        _camera(scene, (0.0, 0.0, 0.0), 0.2)
        view = scene.view_settings
        view.view_transform = "Standard"
        view.look = "None"
        view.exposure = 0.0
        view.use_white_balance = False
        work_dir = Path(tempfile.mkdtemp(prefix="plinth-backdrop-"))
        size = 24
        baseline = _render(scene, work_dir / f"{preset.id}_a.png", size=size, samples=4)
        # The HDRI is for lighting/reflections only: turning it off or way up must
        # not change a single camera pixel.
        hdri = nodes["Backdrop Background"].inputs["Strength"]
        original_strength = float(hdri.default_value)
        hdri.default_value = 0.0
        dark = _render(scene, work_dir / f"{preset.id}_b.png", size=size, samples=4)
        hdri.default_value = max(original_strength * 50.0, 10.0)
        bright = _render(scene, work_dir / f"{preset.id}_c.png", size=size, samples=4)
        hdri.default_value = original_strength
        max_difference = max(abs(a - b) for a, b in zip(baseline, dark, strict=True))
        max_difference = max(
            max_difference, max(abs(a - b) for a, b in zip(baseline, bright, strict=True))
        )
        assert max_difference <= 1.0e-4, (preset.id, max_difference)
        # Camera pixels match the designed backdrop colour / gradient.
        if preset.camera_backdrop_top is None:
            expected = tuple(_srgb_encode(c) for c in preset.camera_backdrop_colour)
            worst = 0.0
            for x, y in (
                (size // 2, size // 2),
                (1, 1),
                (size - 2, size - 2),
                (2, size - 3),
                (size - 3, 2),
            ):
                pixel = _pixel_at(baseline, size, x, y)
                worst = max(worst, max(abs(pixel[i] - expected[i]) for i in range(3)))
            assert worst <= 0.03, (preset.id, worst, expected)
            results[preset.id] = {"kind": "solid", "max_srgb_error": round(worst, 4)}
        else:
            worst = 0.0
            for y in (0, size - 1):
                fraction = (y + 0.5) / size
                expected = tuple(
                    _srgb_encode(
                        preset.camera_backdrop_colour[i]
                        + (
                            preset.camera_backdrop_top[i]
                            - preset.camera_backdrop_colour[i]
                        )
                        * fraction
                    )
                    for i in range(3)
                )
                pixel = _pixel_at(baseline, size, size // 2, y)
                worst = max(worst, max(abs(pixel[i] - expected[i]) for i in range(3)))
            assert worst <= 0.06, (preset.id, worst)
            bottom = _pixel_at(baseline, size, size // 2, 0)
            top = _pixel_at(baseline, size, size // 2, size - 1)
            bottom_luma = sum(bottom) / 3.0
            top_luma = sum(top) / 3.0
            assert bottom_luma - top_luma > 0.30, (preset.id, bottom_luma, top_luma)
            results[preset.id] = {
                "kind": "gradient",
                "max_srgb_error": round(worst, 4),
                "bottom_luma": round(bottom_luma, 4),
                "top_luma": round(top_luma, 4),
            }
        print(f"LIGHTING_BACKDROP_OK {preset.id}", flush=True)
    METRICS["camera_backdrop"] = results
    print("LIGHTING_BACKDROP_ALL_OK", flush=True)


def _corner_luma(pixels: list[float], size: int, *, bottom: bool = False) -> float:
    """Mean luminance of the left/right background corners (sRGB pixels).

    The outer 15 % strips stay clear of the 0.2 m cube product in the framing.
    """
    edge = max(1, int(size * 0.15))
    rows = range(0, edge) if bottom else range(size - edge, size)
    columns = list(range(0, edge)) + list(range(size - edge, size))
    total = 0.0
    count = 0
    for y in rows:
        for x in columns:
            red, green, blue = _pixel_at(pixels, size, x, y)
            total += 0.2126 * red + 0.7152 * green + 0.0722 * blue
            count += 1
    return total / max(count, 1)


def check_preset_looks(core, builder) -> None:
    """Dark dramatic is near-black, High-key is near-white, and the looks are distinct."""
    looks = {}
    for preset in core.PRESETS:
        scene = _reset()
        _box(scene, 0.2)
        assert bpy.ops.plinth.apply_studio_preset(preset_id=preset.id) == {"FINISHED"}
        bounds = builder.model_bounds(scene)
        _camera(scene, bounds["centre"], max(bounds["dims"]))
        work_dir = Path(tempfile.mkdtemp(prefix="plinth-look-"))
        size = 96
        pixels = _render(scene, work_dir / f"{preset.id}.png", size=size, samples=24)
        top = _corner_luma(pixels, size)
        bottom = _corner_luma(pixels, size, bottom=True)
        looks[preset.id] = {
            "background_top_luma": round(top, 4),
            "background_bottom_luma": round(bottom, 4),
        }
        print(
            f"LIGHTING_LOOK {preset.id} top={top:.3f} bottom={bottom:.3f}",
            flush=True,
        )
    assert looks["dark_dramatic"]["background_top_luma"] < 0.10, looks["dark_dramatic"]
    assert looks["high_key_ecommerce"]["background_top_luma"] > 0.88, looks[
        "high_key_ecommerce"
    ]
    assert looks["clean_white"]["background_top_luma"] > 0.70, looks["clean_white"]
    assert (
        looks["clean_white"]["background_top_luma"]
        < looks["high_key_ecommerce"]["background_top_luma"]
    ), looks
    assert 0.30 < looks["soft_grey"]["background_top_luma"] < 0.70, looks["soft_grey"]
    gradient = looks["gradient_sweep"]
    assert (
        gradient["background_bottom_luma"] - gradient["background_top_luma"] > 0.15
    ), gradient
    assert looks["glossy_product"]["background_top_luma"] < 0.10, looks["glossy_product"]
    METRICS["preset_looks"] = looks
    print("LIGHTING_LOOKS_OK", flush=True)


def check_ground_geometry(core, builder) -> None:
    """The script-generated cyclorama is the Ground for the four sweep presets."""
    geometry = {}
    for preset in core.PRESETS:
        scene = _reset()
        _box(scene, 0.2)
        assert bpy.ops.plinth.apply_studio_preset(preset_id=preset.id) == {"FINISHED"}
        ground = bpy.data.objects["Ground"]
        expected = "Cyclorama" if preset.ground.cyclorama else "Ground Plane"
        assert ground.data.name.startswith(expected), (preset.id, ground.data.name)
        if preset.ground.cyclorama:
            assert len(ground.data.polygons) > 800, (preset.id, len(ground.data.polygons))
            max_z = max(vertex.co.z for vertex in ground.data.vertices)
            assert max_z > 0.8, (preset.id, max_z)
            assert all(polygon.use_smooth for polygon in ground.data.polygons), preset.id
            assert abs(ground.scale[0] - ground.scale[2]) < 1.0e-6, (preset.id, ground.scale[:])
            assert ground.scale[2] > 0.5, (preset.id, ground.scale[:])
            gradient_nodes = [
                node
                for node in ground.data.materials[0].node_tree.nodes
                if node.name == "Ground Gradient"
            ]
            assert bool(gradient_nodes) == (preset.ground.gradient_colours is not None), preset.id
        else:
            assert len(ground.data.polygons) == 1, (preset.id, len(ground.data.polygons))
        boxes = builder.softbox_objects(scene)
        assert boxes and all(box.visible_camera is False for box in boxes), preset.id
        geometry[preset.id] = {
            "mesh": ground.data.name,
            "polygons": len(ground.data.polygons),
            "scale": [round(value, 4) for value in ground.scale[:]],
        }
    METRICS["ground_geometry"] = geometry
    print("LIGHTING_CYCLORAMA_OK", flush=True)


def check_tone_and_inspector(core, builder, inspector) -> None:
    """Exposure/white balance/view transform operators and Lights/Scene Inspector."""
    scene = _reset()
    _sphere(scene, 0.1)
    assert bpy.ops.plinth.apply_studio_preset(preset_id="soft_grey") == {"FINISHED"}
    assert scene.view_settings.view_transform == "Khronos PBR Neutral"
    assert bpy.ops.plinth.scene_set_control(key="exposure", value=-1.25) == {"FINISHED"}
    _close(scene.view_settings.exposure, -1.25, rel=1e-6)
    assert bpy.ops.plinth.scene_set_control(key="exposure", value=99.0) == {"FINISHED"}
    _close(scene.view_settings.exposure, core.EXPOSURE_MAX, rel=1e-6)
    result = bpy.ops.plinth.scene_set_control(key="white_balance_kelvin", value=3200.0)
    assert result == {"FINISHED"}
    _close(scene.view_settings.white_balance_temperature, 3200.0, rel=1e-5)
    assert bpy.ops.plinth.scene_set_control(key="view_transform", choice="AgX") == {"FINISHED"}
    assert scene.view_settings.view_transform == "AgX"
    result = bpy.ops.plinth.scene_set_control(key="view_transform", choice="Khronos PBR Neutral")
    assert result == {"FINISHED"}
    context = bpy.context
    softbox = builder.softbox_objects(scene)[0]
    model = inspector.build_model(context, softbox)
    assert model.section == "Lights", model.section
    keys = [control.key for control in model.controls]
    name = softbox.name
    for suffix in ("ev", "size", "kelvin", "spread", "reflections_only"):
        assert f"light:{name}:{suffix}" in keys, (suffix, keys)
    ev_sliders = [key for key in keys if key.startswith("light:") and key.endswith(":ev")]
    toggles = [key for key in keys if key.startswith("light:") and key.endswith(":on")]
    assert len(ev_sliders) == len(builder.softbox_objects(scene)), ev_sliders
    assert len(toggles) == len(builder.softbox_objects(scene)), toggles
    assert "backdrop:ev" in keys and "backdrop:on" in keys, keys
    other = builder.softbox_objects(scene)[1]
    first_energy = float(softbox.data.energy)
    energy_before = float(other.data.energy)
    new_ev = builder.softbox_ev(other) + 0.5
    assert inspector.apply_key(context, f"light:{other.name}:ev", value=new_ev)
    _close(float(other.data.energy), energy_before * 2**0.5, rel=1e-3)
    _close(float(softbox.data.energy), first_energy, rel=1e-6)
    size_before = float(softbox.data.size)
    assert inspector.apply_key(context, f"light:{name}:size", value=size_before * 1000.0 * 1.25)
    _close(float(softbox.data.size), size_before * 1.25, rel=1e-4)
    assert inspector.apply_key(context, f"light:{name}:kelvin", value=5000.0)
    _close(softbox.data.temperature, 5000.0, rel=1e-5)
    assert inspector.apply_key(context, f"light:{name}:spread", value=90.0)
    _close(math.degrees(softbox.data.spread), 90.0, rel=1e-3)
    assert inspector.apply_key(context, f"light:{name}:reflections_only", value=1.0)
    assert softbox.visible_camera is False
    assert inspector.apply_key(context, f"light:{name}:on", value=0.0)
    assert softbox.hide_render is True
    assert inspector.apply_key(context, f"light:{name}:on", value=1.0)
    assert softbox.hide_render is False
    labels = [control.label for control in model.controls]
    for expected in ("Brightness", "Size", "Kelvin", "Spread", "Reflections only"):
        assert expected in labels, (expected, labels)
    lightmix_labels = [
        control.label
        for control in model.controls
        if control.key.startswith("light:") and control.key.endswith(":ev")
    ]
    assert len(lightmix_labels) == len(builder.softbox_objects(scene)), lightmix_labels
    other_groups = {
        str(obj.get(core.KEY_GROUP))
        for obj in builder.softbox_objects(scene)
        if obj.name != name
    }
    assert set(lightmix_labels) == other_groups | {"Brightness"}, (lightmix_labels, other_groups)
    assert "Backdrop" in labels, labels
    scene_model = inspector.build_model(context, None)
    assert scene_model.section == "Scene / Output", scene_model.section
    scene_ev_labels = [
        control.label
        for control in scene_model.controls
        if control.key.startswith("light:") and control.key.endswith(":ev")
    ]
    assert set(scene_ev_labels) == {"Key", "Fill", "Rim", "Back"}, scene_ev_labels
    scene_keys = [control.key for control in scene_model.controls]
    for key in ("exposure", "white_balance_kelvin", "view_transform", "ground:shadows",
                "ground:shadow_strength", "ground:reflections", "ground:roughness",
                "ground:transparent", "ground:colour", "backdrop:ev", "backdrop:on"):
        assert key in scene_keys, (key, scene_keys)
    assert inspector.apply_key(context, "ground:reflections", value=60.0)
    ground = builder.ground_spec_from_object(bpy.data.objects["Ground"])
    _close(ground.reflections, 0.6, rel=1e-4)
    assert inspector.apply_key(context, "ground:shadow_strength", value=0.4)
    ground = builder.ground_spec_from_object(bpy.data.objects["Ground"])
    _close(ground.shadow_strength, 0.4, rel=1e-4)
    assert inspector.apply_key(context, "ground:colour", choice="808080")
    ground = builder.ground_spec_from_object(bpy.data.objects["Ground"])
    assert abs(ground.colour[0] - 0.5 * 0.5) < 0.05 or ground.colour[0] < 0.3, ground.colour
    assert inspector.apply_key(context, "backdrop:ev", value=2.0)
    world = scene.world
    strength = world.node_tree.nodes["Backdrop Background"].inputs["Strength"].default_value
    _close(strength, 4.0, rel=1e-3)
    assert inspector.apply_key(context, "backdrop:on", value=0.0)
    assert builder.backdrop_on(scene) is False
    assert inspector.apply_key(context, "backdrop:on", value=1.0)
    assert builder.backdrop_on(scene) is True
    METRICS["tone"] = {"view_transforms": list(core.VIEW_TRANSFORMS)}
    print("LIGHTING_TONE_INSPECTOR_OK", flush=True)

def _view_half(scene, camera, width: int, height: int) -> float:
    """Half extent of the view plane at unit distance for the square render."""
    del width, height  # every probe render is square, so the sensor fit is trivial
    sensor = float(camera.data.sensor_width)
    lens = float(camera.data.lens)
    return sensor * 0.5 / lens


def _camera_ray(camera, x: float, y: float, width: int, height: int):
    from mathutils import Vector

    half = _view_half(bpy.context.scene, camera, width, height)
    aspect = width / height
    local = Vector(
        (
            ((x + 0.5) / width - 0.5) * 2.0 * half * aspect,
            ((y + 0.5) / height - 0.5) * 2.0 * half,
            -1.0,
        )
    ).normalized()
    matrix = camera.matrix_world
    origin = matrix.translation.copy()
    direction = (matrix.to_3x3() @ local).normalized()
    return origin, direction


def _project(camera, point, width: int, height: int) -> tuple[float, float]:
    from mathutils import Vector

    half = _view_half(bpy.context.scene, camera, width, height)
    aspect = width / height
    local = camera.matrix_world.inverted() @ Vector(point)
    depth = -local.z
    ndc_x = (local.x / depth) / (2.0 * half * aspect) + 0.5
    ndc_y = (local.y / depth) / (2.0 * half) + 0.5
    return ndc_x * width - 0.5, ndc_y * height - 0.5


def _visible_points(
    context, camera, builder, highlight, count: int, size: int = 160, inner: float = 0.45
):
    """Pick ``count`` deterministic visible pixels well inside the model's silhouette.

    Central points keep the mirrored Softbox reflection away from the horizon so the
    rendered highlight blob is not clipped by the silhouette or the frame edge.
    """
    frame = size * 2
    candidates = []
    for gy in range(frame * 2):
        for gx in range(frame * 2):
            if (gx * 7 + gy * 13) % 23 != 0:
                continue
            origin, direction = _camera_ray(camera, gx * 0.5, gy * 0.5, frame, frame)
            hit = builder.raycast_model(context, origin, direction)
            if hit is not None:
                candidates.append((gx * 0.5, gy * 0.5))
    assert candidates, "model is not visible from the probe camera"
    xs = [point[0] for point in candidates]
    ys = [point[1] for point in candidates]
    centre_x = (min(xs) + max(xs)) * 0.5
    centre_y = (min(ys) + max(ys)) * 0.5
    half_x = (max(xs) - min(xs)) * 0.5 * inner
    half_y = (max(ys) - min(ys)) * 0.5 * inner
    inner_points = [
        point for point in candidates
        if abs(point[0] - centre_x) <= half_x and abs(point[1] - centre_y) <= half_y
    ]
    assert len(inner_points) >= count, len(inner_points)
    step = len(inner_points) / float(count)
    scale = size / float(frame)
    return [
        (inner_points[int(index * step)][0] * scale, inner_points[int(index * step)][1] * scale)
        for index in range(count)
    ]


def _prepare_specular_only(scene, builder, product, keep_light):
    """Mirror metal product, no ground/world/other lights: only the placed highlight shows."""
    material = _material("Probe Mirror", (0.9, 0.9, 0.9), 0.02, metallic=1.0)
    product.data.materials.clear()
    product.data.materials.append(material)
    ground = bpy.data.objects.get("Ground")
    if ground is not None:
        ground.hide_render = True
    if scene.world is not None:
        scene.world.node_tree.nodes["Backdrop Background"].inputs["Strength"].default_value = 0.0
        designed = scene.world.node_tree.nodes.get("Designed Backdrop")
        if designed is not None:
            designed.inputs["Strength"].default_value = 0.0
    for softbox in builder.softbox_objects(scene):
        if softbox is not keep_light:
            softbox.hide_render = True
        else:
            softbox.hide_render = False
            softbox.visible_camera = False
    scene.render.use_compositing = False


def _peak_centroid(pixels: list[float], size: int) -> tuple[float, float]:
    luminances = []
    maximum = 0.0
    for index in range(size * size):
        offset = index * 4
        value = 0.2126 * pixels[offset] + 0.7152 * pixels[offset + 1] + 0.0722 * pixels[offset + 2]
        luminances.append(value)
        maximum = max(maximum, value)
    assert maximum > 0.05, f"no highlight visible in specular-only render (max={maximum})"
    threshold = maximum * 0.35
    weight = 0.0
    sum_x = 0.0
    sum_y = 0.0
    for index, value in enumerate(luminances):
        if value >= threshold:
            weight += value
            sum_x += (index % size) * value
            sum_y += (index // size) * value
    return sum_x / weight, sum_y / weight

def _oriented(core_highlight, normal, origin, point):
    return core_highlight.orient_normal(tuple(normal), tuple(origin), tuple(point))


def _mirror_point(point, normal, position):
    from mathutils import Vector

    p = Vector(point)
    n = Vector(normal)
    w = Vector(position) - p
    return tuple(p + (w - 2.0 * w.dot(n) * n))


def _park_light(light, camera):
    """Start each placement from the same distance so clicks do not creep inwards."""
    light.location = camera.matrix_world.translation.copy()
    bpy.context.view_layer.update()


def _analytic_errors(
    context, scene, camera, builder, core_highlight, points, size, *, interpolate=True
):
    errors = []
    light = builder.softbox_objects(scene)[0]
    for x, y in points:
        origin, direction = _camera_ray(camera, x, y, size, size)
        _park_light(light, camera)
        result = builder.place_highlight_ray(
            context, tuple(origin), tuple(direction), light=light, interpolate=interpolate
        )
        assert result is not None, (x, y)
        raw_normal = result["normal"] if interpolate else result["face_normal"]
        normal = _oriented(core_highlight, raw_normal, origin, result["point"])
        mirrored = _mirror_point(result["point"], normal, result["position"])
        px, py = _project(camera, mirrored, size, size)
        errors.append(math.hypot(px - x, py - y) / size * 100.0)
    return errors


def _rendered_errors(
    context, scene, camera, product, builder, core_highlight, points, size,
    *, interpolate=True, points_limit=None
):
    softboxes = builder.softbox_objects(scene)
    keep = softboxes[0]
    keep.hide_render = False
    # Shrink the Softbox relative to its distance so the mirrored blob is a compact
    # peak well inside the silhouette; a Softbox as large as the model would flood
    # the whole visible surface and leave no measurable peak.
    model_size = max(float(value) for value in builder.model_bounds(scene)["dims"])
    keep.data.size = model_size * 1.6
    if keep.data.shape in {"RECTANGLE", "ELLIPSE"}:
        keep.data.size_y = model_size * 1.6
    placement_distance = model_size * 2.6
    _prepare_specular_only(scene, builder, product, keep)
    work_dir = Path(tempfile.mkdtemp(prefix="plinth-highlight-"))
    errors = []
    selected = points[:points_limit] if points_limit else points
    for index, (x, y) in enumerate(selected):
        origin, direction = _camera_ray(camera, x, y, size, size)
        _park_light(keep, camera)
        result = builder.place_highlight_ray(
            context,
            tuple(origin),
            tuple(direction),
            light=keep,
            interpolate=interpolate,
            distance=placement_distance,
        )
        assert result is not None
        pixels = _render(scene, work_dir / f"peak_{index}.png", size=size, samples=16)
        cx, cy = _peak_centroid(pixels, size)
        errors.append(math.hypot(cx - x, cy - y) / size * 100.0)
    return errors


def _summary(errors: list[float]) -> dict:
    return {
        "median_percent": round(statistics.median(errors), 3),
        "max_percent": round(max(errors), 3),
        "n": len(errors),
    }


def check_gizmos_scroll_and_ui(module_name: str, core, builder) -> None:
    """Requirement 2: Softbox Gizmo (size + aim), scroll-wheel controls, H key and top bar."""
    from types import SimpleNamespace

    import bmesh
    from mathutils import Vector

    gizmo = importlib.import_module(f"{module_name}.ui.lighting_gizmo")
    shell = importlib.import_module(f"{module_name}.ui.studio_shell")
    scene = _reset()
    _box(scene, 0.2)
    assert bpy.ops.plinth.apply_studio_preset(preset_id="clean_white") == {"FINISHED"}
    softbox = builder.softbox_objects(scene)[0]
    other = builder.softbox_objects(scene)[1]
    bpy.context.view_layer.objects.active = softbox
    softbox.select_set(True)
    bpy.context.view_layer.update()

    # Gizmo classes are registered (idempotently), are 3D Viewport GizmoGroups and
    # poll on a Softbox only. Gizmo classes are not exposed on bpy.types.
    for cls, idname in (
        (gizmo.PLINTH_GT_softbox_size, "PLINTH_GT_softbox_size"),
        (gizmo.PLINTH_GT_softbox_aim, "PLINTH_GT_softbox_aim"),
        (gizmo.PLINTH_GGT_softbox, "PLINTH_GGT_softbox"),
    ):
        assert cls.bl_idname == idname, (cls, cls.bl_idname)
    gizmo.register()
    assert issubclass(gizmo.PLINTH_GT_softbox_size, bpy.types.Gizmo)
    assert issubclass(gizmo.PLINTH_GT_softbox_aim, bpy.types.Gizmo)
    assert issubclass(gizmo.PLINTH_GGT_softbox, bpy.types.GizmoGroup)
    group = gizmo.PLINTH_GGT_softbox
    assert group.bl_space_type == "VIEW_3D" and group.bl_region_type == "WINDOW", group
    assert group.poll(SimpleNamespace(active_object=softbox)) is True
    assert group.poll(SimpleNamespace(active_object=other)) is True
    assert group.poll(SimpleNamespace(active_object=None)) is False
    plain_bm = bmesh.new()
    bmesh.ops.create_cube(plain_bm, size=0.1)
    plain = _new_mesh_object(
        scene, "Gizmo Box", plain_bm, _material("Gizmo Plain", (0.5, 0.5, 0.5), 0.5)
    )
    assert group.poll(SimpleNamespace(active_object=plain)) is False
    softbox.hide_render = True
    assert group.poll(SimpleNamespace(active_object=softbox)) is False
    softbox.hide_render = False

    # Gizmo handle geometry: an X arrow for size and a -Z arrow for aim.
    size_shape = gizmo.arrow_triangles("X")
    aim_shape = gizmo.arrow_triangles("Z")
    assert len(size_shape) == len(aim_shape) == 12, (len(size_shape), len(aim_shape))
    assert max(vertex[0] for vertex in size_shape) == core.GIZMO_SHAPE_LENGTH
    assert min(vertex[2] for vertex in aim_shape) == -core.GIZMO_SHAPE_LENGTH
    assert all(len(vertex) == 3 for vertex in (*size_shape, *aim_shape))

    # setup() creates both handles at the Softbox and scales them to the model size.
    class _FakeGizmo:
        pass

    class _FakeGizmos:
        def __init__(self):
            self.created = []

        def new(self, idname):
            handle = _FakeGizmo()
            handle.idname = idname
            self.created.append(handle)
            return handle

    fake = SimpleNamespace(gizmos=_FakeGizmos())
    context = SimpleNamespace(active_object=softbox, scene=scene)
    group.setup(fake, context)
    assert [handle.idname for handle in fake.gizmos.created] == [
        gizmo.PLINTH_GT_softbox_size.bl_idname,
        gizmo.PLINTH_GT_softbox_aim.bl_idname,
    ]
    assert fake.size_gizmo is fake.gizmos.created[0]
    assert fake.aim_gizmo is fake.gizmos.created[1]
    model_size = max(float(value) for value in builder.model_bounds(scene)["dims"])
    expected_scale = core.gizmo_scale(model_size)
    for handle in (fake.size_gizmo, fake.aim_gizmo):
        _close(handle.matrix_basis.to_scale()[0], expected_scale, rel=1e-4)
        offset = Vector(handle.matrix_basis.translation) - Vector(softbox.location)
        assert offset.length < 1e-4, tuple(handle.matrix_basis.translation)
    moved_location = (0.12, -0.18, 0.27)
    softbox.location = moved_location
    bpy.context.view_layer.update()
    group.refresh(fake, context)
    for handle in (fake.size_gizmo, fake.aim_gizmo):
        assert (Vector(handle.matrix_basis.translation) - Vector(moved_location)).length < 1e-4

    _check_gizmo_drag_and_scroll(core, builder, softbox, other, gizmo, shell, scene)


def check_place_highlight(module_name: str, repo_root: Path, core, highlight, builder) -> None:

    """Criteria 1 and 2: Place Highlight accuracy on a glossy sphere, a STEP model and a
    coarse faceted sphere (interpolated normals vs the face-normal baseline)."""
    import_ops = importlib.import_module(f"{module_name}.ui.import_ops")
    context = bpy.context
    size = 96
    report = {}
    for label in ("sphere", "fillets"):
        scene = _reset()
        if label == "sphere":
            product = _sphere(scene, 0.1, rough=0.05)
        else:
            before = set(bpy.data.objects)
            step_file = str(repo_root / "tests" / "data" / "fillets_smooth.step")
            import_ops.import_cad_into_scene(bpy.context, step_file, quality="high")
            meshes = [obj for obj in bpy.data.objects if obj not in before and obj.type == "MESH"]
            assert meshes, "fillets_smooth.step did not import"
            product = meshes[0]
        assert bpy.ops.plinth.apply_studio_preset(preset_id="clean_white") == {"FINISHED"}
        bounds = builder.model_bounds(scene)
        camera = _camera(scene, bounds["centre"], max(bounds["dims"]))
        context.view_layer.objects.active = builder.softbox_objects(scene)[0]
        points = _visible_points(context, camera, builder, highlight, 20, size=size)
        analytic = _analytic_errors(context, scene, camera, builder, highlight, points, size)
        report[label] = {"analytic": _summary(analytic)}
        assert statistics.median(analytic) <= 2.0, report[label]
        assert max(analytic) <= 5.0, report[label]
        if label == "sphere":
            # A curved, closed surface mirrors a compact blob centred on the click.
            # Flat faces (the STEP block) mirror the whole Softbox at once, so the
            # rendered peak check runs on the sphere and the coarse sphere instead.
            rendered = _rendered_errors(
                context, scene, camera, product, builder, highlight, points, size, points_limit=6
            )
            report[label]["rendered_peak"] = _summary(rendered)
            assert statistics.median(rendered) <= 2.0, report[label]
            assert max(rendered) <= 5.0, report[label]
        else:
            from mathutils import Vector

            light = builder.softbox_objects(scene)[0]
            gaps = []
            for x, y in points:
                origin, direction = _camera_ray(camera, x, y, size, size)
                _park_light(light, camera)
                result = builder.place_highlight_ray(
                    context, tuple(origin), tuple(direction), light=light
                )
                smooth = Vector(result["normal"]).normalized()
                flat = Vector(result["face_normal"]).normalized()
                gaps.append(math.degrees(smooth.angle(flat)))
            report[label]["normal_vs_face_degrees"] = {
                "median": round(statistics.median(gaps), 3),
                "max": round(max(gaps), 3),
            }
            assert max(gaps) > 0.5, report[label]

    scene = _reset()
    coarse = _sphere(scene, 0.1, segments=14, rings=7, rough=0.05)
    assert bpy.ops.plinth.apply_studio_preset(preset_id="clean_white") == {"FINISHED"}
    bounds = builder.model_bounds(scene)
    camera = _camera(scene, bounds["centre"], max(bounds["dims"]))
    context.view_layer.objects.active = builder.softbox_objects(scene)[0]
    points = _visible_points(context, camera, builder, highlight, 10, size=size)
    interpolated = _rendered_errors(
        context, scene, camera, coarse, builder, highlight, points, size,
        interpolate=True, points_limit=6,
    )
    face = _rendered_errors(
        context, scene, camera, coarse, builder, highlight, points, size,
        interpolate=False, points_limit=6,
    )
    report["coarse_sphere"] = {
        "interpolated": _summary(interpolated),
        "face_normal_baseline": _summary(face),
    }
    assert statistics.median(interpolated) < statistics.median(face) * 0.6, report["coarse_sphere"]
    assert max(interpolated) <= 5.0, report["coarse_sphere"]
    METRICS["place_highlight"] = report
    print("LIGHTING_HIGHLIGHT_OK", flush=True)


def check_library_lighting_tab(module_name: str, core, builder) -> None:
    """Review item 7: Library -> Lighting lists the six presets, thumbnails and click/drop apply."""
    library_core = importlib.import_module(f"{module_name}.core.library")
    ui_library = importlib.import_module(f"{module_name}.ui.library")
    scene = _reset()
    _sphere(scene)
    ui_library.invalidate_index()
    index = ui_library.get_index(force=True)
    presets = library_core.tab_assets(library_core.TAB_LIGHTING, index.assets)
    assert [asset.preset_id for asset in presets] == list(core.preset_names()), presets
    assert [asset.name for asset in presets] == [preset.name for preset in core.PRESETS]
    assert all(asset.kind == library_core.KIND_PRESET for asset in presets), presets
    assert all(asset.library == ui_library.LIGHTING_LIBRARY_NAME for asset in presets)
    finishes = library_core.tab_assets(library_core.TAB_FINISHES, index.assets)
    assert not any(asset.is_lighting_preset for asset in finishes), finishes
    assert library_core.tab_placeholder(library_core.TAB_LIGHTING) == ""
    for asset in presets:
        assert asset.catalog.startswith("Lighting/"), (asset.name, asset.catalog)
        preview = index.previews.get(asset.key)
        assert preview is not None and preview.valid, (asset.name, "preview")
        assert preview.width >= 128 and preview.height >= 128, (asset.name, preview.width)
        # The preview is the thumbnail PNG's pixels, not a flat swatch or linearised copy.
        assert len(set(preview.rgba)) > 16, (asset.name, "flat preview")
        assert ui_library.lighting_thumbnail_path(asset.preset_id).is_file(), asset.preset_id
    # Applying a preset from the Library runs plinth.apply_studio_preset; headless there is
    # no window, so framing is a safe no-op.
    preset = next(asset for asset in presets if asset.preset_id == "clean_white")
    assert bpy.ops.plinth.apply_studio_preset(preset_id=preset.preset_id) == {"FINISHED"}
    assert len(builder.softbox_objects(scene)) == 3, builder.softbox_objects(scene)
    assert scene.get(core.KEY_PRESET_ID) or scene.world is not None
    frame = builder.frame_model_in_viewports(bpy.context)
    assert isinstance(frame, dict), frame
    if frame:
        # Headless Blender may still expose a window: framing targets the model bounds.
        bounds = builder.model_bounds(scene)
        _close(frame["view_distance"], core.frame_view_distance(bounds["dims"]), rel=1e-4)
    _close(core.frame_view_distance((0.30, 0.20, 0.10)), 0.66, rel=1e-6)
    METRICS["library_lighting_tab"] = {
        "presets": len(presets),
        "previews": sum(1 for asset in presets if index.previews.get(asset.key)),
        "drop_applied_preset": "clean_white",
    }
    print("LIGHTING_LIBRARY_TAB_OK", flush=True)


def main() -> None:
    global MODULE
    values = _args()
    module_name = values[0]
    MODULE = module_name
    repo_root = Path(values[1]) if len(values) > 1 else Path.cwd()
    result = bpy.ops.preferences.addon_enable(module=module_name)
    assert result == {"FINISHED"}, result
    core, highlight, builder, _ops, inspector = _modules(module_name)
    check_assets(module_name, core, builder)
    check_library_lighting_tab(module_name, core, builder)
    check_apply_scale_undo(core, builder)
    check_preset_ground_once(core, builder)
    check_ground_alpha(core, builder)
    check_lightmix(core, builder)
    check_tone_and_inspector(core, builder, inspector)
    check_ground_geometry(core, builder)
    check_camera_backdrop(core, builder)
    check_preset_looks(core, builder)
    check_gizmos_scroll_and_ui(module_name, core, builder)
    check_place_highlight(module_name, repo_root, core, highlight, builder)
    print("LIGHTING_METRICS " + json.dumps(METRICS, sort_keys=True), flush=True)
    print("LIGHTING_PROBE_OK", flush=True)


def _check_gizmo_drag_and_scroll(core, builder, softbox, other, gizmo, shell, scene):
    """Drag the size and aim Gizmo handles, then scroll and check the top bar / keymap."""
    from types import SimpleNamespace

    from mathutils import Vector


    # Size Gizmo drag: 60 px right scales the Softbox by 1 + 60 * 0.5 %.
    size_handle = SimpleNamespace()
    start_mm = float(softbox.data.size) * 1000.0
    press = SimpleNamespace(mouse_x=100.0, mouse_y=50.0)
    assert gizmo.PLINTH_GT_softbox_size.invoke(size_handle, bpy.context, press) == {
        "RUNNING_MODAL"
    }
    drag = SimpleNamespace(mouse_x=160.0, mouse_y=50.0)
    assert gizmo.PLINTH_GT_softbox_size.modal(
        size_handle, bpy.context, drag, {"SNAP"}
    ) == {"RUNNING_MODAL"}
    _close(float(softbox.data.size) * 1000.0, core.nudge_size_mm(start_mm, 60.0), rel=1e-4)
    gizmo.PLINTH_GT_softbox_size.exit(size_handle, bpy.context, False)

    # Aim Gizmo drag swings the light towards the dragged azimuth/elevation.
    aim_handle = SimpleNamespace()
    bpy.context.view_layer.update()
    start_direction = tuple(
        (softbox.matrix_world.to_3x3() @ Vector((0.0, 0.0, -1.0))).normalized()
    )
    press = SimpleNamespace(mouse_x=200.0, mouse_y=120.0)
    assert gizmo.PLINTH_GT_softbox_aim.invoke(aim_handle, bpy.context, press) == {
        "RUNNING_MODAL"
    }
    assert aim_handle.light_name == softbox.name
    drag = SimpleNamespace(mouse_x=260.0, mouse_y=140.0)
    assert gizmo.PLINTH_GT_softbox_aim.modal(aim_handle, bpy.context, drag, set()) == {
        "RUNNING_MODAL"
    }
    bpy.context.view_layer.update()
    expected_direction = core.nudge_aim_direction(start_direction, 60.0, 20.0)
    forward = (softbox.matrix_world.to_3x3() @ Vector((0.0, 0.0, -1.0))).normalized()
    angle = math.degrees(forward.angle(Vector(expected_direction)))
    assert angle < 0.05, (angle, tuple(forward), expected_direction)
    gizmo.PLINTH_GT_softbox_aim.exit(aim_handle, bpy.context, False)
    _check_gizmo_scroll_and_ui(core, builder, softbox, other, shell)


def _check_gizmo_scroll_and_ui(core, builder, softbox, other, shell):
    """Scroll-wheel controls + top bar tool + H keymap and modal operator."""
    from types import SimpleNamespace

    # Scroll-wheel over a selected Softbox: brightness +-0.1 EV, Ctrl+scroll size x1.1.
    bpy.context.view_layer.objects.active = softbox
    softbox.select_set(True)
    ev_before = builder.softbox_ev(softbox)
    other_energy = float(other.data.energy)
    assert bpy.ops.plinth.light_scroll_up() == {"FINISHED"}
    _close(builder.softbox_ev(softbox), ev_before + 0.1, rel=1e-4)
    _close(float(other.data.energy), other_energy, rel=1e-6)
    assert bpy.ops.plinth.light_scroll_down() == {"FINISHED"}
    _close(builder.softbox_ev(softbox), ev_before, rel=1e-4)
    size_before = float(softbox.data.size)
    assert bpy.ops.plinth.light_scroll_size_up() == {"FINISHED"}
    _close(float(softbox.data.size), size_before * 1.1, rel=1e-4)
    assert bpy.ops.plinth.light_scroll_size_down() == {"FINISHED"}
    _close(float(softbox.data.size), size_before, rel=1e-4)

    # Studio top bar draws the Place Highlight tool; the H key runs the modal operator.
    class _FakeRow:
        def __init__(self):
            self.operators = []
            self.alignment = "LEFT"

        def menu(self, *args, **kwargs):
            return None

        def separator(self, *args, **kwargs):
            return None

        def operator(self, idname, *args, **kwargs):
            self.operators.append(idname)
            return SimpleNamespace()

    row = _FakeRow()
    layout = SimpleNamespace(row=lambda: row)
    shell.PLINTH_HT_topbar._draw_left(layout, SimpleNamespace(scene=bpy.context.scene))
    assert "plinth.place_highlight" in row.operators, row.operators
    if not shell._KEYMAP_ITEMS:
        shell._register_keymaps()
    items = list(shell._KEYMAP_ITEMS)
    if not items:
        raise AssertionError("Studio keymap items were not registered")

    def _has(key_type, idname, ctrl=False):
        return any(
            item.type == key_type and item.idname == idname and bool(item.ctrl) == ctrl
            for item in items
        )
    assert _has("H", "plinth.place_highlight"), [(i.type, i.idname, i.ctrl) for i in items]
    assert _has("WHEELUPMOUSE", "plinth.light_scroll_up"), "wheel up keymap missing"
    assert _has("WHEELDOWNMOUSE", "plinth.light_scroll_down"), "wheel down keymap missing"
    assert _has("WHEELUPMOUSE", "plinth.light_scroll_size_up", ctrl=True)
    assert _has("WHEELDOWNMOUSE", "plinth.light_scroll_size_down", ctrl=True)
    assert hasattr(bpy.types, "PLINTH_OT_place_highlight")
    modal = bpy.types.PLINTH_OT_place_highlight
    assert modal.bl_options & {"UNDO"}, modal.bl_options
    assert hasattr(modal, "invoke") and hasattr(modal, "modal"), "Place Highlight is not modal"
    METRICS["gizmo_scroll"] = {
        "gizmo_classes": [
            "PLINTH_GT_softbox_size",
            "PLINTH_GT_softbox_aim",
            "PLINTH_GGT_softbox",
        ],
        "keymap_items": len(items),
        "place_highlight_toolbar": True,
        "place_highlight_modal": True,
        "scroll_hooks": [
            "WHEELUPMOUSE",
            "WHEELDOWNMOUSE",
            "Ctrl+WHEELUPMOUSE",
            "Ctrl+WHEELDOWNMOUSE",
        ],
    }
    print("LIGHTING_GIZMO_SCROLL_UI_OK", flush=True)


if __name__ == "__main__":
    main()
