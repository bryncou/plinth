# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Drive the real GUI Blender through the Stage 05 milestone M1 flow and capture screenshots.

Run with the extension installed in a throw-away ``BLENDER_USER_RESOURCES`` directory
whose saved ``userpref.blend`` has ``show_splash = False`` (do not pass
``--factory-startup``, which would ignore those preferences)::

    BLENDER_USER_RESOURCES=<temp user dir> PLINTH_WORKER_PYTHON=<worker python> \\
        blender --python tools/m1_flow_demo.py

The script enables Plinth, opens Studio, imports ``assembly_colours.step`` and gives every
part a library Finish (the Stage 04 Finish Rules are not in this worktree), applies the
Clean white studio preset, places the specular highlight twice on the product, lowers the
Fill light by 0.6 EV in the Lights inspector, then renders. Each step saves a screenshot
into ``handback/img/STAGE-05/m1_*.png`` and the final 1920x1080 render as ``m1_render.png``
there (override the folder with ``PLINTH_M1_SHOTS``); progress goes to
``/tmp/gui_stage05.log``.
"""

from __future__ import annotations

import importlib
import os
import time
import traceback
from pathlib import Path

import bpy

MODULE = os.environ.get("PLINTH_EXTENSION_MODULE", "bl_ext.user_default.plinth")
REPO = Path(os.environ.get("PLINTH_REPO_ROOT", Path.cwd())).resolve()
STEP_FILE = REPO / "tests" / "data" / "assembly_colours.step"
SHOTS = Path(
    os.environ.get("PLINTH_M1_SHOTS", str(REPO / "handback" / "img" / "STAGE-05"))
)
LOG = Path(os.environ.get("PLINTH_M1_LOG", "/tmp/gui_stage05.log"))
PRESET_ID = "clean_white"


def log(*args) -> None:
    text = " ".join(str(arg) for arg in args)
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(text + "\n")


def mod(name: str):
    return importlib.import_module(f"{MODULE}.{name}")


def window():
    return bpy.context.window_manager.windows[0]


def view3d_areas(win):
    return [area for area in win.screen.areas if area.type == "VIEW_3D"]


def main_area(win):
    return max(view3d_areas(win), key=lambda area: area.width * area.height)


def region_of(area):
    return next(region for region in area.regions if region.type == "WINDOW")


class Ctx:
    """temp_override around the Studio window (optionally an area + its WINDOW region)."""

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
    path = SHOTS / name
    with Ctx():
        result = bpy.ops.screen.screenshot(filepath=str(path))
    size = path.stat().st_size if path.is_file() else None
    log("SHOT", name, result, size)
    assert path.is_file() and size, path


STEPS: list = []
STATE = {"wait": 0}


def step(func):
    return func


def settle_and_shot(name: str, ticks: int):
    """Redraw ``ticks`` timer rounds (let the rendered viewport settle), then screenshot."""
    remaining = {"left": ticks}

    def run():
        if remaining["left"] > 0:
            remaining["left"] -= 1
            redraw()
            return 0.6
        shot(name)
        return None

    run.__name__ = f"shot_{name}"
    return run


def select_only(obj) -> None:
    for other in window().scene.objects:
        other.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def frame_view() -> None:
    """Point the main Studio viewport at the product (deterministic framing for shots)."""
    from mathutils import Vector

    builder = mod("ui.lighting_builder")
    win = window()
    area = main_area(win)
    rv3d = area.spaces.active.region_3d
    bounds = builder.model_bounds(win.scene)
    rv3d.view_location = Vector(bounds["centre"])
    rv3d.view_distance = max(float(value) for value in bounds["dims"]) * 3.4
    rv3d.view_perspective = "PERSP"
    log("FRAME_VIEW", tuple(round(v, 3) for v in rv3d.view_location), round(rv3d.view_distance, 3))


@step
def s_import():
    win = window()
    scene = win.scene
    for obj in list(scene.objects):
        if obj.type == "MESH":
            bpy.data.objects.remove(obj, do_unlink=True)
    STATE["wait"] = 0
    with Ctx(main_area(win)):
        result = bpy.ops.plinth.import_cad("EXEC_DEFAULT", filepath=str(STEP_FILE))
    log("IMPORT_CALL", result)


@step
def s_wait_import():
    scene = window().scene
    meshes = [obj for obj in scene.objects if obj.type == "MESH"]
    STATE["wait"] += 1
    if not meshes and STATE["wait"] < 80:
        return "retry"
    log("IMPORT_DONE", "parts", len(meshes), sorted(obj.name for obj in meshes))
    frame_view()
    return None


FINISH_PALETTE = (
    "paint_gloss_red",
    "aluminium_bead_blast",
    "plastic_black_satin",
    "paint_matte_white",
    "anodised_blue",
    "stainless_brushed",
)


@step
def s_finishes():
    """Give every imported part a library Finish (the Inspector's finish controls)."""
    finishes_core = mod("core.finishes")
    finish_builder = mod("ui.finish_builder")
    scene = window().scene
    meshes = sorted((obj for obj in scene.objects if obj.type == "MESH"), key=lambda obj: obj.name)
    assigned = {}
    for index, obj in enumerate(meshes):
        finish_id = FINISH_PALETTE[index % len(FINISH_PALETTE)]
        spec = finishes_core.library_spec(finish_id)
        material = finish_builder.create_finish_material(spec)
        obj.data.materials.clear()
        obj.data.materials.append(material)
        assigned[obj.name] = finish_id
    log("FINISHES_ASSIGNED", assigned)
    assert assigned


@step
def s_preset():
    with Ctx(main_area(window())):
        result = bpy.ops.plinth.apply_studio_preset("EXEC_DEFAULT", preset_id=PRESET_ID)
    lights = mod("ui.lighting_builder").softbox_objects(window().scene)
    log("APPLY_PRESET", result, "lights", len(lights))
    assert result == {"FINISHED"}, result
    frame_view()


def _part_bbox_centre(part):
    from mathutils import Vector

    corners = [part.matrix_world @ Vector(corner) for corner in part.bound_box]
    total = Vector((0.0, 0.0, 0.0))
    for corner in corners:
        total += corner
    return total / len(corners)


def place_highlight(part_name: str):
    """Click the Place Highlight tool on the projected centre of ``part_name``."""

    def run():
        from bpy_extras import view3d_utils

        builder = mod("ui.lighting_builder")
        win = window()
        area = main_area(win)
        region = region_of(area)
        rv3d = area.spaces.active.region_3d
        softbox = builder.softbox_objects(win.scene)[0]
        select_only(softbox)
        part = win.scene.objects.get(part_name)
        assert part is not None, part_name
        projected = view3d_utils.location_3d_to_region_2d(
            region, rv3d, _part_bbox_centre(part)
        )
        assert projected is not None, part_name
        pixel_offsets = [
            (0.0, 0.0),
            (8.0, 0.0),
            (-8.0, 0.0),
            (0.0, 8.0),
            (0.0, -8.0),
            (16.0, 16.0),
            (-16.0, 16.0),
            (16.0, -16.0),
            (-16.0, -16.0),
            (28.0, 0.0),
            (-28.0, 0.0),
            (0.0, 28.0),
            (0.0, -28.0),
            (40.0, 20.0),
            (-40.0, 20.0),
            (40.0, -20.0),
            (-40.0, -20.0),
        ]
        result = None
        clicked = None
        for ox, oy in pixel_offsets:
            coord = (projected[0] + ox, projected[1] + oy)
            origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, coord)
            direction = view3d_utils.region_2d_to_vector_3d(region, rv3d, coord)
            with Ctx(area):
                result = builder.place_highlight_ray(
                    bpy.context, tuple(origin), tuple(direction), light=softbox
                )
            if result is not None:
                clicked = (round(coord[0]), round(coord[1]))
                break
        log(
            "PLACE_HIGHLIGHT",
            part_name,
            "projected",
            (round(projected[0]), round(projected[1])),
            "clicked",
            clicked,
            "hit",
            result["point"] if result else None,
            "on",
            result["object"] if result else None,
        )
        assert result is not None, part_name
        return None

    run.__name__ = f"place_highlight_{part_name}"
    return run


@step
def s_lightmix():
    builder = mod("ui.lighting_builder")
    softboxes = builder.softbox_objects(window().scene)
    fill = next((obj for obj in softboxes if "fill" in obj.name.lower()), softboxes[0])
    old_ev = builder.softbox_ev(fill)
    select_only(fill)
    with Ctx(main_area(window())):
        result = bpy.ops.plinth.light_set_control(
            "EXEC_DEFAULT", light=fill.name, key="ev", value=old_ev - 0.6
        )
    new_ev = builder.softbox_ev(fill)
    log("LIGHTMIX_FILL", fill.name, round(old_ev, 2), "->", round(new_ev, 2), result)
    assert result == {"FINISHED"}, result


@step
def s_render():
    win = window()
    scene = win.scene
    scene.render.filepath = str(SHOTS / "m1_render.png")
    scene.cycles.use_denoising = True
    try:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception:  # noqa: BLE001
        pass
    tree = scene.compositing_node_group
    writer = tree.nodes.get("LightMix passes") if tree is not None else None
    if writer is not None:
        # Keep the LightMix EXR passes out of the repository (and out of the CWD).
        import tempfile

        passes_dir = Path(tempfile.gettempdir()) / "plinth-m1-lightmix"
        passes_dir.mkdir(parents=True, exist_ok=True)
        writer.directory = str(passes_dir)
    started = time.monotonic()
    with Ctx():
        result = bpy.ops.render.render("EXEC_DEFAULT", write_still=True)
    elapsed = time.monotonic() - started
    output = SHOTS / "m1_render.png"
    size = output.stat().st_size if output.is_file() else 0
    log("RENDER", result, f"{elapsed:.1f}s", output.is_file(), size)
    assert result == {"FINISHED"} and output.is_file(), result


STEPS[:] = [
    s_import,
    s_wait_import,
    s_finishes,
    settle_and_shot("m1_01_import_finishes.png", 8),
    s_preset,
    settle_and_shot("m1_02_preset_clean_white.png", 14),
    place_highlight("Housing Cover"),
    settle_and_shot("m1_03_highlight_1.png", 12),
    place_highlight("Knob"),
    settle_and_shot("m1_04_highlight_2.png", 12),
    s_lightmix,
    settle_and_shot("m1_05_lights_inspector.png", 12),
    s_render,
]

_INDEX = [0]


def _tick():
    index = _INDEX[0]
    if index >= len(STEPS):
        log("M1_FLOW_DONE")
        bpy.ops.wm.quit_blender()
        return None
    try:
        retry = STEPS[index]()
    except Exception:
        log("STEP_FAILED", index, STEPS[index].__name__, traceback.format_exc())
        log("M1_FLOW_ABORTED")
        bpy.ops.wm.quit_blender()
        return None
    if isinstance(retry, (int, float)):
        return float(retry)
    if retry == "retry":
        return 0.7
    _INDEX[0] = index + 1
    log("STEP_OK", STEPS[index].__name__)
    return 0.6


LOG.write_text("", encoding="utf-8")
SHOTS.mkdir(parents=True, exist_ok=True)
# Splash / Quick Setup off: saved preferences already disable the splash, and we
# make sure the live session does too before any screenshot is taken.
try:
    bpy.context.preferences.view.show_splash = False
except Exception as exc:  # noqa: BLE001
    log("SPLASH_PREF_FAILED", repr(exc))
try:
    bpy.ops.wm.splash_close()
except Exception:  # noqa: BLE001
    pass


def _close_splash() -> None:
    try:
        bpy.context.preferences.view.show_splash = False
    except Exception:  # noqa: BLE001
        pass
    try:
        bpy.ops.wm.splash_close()
    except Exception:  # noqa: BLE001
        pass


log("ENABLE", bpy.ops.preferences.addon_enable(module=MODULE))
log("OPEN_STUDIO", bpy.ops.plinth.open_studio())
_close_splash()
log(
    "WINDOWS",
    len(bpy.context.window_manager.windows),
    [win.screen.name for win in bpy.context.window_manager.windows],
    "show_splash",
    bpy.context.preferences.view.show_splash,
)
bpy.app.timers.register(_tick, first_interval=5.0)
