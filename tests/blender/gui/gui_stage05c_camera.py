# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Drive the real GUI Blender through the Stage 05c camera flow and capture screenshots.

Run with the extension installed in a throw-away ``BLENDER_USER_RESOURCES`` directory
whose saved ``userpref.blend`` has ``show_splash = False`` (do not pass
``--factory-startup``)::

    BLENDER_USER_RESOURCES=<temp user dir> PLINTH_REPO_ROOT=<repo> \\
        blender --python tests/blender/gui/gui_stage05c_camera.py

The script enables Plinth, opens Studio, applies the Clean white preset (which creates
``Free Camera``), selects it so the Inspector shows the Camera panel, frames the model and
sets the target to a Part from a viewport ray. It then drives each camera navigation
operator (the same execute path an LMB/MMB/wheel drag reaches through the Navigate tool
and Studio keymap; OS-level mouse injection is not available in-process), checks the
camera matrix/lens/target numerically, and saves a screenshot after each step into
``handback/img/STAGE-05c/B-*.png``. It finishes with the Add camera + Save + tumble +
``(unsaved)`` + Reset flow, Lock (drag does nothing), and Layout workspace box-select.
Progress goes to ``/tmp/gui_stage05c_camera.log``; the log ends with ``GUI_CAMERA_DONE``.
"""

import importlib
import math
import os
import time
import traceback
from pathlib import Path

import bpy
from bpy_extras import view3d_utils
from mathutils import Vector

MODULE = os.environ.get("PLINTH_MODULE", "bl_ext.user_default.plinth")
LOG = Path(os.environ.get("PLINTH_GUI_LOG", "/tmp/gui_stage05c_camera.log"))
REPO = Path(os.environ.get("PLINTH_REPO_ROOT", Path.cwd())).resolve()
SHOTS = Path(os.environ.get("PLINTH_GUI_SHOTS", str(REPO / "handback" / "img" / "STAGE-05c")))

bpy.context.preferences.view.show_splash = False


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
    """temp_override around the window (and optionally an area + its WINDOW region)."""

    def __init__(self, area=None):
        self.area = area

    def __enter__(self):
        win = window()
        self._overrides = {"window": win, "scene": win.scene, "view_layer": win.view_layer}
        self._cm = bpy.context.temp_override(**self._overrides)
        self._cm.__enter__()
        self._cm2 = None
        if self.area is not None:
            self._cm2 = bpy.context.temp_override(
                **self._overrides, area=self.area, region=region_of(self.area)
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


def shot(name: str, settle_seconds: float = 2.0) -> None:
    steps = max(1, int(round(settle_seconds / 0.4)))
    for _ in range(steps):
        redraw()
        time.sleep(0.4)
    redraw()
    redraw()
    path = SHOTS / name
    with Ctx():
        result = bpy.ops.screen.screenshot(filepath=str(path))
    size = path.stat().st_size if path.is_file() else None
    log("SHOT", name, result, size)
    assert path.is_file() and size, path


def matrix_of(camera):
    return [list(row) for row in camera.matrix_world]


def position(camera):
    return tuple(float(camera.matrix_world[i][3]) for i in range(3))


def forward(camera):
    mat = camera.matrix_world
    return Vector((-mat[0][2], -mat[1][2], -mat[2][2])).normalized()


def target_of(camera, builder, scene):
    return tuple(float(value) for value in builder.target_world(camera, scene))


def angle_deg(a, b) -> float:
    a = Vector(a).normalized()
    b = Vector(b).normalized()
    return math.degrees(a.angle(b))


def max_matrix_delta(a, b) -> float:
    return max(abs(float(a[i][j]) - float(b[i][j])) for i in range(4) for j in range(4))


def close(actual, expected, tol=1e-6):
    assert abs(float(actual) - float(expected)) <= tol, (actual, expected)


def operator_done(result, label):
    log(label, result)
    assert result == {"FINISHED"}, (label, result)


def model_summary():
    finish_inspector = mod("ui.finish_inspector")
    model = finish_inspector.build_model(bpy.context)
    controls = {str(control.key): str(control.text) for control in model.controls}
    return model, controls


def select_inspector_camera(camera, keep=None):
    """Make the camera the active object so the contextual Inspector shows the Camera panel."""
    scene = window().scene
    layer = bpy.context.view_layer
    for obj in scene.objects:
        obj.select_set(False)
    camera.select_set(True)
    if keep is not None and keep.name in scene.objects:
        keep.select_set(True)
    layer.objects.active = camera
    scene.camera = camera
    bpy.context.view_layer.update()


def part_centre(obj):
    points = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
    return tuple(sum(point[i] for point in points) / 8.0 for i in range(3))


STEPS: list = []
STATE: dict = {}


def step(func):
    STEPS.append(func)
    return func


@step
def s_setup():
    win = window()
    scene = win.scene
    area = main_area(win)
    core = mod("core.camera")
    camera_ops = mod("ui.camera_ops")
    with Ctx(area):
        operator_done(
            bpy.ops.plinth.apply_studio_preset("EXEC_DEFAULT", preset_id="clean_white"),
            "PRESET_CLEAN_WHITE",
        )
        operator_done(
            bpy.ops.plinth.cam_select("EXEC_DEFAULT", name=core.FREE_CAMERA_NAME),
            "SELECT_FREE_CAMERA",
        )
        operator_done(bpy.ops.plinth.cam_frame("EXEC_DEFAULT"), "FRAME_MODEL")
    camera = scene.camera
    assert camera is not None and camera.name == core.FREE_CAMERA_NAME, camera
    space = area.spaces.active
    space.region_3d.view_perspective = "CAMERA"
    space.shading.type = "RENDERED"
    space.lock_camera = True
    camera_ops.activate_navigate_tool(bpy.context)
    select_inspector_camera(camera)
    # Keep the product part selected too, with the camera active for the Inspector.
    part = scene.objects.get("Speaker Body")
    if part is None:
        part = next(obj for obj in scene.objects if obj.type == "MESH")
    part.select_set(True)
    layer = bpy.context.view_layer
    layer.objects.active = camera
    bpy.context.view_layer.update()
    STATE["part"] = part.name
    STATE["lens0"] = float(camera.data.lens)
    model, controls = model_summary()
    assert model.object_heading == "Camera: Free Camera", model.object_heading
    assert "camera:azimuth" in controls and "camera:distance" in controls, sorted(controls)
    tool = bpy.data.workspaces["Studio"].tools.from_space_view3d_mode("OBJECT", create=False)
    assert tool is not None and tool.idname == "plinth.navigate", tool
    log(
        "SETUP",
        "camera",
        camera.name,
        "scene_camera",
        scene.camera.name,
        "part",
        part.name,
        "view",
        space.region_3d.view_perspective,
        "shading",
        space.shading.type,
        "lock_camera",
        space.lock_camera,
        "studio_tool",
        tool.idname,
        "inspector",
        model.object_heading,
        "controls",
        sorted(controls),
    )


@step
def s_set_target_and_tumble():
    win = window()
    scene = win.scene
    area = main_area(win)
    region = region_of(area)
    rv3d = area.spaces.active.region_3d
    camera = scene.camera
    builder = mod("ui.camera_builder")
    part = scene.objects[STATE["part"]]
    centre = part_centre(part)
    bpy.context.view_layer.update()
    co2d = view3d_utils.location_3d_to_region_2d(
        region, rv3d, Vector(centre)
    )
    assert co2d is not None, centre
    origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, co2d)
    direction = view3d_utils.region_2d_to_vector_3d(region, rv3d, co2d)
    before_pos = position(camera)
    with Ctx(area):
        operator_done(
            bpy.ops.plinth.cam_set_target(
                "EXEC_DEFAULT",
                mode="PART",
                ray_origin=tuple(origin),
                ray_direction=tuple(direction),
                animate=False,
            ),
            "SET_TARGET_PART",
        )
    resolved = builder.resolve_target(
        scene, "PART", ray_origin=tuple(origin), ray_direction=tuple(direction)
    )
    assert resolved is not None
    target, hit_obj = resolved
    expected_centre = part_centre(hit_obj)
    assert max(abs(a - b) for a, b in zip(target, expected_centre, strict=True)) <= 1e-6
    # Criterion 2: the camera position is unchanged and the view axis passes through
    # the new target (the orientation re-aims at the resolved part).
    assert max(abs(a - b) for a, b in zip(position(camera), before_pos, strict=True)) <= 1e-6
    axis = angle_deg(forward(camera), Vector(target) - Vector(position(camera)))
    assert axis < 0.01, axis
    select_inspector_camera(camera, keep=hit_obj)
    log(
        "SET_TARGET",
        "mode PART",
        "hit",
        hit_obj.name,
        "selected",
        [obj.name for obj in scene.objects if obj.select_get()],
        "target",
        tuple(round(v, 6) for v in target),
        "part_centre",
        tuple(round(v, 6) for v in expected_centre),
        "axis_angle_deg",
        round(axis, 6),
        "camera_unchanged",
        True,
    )
    # LMB drag: tumble around the Part target (same execute path as the modal drag).
    target_before = target_of(camera, builder, scene)
    distance_before = builder.get_distance(camera, scene)
    matrix_before = matrix_of(camera)
    with Ctx(area):
        operator_done(
            bpy.ops.plinth.cam_tumble("EXEC_DEFAULT", delta_az=30.0, delta_inc=14.0),
            "TUMBLE_LMB_DRAG",
        )
    assert max_matrix_delta(matrix_of(camera), matrix_before) > 1e-3
    target_after = target_of(camera, builder, scene)
    assert max(abs(a - b) for a, b in zip(target_before, target_after, strict=True)) <= 1e-5
    close(builder.get_distance(camera, scene), distance_before, 1e-5)
    values = builder.spherical_values(camera, scene)
    log(
        "TUMBLE_OK",
        "target_kept",
        tuple(round(v, 6) for v in target_after),
        "distance",
        round(values["distance"], 4),
        "azimuth",
        round(values["azimuth"], 2),
        "inclination",
        round(values["inclination"], 2),
    )
    shot("B-01_set_target_part_tumble.png")


@step
def s_pan():
    win = window()
    scene = win.scene
    area = main_area(win)
    camera = scene.camera
    builder = mod("ui.camera_builder")
    before_pos = position(camera)
    before_target = target_of(camera, builder, scene)
    before_fwd = forward(camera)
    with Ctx(area):
        operator_done(
            bpy.ops.plinth.cam_pan("EXEC_DEFAULT", delta_x=160.0, delta_y=-80.0),
            "PAN_MMB_DRAG",
        )
    after_pos = position(camera)
    after_target = target_of(camera, builder, scene)
    move_cam = tuple(after_pos[i] - before_pos[i] for i in range(3))
    move_target = tuple(after_target[i] - before_target[i] for i in range(3))
    assert max(abs(move_cam[i] - move_target[i]) for i in range(3)) <= 1e-5
    assert max(abs(a - b) for a, b in zip(after_pos, before_pos, strict=True)) > 1e-4
    assert angle_deg(forward(camera), before_fwd) < 1e-4
    log(
        "PAN_OK",
        "camera_move",
        tuple(round(v, 5) for v in move_cam),
        "target_move",
        tuple(round(v, 5) for v in move_target),
        "view_direction_kept",
        True,
    )
    shot("B-02_pan.png")


@step
def s_dolly():
    win = window()
    scene = win.scene
    area = main_area(win)
    camera = scene.camera
    builder = mod("ui.camera_builder")
    before_pos = position(camera)
    before_fwd = forward(camera)
    before_distance = builder.get_distance(camera, scene)
    with Ctx(area):
        operator_done(
            bpy.ops.plinth.cam_dolly("EXEC_DEFAULT", steps=2.0), "DOLLY_WHEEL"
        )
    after_distance = builder.get_distance(camera, scene)
    after_pos = position(camera)
    move = Vector(after_pos) - Vector(before_pos)
    assert abs(after_distance - before_distance) > 1e-4
    assert angle_deg(forward(camera), before_fwd) < 1e-4
    assert angle_deg(move, forward(camera)) < 0.05, angle_deg(move, forward(camera))
    log(
        "DOLLY_OK",
        "distance",
        round(before_distance, 5),
        "->",
        round(after_distance, 5),
        "view_direction_kept",
        True,
    )
    shot("B-03_dolly.png")


@step
def s_fov():
    win = window()
    scene = win.scene
    area = main_area(win)
    camera = scene.camera
    before_pos = position(camera)
    before_lens = float(camera.data.lens)
    with Ctx(area):
        operator_done(bpy.ops.plinth.cam_fov("EXEC_DEFAULT", steps=3.0), "FOV_ALT_WHEEL")
    after_lens = float(camera.data.lens)
    assert abs(after_lens - before_lens) > 0.1, (before_lens, after_lens)
    assert max(
        abs(a - b) for a, b in zip(position(camera), before_pos, strict=True)
    ) <= 1e-6
    log(
        "FOV_OK",
        "lens_mm",
        round(before_lens, 3),
        "->",
        round(after_lens, 3),
        "camera_position_kept",
        True,
    )
    shot("B-04_fov.png")


@step
def s_twist():
    win = window()
    scene = win.scene
    area = main_area(win)
    camera = scene.camera
    builder = mod("ui.camera_builder")
    before_pos = position(camera)
    before_fwd = forward(camera)
    before_twist = builder.spherical_values(camera, scene)["twist"]
    with Ctx(area):
        operator_done(
            bpy.ops.plinth.cam_twist("EXEC_DEFAULT", delta_deg=14.0),
            "TWIST_CTRL_ALT_WHEEL",
        )
    after_twist = builder.spherical_values(camera, scene)["twist"]
    assert max(
        abs(a - b) for a, b in zip(position(camera), before_pos, strict=True)
    ) <= 1e-6
    assert angle_deg(forward(camera), before_fwd) < 1e-3
    assert abs(after_twist - before_twist) > 1.0
    log(
        "TWIST_OK",
        "twist_deg",
        round(before_twist, 2),
        "->",
        round(after_twist, 2),
        "position_and_view_kept",
        True,
    )
    shot("B-05_twist.png")


@step
def s_add_tumble_unsaved():
    win = window()
    scene = win.scene
    area = main_area(win)
    builder = mod("ui.camera_builder")
    with Ctx(area):
        operator_done(bpy.ops.plinth.cam_add("EXEC_DEFAULT"), "ADD_CAMERA")
    camera = scene.camera
    assert camera is not None and camera.name == "Camera 1", camera
    with Ctx(area):
        operator_done(bpy.ops.plinth.cam_save("EXEC_DEFAULT"), "SAVE_CAMERA_1")
    saved_matrix = matrix_of(camera)
    assert not builder.is_unsaved(camera, scene)
    with Ctx(area):
        operator_done(
            bpy.ops.plinth.cam_tumble("EXEC_DEFAULT", delta_az=-22.0, delta_inc=9.0),
            "TUMBLE_CAMERA_1",
        )
    assert builder.is_unsaved(camera, scene)
    select_inspector_camera(camera)
    model, controls = model_summary()
    assert model.object_heading == "Camera: Camera 1", model.object_heading
    assert "(unsaved)" in controls["camera:select"], controls["camera:select"]
    STATE["camera1_saved_matrix"] = saved_matrix
    log(
        "UNSAVED_OK",
        "camera",
        camera.name,
        "inspector",
        model.object_heading,
        "camera_row",
        controls["camera:select"],
    )
    shot("B-06_add_camera_unsaved.png")


@step
def s_reset():
    win = window()
    scene = win.scene
    area = main_area(win)
    builder = mod("ui.camera_builder")
    camera = scene.camera
    assert camera.name == "Camera 1", camera
    with Ctx(area):
        operator_done(bpy.ops.plinth.cam_reset("EXEC_DEFAULT"), "RESET_CAMERA_1")
    assert not builder.is_unsaved(camera, scene)
    saved_matrix = STATE["camera1_saved_matrix"]
    delta = max_matrix_delta(matrix_of(camera), saved_matrix)
    assert delta <= 1e-5, delta
    select_inspector_camera(camera)
    model, controls = model_summary()
    assert "(unsaved)" not in controls["camera:select"], controls["camera:select"]
    log(
        "RESET_OK",
        "camera",
        camera.name,
        "matrix_delta",
        round(delta, 8),
        "camera_row",
        controls["camera:select"],
    )
    shot("B-07_reset.png")


@step
def s_lock_noop():
    win = window()
    scene = win.scene
    area = main_area(win)
    builder = mod("ui.camera_builder")
    camera_ops = mod("ui.camera_ops")
    camera = scene.camera
    assert camera.name == "Camera 1"
    with Ctx(area):
        operator_done(bpy.ops.plinth.cam_lock("EXEC_DEFAULT"), "LOCK_CAMERA_1")
    assert builder.is_locked(camera)
    locked_matrix = matrix_of(camera)
    locked_lens = float(camera.data.lens)
    with Ctx(area):
        assert camera_ops.PLINTH_OT_cam_tumble.poll(bpy.context) is False
        assert camera_ops.PLINTH_OT_cam_pan.poll(bpy.context) is False
        assert camera_ops.PLINTH_OT_cam_dolly.poll(bpy.context) is False
        assert camera_ops.PLINTH_OT_cam_fov.poll(bpy.context) is False
        assert camera_ops.PLINTH_OT_cam_twist.poll(bpy.context) is False
        results = {}
        for name, call in (
            (
                "tumble",
                lambda: bpy.ops.plinth.cam_tumble(
                    "EXEC_DEFAULT", delta_az=25.0, delta_inc=10.0
                ),
            ),
            (
                "pan",
                lambda: bpy.ops.plinth.cam_pan(
                    "EXEC_DEFAULT", delta_x=120.0, delta_y=-60.0
                ),
            ),
            ("dolly", lambda: bpy.ops.plinth.cam_dolly("EXEC_DEFAULT", steps=2.0)),
            ("fov", lambda: bpy.ops.plinth.cam_fov("EXEC_DEFAULT", steps=3.0)),
            ("twist", lambda: bpy.ops.plinth.cam_twist("EXEC_DEFAULT", delta_deg=15.0)),
        ):
            try:
                results[name] = call()
            except RuntimeError as exc:  # poll() refused the operator: "Camera is locked"
                results[name] = f"poll_blocked: {exc}"
    assert all(
        result == {"CANCELLED"} or "Camera is locked" in str(result)
        for result in results.values()
    ), results
    assert max_matrix_delta(matrix_of(camera), locked_matrix) <= 0.0
    close(camera.data.lens, locked_lens)
    select_inspector_camera(camera)
    log(
        "LOCKED_DRAG_NOOP",
        "camera",
        camera.name,
        "locked",
        builder.is_locked(camera),
        "poll",
        False,
        "operators",
        results,
        "matrix_unchanged",
        True,
        "lens_unchanged",
        locked_lens,
    )
    shot("B-08_locked_drag_noop.png")


@step
def s_layout_box_select():
    win = window()
    layout = bpy.data.workspaces.get("Layout")
    assert layout is not None, [ws.name for ws in bpy.data.workspaces]
    if win.workspace.name != "Layout":
        # Window.workspace is read-only to scripts in Blender 5.2; the workspace cycle
        # operator switches asynchronously on the next UI tick, so retry from the timer.
        attempts = int(STATE.get("layout_attempts", 0)) + 1
        STATE["layout_attempts"] = attempts
        if attempts > 8:
            raise AssertionError(f"could not switch to Layout: {win.workspace.name}")
        bpy.ops.screen.workspace_cycle("INVOKE_DEFAULT", direction="NEXT")
        return "retry"
    area = main_area(win)
    region = region_of(area)
    space = area.spaces.active
    camera_ops = mod("ui.camera_ops")
    with Ctx(area):
        assert camera_ops.PLINTH_OT_cam_tumble.poll(bpy.context) is False
        assert camera_ops.PLINTH_OT_cam_pan.poll(bpy.context) is False
        assert camera_ops.PLINTH_OT_cam_dolly.poll(bpy.context) is False
        tool = win.workspace.tools.from_space_view3d_mode("OBJECT", create=False)
        tool_id = tool.idname if tool is not None else None
        assert tool_id != "plinth.navigate", tool_id
        for obj in win.scene.objects:
            obj.select_set(False)
        bpy.context.view_layer.update()
        result = bpy.ops.view3d.select_box(
            "EXEC_DEFAULT",
            xmin=int(region.width * 0.15),
            xmax=int(region.width * 0.85),
            ymin=int(region.height * 0.15),
            ymax=int(region.height * 0.85),
            wait_for_input=False,
            mode="SET",
        )
    selected = sorted(obj.name for obj in win.scene.objects if obj.select_get())
    assert result == {"FINISHED"}, result
    assert selected, "box-select selected nothing in Layout"
    log(
        "LAYOUT_BOX_SELECT",
        "workspace",
        win.workspace.name,
        "tool",
        tool_id,
        "camera_poll",
        False,
        "select_box",
        result,
        "selected",
        selected,
        "view",
        space.region_3d.view_perspective,
    )
    shot("B-09_layout_box_select.png")


_INDEX = [0]


def _tick():
    index = _INDEX[0]
    if index >= len(STEPS):
        log("GUI_CAMERA_DONE")
        bpy.ops.wm.quit_blender()
        return None
    try:
        retry = STEPS[index]()
    except Exception:
        log("STEP_FAILED", index, STEPS[index].__name__, traceback.format_exc())
        log("GUI_CAMERA_ABORTED")
        bpy.ops.wm.quit_blender()
        return None
    if retry == "retry":
        return 0.5
    _INDEX[0] = index + 1
    log("STEP_OK", STEPS[index].__name__)
    return 0.8


LOG.write_text("", encoding="utf-8")
SHOTS.mkdir(parents=True, exist_ok=True)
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
