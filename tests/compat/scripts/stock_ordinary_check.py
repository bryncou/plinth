# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stock-Blender check: drivers, external image paths and system ``plinth`` property."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, emit, ordinary_file_snapshot


def main() -> int:
    args = cli_args()
    if not args:
        raise SystemExit("usage: stock_ordinary_check.py -- <file.blend>")
    filepath = args[0]

    import bpy

    result = bpy.ops.wm.open_mainfile(filepath=filepath, load_ui=True)
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not open {filepath}: {result}")
    emit({"file": filepath, "snapshot": ordinary_file_snapshot()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
