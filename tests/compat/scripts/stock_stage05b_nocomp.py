# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stock Blender: save a copy of a Stage 05b scene with the compositor disabled.

Run as: blender -b --factory-startup --python stock_stage05b_nocomp.py -- <in.blend> <out.blend>

Used by the compat test to prove that the compat render really goes through the Plinth Image
compositor group: the copy renders differently from the compositor-on original.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, emit, ensure_cycles  # noqa: E402


def main() -> int:
    args = cli_args()
    if len(args) < 2:
        raise SystemExit("usage: stock_stage05b_nocomp.py -- <in.blend> <out.blend>")
    source, target = args[0], args[1]

    import bpy

    ensure_cycles()
    result = bpy.ops.wm.open_mainfile(filepath=source, load_ui=False)
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not open {source}: {result}")
    scene = bpy.context.scene
    scene.render.use_compositing = False
    bpy.ops.wm.save_as_mainfile(filepath=target, check_existing=False, compress=False)
    emit(
        {
            "source": source,
            "target": target,
            "use_compositing": bool(scene.render.use_compositing),
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())