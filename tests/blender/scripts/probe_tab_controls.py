# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless probe: the Project tab controls read and write ordinary Blender data.

Run as: blender -b --factory-startup --python probe_tab_controls.py -- <extension module>
Prints one ``TAB_CONTROLS_<name>_OK`` line for each group of controls.
"""

from __future__ import annotations

import faulthandler
import importlib
import math
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import bpy
from mathutils import Vector

MODULE = sys.argv[sys.argv.index("--") + 1]
FINISHED = {"FINISHED"}


def _module(name: str) -> Any:
    return importlib.import_module(f"{MODULE}.{name}")


def _near(first: Any, second: Any, tolerance: float = 1.0e-4) -> bool:
    if isinstance(first, (int, float)):
        return abs(first - second) <= tolerance
    return all(abs(a - b) <= tolerance for a, b in zip(first, second, strict=True))


def _select(*objects: Any) -> None:
    for obj in bpy.context.view_layer.objects:
        obj.select_set(obj in objects)
    bpy.context.view_layer.objects.active = objects[0] if objects else None


def check_lighting(scene: Any) -> None:
    light = scene.plinth_light_settings
    assert light.preset == "PRODUCT", (light.preset, "a new project starts on Product")
    for key in ("PERFORMANCE", "BASIC", "INTERIOR", "JEWELLERY", "PRODUCT"):
        light.preset = key
        assert light.preset == key, (key, light.preset)
    assert scene.cycles.caustics_reflective is False
    light.preset = "JEWELLERY"
    assert scene.cycles.caustics_reflective and scene.cycles.caustics_refractive
    light.ray_bounces = 21
    assert light.preset == "CUSTOM" and scene.cycles.max_bounces == 21
    assert bpy.ops.plinth.light_preset_add(name="Probe") == FINISHED
    light.preset = "BASIC"
    light.custom = "Probe"
    assert light.ray_bounces == 21
    assert bpy.ops.plinth.light_preset_remove("EXEC_DEFAULT") == FINISHED
    light.preset = "PRODUCT"
    print("TAB_CONTROLS_LIGHTING_OK")


def check_camera(scene: Any) -> None:
    free = scene.camera
    free.plinth_camera.locked = True
    assert free.plinth_camera.locked is False, "the Free Camera is never locked"
    assert bpy.ops.plinth.cam_add() == FINISHED
    camera = scene.camera
    settings = camera.plinth_camera
    target = tuple(settings.target)
    settings.azimuth = math.radians(40.0)
    settings.inclination = math.radians(20.0)
    settings.distance = 1.5
    assert _near(settings.distance, 1.5) and _near(settings.azimuth, math.radians(40.0))
    assert _near(tuple(settings.target), target), "orbiting keeps the target"
    assert _near((camera.matrix_world.translation - Vector(target)).length, 1.5)
    settings.keep_direction = True
    rotation = tuple(camera.matrix_world.to_euler())
    settings.position = (0.6, -1.0, 0.4)
    assert _near(tuple(camera.matrix_world.to_euler()), rotation)
    settings.stay_above_ground = True
    settings.inclination = math.radians(-20.0)
    assert settings.inclination > -1.0e-3
    for mode, native in (("ORTHO", "ORTHO"), ("SHIFT", "PERSP"), ("PANO", "PANO")):
        settings.lens = mode
        assert settings.lens == mode and camera.data.type == native
    settings.lens = "SHIFT"
    camera.data.shift_y = 0.2
    settings.lens = "PERSP"
    assert camera.data.shift_y == 0.0
    settings.field_of_view = math.radians(30.0)
    assert _near(camera.data.angle, math.radians(30.0), 1.0e-3)
    settings.locked = True
    before = (tuple(settings.position), settings.distance, camera.data.lens)
    settings.position = (1.0, 1.0, 1.0)
    settings.distance = 3.0
    settings.focal_length = 20.0
    assert before == (tuple(settings.position), settings.distance, camera.data.lens)
    settings.locked = False
    scene.camera = free
    print("TAB_CONTROLS_CAMERA_OK")


def check_image(scene: Any) -> None:
    image = scene.plinth_image
    render = scene.render
    render.resolution_x, render.resolution_y = 1920, 1080
    for width in (1000, 33, 7, 1920):
        image.width = width
    assert (render.resolution_x, render.resolution_y) == (1920, 1080)
    image.size_locked = True
    image.width = 50
    assert render.resolution_x == 1920 and not bpy.ops.plinth.image_size_set.poll()
    image.size_locked = False

    # Format is gone from Studio, so Resolution shows Scale only when it is not 100 and the
    # pixel aspect only when it is not square; both follow the size lock.
    image_tab = _module("ui.image_tab")

    class _FakeRow:
        def __init__(self, layout: Any, align: bool = False) -> None:
            self.layout = layout
            self.enabled = True
            self.align = align

        def row(self, align: bool = False) -> Any:
            return _FakeRow(self.layout, align)

        def prop(self, data: Any, name: str, **kwargs: Any) -> None:
            self.layout.calls.append((self.enabled, data, name, kwargs))

        def menu(self, *_args: Any, **_kwargs: Any) -> None:
            self.layout.calls.append((self.enabled, None, "menu", {}))

    class _FakeLayout:
        def __init__(self) -> None:
            self.calls: list[tuple[Any, Any, str, dict]] = []
            self.use_property_split = False
            self.use_property_decorate = False

        def row(self, align: bool = False) -> Any:
            return _FakeRow(self, align)

    def resolution_props() -> dict[str, bool]:
        layout = _FakeLayout()
        image_tab.PLINTH_PT_image_resolution.draw(
            SimpleNamespace(layout=layout), SimpleNamespace(scene=scene)
        )
        return {
            name: bool(enabled)
            for enabled, _data, name, _kwargs in layout.calls
            if name in {"resolution_percentage", "pixel_aspect_x", "pixel_aspect_y"}
        }

    render.resolution_percentage = 100
    render.pixel_aspect_x = render.pixel_aspect_y = 1.0
    assert resolution_props() == {}
    render.resolution_percentage = 50
    assert resolution_props() == {"resolution_percentage": True}
    image.size_locked = True
    assert resolution_props() == {"resolution_percentage": False}
    image.size_locked = False
    render.pixel_aspect_x = 1.25
    assert resolution_props() == {
        "resolution_percentage": True,
        "pixel_aspect_x": True,
        "pixel_aspect_y": True,
    }
    image.size_locked = True
    assert resolution_props() == {
        "resolution_percentage": False,
        "pixel_aspect_x": False,
        "pixel_aspect_y": False,
    }
    image.size_locked = False
    render.pixel_aspect_y = 2.0
    render.pixel_aspect_x = 1.0
    assert set(resolution_props()) == {
        "resolution_percentage",
        "pixel_aspect_x",
        "pixel_aspect_y",
    }
    render.resolution_percentage = 100
    render.pixel_aspect_x = render.pixel_aspect_y = 1.0
    assert resolution_props() == {}

    view = scene.view_settings
    styles = scene.plinth_image_styles
    view.exposure = 0.5
    view.use_white_balance = True
    image.shadows = 0.4
    styles.mode = "BASIC"
    assert not view.use_curve_mapping and not view.use_white_balance
    styles.mode = "PHOTOGRAPHIC"
    assert view.use_curve_mapping and view.use_white_balance
    styles.mode = "BASIC"
    view.use_white_balance = True
    assert styles.mode == "PHOTOGRAPHIC", "a setting that shows is never hidden"

    assert bpy.ops.plinth.image_style_add() == FINISHED
    assert [style.name for style in styles.styles] == ["Default", "Image Style 1"]
    assert view.exposure == 0.0 and not view.use_curve_mapping
    view.exposure = -1.0
    image.vignette = True
    assert bpy.ops.plinth.image_style_duplicate() == FINISHED
    styles.styles[2].name = "Default"
    assert styles.styles[2].name == "Default 2"
    styles.index = 0
    assert _near(view.exposure, 0.5) and _near(image.shadows, 0.4) and not image.vignette
    styles.index = 1
    assert _near(view.exposure, -1.0) and image.vignette
    styles.styles[1].locked = True
    view.exposure = 4.0
    styles.index = 2
    styles.index = 1
    assert _near(view.exposure, -1.0), "a locked style keeps its settings"
    assert not bpy.ops.plinth.image_style_delete.poll()
    styles.index = 2
    assert bpy.ops.plinth.image_style_delete() == FINISHED
    assert len(styles.styles) == 2
    styles.index = 0

    # Sliders of Bloom, Vignette and Chromatic aberration switch their effect on.
    rig = _module("ui.image_rig")
    core_rig = _module("core.image_rig")

    def controls() -> dict[str, float]:
        return rig.image_controls(scene)

    for prop_name, on_key, slider_name, slider_key in (
        ("bloom", "bloom_on", "bloom_intensity", "bloom_intensity"),
        ("bloom", "bloom_on", "bloom_radius", "bloom_radius"),
        ("bloom", "bloom_on", "bloom_threshold", "bloom_threshold"),
        ("vignette", "vignette_on", "vignette_strength", "vignette_strength"),
        ("vignette", "vignette_on", "vignette_size", "vignette_size"),
        ("aberration", "aberration_on", "aberration_strength", "aberration"),
    ):
        setattr(image, prop_name, False)
        assert controls()[on_key] == 0.0, on_key
        setattr(image, slider_name, 0.6)
        values = controls()
        assert values[on_key] == 1.0, slider_name
        assert _near(values[slider_key], 0.6), (slider_name, values[slider_key])

    # Ticking a box whose strength is 0 gives its default strength, so the tick always shows.
    for prop_name, on_key, strength_name, strength_key in (
        ("bloom", "bloom_on", "bloom_intensity", "bloom_intensity"),
        ("vignette", "vignette_on", "vignette_strength", "vignette_strength"),
        ("aberration", "aberration_on", "aberration_strength", "aberration"),
    ):
        setattr(image, strength_name, 0.0)
        setattr(image, prop_name, False)
        assert controls()[on_key] == 0.0, on_key
        setattr(image, prop_name, True)
        default = core_rig.IMAGE_CONTROL_BY_KEY[strength_key].default
        values = controls()
        assert values[on_key] == 1.0, on_key
        assert _near(values[strength_key], default), (strength_key, values[strength_key])

    # Choosing another style resets the effects without switching them on, and the old style
    # keeps its own effects when selected again.
    image.bloom = True
    image.vignette = True
    image.aberration = True
    previous = styles.active
    assert bpy.ops.plinth.image_style_add() == FINISHED
    values = controls()
    assert values["bloom_on"] == 0.0, values
    assert values["vignette_on"] == 0.0, values
    assert values["aberration_on"] == 0.0, values
    assert _near(values["bloom_intensity"], 1.0), values
    assert _near(values["vignette_strength"], 0.5), values
    assert _near(values["aberration"], 0.25), values
    styles.index = previous
    values = controls()
    assert values["bloom_on"] == 1.0, values
    assert values["vignette_on"] == 1.0, values
    assert values["aberration_on"] == 1.0, values
    image.bloom = False
    image.vignette = False
    image.aberration = False
    print("TAB_CONTROLS_IMAGE_OK")


def check_looks(scene: Any) -> None:
    image = scene.plinth_image
    styles = scene.plinth_image_styles
    view = scene.view_settings
    rig = _module("ui.image_rig")
    core_styles = _module("core.image_styles")
    look_operator = getattr(bpy.types, "PLINTH_OT_image_look_add", None)
    assert look_operator is not None and "UNDO" in look_operator.bl_options
    assert getattr(bpy.types, "PLINTH_MT_image_looks", None) is not None
    assert bpy.ops.plinth.image_look_add.poll()

    # Remember the view transform: adding a look keeps it.
    transform = str(view.view_transform)
    view.exposure = 0.6
    image.contrast = 0.4
    image.bloom_intensity = 0.8
    image.bloom = True
    previous_index = int(styles.active)
    previous_name = styles.styles[previous_index].name
    previous_count = len(styles.styles)

    # One click adds a named style and makes it active; the previous style stays untouched.
    assert bpy.ops.plinth.image_look_add(look="dramatic") == FINISHED
    assert len(styles.styles) == previous_count + 1
    assert styles.active == previous_count
    added_index = int(styles.active)
    assert styles.styles[styles.active].name == "Dramatic"
    assert str(view.view_transform) == transform
    values = rig.image_controls(scene)
    # Dramatic is 0.35 darker than the exposure the lighting had.
    assert _near(view.exposure, 0.25), view.exposure
    assert _near(values["contrast"], 0.45) and values["contrast_on"] == 1.0, values
    assert _near(values["vignette_strength"], 0.65) and _near(values["vignette_size"], 0.35)
    assert values["vignette_on"] == 1.0, values

    styles.index = previous_index
    values = rig.image_controls(scene)
    assert styles.styles[previous_index].name == previous_name
    assert _near(view.exposure, 0.6), view.exposure
    assert _near(values["contrast"], 0.4), values
    assert _near(values["bloom_intensity"], 0.8) and values["bloom_on"] == 1.0, values
    styles.index = added_index
    assert _near(view.exposure, 0.25), view.exposure

    # Names stay unique when the same look is added twice.
    assert bpy.ops.plinth.image_look_add(look="dramatic") == FINISHED
    assert styles.styles[styles.active].name == "Dramatic 2", styles.styles[styles.active].name
    assert _near(view.exposure, 0.25), "looks must not add up"

    # Warm Film turns white balance on and writes its temperature and tint.
    assert bpy.ops.plinth.image_look_add(look="warm_film") == FINISHED
    assert view.use_white_balance is True
    assert _near(view.exposure, 0.6), view.exposure
    assert _near(view.white_balance_temperature, 7400.0, 1.0e-2)
    assert _near(view.white_balance_tint, 10.0, 1.0e-2)

    # Every look in the core data adds cleanly with its controls on.
    for look_id, data in core_styles.LOOKS.items():
        assert bpy.ops.plinth.image_look_add(look=look_id) == FINISHED
        values = rig.image_controls(scene)
        for key, expected in data["controls"].items():
            assert _near(values[key], expected), (look_id, key, values[key])
        assert styles.styles[styles.active].name.startswith(str(data["name"]))
    assert str(view.view_transform) == transform
    print("TAB_CONTROLS_LOOKS_OK")


def check_effects(scene: Any, folder: Path) -> None:
    import numpy as np

    image = scene.plinth_image
    image.shadows = 0.0
    render = scene.render
    render.resolution_x, render.resolution_y = 96, 64
    scene.cycles.samples = 4
    # Studio picks the graphics card when there is one. This checks the image effects, not the
    # card, and on a hosted Mac the first render had not finished after 200 seconds.
    scene.cycles.device = "CPU"
    scene.cycles.use_denoising = False
    render.image_settings.file_format = "OPEN_EXR"

    def pixels(name: str) -> Any:
        render.filepath = str(folder / f"{name}.exr")
        bpy.ops.render.render(write_still=True)
        loaded = bpy.data.images.load(render.filepath)
        values = np.array(loaded.pixels[:]).reshape(64, 96, -1)[..., :3]
        bpy.data.images.remove(loaded)
        return values

    plain = pixels("plain")
    image.vignette = True
    image.vignette_strength = 1.0
    image.vignette_size = 0.2
    vignette = pixels("vignette")
    assert vignette[0, 0].sum() < 0.1 * plain[0, 0].sum()
    assert np.allclose(vignette[32, 48], plain[32, 48], rtol=0.01)
    image.vignette = False
    image.aberration = True
    image.aberration_strength = 1.0
    assert np.abs(pixels("aberration") - plain).max() > 0.02
    image.aberration = False
    assert np.allclose(pixels("off"), plain)

    # A group made by an older Plinth gets the new controls and keeps its values.
    rig = _module("ui.image_rig")
    image.contrast = 0.3
    group = bpy.data.node_groups["Plinth Image"]
    for item in list(group.interface.items_tree):
        if item.name.startswith(("Vignette", "Chromatic")):
            group.interface.remove(item)
    image.vignette = True
    values = rig.image_controls(scene)
    assert _near(values["contrast"], 0.3) and values["vignette_on"] == 1.0
    image.vignette = False
    image.contrast = 0.0

    # A saved file whose group has the old version is rebuilt in place on the next write,
    # keeping its values and getting the live-view Noise mix gate.
    core_rig = _module("core.image_rig")
    image.contrast = 0.3
    group = bpy.data.node_groups["Plinth Image"]
    group[core_rig.KEY_IMAGE_VERSION] = 1
    assert rig._group_is_valid(group) is False
    image.vignette_strength = 0.75
    rebuilt = bpy.data.node_groups["Plinth Image"]
    assert rebuilt == group
    assert int(rebuilt[core_rig.KEY_IMAGE_VERSION]) == core_rig.IMAGE_GROUP_VERSION
    assert rig._group_is_valid(rebuilt) is True
    values = rig.image_controls(scene)
    assert _near(values["contrast"], 0.3) and _near(values["vignette_strength"], 0.75)
    assert "Noisy Image Present" in rebuilt.nodes
    assert "Denoise Blend Amount Live" in rebuilt.nodes
    image.vignette_strength = 0.5
    image.contrast = 0.0
    print("TAB_CONTROLS_EFFECTS_OK")


def _finish(finish_id: str) -> Any:
    finishes = _module("core.finishes")
    return _module("ui.finish_builder").create_finish_material(finishes.library_spec(finish_id))


def check_textures(folder: Path) -> None:
    textures = _module("ui.finish_textures")
    inspector = _module("ui.finish_inspector")
    path = folder / "checker.png"
    made = bpy.data.images.new("checker", 16, 16)
    made.filepath_raw = str(path)
    made.file_format = "PNG"
    made.save()
    bpy.data.images.remove(made)

    body = bpy.data.objects["Speaker Body"]
    _select(body)
    for finish in (None, _finish("anodised_black")):
        if finish is not None:
            body.material_slots[0].material = finish
        material = body.active_material
        nodes = len(material.node_tree.nodes)
        keys = [item.key for item in textures.channels(material)]
        assert len(keys) >= 3, keys
        for key in keys:
            assert bpy.ops.plinth.texture_add(channel=key, filepath=str(path)) == FINISHED
            node = textures.texture_node(textures.channel(material, key))
            node.plinth_size = 0.05
            assert node.projection == "BOX" and _near(node.plinth_size, 0.05)
            node.plinth_mapping = "FLAT"
            assert node.projection == "FLAT" and _near(node.plinth_repeat, 1.0)
        for key in keys:
            assert bpy.ops.plinth.texture_remove(channel=key) == FINISHED
        assert len(material.node_tree.nodes) == nodes, "removing leaves nothing behind"

    material = body.active_material
    bpy.ops.plinth.texture_add(channel="colour", filepath=str(path))
    model = inspector.build_model(bpy.context, material)
    colour = next(control for control in model.controls if control.key == "colour")
    assert colour.read_only, "an image drives the colour"
    for finish_type in ("metal", "glass", "plastic"):
        inspector.set_type(material, finish_type)
        assert len(textures.read_textures(material)) == 1, finish_type
    bpy.ops.plinth.texture_remove(channel="colour")
    print("TAB_CONTROLS_TEXTURES_OK")


def check_multi_material(scene: Any) -> None:
    body = bpy.data.objects["Speaker Body"]
    driver = bpy.data.objects["Speaker Driver"]
    first = body.active_material
    driver.material_slots[0].material = first
    _select(body)
    assert not bpy.ops.plinth.multi_material_add.poll()
    assert bpy.ops.plinth.multi_material_create() == FINISHED
    group = scene.plinth_multi_materials[0]
    assert group.index == 1 and body.active_material == driver.active_material != first
    group.index = 0
    assert body.active_material == driver.active_material == first
    for _ in range(2):
        bpy.ops.plinth.multi_material_remove()
        if not scene.plinth_multi_materials:
            break
    assert not scene.plinth_multi_materials, "one material left is no choice"
    assert body.active_material == driver.active_material
    print("TAB_CONTROLS_MULTI_OK")


def check_model_sets(scene: Any, folder: Path) -> None:
    sets = _module("ui.model_sets")
    bounds = _module("ui.lighting_builder").model_bounds
    first = sets.active_set(scene)
    parts = len(first.objects)
    assert bpy.ops.plinth.model_set_add(name="Exploded") == FINISHED
    second = sets.active_set(scene)
    assert second != first and len(second.objects) == parts
    assert second.plinth_model_set.shown and not first.plinth_model_set.shown
    body = next(obj for obj in second.objects if obj.name.startswith("Speaker Body"))
    original = bpy.data.objects["Speaker Body"]
    assert body.data == original.data
    body.material_slots[0].material = None
    assert original.material_slots[0].material is not None, "each copy has its own material"
    for obj in second.objects:
        obj.location.z += 1.0
    bpy.context.view_layer.update()
    assert bounds(scene)["min_z"] > 0.9, "a hidden set doesn't count"
    first.plinth_model_set.always_visible = True
    assert bpy.ops.plinth.model_set_isolate() == FINISHED
    assert first.plinth_model_set.shown, "always visible"

    imported = bpy.data.objects.new("Imported", None)
    _module("ui.scene_collections").place_imported(scene, [imported])
    assert imported.name in second.objects

    render = scene.render
    before = (render.resolution_x, render.filepath, scene.cycles.samples, render.use_compositing)
    assert bpy.ops.plinth.model_set_thumbnail() == FINISHED
    after = (render.resolution_x, render.filepath, scene.cycles.samples, render.use_compositing)
    assert before == after, (before, after)
    path = str(folder / "sets.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    scene = bpy.context.scene
    second = sets.active_set(scene)
    assert second.name == "Exploded" and second.preview.is_image_custom

    objects = len(bpy.data.objects)
    assert bpy.ops.plinth.model_set_delete() == FINISHED
    assert len(bpy.data.objects) == objects - parts - 1
    assert not bpy.ops.plinth.model_set_delete.poll(), "the last set stays"
    print("TAB_CONTROLS_SETS_OK")


def check_scene(scene: Any) -> None:
    names = ("Speaker Body", "Speaker Driver", "Speaker Tweeter")
    parts = [bpy.data.objects[name] for name in names]
    group = bpy.data.objects.new("Assembly", None)
    parts[0].users_collection[0].objects.link(group)
    for part in parts:
        part.parent = group
    _select(group)
    group.location = (3.0, 1.0, 0.5)
    assert bpy.ops.plinth.snap_to_ground() == FINISHED
    assert bpy.ops.plinth.centre_parts() == FINISHED
    bpy.context.view_layer.update()
    low, high = _module("ui.scene_tab").world_bounds(parts)
    assert _near((low.z, low.x + high.x, low.y + high.y), (0.0, 0.0, 0.0))
    assert bpy.ops.plinth.group_unlink() == FINISHED
    assert len({part.active_material for part in parts}) == len(parts)
    group.plinth_position_locked = True
    assert all(all(part.lock_location) for part in parts)
    assert not bpy.ops.plinth.snap_to_ground.poll()
    assert bpy.ops.plinth.group_select_parts() == FINISHED
    assert set(bpy.context.selected_objects) == set(parts)
    material = parts[1].active_material
    assert bpy.ops.plinth.material_edit(material=material.name) == FINISHED
    assert bpy.context.view_layer.objects.active == parts[1]
    print("TAB_CONTROLS_SCENE_OK")


def main() -> None:
    faulthandler.dump_traceback_later(200)  # Shows where it hangs, before the test gives up.
    assert bpy.ops.preferences.addon_enable(module=MODULE) == FINISHED
    assert bpy.ops.plinth.open_studio() == FINISHED
    scene = bpy.context.scene
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        check_lighting(scene)
        check_camera(scene)
        check_image(scene)
        check_looks(scene)
        check_effects(scene, folder)
        check_textures(folder)
        check_multi_material(scene)
        check_model_sets(scene, folder)
        check_scene(bpy.context.scene)


main()
