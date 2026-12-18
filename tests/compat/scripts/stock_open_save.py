# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Open a .blend in clean stock Blender, re-save it, and emit a file snapshot."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, emit, file_snapshot


def main() -> int:
    args = cli_args()
    if len(args) < 2:
        raise SystemExit("usage: stock_open_save.py -- <in.blend> <out.blend>")
    source, target = args[0], args[1]

    import bpy

    result = bpy.ops.wm.open_mainfile(filepath=source, load_ui=True)
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not open {source}: {result}")
    before = file_snapshot()
    result = bpy.ops.wm.save_as_mainfile(filepath=target, copy=False)
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not save {target}: {result}")
    after = file_snapshot()
    emit({"source": source, "target": target, "before": before, "after": after})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
