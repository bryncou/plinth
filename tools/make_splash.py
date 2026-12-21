#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate the Plinth Studio splash images (Stage 01b requirement 9).

Run inside headless Blender::

    blender -b --factory-startup --python tools/make_splash.py

Writes ``splash_2x.png`` (1002x500) and ``splash.png`` (501x250) into the app template
(``addon/plinth/app_template/plinth_studio/`` and the ``app_template/`` mirror). The image is
self-made: the wordmark in Blender's built-in UI font, on Blender's own default dark splash
background, over one Cycles render of the template's sample product. Blender's background
colour is read from Blender's own bundled ``datafiles/splash.png`` (or the active theme when
that file is absent) so no colour literal lives in this script.
"""

from __future__ import annotations

import shutil
import struct
import tempfile
import zlib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ADDON_DIR = REPO_ROOT / "addon" / "plinth"
TEMPLATE_DIR = ADDON_DIR / "app_template" / "plinth_studio"
MIRROR_DIR = REPO_ROOT / "app_template" / "plinth_studio"
WORDMARK = ADDON_DIR / "assets" / "icons" / "wordmark.png"
WIDTH_2X, HEIGHT_2X = 1002, 500


def _ensure_addon_path() -> None:
    path = str(REPO_ROOT / "addon")
    import sys

    if path not in sys.path:
        sys.path.insert(0, path)


def _write_png(path: Path, width: int, height: int, rgba: bytes) -> None:
    """Write an 8-bit RGBA PNG (rows given top to bottom)."""
    raw = bytearray()
    stride = width * 4
    for row in range(height):
        raw.append(0)  # filter type 0 (None)
        raw.extend(rgba[row * stride : (row + 1) * stride])

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + chunk(b"IEND", b"")
    )


def _read_image(path: Path) -> tuple[int, int, list[float]]:
    """Load an image with Blender and return (width, height, RGBA floats bottom-up)."""
    import bpy

    image = bpy.data.images.load(str(path), check_existing=False)
    width, height = int(image.size[0]), int(image.size[1])
    pixels = list(image.pixels[:])
    return width, height, pixels


def _background_rgb() -> tuple[int, int, int]:
    """Blender's default dark splash background, read from Blender's own splash image."""
    import bpy

    try:
        base = Path(bpy.utils.system_resource("DATAFILES") or "")
        splash = base / "splash.png"
        if splash.is_file():
            width, _height, pixels = _read_image(splash)
            index = 0
            return tuple(int(round(min(1.0, max(0.0, pixels[index + c])) * 255)) for c in range(3))  # type: ignore[return-value]
    except Exception:  # noqa: BLE001
        pass
    # Fallback: the active theme's widget background (linear) converted to sRGB bytes.
    _ensure_addon_path()
    from plinth.core import colour as colour_core

    theme = bpy.context.preferences.themes[0]
    red, green, blue, _alpha = theme.user_interface.wcol_regular.inner
    return tuple(
        int(round(colour_core.linear_to_srgb(component) * 255)) for component in (red, green, blue)
    )  # type: ignore[return-value]


def _scale_nearest(
    pixels: list[float], width: int, height: int, new_w: int, new_h: int
) -> list[float]:
    out: list[float] = [0.0] * (new_w * new_h * 4)
    for y in range(new_h):
        sy = min(height - 1, int(y * height / new_h))
        for x in range(new_w):
            sx = min(width - 1, int(x * width / new_w))
            source = (sy * width + sx) * 4
            target = (y * new_w + x) * 4
            out[target : target + 4] = pixels[source : source + 4]
    return out


def _render_product(path: Path) -> None:
    """Render the template's sample product with a transparent film."""
    import bpy

    startup = TEMPLATE_DIR / "startup.blend"
    bpy.ops.wm.open_mainfile(filepath=str(startup), load_ui=False)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 48
    scene.render.resolution_x = WIDTH_2X
    scene.render.resolution_y = HEIGHT_2X
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.filepath = str(path)
    camera = scene.camera
    if camera is not None and camera.data is not None:
        camera.data.shift_x = -0.34  # push the product to the right of the wordmark
    bpy.ops.render.render(write_still=True)


def _composite(product: Path, out_2x: Path, out_1x: Path) -> None:
    """Composite background, product render and wordmark; write both splash files."""
    background = _background_rgb()
    canvas = [float(value) / 255.0 for value in (*background, 255)] * (WIDTH_2X * HEIGHT_2X)
    _pw, _ph, product_pixels = _read_image(product)
    for index in range(WIDTH_2X * HEIGHT_2X):
        alpha = product_pixels[index * 4 + 3]
        if alpha <= 0.0:
            continue
        base = index * 4
        for channel in range(3):
            canvas[base + channel] = product_pixels[base + channel] * alpha + canvas[
                base + channel
            ] * (1.0 - alpha)
    word_w, word_h, word_pixels = _read_image(WORDMARK)
    scaled_w, scaled_h = int(word_w * 1.5), int(word_h * 1.5)
    scaled = _scale_nearest(word_pixels, word_w, word_h, scaled_w, scaled_h)
    offset_x = int(WIDTH_2X * 0.06)
    offset_y = int((HEIGHT_2X - scaled_h) * 0.5)
    for y in range(scaled_h):
        canvas_y = offset_y + y
        if canvas_y >= HEIGHT_2X:
            break
        for x in range(scaled_w):
            canvas_x = offset_x + x
            if canvas_x >= WIDTH_2X:
                break
            source = (y * scaled_w + x) * 4
            alpha = scaled[source + 3]
            base = (canvas_y * WIDTH_2X + canvas_x) * 4
            for channel in range(3):
                canvas[base + channel] = scaled[source + channel] * alpha + canvas[
                    base + channel
                ] * (1.0 - alpha)
    # Pixels are bottom-up; PNG rows are top-down.
    rows = bytearray()
    for row in range(HEIGHT_2X - 1, -1, -1):
        for column in range(WIDTH_2X):
            base = (row * WIDTH_2X + column) * 4
            for channel in range(3):
                rows.append(int(round(min(1.0, max(0.0, canvas[base + channel])) * 255)))
            rows.append(255)
    _write_png(out_2x, WIDTH_2X, HEIGHT_2X, bytes(rows))
    # 1x: average each 2x2 block.
    width_1x, height_1x = WIDTH_2X // 2, HEIGHT_2X // 2
    small = bytearray()
    for y in range(height_1x):
        for x in range(width_1x):
            totals = [0, 0, 0]
            for dy in (0, 1):
                for dx in (0, 1):
                    source = ((y * 2 + dy) * WIDTH_2X + (x * 2 + dx)) * 4
                    for channel in range(3):
                        totals[channel] += int(
                            round(min(1.0, max(0.0, canvas[source + channel])) * 255)
                        )
            for channel in range(3):
                small.append(totals[channel] // 4)
            small.append(255)
    _write_png(out_1x, width_1x, height_1x, bytes(small))


def main() -> int:
    tmp_dir = Path(tempfile.mkdtemp(prefix="plinth-splash-"))
    try:
        product = tmp_dir / "product.png"
        _render_product(product)
        out_2x = TEMPLATE_DIR / "splash_2x.png"
        out_1x = TEMPLATE_DIR / "splash.png"
        _composite(product, out_2x, out_1x)
        for name in ("splash.png", "splash_2x.png"):
            shutil.copyfile(TEMPLATE_DIR / name, MIRROR_DIR / name)
        print(f"Wrote {out_1x} and {out_2x}")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
