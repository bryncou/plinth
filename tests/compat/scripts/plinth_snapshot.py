# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Open a .blend with Plinth enabled and emit its ``plinth`` metadata snapshot."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, emit, enable_plinth_from_env, metadata_snapshot


def main() -> int:
    args = cli_args()
    if not args:
        raise SystemExit("usage: plinth_snapshot.py -- <file.blend>")
    filepath = args[0]

    import bpy

    module = enable_plinth_from_env()
    result = bpy.ops.wm.open_mainfile(filepath=filepath, load_ui=False)
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not open {filepath}: {result}")
    emit({"file": filepath, "module": module, "metadata": metadata_snapshot()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
