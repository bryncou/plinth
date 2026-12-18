# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Open a .blend with UI in stock Blender and emit a file snapshot (IDs/custom props)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, emit, file_snapshot


def main() -> int:
    args = cli_args()
    if not args:
        raise SystemExit("usage: stock_snapshot.py -- <file.blend>")
    source = args[0]

    import bpy

    if bpy.ops.wm.open_mainfile(filepath=source, load_ui=True) != {"FINISHED"}:
        raise RuntimeError(f"could not open {source}")
    emit({"file": source, "snapshot": file_snapshot()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
