# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Independent stock-Blender lint: list Python (SCRIPTED) drivers in a saved .blend."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import ID_COLLECTIONS, cli_args, emit


def main() -> int:
    args = cli_args()
    if not args:
        raise SystemExit("usage: scan_python_drivers.py -- <file.blend>")
    filepath = args[0]

    import bpy

    result = bpy.ops.wm.open_mainfile(filepath=filepath, load_ui=False)
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not open {filepath}: {result}")
    offenders = []
    seen_anim: set[int] = set()
    for attr in ID_COLLECTIONS:
        collection = getattr(bpy.data, attr, None)
        if collection is None:
            continue
        for block in list(collection):
            owners = [(block, str(getattr(block, "name", "?")))]
            node_tree = getattr(block, "node_tree", None)
            if node_tree is not None:
                owners.append((node_tree, f"{block.name}.node_tree"))
            shape_keys = getattr(block, "shape_keys", None)
            if shape_keys is not None:
                owners.append((shape_keys, f"{block.name}.shape_keys"))
            for owner, label in owners:
                anim = getattr(owner, "animation_data", None)
                if anim is None or id(anim) in seen_anim:
                    continue
                seen_anim.add(id(anim))
                for fcurve in list(anim.drivers):
                    driver = getattr(fcurve, "driver", None)
                    if driver is None:
                        continue
                    driver_type = str(getattr(driver, "type", ""))
                    expression = str(getattr(driver, "expression", "") or "")
                    is_simple = bool(getattr(driver, "is_simple_expression", False))
                    is_python = (
                        (driver_type == "SCRIPTED" and not is_simple)
                        or (driver_type != "SCRIPTED" and expression.lstrip().startswith("#"))
                    )
                    if is_python:
                        offenders.append(
                            {
                                "id": label,
                                "data_path": str(getattr(fcurve, "data_path", "")),
                                "driver_type": driver_type,
                                "expression": expression,
                                "is_simple": is_simple,
                            }
                        )
    emit({"file": filepath, "python_drivers": offenders, "driver_count": len(offenders)})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
