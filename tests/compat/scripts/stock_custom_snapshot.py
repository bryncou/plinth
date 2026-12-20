# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stock-Blender snapshot of a world node tree, samples, view transform and render settings."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, emit, render_world_snapshot


def main() -> int:
    args = cli_args()
    if not args:
        raise SystemExit("usage: stock_custom_snapshot.py -- <file.blend>")
    filepath = args[0]

    import bpy

    result = bpy.ops.wm.open_mainfile(filepath=filepath, load_ui=True)
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not open {filepath}: {result}")
    emit({"file": filepath, "snapshot": render_world_snapshot()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
