# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""See the image effects change in the Studio live view, in a real window.

Run it like ``gui_pick_and_highlight.py`` (with --enable-event-simulate) in a throw-away
``BLENDER_USER_RESOURCES`` directory. It opens the Studio, waits for the Cycles view to
settle, then screenshots the 3D view with everything off, with Vignette 1.0 / Size 0.2,
with Chromatic aberration 1.0 and with Noise mix 1.0. It checks that the vignette makes
the frame corners clearly darker and that Noise mix does not blank the picture.
Screenshots go to handback/img/image-live/. Exit status 0 and ``LIVE_EFFECTS_OK`` mean
every step held.
"""

import importlib
import os
import sys
import time
from pathlib import Path

import bpy
import numpy as np
from bpy_extras import view3d_utils

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gui_pick_and_highlight as gui  # noqa: E402  (also opens the Studio and starts `steps`)

FINISHED = {"FINISHED"}
REPO = Path(os.environ.get("PLINTH_REPO_ROOT", Path.cwd())).resolve()
SHOTS = Path(os.environ.get("PLINTH_GUI_SHOTS", str(REPO / "handback" / "img" / "image-live")))
SETTLE_SECONDS = float(os.environ.get("PLINTH_SETTLE_SECONDS", "12"))


def image_rig():
    return importlib.import_module(f"{gui.MODULE}.ui.image_rig")


def run_in_studio(operator, *args, **options):
    with bpy.context.temp_override(window=gui.window()):
        return operator(*args, **options)


def redraw_pump(seconds):
    """Redraw the window repeatedly so the Cycles RENDERED view settles."""
    win = gui.window()
    steps = max(1, int(round(float(seconds) / 0.25)))
    for _ in range(steps):
        try:
            with bpy.context.temp_override(window=win):
                bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.25)
    for _ in range(2):
        try:
            with bpy.context.temp_override(window=win):
                bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
        except Exception:  # noqa: BLE001
            pass


def shot(name: str, settle: float = SETTLE_SECONDS) -> Path:
    SHOTS.mkdir(parents=True, exist_ok=True)
    redraw_pump(settle)
    area, region = gui.viewport()
    path = SHOTS / name
    overrides = {"window": gui.window(), "area": area, "region": region}
    with bpy.context.temp_override(**overrides):
        result = bpy.ops.screen.screenshot_area(filepath=str(path))
        if result != FINISHED or not path.is_file():
            result = bpy.ops.screen.screenshot(filepath=str(path))
    assert result == FINISHED and path.is_file(), (name, result)
    return path


def load_pixels(path: Path):
    image = bpy.data.images.load(str(path), check_existing=False)
    try:
        width, height = (int(value) for value in image.size)
        raw = np.empty(width * height * 4, dtype=np.float32)
        image.pixels.foreach_get(raw)
        return raw.reshape(height, width, 4)[:, :, :3]
    finally:
        bpy.data.images.remove(image)


def frame_corners_window():
    """The camera frame's four corners in window coordinates (bottom-left origin)."""
    area, region = gui.viewport()
    scene = gui.window().scene
    camera = scene.camera
    rv3d = area.spaces.active.region_3d
    frame = camera.data.view_frame(scene=scene)
    points = []
    for local in frame:
        world = camera.matrix_world @ local
        spot = view3d_utils.location_3d_to_region_2d(region, rv3d, world)
        assert spot is not None, local
        points.append((region.x + spot.x, region.y + spot.y))
    return points, (area, region)


def image_offset(width: int, height: int, area) -> tuple[float, float]:
    """Window coordinates -> screenshot pixel coordinates (area-only or full window)."""
    if (width, height) == (int(area.width), int(area.height)):
        return float(area.x), float(area.y)
    return 0.0, 0.0


def patch_luma(pixels, x: float, y: float, radius: int = 4) -> float:
    height, width = pixels.shape[:2]
    cx = int(round(x))
    cy = int(round(y))
    x0, x1 = max(0, cx - radius), min(width, cx + radius + 1)
    y0, y1 = max(0, cy - radius), min(height, cy + radius + 1)
    patch = pixels[y0:y1, x0:x1]
    luma = 0.2126 * patch[..., 0] + 0.7152 * patch[..., 1] + 0.0722 * patch[..., 2]
    return float(luma.mean())


def measure(path: Path) -> dict[str, float]:
    pixels = load_pixels(path)
    height, width = pixels.shape[:2]
    corners, (area, _region) = frame_corners_window()
    offset_x, offset_y = image_offset(width, height, area)
    xs = [point[0] - offset_x for point in corners]
    ys = [point[1] - offset_y for point in corners]
    centre_x = sum(xs) / len(xs)
    centre_y = sum(ys) / len(ys)
    # Sample a little inside each camera-frame corner (2 % of the half frame towards the
    # centre) so the frame's own border line is left out and the vignette is well in effect.
    corner_values = []
    for x, y in zip(xs, ys, strict=True):
        inset_x = x + (centre_x - x) * 0.04
        inset_y = y + (centre_y - y) * 0.04
        corner_values.append(patch_luma(pixels, inset_x, inset_y))
    luma = 0.2126 * pixels[..., 0] + 0.7152 * pixels[..., 1] + 0.0722 * pixels[..., 2]
    return {
        "width": float(width),
        "height": float(height),
        "corners": float(np.mean(corner_values)),
        "centre": patch_luma(pixels, centre_x, centre_y),
        "whole": float(luma.mean()),
    }


def steps():
    scene = bpy.context.scene
    image = scene.plinth_image
    assert run_in_studio(bpy.ops.plinth.image_reset) == FINISHED
    for _wait in range(4):
        yield
    off_path = shot("live_1_off.png")
    off = measure(off_path)

    # Vignette: dragging Strength switches it on and the frame corners go darker.
    image.vignette_strength = 1.0
    image.vignette_size = 0.2
    vignette_path = shot("live_2_vignette.png")
    vignette = measure(vignette_path)
    assert vignette["corners"] < off["corners"] * 0.8, (off, vignette)
    assert abs(vignette["centre"] - off["centre"]) < max(0.15, off["centre"] * 0.4), (
        off,
        vignette,
    )

    # Chromatic aberration: the slider switches it on too.
    image.aberration_strength = 1.0
    aberration_path = shot("live_3_aberration.png")
    aberration = measure(aberration_path)

    # Noise mix: the live view has no Noisy Image pass, so it must not blank the picture.
    image.denoise_blend = 1.0
    noise_path = shot("live_4_noise_mix.png")
    noise = measure(noise_path)
    assert noise["whole"] > 0.5 * aberration["whole"], (aberration, noise)
    assert noise["centre"] > 0.5 * aberration["centre"], (aberration, noise)
    print(
        "LIVE_EFFECTS metrics",
        {"off": off, "vignette": vignette, "aberration": aberration, "noise": noise},
        flush=True,
    )


gui.steps = steps
gui.OK_MESSAGE = "LIVE_EFFECTS_OK"

