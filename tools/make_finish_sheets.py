# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compose contact sheets from rendered Finish tiles (pure Python, no Blender).

Reads the 8-bit RGB/RGBA PNG tiles written by ``tools/render_thumbnails.py`` and writes a
labelled grid (``types_sheet.png``, ``library_sheet.png``) using only the standard library.
Labels are drawn with a small built-in 5x7 bitmap font so the sheets need no font files.
"""

from __future__ import annotations

import struct
import sys
import zlib
from pathlib import Path

_FONT = {
    "A": (14, 17, 17, 31, 17, 17, 17),
    "B": (30, 17, 17, 30, 17, 17, 30),
    "C": (14, 17, 16, 16, 16, 17, 14),
    "D": (30, 17, 17, 17, 17, 17, 30),
    "E": (31, 16, 16, 30, 16, 16, 31),
    "F": (31, 16, 16, 30, 16, 16, 16),
    "G": (14, 17, 16, 23, 17, 17, 14),
    "H": (17, 17, 17, 31, 17, 17, 17),
    "I": (31, 4, 4, 4, 4, 4, 31),
    "J": (7, 2, 2, 2, 2, 18, 12),
    "K": (17, 18, 20, 24, 20, 18, 17),
    "L": (16, 16, 16, 16, 16, 16, 31),
    "M": (17, 27, 21, 21, 17, 17, 17),
    "N": (17, 25, 21, 19, 17, 17, 17),
    "O": (14, 17, 17, 17, 17, 17, 14),
    "P": (30, 17, 17, 30, 16, 16, 16),
    "Q": (14, 17, 17, 17, 21, 18, 13),
    "R": (30, 17, 17, 30, 20, 18, 17),
    "S": (15, 16, 16, 14, 1, 1, 30),
    "T": (31, 4, 4, 4, 4, 4, 4),
    "U": (17, 17, 17, 17, 17, 17, 14),
    "V": (17, 17, 17, 17, 17, 10, 4),
    "W": (17, 17, 17, 21, 21, 27, 17),
    "X": (17, 17, 10, 4, 10, 17, 17),
    "Y": (17, 17, 10, 4, 4, 4, 4),
    "Z": (31, 1, 2, 4, 8, 16, 31),
    "0": (14, 17, 19, 21, 25, 17, 14),
    "1": (4, 12, 4, 4, 4, 4, 14),
    "2": (14, 17, 1, 2, 4, 8, 31),
    "3": (31, 2, 4, 2, 1, 17, 14),
    "4": (2, 6, 10, 18, 31, 2, 2),
    "5": (31, 16, 30, 1, 1, 17, 14),
    "6": (6, 8, 16, 30, 17, 17, 14),
    "7": (31, 1, 2, 4, 8, 8, 8),
    "8": (14, 17, 17, 14, 17, 17, 14),
    "9": (14, 17, 17, 15, 1, 2, 12),
    " ": (0, 0, 0, 0, 0, 0, 0),
    "-": (0, 0, 0, 31, 0, 0, 0),
    ".": (0, 0, 0, 0, 0, 12, 12),
    ",": (0, 0, 0, 0, 12, 4, 8),
    "&": (12, 18, 20, 8, 21, 18, 13),
    "/": (1, 2, 2, 4, 8, 8, 16),
    "(": (2, 4, 8, 8, 8, 4, 2),
    ")": (8, 4, 2, 2, 2, 4, 8),
    "+": (0, 4, 4, 31, 4, 4, 0),
    "%": (25, 26, 2, 4, 8, 11, 19),
    ":": (0, 12, 12, 0, 12, 12, 0),
    "'": (4, 4, 8, 0, 0, 0, 0),
    "!": (4, 4, 4, 4, 4, 0, 4),
}


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def read_png_rgb(path: str | Path) -> tuple[int, int, bytearray]:
    """Decode an 8-bit RGB/RGBA non-interlaced PNG to packed RGB bytes."""
    data = Path(path).read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"not a PNG: {path}")
    pos = 8
    width = height = 0
    color_type = 2
    idat = bytearray()
    while pos + 8 <= len(data):
        length, kind = struct.unpack(">I4s", data[pos : pos + 8])
        pos += 8
        chunk = data[pos : pos + length]
        pos += length + 4
        if kind == b"IHDR":
            width, height, depth, color_type, _c, _f, interlace = struct.unpack(
                ">IIBBBBB", chunk
            )
            if depth != 8 or interlace != 0 or color_type not in (2, 6):
                raise ValueError(f"unsupported PNG in {path}: depth={depth} type={color_type}")
        elif kind == b"IDAT":
            idat.extend(chunk)
        elif kind == b"IEND":
            break
    if not width or not height or not idat:
        raise ValueError(f"incomplete PNG: {path}")
    bpp = 3 if color_type == 2 else 4
    stride = width * bpp
    raw = zlib.decompress(bytes(idat))
    rows: list[bytes] = []
    previous = bytearray(stride)
    offset = 0
    for _row in range(height):
        filter_type = raw[offset]
        offset += 1
        line = bytearray(raw[offset : offset + stride])
        offset += stride
        for index in range(stride):
            left = line[index - bpp] if index >= bpp else 0
            up = previous[index]
            up_left = previous[index - bpp] if index >= bpp else 0
            if filter_type == 1:
                line[index] = (line[index] + left) & 0xFF
            elif filter_type == 2:
                line[index] = (line[index] + up) & 0xFF
            elif filter_type == 3:
                line[index] = (line[index] + ((left + up) >> 1)) & 0xFF
            elif filter_type == 4:
                line[index] = (line[index] + _paeth(left, up, up_left)) & 0xFF
        rows.append(bytes(line))
        previous = line
    if bpp == 3:
        rgb = bytearray(b"".join(rows))
    else:
        rgb = bytearray()
        for row in rows:
            for index in range(0, len(row), 4):
                rgb.extend(row[index : index + 3])
    return width, height, rgb


def write_png_rgb(path: str | Path, width: int, height: int, rgb: bytes | bytearray) -> None:
    """Write packed 8-bit RGB pixels as a non-interlaced PNG."""
    raw = bytearray()
    stride = width * 3
    for row in range(height):
        raw.append(0)
        raw.extend(rgb[row * stride : (row + 1) * stride])

    def chunk(kind: bytes, payload: bytes) -> bytes:
        body = kind + payload
        return struct.pack(">I", len(payload)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", header)
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    png += chunk(b"IEND", b"")
    Path(path).write_bytes(png)


def text_width(text: str, scale: int = 2) -> int:
    return max(0, len(text) * (5 * scale + scale) - scale)


def draw_text(
    rgb: bytearray,
    width: int,
    height: int,
    text: str,
    x: int,
    y_top: int,
    scale: int = 2,
    color: tuple[int, int, int] = (232, 232, 236),
) -> None:
    """Draw uppercase bitmap text with its top-left corner at ``(x, y_top)``."""
    cursor = x
    for character in text.upper():
        glyph = _FONT.get(character, _FONT[" "])
        for row_index, bits in enumerate(glyph):
            for column in range(5):
                if not bits & (1 << (4 - column)):
                    continue
                px = cursor + column * scale
                py = y_top + row_index * scale
                for dy in range(scale):
                    for dx in range(scale):
                        xx = px + dx
                        yy = py + dy
                        if 0 <= xx < width and 0 <= yy < height:
                            offset = (yy * width + xx) * 3
                            rgb[offset : offset + 3] = bytes(color)
        cursor += 6 * scale


def contact_sheet(
    tiles: list[tuple[str, str | Path]],
    output: str | Path,
    *,
    columns: int,
    tile_size: int = 256,
    label_height: int = 26,
    background: tuple[int, int, int] = (22, 22, 24),
) -> dict:
    """Compose ``tiles`` (label, PNG path) into a labelled grid PNG."""
    rows = (len(tiles) + columns - 1) // columns
    cell_height = tile_size + label_height
    width = columns * tile_size
    height = rows * cell_height
    canvas = bytearray(bytes(background) * (width * height))
    for index, (label, path) in enumerate(tiles):
        tile_w, tile_h, tile = read_png_rgb(path)
        if (tile_w, tile_h) != (tile_size, tile_size):
            raise ValueError(f"tile {path} is {tile_w}x{tile_h}, expected {tile_size}")
        column = index % columns
        row = index // columns
        origin_x = column * tile_size
        origin_y = row * cell_height
        for line in range(tile_size):
            source = line * tile_w * 3
            target = ((origin_y + line) * width + origin_x) * 3
            canvas[target : target + tile_w * 3] = tile[source : source + tile_w * 3]
        label_y = origin_y + tile_size + max(2, (label_height - 14) // 2)
        draw_text(canvas, width, height, label, origin_x + 6, label_y, scale=2)
    write_png_rgb(output, width, height, canvas)
    return {
        "output": str(output),
        "tiles": len(tiles),
        "columns": columns,
        "rows": rows,
        "width": width,
        "height": height,
    }


def main(argv: list[str]) -> int:
    """CLI: make_finish_sheets.py OUTPUT TILE_SIZE COLUMNS LABEL=PATH ..."""
    if len(argv) < 4:
        print("usage: make_finish_sheets.py OUTPUT TILE_SIZE COLUMNS LABEL=PATH ...")
        return 2
    output = argv[0]
    tile_size = int(argv[1])
    columns = int(argv[2])
    tiles: list[tuple[str, str]] = []
    for item in argv[3:]:
        label, _sep, path = item.partition("=")
        tiles.append((label, path))
    info = contact_sheet(tiles, output, columns=columns, tile_size=tile_size)
    print(f"[make_finish_sheets] {info}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
