# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stock Blender (no Plinth) fixture: a folder asset library with two material assets.

Run as: blender -b --factory-startup --python stock_foreign_library.py -- <folder>
"""

from __future__ import annotations

import sys
from pathlib import Path

import bpy

CATALOG_UUID = "a1b2c3d4-0000-4000-8000-000000000001"
CATALOG_PATH = "Stock/Soft"


def _args() -> list[str]:
    raw = sys.argv
    return raw[raw.index("--") + 1 :] if "--" in raw else []


def _make(name: str, colour: tuple[float, float, float]):
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    bsdf = material.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (colour[0], colour[1], colour[2], 1.0)
    material.asset_mark()
    material.asset_data.description = f"Stock material asset {name}"
    material.asset_data.catalog_id = CATALOG_UUID
    size = 32
    preview = material.preview_ensure()
    preview.image_size = (size, size)
    preview.image_pixels_float = [colour[0], colour[1], colour[2], 1.0] * (size * size)
    return material


def main() -> int:
    values = _args()
    if not values:
        raise SystemExit("usage: ... -- <folder>")
    folder = Path(values[0])
    folder.mkdir(parents=True, exist_ok=True)
    first = _make("Stock Vinyl", (0.25, 0.10, 0.05))
    second = _make("Stock Felt", (0.10, 0.25, 0.10))
    target = folder / "foreign_materials.blend"
    if target.exists():
        target.unlink()
    # Note: libraries.write() returns None on success in Blender 5.2; check the file itself.
    bpy.data.libraries.write(
        filepath=str(target), datablocks={first, second}, path_remap="NONE", fake_user=True
    )
    assert target.is_file() and target.stat().st_size > 0, target
    catalog_file = folder / "blender_assets.cats.txt"
    catalog_file.write_text(
        "# This is an Asset Catalog Definition file for Blender.\n"
        "\n"
        "VERSION 1\n"
        "\n"
        f"{CATALOG_UUID}:{CATALOG_PATH}:Soft\n",
        encoding="utf-8",
    )
    assert "plinth" not in {name.split(".")[-1] for name in bpy.context.preferences.addons.keys()}
    print("STOCK_FOREIGN_LIBRARY_OK", target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
