# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Save a file containing a Python (SCRIPTED) driver; the save hook must strip it."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, emit, enable_plinth_from_env, plinth_module


def main() -> int:
    args = cli_args()
    if len(args) < 2:
        raise SystemExit("usage: plinth_driver_strip_probe.py -- <in.blend> <out.blend>")
    source, target = args[0], args[1]

    import bpy

    module = enable_plinth_from_env()
    file_compat = plinth_module("ui.file_compat")
    if bpy.ops.wm.open_mainfile(filepath=source, load_ui=True) != {"FINISHED"}:
        raise RuntimeError(f"could not open {source}")
    obj = next(iter(bpy.data.objects), None)
    if obj is None:
        raise RuntimeError("no object to attach a driver to")
    fcurve = obj.driver_add("location", 0)
    fcurve.driver.type = "SCRIPTED"
    fcurve.driver.expression = "0.0 + 1"
    before = file_compat.python_driver_report()
    if bpy.ops.wm.save_as_mainfile(filepath=target, copy=False) != {"FINISHED"}:
        raise RuntimeError(f"could not save {target}")
    after = file_compat.python_driver_report()
    emit(
        {
            "module": module,
            "source": source,
            "target": target,
            "before_count": len(before),
            "after_count": len(after),
            "after": after,
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
