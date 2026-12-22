# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Author the Library's Colours: ``addon/plinth/assets/colours.blend``.

Run inside the pinned Blender::

    blender -b --factory-startup --python tools/build_colours.py [-- --output-dir DIR]

Every entry of ``library_content.COLOURS`` becomes a plain material in that colour with a flat
swatch as its thumbnail. In Blender without Plinth it is simply that material; in the Studio a
drop recolours the part's own finish.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
for folder in (str(ROOT / "addon"), str(Path(__file__).resolve().parent)):
    if folder not in sys.path:
        sys.path.insert(0, folder)

import library_content as content  # noqa: E402

SWATCH_SIZE = 128


def swatch(hex_colour: str) -> np.ndarray:
    """A rounded square in the colour, with a thin edge so white shows on a light theme."""
    size = SWATCH_SIZE
    across = np.abs(np.arange(size) - (size - 1) / 2.0)
    half, corner = size / 2.0 - 3.0, 14.0
    outside = np.hypot(
        (across[:, None] - half + corner).clip(0.0), (across[None, :] - half + corner).clip(0.0)
    )
    inside = np.maximum(across[:, None] - half, across[None, :] - half).clip(None, 0.0)
    distance = np.where(outside > 0.0, outside - corner, np.maximum(inside, -corner))
    colour = np.array([int(hex_colour[index : index + 2], 16) for index in (1, 3, 5)]) / 255.0
    pixels = np.empty((size, size, 4), dtype=np.float32)
    edge = (distance + 2.5).clip(0.0, 1.0)[:, :, None] * 0.35
    pixels[:, :, :3] = colour * (1.0 - edge) + 0.5 * edge
    pixels[:, :, 3] = (0.5 - distance).clip(0.0, 1.0)
    return pixels


def build(bpy: Any, output_dir: Path) -> None:
    from build_backplates import linear
    from build_environments import mark_asset
    from build_finish_types import clear_file, save_clean
    from plinth.core import catalog

    clear_file(bpy)
    for spec in content.COLOURS:
        material = bpy.data.materials.new(spec.name)
        shader = next(
            node
            for node in material.node_tree.nodes
            if node.bl_idname == "ShaderNodeBsdfPrincipled"
        )
        shader.inputs["Base Color"].default_value = linear(spec.hex)
        shader.inputs["Roughness"].default_value = 0.4
        material.diffuse_color = linear(spec.hex)
        material[catalog.KEY_ASSET_KIND] = catalog.KIND_COLOUR
        material.use_fake_user = True
        mark_asset(
            material, spec, catalog.COLOUR_UUIDS[spec.family], ("colour", spec.family.lower())
        )
        preview = material.preview_ensure()
        preview.image_size = (SWATCH_SIZE, SWATCH_SIZE)
        preview.image_pixels_float.foreach_set(swatch(spec.hex).ravel())
    save_clean(bpy, output_dir / "colours.blend")


def main() -> int:
    import bpy
    from build_finish_types import _cli_args, _option

    output_dir = Path(
        _option(_cli_args(), "--output-dir", str(ROOT / "addon" / "plinth" / "assets"))
    )
    build(bpy, output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
