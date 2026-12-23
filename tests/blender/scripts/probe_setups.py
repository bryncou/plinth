# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless probe: saved setups bring back the whole picture.

Run as: blender -b --factory-startup --python probe_setups.py -- <extension module> <folder>
<check>... where each check is a name in ``CHECKS``. Prints one ``SETUPS_<CHECK>_OK`` line each.
"""

from __future__ import annotations

import importlib
import json
import sys
import time
from pathlib import Path
from typing import Any

import bpy
import numpy as np

ARGS = sys.argv[sys.argv.index("--") + 1 :]
MODULE, WORK = ARGS[0], Path(ARGS[1])
SAVED, WANTED, SHOTS = WORK / "setups.blend", WORK / "wanted.json", WORK / "shots.npy"
FINISHED = {"FINISHED"}
PARTS = 2000
SWITCH_LIMIT_S, COMPARE_LIMIT_S = 2.0, 0.1  # Of this thread, so other work doesn't count.


def _module(name: str) -> Any:
    return importlib.import_module(f"{MODULE}.{name}")


assert bpy.ops.preferences.addon_enable(module=MODULE) == FINISHED
setups = _module("ui.setups")
builder = _module("ui.lighting_builder")
cameras = _module("ui.camera_builder")
environment = _module("ui.environment_tab")
model_sets = _module("ui.model_sets")
multi_material = _module("ui.multi_material")
matches = _module("core.camera").snapshot_matches


# ---------------------------------------------------------------------------
# The scene


def new_part(name: str, z: float, collection: Any) -> Any:
    mesh = bpy.data.meshes.new(name)
    half = 0.05
    corners = [(x, y, h) for x in (-half, half) for y in (-half, half) for h in (0.0, 0.08)]
    faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    mesh.from_pydata(corners, [], faces)
    part = bpy.data.objects.new(name, mesh)
    part.location.z = z
    collection.objects.link(part)
    return part


def new_material(name: str, colour: tuple[float, float, float]) -> Any:
    material = bpy.data.materials.new(name)
    shader = material.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = (*colour, 1.0)
    return material


def new_scene() -> Any:
    bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    model = bpy.data.collections.new("Model")
    scene.collection.children.link(model)
    red = new_material("Red", (0.8, 0.05, 0.05))
    for name, z in (("Body", 0.0), ("Lid", 0.1)):
        new_part(name, z, model).data.materials.append(red)
    bpy.context.view_layer.update()
    builder.apply_studio_preset(bpy.context, "clean_white")
    scene.render.resolution_x, scene.render.resolution_y = 96, 64
    scene.cycles.samples = 8
    scene.cycles.use_denoising = False
    return scene


def picture(scene: Any) -> dict[str, Any]:
    """What the scene shows, read from Blender's own data."""
    for layer in scene.view_layers:
        layer.update()
    camera, world, view = scene.camera, scene.world, scene.view_settings
    background = world.node_tree.nodes[environment.BACKDROP_NODE]
    ground = builder.ground_objects(scene)["shadow"]
    return {
        "camera": [camera.name, cameras.matrix_of(camera), camera.data.lens],
        "world": [background.inputs["Strength"].default_value, len(world.node_tree.nodes)],
        "turn": environment.rotation_radians(world) or 0.0,
        "lights": {
            obj.name: [list(obj.location), obj.data.energy, obj.data.size, obj.hide_render]
            for obj in scene.objects
            if obj.type == "LIGHT"
        },
        "ground": [list(ground.location), builder.ground_spec_from_object(ground).__dict__],
        "groups": sorted(group.name for group in scene.view_layers[0].lightgroups),
        "gains": builder.stored_lightmix_gains(scene.compositing_node_group),
        "view": [view.view_transform, view.exposure, view.use_white_balance],
        "vignette": scene.plinth_image.vignette,
        "shown": {
            item.name: not item.hide_render
            for item in scene.collection.children
            if item.plinth_model_set.is_set or item.name == "Model"
        },
        "materials": {
            obj.name: [slot.material.name for slot in obj.material_slots]
            for obj in scene.objects
            if obj.type == "MESH" and not obj.get("plinth_rig_object")
        },
    }


def differences(now: dict[str, Any], wanted: dict[str, Any]) -> dict[str, Any]:
    return {
        key: (now[key], wanted[key])
        for key in wanted
        if not matches(json.loads(json.dumps(now[key])), json.loads(json.dumps(wanted[key])))
    }


def render(scene: Any, name: str) -> np.ndarray:
    path = WORK / f"{name}.exr"
    settings = scene.render.image_settings
    settings.media_type = "IMAGE"
    settings.file_format = "OPEN_EXR"
    settings.color_depth = "32"
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True, scene=scene.name)
    image = bpy.data.images.load(str(path))
    pixels = np.array(image.pixels[:])
    bpy.data.images.remove(image)
    return pixels


def expect(scene: Any, uid: str, wanted: dict[str, Any], *, missing: tuple[str, ...] = ()) -> None:
    """Switch to a setup and compare the picture with the one that was saved."""
    item = setups.find(scene, uid)
    assert setups.apply(scene, item) == list(missing)
    wrong = differences(picture(scene), wanted)
    assert not wrong, (item.name, wrong)
    assert setups.changes(scene, item) == [], (item.name, setups.changes(scene, item))
    assert setups.active(scene).uid == uid


def expect_render(scene: Any, wanted: Any) -> None:
    worst = float(np.abs(render(scene, "now") - wanted).max())
    assert worst < 1.0e-3, (setups.active(scene).name, "renders differently", worst)


# ---------------------------------------------------------------------------
# Checks


def make_three(
    scene: Any, shots: list[Any] | None = None
) -> tuple[list[str], list[dict[str, Any]]]:
    """Three setups that differ in everything a setup keeps; ``shots`` gets their renders."""
    uids: list[str] = []
    wanted: list[dict[str, Any]] = []

    def save_setup() -> None:
        assert bpy.ops.plinth.setup_add() == FINISHED
        uids.append(setups.active(scene).uid)
        wanted.append(picture(scene))
        if shots is not None:
            shots.append(render(scene, "saved"))

    save_setup()

    # The same camera, environment, lights and style, all changed.
    cameras.tumble_camera(scene.camera, scene, 50.0, 10.0)
    scene.camera.data.lens = 85.0
    environment.set_brightness(scene.world, 1.0)
    environment.set_rotation_radians(scene.world, 0.8)
    softbox = builder.softbox_objects(scene)[0]
    softbox.data.energy *= 4.0
    softbox.location.x += 0.2
    builder.set_ground_control(scene, "reflections", value=90.0)
    builder.set_lightmix_gains(scene, {"Key": 2.0})
    scene.view_settings.exposure = 0.75
    scene.plinth_image.vignette = True
    body = bpy.data.objects["Body"]
    blue = new_material("Blue", (0.05, 0.1, 0.8))
    group = multi_material.create_set(scene, body.material_slots[0].material)
    multi_material.add_alternative(scene, group, body.material_slots[0].material, blue)
    item = setups.active(scene)
    changed = ["Lighting", "Image style", "Materials", "Camera"]
    assert setups.changes(scene, item) == changed, setups.changes(scene, item)
    save_setup()

    # Another light rig, image style and model set.
    builder.apply_studio_preset(bpy.context, "dark_dramatic")
    assert bpy.ops.plinth.image_style_add() == FINISHED
    scene.view_settings.exposure = -0.5
    model_sets.add_set(scene, "Tall", [body])
    bpy.data.collections["Tall"].objects[0].scale.z = 2.0
    save_setup()
    for early in wanted[:2]:  # Added later, so it stays hidden there.
        early["shown"]["Tall"] = False
        early["materials"][bpy.data.collections["Tall"].objects[0].name] = ["Blue"]
    return uids, wanted


def check_round_trip() -> None:
    scene = new_scene()
    shots: list[Any] = []
    uids, wanted = make_three(scene, shots)
    assert [item.name for item in setups.saved(scene)] == ["Setup 1", "Setup 2", "Setup 3"]
    for first, second in ((0, 1), (1, 2), (0, 2)):
        assert np.abs(shots[first] - shots[second]).mean() > 0.01, "the setups look different"
    # Every way from one setup to another.
    for index in (0, 1, 0, 2, 1, 2, 0):
        expect(scene, uids[index], wanted[index])
        expect_render(scene, shots[index])
    hidden = [world.name for world in bpy.data.worlds if world.name.startswith(".")]
    assert len(hidden) == 3, hidden
    assert not [world for world in environment.rig.environments() if world.name in hidden]
    print("SETUPS_ROUND_TRIP_OK")


def check_each_stays_as_saved() -> None:
    scene = new_scene()
    uids, wanted = make_three(scene)
    # Unsaved changes are dropped by switching, and saving one setup leaves the others alone.
    expect(scene, uids[0], wanted[0])
    scene.view_settings.exposure = 2.0
    cameras.tumble_camera(scene.camera, scene, 20.0, 0.0)
    builder.softbox_objects(scene)[0].data.energy = 1.0
    assert bpy.ops.plinth.setup_reset() == FINISHED
    assert not differences(picture(scene), wanted[0])
    environment.set_brightness(scene.world, -2.0)
    cameras.tumble_camera(scene.camera, scene, 20.0, 0.0)
    assert bpy.ops.plinth.setup_save() == FINISHED
    wanted[0] = picture(scene)
    for index in (1, 2, 0):
        expect(scene, uids[index], wanted[index])

    # Save to All shares everything but the camera.
    scene.view_settings.exposure = 0.3
    cameras.tumble_camera(scene.camera, scene, -15.0, 5.0)
    assert bpy.ops.plinth.setup_save_all() == FINISHED
    assert setups.changes(scene, setups.find(scene, uids[0])) == ["Camera"]
    style = scene.plinth_image_styles.styles[scene.plinth_image_styles.active].name
    for index in (1, 2, 0):
        setups.apply(scene, setups.find(scene, uids[index]))
        now = picture(scene)
        assert abs(now["view"][1] - 0.3) < 1.0e-4, now["view"]
        assert scene.plinth_image_styles.styles[scene.plinth_image_styles.active].name == style
        assert not differences(now, {key: wanted[index][key] for key in ("camera", "lights")})
    print("SETUPS_INDEPENDENT_OK")


def check_deleted_things_come_back() -> None:
    scene = new_scene()
    uids, wanted = make_three(scene)
    setups.apply(scene, setups.find(scene, uids[2]))
    bpy.data.objects.remove(setups.find(scene, uids[0]).camera)
    bpy.data.worlds.remove(setups.find(scene, uids[0]).environment)
    styles = scene.plinth_image_styles
    styles.styles.remove(0)
    styles.active = 0
    expect(scene, uids[0], wanted[0])
    # A camera taken out of the scene, as Delete does, is put back.
    camera = setups.find(scene, uids[1]).camera
    for collection in list(camera.users_collection):
        collection.objects.unlink(camera)
    expect(scene, uids[1], wanted[1])
    # A material and a model set can't come back; the rest still does.
    bpy.data.materials.remove(bpy.data.materials["Red"])
    model_sets.delete_set(scene, bpy.data.collections["Tall"])
    assert setups.apply(scene, setups.find(scene, uids[0])) == ["2 materials"]
    assert setups.apply(scene, setups.find(scene, uids[2])) == ["1 model set"]
    assert picture(scene)["shown"] == {"Model": True}, "never an empty picture"

    # A light added by hand is turned off in a setup without it, not deleted.
    lamp = bpy.data.objects.new("Lamp", bpy.data.lights.new("Lamp", "POINT"))
    scene.collection.objects.link(lamp)
    with_lamp = setups.add(scene, "With lamp").uid
    setups.apply(scene, setups.find(scene, uids[1]))
    assert lamp.hide_render and not setups.is_changed(scene, setups.active(scene))
    setups.apply(scene, setups.find(scene, with_lamp))
    assert not lamp.hide_render
    print("SETUPS_DELETED_OK")


def check_multi_material() -> None:
    """The alternative a setup uses also goes on parts that were added after saving it."""
    scene = new_scene()
    red, blue = bpy.data.materials["Red"], new_material("Blue", (0.05, 0.1, 0.8))
    group = multi_material.create_set(scene, red)
    first = setups.add(scene).uid
    multi_material.add_alternative(scene, group, red, blue)
    second = setups.add(scene).uid
    late = new_part("Late", 0.2, bpy.data.collections["Model"])
    late.data.materials.append(blue)
    for uid, material in ((first, red), (second, blue)):
        setups.apply(scene, setups.find(scene, uid))
        assert late.material_slots[0].material == material, (uid, late.material_slots[0].material)
        assert setups.changes(scene, setups.active(scene)) == []
    print("SETUPS_MULTI_MATERIAL_OK")


def check_copied_scene() -> None:
    """A linked copy of the scene has the same setups; saving there doesn't break these."""
    scene = new_scene()
    uids, wanted = make_three(scene)
    assert bpy.ops.scene.new(type="LINK_COPY") == FINISHED
    copy = bpy.context.scene
    assert copy != scene and [item.uid for item in setups.saved(copy)] == uids
    for item in setups.saved(copy):
        setups.save(copy, item)
    setups.delete(copy, setups.saved(copy)[0])
    bpy.context.window.scene = scene
    for index in (0, 1, 2):
        expect(scene, uids[index], wanted[index])
    print("SETUPS_COPIED_SCENE_OK")


def check_list() -> None:
    scene = new_scene()
    uids, _wanted = make_three(scene)
    settings = scene.plinth_setups
    settings.items[2].name = "Hero"
    settings.items[1].name = "Hero"
    assert [item.name for item in settings.items] == ["Setup 1", "Hero 2", "Hero"]
    settings.index = 0
    assert setups.active(scene).uid == uids[0]
    exposure = scene.view_settings.exposure = 1.5
    settings.index = 0
    assert scene.view_settings.exposure == exposure, "the click before a rename changes nothing"
    assert bpy.ops.plinth.setup_move(step=1) == FINISHED
    assert [item.uid for item in setups.saved(scene)] == [uids[1], uids[0], uids[2]]
    assert setups.active(scene).uid == uids[0] and settings.index == 1
    before = picture(scene)
    assert bpy.ops.plinth.setup_delete() == FINISHED
    assert not differences(picture(scene), before) and setups.active(scene) is None
    assert setups.find(scene, uids[0]) is None and settings.index == -1
    assert len([world for world in bpy.data.worlds if world.name.startswith(".")]) == 2
    assert not bpy.ops.plinth.setup_save.poll()
    print("SETUPS_LIST_OK")


def check_another_scene() -> None:
    """A background render: the scene comes from a library and isn't the active one."""
    scene = new_scene()
    shots: list[Any] = []
    uids, wanted = make_three(scene, shots)
    path = str(WORK / "scene.blend")
    bpy.data.libraries.write(path, {scene})
    bpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)
    with bpy.data.libraries.load(path) as (source, target):
        target.scenes = list(source.scenes)
    scene = target.scenes[0]
    assert scene != bpy.context.scene

    def no_render(_scene: Any) -> None:
        raise AssertionError("switching must not render")

    warmup = builder._warmup_render_layers
    builder._warmup_render_layers = no_render
    try:
        for index in (0, 1, 2, 0):
            expect(scene, uids[index], wanted[index])
            expect_render(scene, shots[index])
    finally:
        builder._warmup_render_layers = warmup
    print("SETUPS_ANOTHER_SCENE_OK")


def check_without_studio_lighting() -> None:
    """A file from stock Blender, before and after studio lighting is added to it."""
    bpy.ops.wm.read_homefile(use_factory_startup=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    lamp = bpy.data.objects["Light"]
    bare = setups.add(scene, "Bare").uid
    builder.apply_studio_preset(bpy.context, "clean_white")
    lamp.hide_render = lamp.hide_viewport = True
    studio = setups.add(scene, "Studio").uid
    assert setups.apply(scene, setups.find(scene, bare)) == []
    assert setups.changes(scene, setups.active(scene)) == []
    assert not lamp.hide_render and not builder.softbox_objects(scene)
    assert not builder.ground_objects(scene) and scene.compositing_node_group is None
    assert setups.apply(scene, setups.find(scene, studio)) == []
    assert setups.changes(scene, setups.active(scene)) == []
    assert lamp.hide_render and len(builder.softbox_objects(scene)) > 1
    print("SETUPS_WITHOUT_STUDIO_LIGHTING_OK")


def check_speed() -> None:
    scene = new_scene()
    model = bpy.data.collections["Model"]
    mesh = bpy.data.objects["Body"].data
    red, blue = bpy.data.materials["Red"], new_material("Blue", (0.0, 0.0, 1.0))
    parts = []
    for index in range(PARTS):
        part = bpy.data.objects.new(f"Part {index}", mesh.copy())
        model.objects.link(part)
        parts.append(part)
    first = setups.add(scene).uid
    for part in parts:
        part.material_slots[0].material = blue
    builder.apply_studio_preset(bpy.context, "dark_dramatic")
    second = setups.add(scene).uid
    times = []
    for uid in (first, second, first, second):
        started = time.thread_time()
        setups.apply(scene, setups.find(scene, uid))
        times.append(time.thread_time() - started)
        assert parts[-1].material_slots[0].material == (red if uid == first else blue)
    started = time.thread_time()
    assert not setups.is_changed(scene, setups.active(scene))
    compare = time.thread_time() - started
    print(f"SETUPS_SPEED switch {max(times) * 1000:.0f} ms, compare {compare * 1000:.0f} ms")
    assert max(times) < SWITCH_LIMIT_S and compare < COMPARE_LIMIT_S, (times, compare)
    print("SETUPS_SPEED_OK")


def save_file() -> None:
    scene = new_scene()
    shots: list[Any] = []
    uids, wanted = make_three(scene, shots)
    setups.apply(scene, setups.find(scene, uids[0]))
    bpy.ops.wm.save_as_mainfile(filepath=str(SAVED))
    WANTED.write_text(json.dumps([uids, wanted]), encoding="utf-8")
    np.save(SHOTS, np.array(shots))
    print("SETUPS_SAVED_OK")


def check_reopened() -> None:
    uids, wanted = json.loads(WANTED.read_text(encoding="utf-8"))
    shots = np.load(SHOTS)
    bpy.ops.wm.open_mainfile(filepath=str(SAVED))
    scene = bpy.context.scene
    assert setups.active(scene).uid == uids[0]
    assert setups.changes(scene, setups.active(scene)) == []
    for index in (1, 2, 0):
        expect(scene, uids[index], wanted[index])
        expect_render(scene, shots[index])
    print("SETUPS_REOPENED_OK")


CHECKS = {
    "round_trip": check_round_trip,
    "independent": check_each_stays_as_saved,
    "deleted": check_deleted_things_come_back,
    "multi_material": check_multi_material,
    "copied_scene": check_copied_scene,
    "list": check_list,
    "another_scene": check_another_scene,
    "without_studio_lighting": check_without_studio_lighting,
    "speed": check_speed,
    "saved": save_file,
    "reopened": check_reopened,
}
for name in ARGS[2:]:
    CHECKS[name]()
