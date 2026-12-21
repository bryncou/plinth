#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate the Stage 08 label test images and ``expected_labels.json``.

Run with any Python 3.11+ (standard library only, no Pillow and no Blender)::

    python tests/data/gen_labels.py [--out-dir tests/data/labels]

Every image is a self-made geometric PNG with an alpha channel, generated from
deterministic formulas so re-running produces identical bytes on the same
platform.  Pixel hashes in ``expected_labels.json`` are over decoded RGBA bytes,
so tests can compare parsed content across platforms even if zlib's compressed
stream differs.  Licence: GPL-3.0-or-later (self-made; also dedicated CC0-1.0).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import struct
import zlib
from pathlib import Path
from typing import Any

RGBA = tuple[int, int, int, int]


def _chunk(kind: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(kind + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)


def write_png(path: Path, width: int, height: int, pixels: bytes) -> None:
    """Write an 8-bit non-interlaced RGBA PNG from raw row-major RGBA bytes."""
    if len(pixels) != width * height * 4:
        raise ValueError("pixel buffer has the wrong length")
    if width == 0 or height == 0 or width > 65535 or height > 65535:
        raise ValueError("unsupported PNG dimensions")
    rows = bytearray()
    stride = width * 4
    for y in range(height):
        rows.append(0)  # filter type 0 (None)
        rows.extend(pixels[y * stride : (y + 1) * stride])
    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    data = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(bytes(rows), 9))
        + _chunk(b"IEND", b"")
    )
    path.write_bytes(data)


def _image(width: int, height: int, fill: RGBA = (0, 0, 0, 0)) -> bytearray:
    return bytearray(bytes(fill) * (width * height))


def _set_pixel(img: bytearray, width: int, height: int, x: int, y: int, colour: RGBA) -> None:
    if 0 <= x < width and 0 <= y < height:
        offset = (y * width + x) * 4
        img[offset : offset + 4] = bytes(colour)


def _rect(
    img: bytearray,
    width: int,
    height: int,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    colour: RGBA,
) -> None:
    for y in range(max(0, y0), min(height, y1)):
        start = (y * width + max(0, x0)) * 4
        end = (y * width + min(width, x1)) * 4
        img[start:end] = bytes(colour) * ((end - start) // 4)


def _disc(
    img: bytearray,
    width: int,
    height: int,
    cx: float,
    cy: float,
    radius: float,
    colour: RGBA,
) -> None:
    for y in range(height):
        for x in range(width):
            dx = x + 0.5 - cx
            dy = y + 0.5 - cy
            if dx * dx + dy * dy <= radius * radius:
                _set_pixel(img, width, height, x, y, colour)


def make_alpha_256() -> bytearray:
    """256 x 256 target mark: opaque red/white shapes, soft halo, transparent background."""
    size = 256
    img = _image(size, size)
    for y in range(size):
        for x in range(size):
            dx = x + 0.5 - size / 2.0
            dy = y + 0.5 - size / 2.0
            radius = math.hypot(dx, dy)
            if radius <= 28.0:
                colour: RGBA = (192, 64, 48, 255)
            elif radius <= 64.0:
                colour = (238, 238, 238, 255)
            elif radius <= 84.0:
                colour = (192, 64, 48, 255)
            elif radius <= 104.0:
                colour = (238, 238, 238, 255)
            elif radius <= 114.0:
                colour = (238, 238, 238, 96)
            else:
                colour = (0, 0, 0, 0)
            _set_pixel(img, size, size, x, y, colour)
    return img


def make_logo_512() -> bytearray:
    """512 x 512 logo-like mark: a block 'P' on a teal disc with transparent corners."""
    size = 512
    img = _image(size, size)
    teal: RGBA = (24, 90, 140, 255)
    white: RGBA = (245, 245, 245, 255)
    _disc(img, size, size, 256.0, 256.0, 210.0, teal)
    _rect(img, size, size, 196, 126, 246, 386, white)
    _rect(img, size, size, 246, 126, 368, 176, white)
    _rect(img, size, size, 318, 176, 368, 306, white)
    _rect(img, size, size, 246, 256, 318, 306, white)
    _rect(img, size, size, 246, 176, 318, 256, teal)
    return img


def make_text_strip() -> bytearray:
    """512 x 128 transparent strip with dark text-like pseudo-glyph blocks."""
    width, height = 512, 128
    img = _image(width, height)
    ink: RGBA = (24, 24, 24, 255)
    x = 24
    glyph = 0
    while x + 20 <= width - 24:
        for row in range(7):
            for col in range(4):
                bit = (glyph * 31 + row * 17 + col * 7 + (glyph // 4) * 11) % 5
                if bit < 2:
                    _rect(
                        img,
                        width,
                        height,
                        x + col * 5,
                        29 + row * 10,
                        x + col * 5 + 5,
                        29 + row * 10 + 10,
                        ink,
                    )
        x += 26
        glyph += 1
        if glyph % 4 == 0:
            x += 10
    return img


def _qr_module(row: int, col: int, modules: int) -> bool:
    for finder_row, finder_col in ((0, 0), (0, modules - 7), (modules - 7, 0)):
        if finder_row <= row < finder_row + 7 and finder_col <= col < finder_col + 7:
            rr = row - finder_row
            cc = col - finder_col
            if rr in (0, 6) or cc in (0, 6):
                return True
            return 2 <= rr <= 4 and 2 <= cc <= 4
    if row == 6 or col == 6:
        return (row + col) % 2 == 0
    return (row * 73 + col * 151 + row * col * 7 + 0x2F) % 11 < 5


def make_qr_256() -> bytearray:
    """256 x 256 opaque black/white QR-like 21-module grid with finder patterns."""
    size, modules, quiet, scale = 256, 21, 2, 10
    img = _image(size, size, (250, 250, 250, 255))
    black: RGBA = (16, 16, 16, 255)
    offset = (size - (modules + 2 * quiet) * scale) // 2
    for row in range(modules):
        for col in range(modules):
            if _qr_module(row, col, modules):
                x0 = offset + (col + quiet) * scale
                y0 = offset + (row + quiet) * scale
                _rect(img, size, size, x0, y0, x0 + scale, y0 + scale, black)
    return img


def make_measure_512() -> bytearray:
    """512 x 512 fully opaque solid label for 40 mm orthographic size measurement."""
    return _image(512, 512, (41, 128, 185, 255))


def image_stats(width: int, height: int, pixels: bytes) -> dict[str, Any]:
    """Summarise decoded RGBA pixels for expected_labels.json."""
    alpha_values = sorted({pixels[index] for index in range(3, len(pixels), 4)})
    opaque = transparent = semi = 0
    colours: set[str] = set()
    for index in range(0, len(pixels), 4):
        red, green, blue, alpha = pixels[index : index + 4]
        colours.add(f"#{red:02X}{green:02X}{blue:02X}")
        if alpha == 0:
            transparent += 1
        elif alpha == 255:
            opaque += 1
        else:
            semi += 1
    return {
        "width": width,
        "height": height,
        "png_color_type": "RGBA",
        "bit_depth": 8,
        "has_alpha": True,
        "alpha_values": alpha_values,
        "opaque_pixels": opaque,
        "transparent_pixels": transparent,
        "semi_transparent_pixels": semi,
        "unique_rgb_hex": sorted(colours),
        "pixel_sha256": hashlib.sha256(pixels).hexdigest(),
    }


def image_specs() -> list[dict[str, Any]]:
    return [
        {
            "filename": "label_alpha_256.png",
            "width": 256,
            "height": 256,
            "builder": make_alpha_256,
            "purpose": (
                "PNG with real alpha: opaque red/white target, semi-transparent halo "
                "(alpha 96) and transparent background"
            ),
            "used_by": [
                "stage08.criterion_1_no_bleed",
                "stage08.criterion_1_no_bleed_thin_wall",
                "stage08.criterion_7_file_compat",
            ],
            "suggested_label_size_mm": 30.0,
        },
        {
            "filename": "label_logo_512.png",
            "width": 512,
            "height": 512,
            "builder": make_logo_512,
            "purpose": (
                "Logo-like alpha mark (block P on a teal disc) for drag-drop, gizmo, "
                "foil/emboss and copy/paste stack tests"
            ),
            "used_by": [
                "stage08.criterion_6_foil_emboss",
                "stage08.criterion_7_file_compat",
                "stage08.criterion_8_copy_paste",
            ],
            "suggested_label_size_mm": 40.0,
        },
        {
            "filename": "label_text_strip_512x128.png",
            "width": 512,
            "height": 128,
            "builder": make_text_strip,
            "purpose": (
                "Transparent text-like strip (4:1) for cylindrical wrap stretch "
                "measurement and wide label placement"
            ),
            "used_by": [
                "stage08.criterion_2_size_accuracy",
                "stage08.criterion_3_curved_surfaces",
            ],
            "suggested_label_size_mm": 40.0,
        },
        {
            "filename": "label_qr_256.png",
            "width": 256,
            "height": 256,
            "builder": make_qr_256,
            "purpose": (
                "Opaque QR-like 21-module grid with finder patterns for crisp pattern "
                "and two-label stack tests"
            ),
            "used_by": [
                "stage08.criterion_6_foil_emboss",
                "stage08.criterion_8_copy_paste",
            ],
            "suggested_label_size_mm": 20.0,
        },
        {
            "filename": "label_measure_512.png",
            "width": 512,
            "height": 512,
            "builder": make_measure_512,
            "purpose": "Fully opaque solid square for the 40 mm orthographic size measurement",
            "used_by": ["stage08.criterion_2_size_accuracy"],
            "suggested_label_size_mm": 40.0,
        },
    ]


def generate_labels(out_dir: Path) -> dict[str, Any]:
    """Write every label PNG and expected_labels.json; return the expected dict."""
    out_dir.mkdir(parents=True, exist_ok=True)
    images: dict[str, Any] = {}
    for spec in image_specs():
        pixels = bytes(spec["builder"]())
        write_png(out_dir / spec["filename"], spec["width"], spec["height"], pixels)
        entry: dict[str, Any] = {
            "filename": spec["filename"],
            "licence": "GPL-3.0-or-later",
            "origin": "self-made by tests/data/gen_labels.py",
            "purpose": spec["purpose"],
            "used_by": spec["used_by"],
            "suggested_label_size_mm": spec["suggested_label_size_mm"],
        }
        entry.update(image_stats(spec["width"], spec["height"], pixels))
        images[spec["filename"]] = entry
    expected: dict[str, Any] = {
        "generator": "tests/data/gen_labels.py",
        "licence": (
            "GPL-3.0-or-later (self-made; CC0-1.0 compatible geometric shapes, "
            "no third-party assets)"
        ),
        "stage": "08",
        "note": (
            "pixel_sha256 hashes decoded RGBA bytes (width*height*4); PNG "
            "compressed bytes may vary between zlib builds"
        ),
        "images": images,
    }
    (out_dir / "expected_labels.json").write_text(
        json.dumps(expected, indent=2, sort_keys=False) + "\n", encoding="utf-8"
    )
    return expected


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path(__file__).resolve().parent / "labels",
        help="Directory to write label PNGs and expected_labels.json",
    )
    args = parser.parse_args()
    out_dir = args.out_dir.resolve()
    expected = generate_labels(out_dir)
    print(f"generated {len(expected['images'])} label images in {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
