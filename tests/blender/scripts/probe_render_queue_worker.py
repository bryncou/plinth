# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless probe: freezing a scene leaves it alone, and the worker renders it faithfully.

Run as: blender -b --factory-startup --python probe_render_queue_worker.py -- <extension module>
Prints one ``RENDER_QUEUE_<name>_OK`` line for each group of checks.
"""

from __future__ import annotations

import dataclasses
import importlib
import math
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import bmesh
import bpy
import numpy as np

MODULE = sys.argv[sys.argv.index("--") + 1]
SIZE = (64, 48)
SAMPLES = 4
PICKS = {
    "model_set": "Other Set",
    "environment": "Second World",
    "multi_material": "Blue",
    "image_style": "Bright",
    "camera": "Side",
}

# What a person would do by hand for PICKS, in a Blender without Plinth.
BASELINE = """
import bpy, sys
out, picked = sys.argv[-2:]
scene = bpy.context.scene
if picked == "1":
    bpy.data.collections["Model"].hide_render = True
    bpy.data.collections["Other Set"].hide_render = False
    scene.world = bpy.data.worlds["Second World"]
    for obj in scene.objects:
        for slot in obj.material_slots:
            if slot.material == bpy.data.materials["Red"]:
                slot.material = bpy.data.materials["Blue"]
    scene.view_settings.exposure = 1.5
    scene.camera = bpy.data.objects["Side"]
scene.render.filepath = out
bpy.ops.render.render(write_still=True)
"""


def _module(name: str) -> Any:
    return importlib.import_module(f"{MODULE}.{name}")


def _pixels(path: str | Path) -> np.ndarray:
    image = bpy.data.images.load(str(path))
    values = np.empty(len(image.pixels), dtype=np.float32)
    image.pixels.foreach_get(values)
    bpy.data.images.remove(image)
    return values


def _on_screen(path: Path) -> np.ndarray:
    """The pixels as a screen shows them; Blender reads files with 16 bits as linear light."""
    values = _pixels(path)
    image = bpy.data.images.load(str(path))
    linear = image.is_float
    bpy.data.images.remove(image)
    if not linear:
        return values
    return np.where(values <= 0.0031308, values * 12.92, 1.055 * values ** (1.0 / 2.4) - 0.055)


def _blender(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [bpy.app.binary_path, "-b", "--factory-startup", *args],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


# ---------------------------------------------------------------------------
# The scene


def _material(name: str, colour: tuple[float, float, float, float]) -> Any:
    material = bpy.data.materials.new(name)
    material.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = colour
    return material


def _world(name: str, colour: tuple[float, float, float, float]) -> Any:
    world = bpy.data.worlds.new(name)
    background = world.node_tree.nodes.get("Background")
    background.inputs["Color"].default_value = colour
    world.use_fake_user = True
    return world


def _camera(scene: Any, name: str, location: tuple[float, float, float], turn: float) -> Any:
    camera = bpy.data.objects.new(name, bpy.data.cameras.new(name))
    camera.location = location
    camera.rotation_euler = (1.1, 0.0, turn)
    scene.collection.objects.link(camera)
    return camera


def build_project(folder: Path) -> Any:
    """A scene with every kind of pick, unsaved paint and a mesh in Edit Mode."""
    scene = bpy.context.scene
    render = scene.render
    render.engine = "CYCLES"
    render.resolution_x, render.resolution_y = SIZE[0] * 2, SIZE[1] * 2
    render.resolution_percentage = 50
    scene.cycles.device = "CPU"
    scene.cycles.samples = SAMPLES
    scene.cycles.use_denoising = False
    scene.cycles.use_adaptive_sampling = False

    red, blue = _material("Red", (0.8, 0.05, 0.05, 1.0)), _material("Blue", (0.05, 0.1, 0.9, 1.0))
    painted = bpy.data.images.new("Paint", 32, 32)
    painted.filepath_raw = str(folder / "paint.png")
    painted.file_format = "PNG"
    painted.save()
    texture = red.node_tree.nodes.new("ShaderNodeTexImage")
    texture.image = painted
    red.node_tree.links.new(
        texture.outputs["Color"], red.node_tree.nodes["Principled BSDF"].inputs["Base Color"]
    )

    cube = bpy.data.objects["Cube"]
    cube.data.materials.clear()
    cube.data.materials.append(red)
    model = bpy.data.collections.new("Model")
    scene.collection.children.link(model)
    model.objects.link(cube)
    bpy.data.collections["Collection"].objects.unlink(cube)
    model_sets = _module("ui.model_sets")
    model_sets.add_set(scene, "Other Set", [cube])
    other = bpy.data.collections["Other Set"].objects[0]
    other.data = cube.data.copy()
    other.scale = (0.5, 1.5, 0.7)
    model_sets.isolate(scene, model)

    group = _module("ui.multi_material").create_set(scene, red)
    group.items.add().material = blue

    scene.world = _world("First World", (0.4, 0.5, 0.6, 1.0))
    _world("Second World", (0.9, 0.6, 0.2, 1.0))

    scene.camera = bpy.data.objects["Camera"]
    side = _camera(scene, "Side", (6.0, -2.0, 4.0), 1.2)
    side.hide_viewport = side.hide_render = True

    styles = _module("ui.image_styles")
    styles.add_style(scene, copy_active=True).name = "Bright"
    scene.view_settings.exposure = 1.5
    styles.select_style(scene, 0)
    assert abs(scene.view_settings.exposure) < 1.0e-6

    bpy.ops.wm.save_as_mainfile(filepath=str(folder / "Speaker.blend"))
    return scene


def edit_without_saving() -> None:
    """Paint, and move a corner in Edit Mode, as a person in the middle of work has."""
    image = bpy.data.images["Paint"]
    image.pixels.foreach_set([0.1, 0.8, 0.2, 1.0] * (32 * 32))
    image.update()
    cube = bpy.data.objects["Cube"]
    bpy.context.view_layer.objects.active = cube
    bpy.ops.object.mode_set(mode="EDIT")
    mesh = bmesh.from_edit_mesh(cube.data)
    mesh.verts.ensure_lookup_table()
    mesh.verts[7].co.z += 1.5
    bmesh.update_edit_mesh(cube.data)


def file_state() -> dict[str, Any]:
    state: dict[str, Any] = {"dirty": bpy.data.is_dirty, "path": bpy.data.filepath}
    for name in dir(bpy.data):
        items = getattr(bpy.data, name)
        if isinstance(items, bpy.types.bpy_prop_collection):
            state[name] = [(item.name, item.users, item.use_fake_user) for item in items]
    state["images"] = [
        (item.name, item.filepath, item.source, item.is_dirty, item.packed_file is None)
        for item in bpy.data.images
    ]
    state["mode"] = bpy.data.objects["Cube"].mode
    return state


# ---------------------------------------------------------------------------
# Running the worker


class Runner:
    def __init__(self, folder: Path) -> None:
        self.store = _module("render_queue.store").Store(folder / "queue")
        self.output = folder / "renders"
        self.device = {"type": "NONE", "devices": []}
        self.log = ""

    def run(self, job: Any, **changes: Any) -> dict[str, Any]:
        core = _module("core.render_queue")
        job = dataclasses.replace(job, uid=core.new_uid(), **changes)
        extra = {"device": self.device, "thumbnail": str(self.store.thumbnail_path(job.uid))}
        self.store.write_job(job, extra)
        worker = Path(_module("render_queue.store").__file__).with_name("worker.py")
        result = _blender(
            str(self.store.snapshot_path(job.snapshot)),
            "--python",
            str(worker),
            "--",
            str(self.store.job_dir(job.uid)),
        )
        self.log = result.stdout + result.stderr
        self.thumbnail = self.store.thumbnail_path(job.uid)
        status = self.store.read_status(job.uid)
        assert status, self.log
        return status


def check_freeze(scene: Any, runner: Runner) -> str:
    saves: list[Any] = []
    bpy.app.handlers.save_pre.append(lambda *args: saves.append(args))
    before = file_state()
    choices = _module("render_queue.picks").choices(scene)
    ids = _module("render_queue.picks").ids_for(scene, PICKS)
    uid = _module("render_queue.snapshot").freeze(scene, runner.store, ids)
    after = file_state()
    changed = {key: (before[key], after[key]) for key in before if before[key] != after[key]}
    assert not changed, changed
    assert not saves, "freezing must not run the save hooks"
    assert after["dirty"] is False and after["mode"] == "EDIT", after
    assert {kind: [item.label for item in items] for kind, items in choices.items()} == {
        "model_set": ["Model", "Other Set"],
        "environment": ["First World", "Second World", "World"],
        "multi_material": ["Red", "Blue"],
        "image_style": ["Default", "Bright"],
        "camera": ["Camera", "Side"],
    }, choices
    current = {kind: [i.label for i in items if i.current] for kind, items in choices.items()}
    assert current == {
        "model_set": ["Model"],
        "environment": ["First World"],
        "multi_material": ["Red"],
        "image_style": ["Default"],
        "camera": ["Camera"],
    }, current
    print("RENDER_QUEUE_FREEZE_OK")
    return uid


def _baseline(folder: Path, picked: bool) -> np.ndarray:
    script = folder / "baseline.py"
    script.write_text(BASELINE)
    out = folder / f"baseline_{int(picked)}.png"
    result = _blender(
        str(folder / "Edited.blend"), "--python", str(script), "--", str(out), str(int(picked))
    )
    assert out.is_file(), result.stdout + result.stderr
    return _pixels(out)


def check_equal(folder: Path, runner: Runner, job: Any) -> None:
    seen = {}
    for picks, name in (({}, "EQUAL"), (PICKS, "PICKS")):
        status = runner.run(job, picks=picks)
        assert status["state"] == "DONE" and status["warnings"] == [], (status, runner.log)
        mine, wanted = _pixels(status["output"]), _baseline(folder, bool(picks))
        assert mine.shape == wanted.shape == (SIZE[0] * SIZE[1] * 4,), (mine.shape, wanted.shape)
        difference = float(np.abs(mine - wanted).max())
        assert difference == 0.0, (name, difference)
        seen[name] = mine
        print(f"RENDER_QUEUE_{name}_OK")
    assert np.abs(seen["EQUAL"] - seen["PICKS"]).max() > 0.1, "the picks must show"


def check_formats(runner: Runner, job: Any, transparent: Any) -> None:
    for name, ending in (("PNG", ".png"), ("JPEG", ".jpg"), ("TIFF", ".tif"), ("OPEN_EXR", ".exr")):
        status = runner.run(transparent, file_format=name, name=f"Format {name}")
        assert status["state"] == "DONE", (status, runner.log)
        assert Path(status["output"]) == runner.output / f"Format {name}{ending}", status
        assert Path(status["output"]).is_file()
        assert bool(status["warnings"]) == (name == "JPEG"), status
        thumbnail = bpy.data.images.load(str(runner.thumbnail))
        assert max(thumbnail.size) == max(SIZE), tuple(thumbnail.size)
        bpy.data.images.remove(thumbnail)
    # Every thumbnail shows the picture as it looks on screen, an EXR too.
    small = {}
    for name in ("PNG", "TIFF", "OPEN_EXR"):
        status = runner.run(job, file_format=name, width=400, height=300, samples=1)
        assert status["state"] == "DONE", (status, runner.log)
        small[name] = _on_screen(runner.thumbnail)
        assert small[name].shape == (256 * 192 * 4,), small[name].shape
        difference = float(np.abs(small["PNG"] - small[name]).mean())
        assert difference < 0.01, (name, difference)
    print("RENDER_QUEUE_FORMATS_OK")


def check_folder(folder: Path, runner: Runner, job: Any) -> None:
    kept = runner.output / "Same.png"
    kept.write_bytes(b"mine")
    outputs = [Path(runner.run(job, name="Same")["output"]).name for _ in range(2)]
    assert outputs == ["Same 2.png", "Same 3.png"], outputs
    assert kept.read_bytes() == b"mine"
    blocked = folder / "file"
    blocked.write_text("not a folder")
    status = runner.run(job, folder=str(blocked / "renders"))
    assert status["state"] == "DONE" and len(status["warnings"]) == 1, (status, runner.log)
    assert Path(status["output"]).is_file() and str(blocked) in status["warnings"][0], status
    print("RENDER_QUEUE_FOLDER_OK")


def check_warnings(runner: Runner, job: Any, missing: Any) -> None:
    status = runner.run(job, picks={"camera": "Gone"})
    assert status["state"] == "DONE", (status, runner.log)
    assert status["warnings"] == ['Not in the project any more: camera "Gone"'], status
    status = runner.run(missing)
    assert status["warnings"] == ["1 image file is missing: gone.png"], (status, runner.log)
    runner.device = {"type": "OPTIX", "devices": ["none"]}
    status = runner.run(missing)
    runner.device = {"type": "NONE", "devices": []}
    assert status["state"] == "DONE" and len(status["warnings"]) == 2, (status, runner.log)
    assert "graphics card" in status["warnings"][0], status
    print("RENDER_QUEUE_WARNINGS_OK")


def check_failures(runner: Runner, job: Any, no_camera: Any) -> None:
    status = runner.run(no_camera)
    assert status["state"] == "FAILED" and "no camera" in status["message"], status
    explain = _module("render_queue.worker")._plain_error
    assert "graphics card ran out of memory" in explain("Error: System is out of GPU memory\n")
    assert "computer ran out of memory" in explain("Out of memory")
    status = runner.run(job, scene="Not there")
    assert status["state"] == "FAILED" and "missing or damaged" in status["message"], status
    print("RENDER_QUEUE_FAILURES_OK")


def check_nodes(folder: Path, runner: Runner, scene: Any) -> None:
    """File Output nodes of the person write beside the project; Plinth's own one is silent."""
    snapshot = _module("render_queue.snapshot")
    lighting_builder = _module("ui.lighting_builder")
    tree = bpy.data.node_groups.new("Compositing", "CompositorNodeTree")
    tree.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    layers = tree.nodes.new("CompositorNodeRLayers")
    group_output = tree.nodes.new("NodeGroupOutput")
    tree.links.new(layers.outputs["Image"], group_output.inputs[0])
    for name, directory in (("Mine", "//extra/"), (lighting_builder.LIGHTMIX_WRITER_NAME, "//no/")):
        node = tree.nodes.new("CompositorNodeOutputFile")
        node.name = name
        node.directory = directory
        node.file_name = "pass_"
        node.file_output_items.new("RGBA", "Image")
        tree.links.new(layers.outputs["Image"], node.inputs[0])
    scene.compositing_node_group = tree
    # As in Plinth's own scenes: the Windows test machine has no graphics card to composite on.
    scene.render.compositor_device = "CPU"
    scene.render.use_multiview = True
    status = runner.run(snapshot.job_for(scene, snapshot.freeze(scene, runner.store)), name="Two")
    scene.render.use_multiview = False
    scene.compositing_node_group = None
    assert status["state"] == "DONE", (status, runner.log)
    assert sorted(path.name for path in runner.output.glob("Two*")) == ["Two_L.png", "Two_R.png"]
    assert Path(status["output"]).name == "Two_L.png", status
    assert runner.thumbnail.is_file(), runner.log
    assert list((folder / "extra").iterdir()), "a person's own File Output node still writes"
    assert not list(folder.rglob("no")), "the LightMix passes are not written"
    print("RENDER_QUEUE_NODES_OK")


def check_adding(runner: Runner) -> None:
    """Every combination gets its own render, and they share one frozen copy."""
    snapshot = _module("render_queue.snapshot")
    choices = _module("render_queue.picks").choices(bpy.context.scene)
    chosen = {kind: choices[kind] for kind in ("multi_material", "camera")}
    jobs = snapshot.add_several(bpy.context, runner.store, chosen)
    assert [job.labels for job in jobs] == [
        ["Camera", "Red"],
        ["Side", "Red"],
        ["Camera", "Blue"],
        ["Side", "Blue"],
    ], jobs
    assert [job.picks for job in jobs] == [
        {},
        {"camera": "Side"},
        {"multi_material": "Blue"},
        {"multi_material": "Blue", "camera": "Side"},
    ], jobs
    assert len({job.snapshot for job in jobs}) == 1
    added = snapshot.add_current(bpy.context, runner.store)
    queued = runner.store.load().jobs
    assert [job.uid for job in queued] == [job.uid for job in (*jobs, added)], queued
    assert queued[3].name == "Speaker - Side - Blue", queued[3]
    assert added.name == "Speaker - Camera - Model - Red", added
    assert added.labels == ["Camera", "Model", "First World", "Red", "Default"], added
    assert all(runner.store.snapshot_path(job.snapshot).is_file() for job in queued)
    print("RENDER_QUEUE_ADDING_OK")


def check_two_multi_materials(runner: Runner) -> None:
    """Two multi-materials are two choices, so that their alternatives can be combined."""
    scene = bpy.context.scene
    picks = _module("render_queue.picks")
    part = bpy.data.collections["Other Set"].objects[0]
    oak, ash = bpy.data.materials.new("Oak"), bpy.data.materials.new("Ash")
    part.data.materials.append(oak)
    group = _module("ui.multi_material").create_set(scene, oak)
    group.items.add().material = ash
    found = picks.choices(scene)
    chosen = {kind: found[kind] for kind in ("multi_material", "multi_material.2")}
    jobs = _module("render_queue.snapshot").add_several(bpy.context, runner.store, chosen)
    assert [job.labels for job in jobs] == [
        ["Red", "Oak"],
        ["Red", "Ash"],
        ["Blue", "Oak"],
        ["Blue", "Ash"],
    ], jobs
    status = runner.run(jobs[3], name="Blue and Ash")
    assert status["state"] == "DONE" and not status["warnings"], (status, runner.log)
    assert picks.apply(scene, jobs[3].picks) == []
    shown = {slot.material.name for obj in scene.objects for slot in obj.material_slots}
    assert shown == {"Blue", "Ash"}, shown
    assert picks.apply(scene, {"multi_material": "Red", "multi_material.2": "Oak"}) == []
    scene.plinth_multi_materials.remove(1)
    print("RENDER_QUEUE_TWO_MULTI_MATERIALS_OK")


def check_setups(runner: Runner) -> None:
    """A saved setup brings its own camera; the one showing now doesn't replace it."""
    scene = bpy.context.scene
    picks = _module("render_queue.picks")
    snapshot = _module("render_queue.snapshot")
    setups = [picks.Choice("setup", key, key.title(), False) for key in ("hero", "side")]
    cameras = picks.choices(scene)["camera"]
    jobs = snapshot.add_several(
        bpy.context, runner.store, {"setup": setups, "camera": cameras[:1]}
    )
    assert [job.picks for job in jobs] == [{"setup": "hero"}, {"setup": "side"}], jobs
    assert [job.name for job in jobs] == ["Speaker - Hero", "Speaker - Side"], jobs
    jobs = snapshot.add_several(
        bpy.context, runner.store, {"setup": setups[:1], "camera": cameras}
    )
    assert [job.picks["camera"] for job in jobs] == ["Camera", "Side"], jobs
    status = runner.run(jobs[1], name="Setup Is Gone")
    assert status["state"] == "DONE" and "saved setup" in status["warnings"][0], status
    # A real one: the image shows the setup, not what the scene showed when it was added.
    saved = _module("ui.setups")
    scene.camera = bpy.data.objects["Side"]
    from_the_side = saved.add(scene, "From the Side")
    scene.camera = bpy.data.objects["Camera"]
    chosen = {"setup": picks.choices(scene)["setup"], "camera": cameras[:1]}
    environments = [choice.label for choice in picks.choices(scene)["environment"]]
    assert environments == ["First World", "Second World", "World"], environments
    (job,) = snapshot.add_several(bpy.context, runner.store, chosen)
    assert job.name == "Speaker - From the Side", job
    status = runner.run(job)
    assert status["state"] == "DONE" and not status["warnings"], (status, runner.log)
    scene.camera = bpy.data.objects["Side"]
    direct = runner.run(snapshot.job_for(scene, snapshot.freeze(scene, runner.store)))
    scene.camera = bpy.data.objects["Camera"]
    difference = np.abs(_pixels(status["output"]) - _pixels(direct["output"])).max()
    assert difference < 0.01, difference
    saved.delete(scene, from_the_side)
    print("RENDER_QUEUE_SETUPS_OK")


def check_time(runner: Runner, job: Any) -> None:
    status = runner.run(job, quality="TIME", minutes=0.05)
    assert status["state"] == "DONE" and 2.0 < status["seconds"] < 30.0, (status, runner.log)
    # An image of several tiles gets the same time, not that time for each of its tiles.
    scene = bpy.context.scene
    scene.cycles.tile_size = 16
    scene.camera = bpy.data.objects["Camera"]
    tiled = _module("render_queue.snapshot").freeze(scene, runner.store)
    status = runner.run(job, snapshot=tiled, quality="TIME", minutes=0.05)
    tiles = math.ceil(SIZE[0] / 16) * math.ceil(SIZE[1] / 16)
    assert tiles >= 6 and status["state"] == "DONE", (tiles, status, runner.log)
    assert status["seconds"] < tiles * 0.6 * 3.0, (tiles, status)
    print("RENDER_QUEUE_TIME_OK")


def main() -> None:
    assert bpy.ops.preferences.addon_enable(module=MODULE) == {"FINISHED"}
    snapshot = _module("render_queue.snapshot")
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        scene = build_project(folder)
        edit_without_saving()
        runner = Runner(folder)
        uid = check_freeze(scene, runner)
        job = snapshot.job_for(scene, uid)
        assert (job.width, job.height, job.samples) == (*SIZE, SAMPLES), job
        assert (job.file_format, job.folder) == ("PNG", str(runner.output)), job
        assert job.project == "Speaker" and job.scene == scene.name, job

        # The same edits, saved the ordinary way, for a normal Blender to render.
        bpy.ops.object.mode_set(mode="OBJECT")
        bpy.data.images["Paint"].pack()
        bpy.ops.wm.save_as_mainfile(filepath=str(folder / "Edited.blend"), copy=True)

        check_equal(folder, runner, job)

        scene.render.film_transparent = True
        check_formats(runner, job, snapshot.job_for(scene, snapshot.freeze(scene, runner.store)))
        scene.render.film_transparent = False
        check_folder(folder, runner, job)
        check_nodes(folder, runner, scene)
        check_adding(runner)
        check_two_multi_materials(runner)
        check_setups(runner)

        gone = bpy.data.images.new("Gone", 4, 4)
        gone.source = "FILE"
        gone.filepath = str(folder / "gone.png")
        bpy.data.materials["Red"].node_tree.nodes["Image Texture"].image = gone
        scene.cycles.device = "GPU"
        check_warnings(
            runner, job, snapshot.job_for(scene, snapshot.freeze(scene, runner.store))
        )
        scene.camera = None
        check_failures(
            runner, job, snapshot.job_for(scene, snapshot.freeze(scene, runner.store))
        )
        check_time(runner, job)


main()
