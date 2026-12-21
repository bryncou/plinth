# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Plinth enabled: open the same Finish scene, snapshot it and render 64x64.

Run as: blender -b --factory-startup --python plinth_finish_roundtrip.py -- <file> <out.png>
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _finishes  # noqa: E402
from _common import cli_args, emit, enable_plinth_from_env, ensure_cycles  # noqa: E402


def main() -> int:
    args = cli_args()
    if len(args) < 2:
        raise SystemExit("usage: plinth_finish_roundtrip.py -- <file.blend> <out.png>")
    filepath, out_path = args[0], args[1]

    import bpy

    enable_plinth_from_env()
    ensure_cycles()
    result = bpy.ops.wm.open_mainfile(filepath=filepath, load_ui=False)
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not open {filepath}: {result}")
    snapshot = _finishes.materials_snapshot()
    dependencies = _finishes.missing_dependencies()
    render = _finishes.render_small(out_path)
    emit(
        {
            "file": filepath,
            "materials": snapshot["materials"],
            "node_groups": snapshot["node_groups"],
            "dependencies": dependencies,
            "render": render,
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
