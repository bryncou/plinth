# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Drag light pins on the HDRI picture, then undo and cancel, in a real Studio window.

Run it like ``gui_pick_and_highlight.py`` (simulated events through Blender's own event
queue) with ``--enable-event-simulate``; on Linux the same presses can come from xdotool.
It switches to the Environment tab's HDRI Editor page, finds the picture on screen from two
screenshots, then does five drags in a row: presses away from a pin jump it there and keep
it under the pointer, presses on a pin move it by exactly the pointer distance. Ctrl+Z once
undoes one drag and Esc puts a pin back. It also saves screenshots of both pages.
Exit status 0 and ``HDRI_DRAG_OK`` mean every step held.
"""

import importlib
import math
import os
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gui_pick_and_highlight as gui  # noqa: E402  (also opens the Studio and starts `steps`)

FINISHED = {"FINISHED"}
SHOTS = Path(os.environ.get("PLINTH_GUI_SHOTS", "/tmp/plinth-hdri-shots"))


def mod(name: str):
    return importlib.import_module(f"{gui.MODULE}.{name}")


def window():
    return gui.window()


def properties():
    area = next(area for area in window().screen.areas if area.type == "PROPERTIES")
    region = next(region for region in area.regions if region.type == "WINDOW")
    return area, region


def redraw() -> None:
    with bpy.context.temp_override(window=window()):
        try:
            bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
        except Exception:  # noqa: BLE001
            pass


def screenshot(path: Path) -> np.ndarray:
    """The window pixels, bottom row first, as window coordinates."""
    with bpy.context.temp_override(window=window()):
        result = bpy.ops.screen.screenshot(filepath=str(path))
    assert result == FINISHED, result
    image = bpy.data.images.load(str(path), check_existing=False)
    width, height = image.size
    pixels = np.empty(width * height * 4, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    bpy.data.images.remove(image)
    return pixels.reshape(height, width, 4)[..., :3]


def hdri_image(name: str, bright: bool):
    """A packed float HDRI whose pixels are easy to tell apart on screen."""
    width, height = 128, 64
    pixels = np.ones((height, width, 4), dtype=np.float32)
    if bright:
        across = (np.arange(width) + 0.5) / width
        down = (np.arange(height) + 0.5) / height
        pixels[..., 0] = 0.45 + 0.4 * across[None, :]
        pixels[..., 1] = 0.35 + 0.4 * down[:, None]
        pixels[..., 2] = 0.2
    else:
        pixels[..., :3] = 0.04
    image = bpy.data.images.new(name, width, height, float_buffer=True)
    image.colorspace_settings.name = "Linear Rec.709"
    image.pixels.foreach_set(pixels.ravel())
    image.pack()
    return image


def send(kind: str, value: str, spot, **modifiers) -> None:
    window().event_simulate(type=kind, value=value, x=spot[0], y=spot[1], **modifiers)


def drag(start, end, steps=4, cancel=False):
    """Press at ``start``, move to ``end`` in steps, release (or Esc when cancelling)."""
    gui.move(start)
    yield
    send("LEFTMOUSE", "PRESS", start)
    yield
    for index in range(1, steps + 1):
        spot = (
            int(round(start[0] + (end[0] - start[0]) * index / steps)),
            int(round(start[1] + (end[1] - start[1]) * index / steps)),
        )
        gui.move(spot)
        yield
    if cancel:
        gui.tap("ESC", end)
        yield
        send("LEFTMOUSE", "RELEASE", end)
        yield
    else:
        send("LEFTMOUSE", "RELEASE", end)
        yield
    yield



def steps():
    win = window()
    scene = win.scene
    env_tab = mod("ui.environment_tab")
    env_rig = mod("ui.environment_rig")
    env_core = importlib.import_module(f"{gui.MODULE}.core.environment")
    project_tabs = mod("ui.project_tabs")

    with bpy.context.temp_override(window=win, scene=scene):
        project_tabs.set_tab(bpy.context, "ENVIRONMENT")
    for _ in range(10):
        redraw()
        yield

    dark = hdri_image("Drag HDRI Dark", False)
    bright = hdri_image("Drag HDRI Bright", True)
    world = env_rig.new_environment("Drag HDRI", dark)
    env_rig.activate(scene, world)
    pin = env_rig.add_pin(scene, world)
    pin.inputs["Azimuth"].default_value = 0.2
    pin.inputs["Elevation"].default_value = 0.1
    pin.inputs["Size"].default_value = math.radians(30.0)
    bpy.context.window_manager.plinth_env["pin"] = pin.name
    bpy.context.window_manager.plinth_env.page = "EDITOR"
    env_tab.build_preview(world)
    for _ in range(6):
        redraw()
        yield
    assert env_rig.thumbnail_ready(dark), "the preview did not build"

    # Two screenshots, swapping only the HDRI image: where they differ is the picture.
    SHOTS.mkdir(parents=True, exist_ok=True)
    first = screenshot(SHOTS / "find-picture-a.png")
    env_rig.hdri_node(world).image = bright
    env_tab.build_preview(world)
    for _ in range(4):
        redraw()
        yield
    second = screenshot(SHOTS / "find-picture-b.png")
    _area, region = properties()
    changed = np.abs(first - second).max(axis=2) > 0.05
    inside = changed[
        region.y : region.y + region.height,
        region.x : region.x + region.width,
    ]
    rows = np.flatnonzero(inside.any(axis=1)) + region.y
    columns = np.flatnonzero(inside.any(axis=0)) + region.x
    assert len(rows) > 20 and len(columns) > 40, (len(rows), len(columns))
    bottom, top = int(rows[0]), int(rows[-1]) + 1
    left, right = int(columns[0]), int(columns[-1]) + 1
    width_px, height_px = right - left, top - bottom
    unit = 20.0 * bpy.context.preferences.system.ui_scale
    units = max(1, min(16, int(region.width / unit - 2.6)))
    assert abs(width_px - units * unit) <= 0.05 * units * unit, (
        width_px,
        units,
        unit,
        region.width,
    )
    assert abs(height_px - width_px / 2.0) <= 2, (width_px, height_px)
    columns_count, rows_count = env_tab._GRID["size"]
    assert (columns_count, rows_count) == (units * 2, units), (columns_count, rows_count)
    grid_width = float(env_tab._GRID["width"])
    cell = width_px / columns_count
    print(
        f"[hdri-drag] picture {left},{bottom} {width_px}x{height_px} "
        f"units={units} cells={columns_count}x{rows_count} "
        f"scale={bpy.context.preferences.system.ui_scale} "
        f"win={win.width}x{win.height} shot={first.shape[1]}x{first.shape[0]} "
        f"properties={region.x},{region.y} {region.width}x{region.height} "
        f"grid={grid_width}",
        flush=True,
    )

    def cell_center(column: int, row: int) -> tuple[int, int]:
        return (
            int(round(left + (column + 0.5) * cell)),
            int(round(top - (row + 0.5) * cell)),
        )

    def pin_uv() -> tuple[float, float]:
        rotation = env_tab.rotation_radians(world) or 0.0
        return env_core.picture_uv(
            pin.inputs["Azimuth"].default_value,
            pin.inputs["Elevation"].default_value,
            rotation,
        )

    def pointer_uv(spot) -> tuple[float, float]:
        return (spot[0] - left) / width_px, (spot[1] - bottom) / height_px

    def cell_distance(across: float, down: float) -> float:
        return max(abs(across) * columns_count, abs(down) * rows_count)

    rotation = env_tab.rotation_radians(world) or 0.0

    def away_cell() -> tuple[int, int]:
        u, v = pin_uv()
        candidates = [
            (1, rows_count - 2),
            (columns_count - 2, rows_count - 2),
            (1, 1),
            (columns_count - 2, 1),
            (columns_count // 2, 1),
            (columns_count // 2, rows_count - 2),
        ]
        for column, row in candidates:
            cu = (column + 0.5) / columns_count
            cv = 1.0 - (row + 0.5) / rows_count
            if cell_distance(u - cu, v - cv) > 4.0:
                return column, row
        raise AssertionError("no cell is far from the pin")

    def inward(start, cells_across: int, cells_up: int):
        x, y = start
        dx, dy = cells_across * cell, cells_up * cell
        if x + dx > right - 2 * cell or x + dx < left + 2 * cell:
            dx = -dx
        if y + dy > top - 2 * cell or y + dy < bottom + 2 * cell:
            dy = -dy
        return int(round(x + dx)), int(round(y + dy))

    positions = []
    for turn in range(5):
        before = (
            pin.inputs["Azimuth"].default_value,
            pin.inputs["Elevation"].default_value,
        )
        positions.append(before)
        if turn % 2 == 0:
            # Pressed away from the pin: it jumps to the pointer and follows it.
            column, row = away_cell()
            start = cell_center(column, row)
            end = inward(start, 3, 1)
            yield from drag(start, end)
        else:
            # Pressed on the pin: it moves by exactly the pointer distance.
            u, v = pin_uv()
            start = (
                int(round(left + u * width_px)),
                int(round(bottom + v * height_px)),
            )
            end = inward(start, 3, 2)
            yield from drag(start, end)
        after = (
            pin.inputs["Azimuth"].default_value,
            pin.inputs["Elevation"].default_value,
        )
        assert after != before, f"drag {turn + 1} did not register"
        assert not env_tab._GRID["busy"], f"drag {turn + 1} left the grid busy"
        u, v = pin_uv()
        if turn % 2 == 0:
            pu, pv = pointer_uv(end)
            distance = cell_distance(u - pu, v - pv)
            assert distance < 1.0, f"drag {turn + 1}: pin {distance:.2f} cells from pointer"
        else:
            u0, v0 = env_core.picture_uv(before[0], before[1], rotation)
            want_u = (u0 + (end[0] - start[0]) / grid_width) % 1.0
            want_v = v0 + (end[1] - start[1]) / (grid_width / 2.0)
            assert abs((u - want_u + 0.5) % 1.0 - 0.5) * columns_count < 0.05, (
                turn + 1,
                u,
                want_u,
            )
            assert abs(v - want_v) * rows_count < 0.05, (turn + 1, v, want_v)

    # Ctrl+Z once puts back the pin where it was before the fifth drag only.
    undo_spot = (left + width_px // 2, bottom + height_px // 2)
    gui.move(undo_spot)
    yield
    send("Z", "PRESS", undo_spot, ctrl=True)
    send("Z", "RELEASE", undo_spot, ctrl=True)
    for _ in range(4):
        yield
    # Undo reloads the file data, so the node is looked up again.
    world = bpy.context.scene.world
    pin = env_tab.active_pin(world)
    assert pin is not None
    restored = (
        pin.inputs["Azimuth"].default_value,
        pin.inputs["Elevation"].default_value,
    )
    assert abs(restored[0] - positions[-1][0]) < 1.0e-4, (restored, positions[-1])
    assert abs(restored[1] - positions[-1][1]) < 1.0e-4, (restored, positions[-1])

    # Esc puts a pin back.
    before = (
        pin.inputs["Azimuth"].default_value,
        pin.inputs["Elevation"].default_value,
    )
    u, v = pin_uv()
    start = (
        int(round(left + u * width_px)),
        int(round(bottom + v * height_px)),
    )
    end = inward(start, 3, 1)
    yield from drag(start, end, cancel=True)
    after = (
        pin.inputs["Azimuth"].default_value,
        pin.inputs["Elevation"].default_value,
    )
    assert abs(after[0] - before[0]) < 1.0e-4 and abs(after[1] - before[1]) < 1.0e-4, (
        before,
        after,
    )
    assert not env_tab._GRID["busy"], "Esc left the grid busy"

    # Screenshots: the HDRI Editor page, then the Settings page, with Contrast 2 and
    # Rotation 90 degrees.
    bpy.context.window_manager.plinth_env.contrast = 2.0
    bpy.context.window_manager.plinth_env.rotation = math.pi / 2.0
    bpy.context.window_manager.plinth_env.page = "EDITOR"
    for _ in range(6):
        redraw()
        yield
    editor_shot = SHOTS / "hdri-editor.png"
    screenshot(editor_shot)
    bpy.context.window_manager.plinth_env.page = "SETTINGS"
    for _ in range(6):
        redraw()
        yield
    settings_shot = SHOTS / "settings-contrast2-rotation90.png"
    screenshot(settings_shot)
    assert editor_shot.is_file() and settings_shot.is_file()


gui.steps = steps
gui.OK_MESSAGE = "HDRI_DRAG_OK"

