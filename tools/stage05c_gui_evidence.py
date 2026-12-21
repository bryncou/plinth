# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Capture Stage 05c Part A GUI evidence on macOS in the live Studio viewport.

Run with the extension installed in a throw-away ``BLENDER_USER_RESOURCES`` directory
whose saved ``userpref.blend`` has ``show_splash = False`` (do not pass
``--factory-startup``, which would ignore those preferences)::

    BLENDER_USER_RESOURCES=<temp user dir> \\
        blender --python tools/stage05c_gui_evidence.py

The script opens Studio, puts a glossy red sphere product in the scene, applies the
Clean white preset, switches the main Studio viewport to RENDERED shading and saves
``handback/img/STAGE-05c/A-*.png``: the white preset, shadows off, occlusion,
reflections, and the matching F12 render. Progress goes to ``/tmp/gui_stage05c.log``.
"""

from __future__ import annotations

import importlib
import os
import subprocess
import tempfile
import time
import traceback
from pathlib import Path

import bpy

MODULE = os.environ.get("PLINTH_EXTENSION_MODULE", "bl_ext.user_default.plinth")
REPO = Path(os.environ.get("PLINTH_REPO_ROOT", Path.cwd())).resolve()
SHOTS = Path(os.environ.get("PLINTH_05C_SHOTS", str(REPO / "handback" / "img" / "STAGE-05c")))
LOG = Path(os.environ.get("PLINTH_05C_LOG", "/tmp/gui_stage05c.log"))


def log(*args) -> None:
    text = " ".join(str(arg) for arg in args)
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(text + "\n")


def mod(name: str):
    return importlib.import_module(f"{MODULE}.{name}")


def window():
    return bpy.context.window_manager.windows[0]


def main_area(win):
    return max(
        (area for area in win.screen.areas if area.type == "VIEW_3D"),
        key=lambda area: area.width * area.height,
    )


def region_of(area):
    return next(region for region in area.regions if region.type == "WINDOW")


class Ctx:
    def __init__(self, area=None):
        self.area = area

    def __enter__(self):
        win = window()
        overrides = {"window": win, "scene": win.scene, "view_layer": win.view_layer}
        self._cm = bpy.context.temp_override(**overrides)
        self._cm.__enter__()
        self._cm2 = None
        if self.area is not None:
            self._cm2 = bpy.context.temp_override(
                **overrides, area=self.area, region=region_of(self.area)
            )
            self._cm2.__enter__()
        return bpy.context

    def __exit__(self, *exc):
        if self._cm2 is not None:
            self._cm2.__exit__(*exc)
        self._cm.__exit__(*exc)
        return False


def redraw() -> None:
    with Ctx():
        try:
            bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
        except Exception as exc:  # noqa: BLE001
            log("redraw failed", repr(exc))


def shot(name: str) -> None:
    redraw()
    redraw()
    try:
        subprocess.run(
            ["osascript", "-e", 'tell application "Blender" to activate'],
            check=False,
            timeout=5,
            capture_output=True,
        )
        time.sleep(0.8)
    except Exception as exc:  # noqa: BLE001
        log("activate failed", repr(exc))
    path = SHOTS / name
    with Ctx():
        result = bpy.ops.screen.screenshot(filepath=str(path))
    size = path.stat().st_size if path.is_file() else None
    log("SHOT", name, result, size)
    assert path.is_file() and size, path


def add_product() -> None:
    import bmesh

    scene = window().scene
    for obj in list(scene.objects):
        if obj.type == "MESH":
            bpy.data.objects.remove(obj, do_unlink=True)
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=64, v_segments=32, radius=0.1)
    mesh = bpy.data.meshes.new("Product")
    bm.to_mesh(mesh)
    bm.free()
    for polygon in mesh.polygons:
        polygon.use_smooth = True
    mesh.update()
    material = bpy.data.materials.new("Product Red Gloss")
    material.use_nodes = True
    principled = material.node_tree.nodes.get("Principled BSDF")
    if principled is not None:
        principled.inputs["Base Color"].default_value = (0.62, 0.10, 0.07, 1.0)
        principled.inputs["Roughness"].default_value = 0.22
    mesh.materials.append(material)
    obj = bpy.data.objects.new("Product", mesh)
    scene.collection.objects.link(obj)
    obj.location = (0.0, 0.0, 0.1)
    bpy.context.view_layer.update()


def configure_view() -> None:
    win = window()
    area = main_area(win)
    space = area.spaces.active
    space.shading.type = "RENDERED"
    rv3d = space.region_3d
    if rv3d is not None:
        rv3d.view_perspective = "CAMERA"
    scene = win.scene
    try:
        scene.cycles.preview_samples = 16
        scene.cycles.use_preview_denoising = True
    except Exception:  # noqa: BLE001
        pass
    log("VIEW", space.shading.type, rv3d.view_perspective if rv3d else None)

STEPS: list = []


def _ground_control(key: str, value: float) -> None:
    with Ctx(main_area(window())):
        result = bpy.ops.plinth.ground_set_control("EXEC_DEFAULT", key=key, value=float(value))
    log("GROUND", key, value, result)
    assert result == {"FINISHED"}, (key, result)


def _preset() -> None:
    builder = mod("ui.lighting_builder")
    with Ctx(main_area(window())):
        result = bpy.ops.plinth.apply_studio_preset("EXEC_DEFAULT", preset_id="clean_white")
    log("PRESET", result)
    assert result == {"FINISHED"}, result
    builder.frame_model_in_viewports(bpy.context)
    configure_view()


def _step(func):
    STEPS.append(func)
    return func


@_step
def s_setup():
    add_product()
    _preset()
    return 12


@_step
def s_shot_white():
    shot("A-01-white-preset.png")
    return 0.6


@_step
def s_shadows_off():
    _ground_control("shadows", 0.0)
    _ground_control("occlusion", 1.0)
    _ground_control("occlusion_strength", 0.5)
    _ground_control("reflections", 35.0)
    return 14


@_step
def s_shot_shadows_off():
    shot("A-02-shadows-off.png")
    return 0.6


@_step
def s_occlusion():
    _ground_control("shadows", 1.0)
    _ground_control("occlusion", 1.0)
    _ground_control("occlusion_strength", 1.0)
    _ground_control("reflections", 0.0)
    return 14


@_step
def s_shot_occlusion():
    shot("A-03-occlusion.png")
    return 0.6


@_step
def s_reflections():
    _ground_control("shadows", 1.0)
    _ground_control("occlusion", 0.0)
    _ground_control("reflections", 65.0)
    _ground_control("roughness", 0.12)
    return 14


@_step
def s_shot_reflections():
    shot("A-04-reflections.png")
    return 0.6


@_step
def s_f12():
    _ground_control("shadows", 1.0)
    _ground_control("occlusion", 1.0)
    _ground_control("occlusion_strength", 0.5)
    _ground_control("reflections", 35.0)
    _ground_control("roughness", 0.35)
    scene = window().scene
    scene.render.resolution_x = 960
    scene.render.resolution_y = 540
    scene.render.resolution_percentage = 100
    scene.cycles.samples = 32
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception:  # noqa: BLE001
        pass
    tree = scene.compositing_node_group
    writer = tree.nodes.get("LightMix passes") if tree is not None else None
    if writer is not None:
        passes_dir = Path(tempfile.gettempdir()) / "plinth-stage05c-lightmix"
        passes_dir.mkdir(parents=True, exist_ok=True)
        writer.directory = str(passes_dir)
    scene.render.filepath = str(SHOTS / "A-05-f12-clean-white.png")
    started = time.monotonic()
    with Ctx():
        result = bpy.ops.render.render("EXEC_DEFAULT", write_still=True)
    elapsed = time.monotonic() - started
    output = SHOTS / "A-05-f12-clean-white.png"
    size = output.stat().st_size if output.is_file() else 0
    log("RENDER", result, f"{elapsed:.1f}s", output.is_file(), size)
    assert result == {"FINISHED"} and output.is_file(), result
    return None


WAIT = {"left": 0}
_INDEX = [0]


def _tick():
    if WAIT["left"] > 0:
        WAIT["left"] -= 1
        redraw()
        return 0.6
    index = _INDEX[0]
    if index >= len(STEPS):
        log("STAGE05C_GUI_DONE")
        bpy.ops.wm.quit_blender()
        return None
    try:
        wait = STEPS[index]()
    except Exception:
        log("STEP_FAILED", index, STEPS[index].__name__, traceback.format_exc())
        log("STAGE05C_GUI_ABORTED")
        bpy.ops.wm.quit_blender()
        return None
    _INDEX[0] = index + 1
    if isinstance(wait, int):
        WAIT["left"] = wait
        log("WAIT", STEPS[index].__name__, wait)
    log("STEP_OK", STEPS[index].__name__)
    return 0.6


LOG.write_text("", encoding="utf-8")
SHOTS.mkdir(parents=True, exist_ok=True)
try:
    bpy.context.preferences.view.show_splash = False
except Exception as exc:  # noqa: BLE001
    log("SPLASH_PREF_FAILED", repr(exc))
try:
    bpy.ops.wm.splash_close()
except Exception:  # noqa: BLE001
    pass
log("ENABLE", bpy.ops.preferences.addon_enable(module=MODULE))
log("OPEN_STUDIO", bpy.ops.plinth.open_studio())
try:
    bpy.context.preferences.view.show_splash = False
    bpy.ops.wm.splash_close()
except Exception:  # noqa: BLE001
    pass
log(
    "WINDOWS",
    len(bpy.context.window_manager.windows),
    [win.screen.name for win in bpy.context.window_manager.windows],
    "show_splash",
    bpy.context.preferences.view.show_splash,
)
bpy.app.timers.register(_tick, first_interval=5.0)
