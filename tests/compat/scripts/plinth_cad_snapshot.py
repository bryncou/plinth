# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Open a CAD .blend with Plinth and emit CAD metadata/cache availability."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, emit, enable_plinth_from_env


def main() -> int:
    args = cli_args()
    if not args:
        raise SystemExit("usage: plinth_cad_snapshot.py -- <file.blend>")
    filepath = args[0]
    import bpy

    module = enable_plinth_from_env()
    result = bpy.ops.wm.open_mainfile(filepath=filepath, load_ui=False)
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not open {filepath}: {result}")
    file_compat = importlib.import_module(module + ".ui.file_compat")
    objects = []
    for obj in sorted(bpy.data.objects, key=lambda item: item.name):
        if obj.type != "MESH":
            continue
        try:
            group = obj.plinth
            part_key = str(group.part_key or "")
            fp = str(obj.get("plinth_fp", "") or "")
            brep_cache = str(group.brep_cache or "")
            available = bool(file_compat.brep_cache_available(obj))
        except Exception as exc:  # noqa: BLE001
            objects.append({"object": obj.name, "error": str(exc)})
            continue
        objects.append(
            {
                "object": obj.name,
                "part_key": part_key,
                "plinth_fp": fp,
                "brep_cache": brep_cache,
                "brep_sha": str(obj.get("plinth_brep_sha", "") or ""),
                "brep_cache_available": available,
                "plinth_cad_path": str(obj.get("plinth_cad_path", "") or ""),
                "plinth_product_path": str(obj.get("plinth_product_path", "") or ""),
            }
        )
    emit({"file": filepath, "module": module, "objects": objects})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
