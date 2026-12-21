# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stock Blender (no Plinth) round trip: read plinth metadata, assign a stock material, save.

Run as: blender -b --factory-startup --python stock_rules_roundtrip.py -- \\
    <input.blend> <output.blend> <snapshot.json>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import bpy


def _args() -> list[str]:
    raw = sys.argv
    return raw[raw.index("--") + 1 :] if "--" in raw else []


def main() -> int:
    values = _args()
    if len(values) < 3:
        raise SystemExit("usage: ... -- <input.blend> <output.blend> <snapshot.json>")
    source, output, snapshot_path = values[:3]
    bpy.ops.wm.open_mainfile(filepath=source)
    scene = bpy.context.scene
    snapshot = {
        "plinth_addons": sorted(
            name for name in bpy.context.preferences.addons.keys() if "plinth" in name
        ),
        "rules_set": str(scene.get("plinth_rules_set", "")),
        "rules_json": str(scene.get("plinth_rules_json", "")),
        "report": str(scene.get("plinth_rules_report", "")),
        "locked": {
            obj.name: bool(obj.get("plinth_finish_locked", False))
            for obj in sorted(scene.objects, key=lambda item: item.name)
            if "plinth_finish_locked" in obj.keys()
        },
        "part_finish_ids": {
            obj.name: str(obj.data.materials[0].get("plinth_finish_id", ""))
            for obj in sorted(scene.objects, key=lambda item: item.name)
            if obj.type == "MESH" and obj.data.materials and obj.data.materials[0] is not None
        },
    }
    part = bpy.data.objects.get("RulePart")
    assert part is not None, sorted(obj.name for obj in scene.objects)
    stock = bpy.data.materials.new("Stock Vinyl")
    stock.use_nodes = True
    bsdf = stock.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.2, 0.4, 0.8, 1.0)
    part.data.materials[0] = stock
    bpy.ops.wm.save_as_mainfile(filepath=output)
    snapshot["saved"] = Path(output).is_file()
    Path(snapshot_path).write_text(json.dumps(snapshot), encoding="utf-8")
    print("STOCK_RULES_ROUNDTRIP_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
