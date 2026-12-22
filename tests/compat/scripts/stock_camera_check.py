# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stock Blender (no Plinth installed): read back Stage 05c cameras and their metadata.

Run as: blender -b --factory-startup --python stock_camera_check.py -- <file.blend>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, drivers_snapshot, emit, ensure_cycles  # noqa: E402


def _row(matrix) -> list[list[float]]:
    return [[round(float(value), 9) for value in row] for row in matrix]


def main() -> int:
    args = cli_args()
    if len(args) < 1:
        raise SystemExit("usage: stock_camera_check.py -- <file.blend>")
    filepath = args[0]

    import bpy

    ensure_cycles()
    result = bpy.ops.wm.open_mainfile(filepath=filepath, load_ui=False)
    if result != {"FINISHED"}:
        raise RuntimeError(f"could not open {filepath}: {result}")
    try:
        plinth_loaded = any(
            "plinth" in name for name in bpy.context.preferences.addons
        )
    except Exception:  # noqa: BLE001
        plinth_loaded = False
    scene = bpy.context.scene
    cameras: dict[str, dict] = {}
    for obj in sorted(bpy.data.objects, key=lambda item: item.name):
        if obj.type != "CAMERA":
            continue
        data = obj.data
        raw_saved = None
        try:
            raw_saved = obj.get("plinth_saved")
        except Exception:  # noqa: BLE001
            raw_saved = None
        saved_state = None
        if raw_saved:
            try:
                saved_state = json.loads(str(raw_saved))
            except Exception:  # noqa: BLE001
                saved_state = None
        animation = getattr(obj, "animation_data", None)
        cameras[str(obj.name)] = {
            "type": str(data.type),
            "lens": float(data.lens),
            "ortho_scale": float(data.ortho_scale),
            "shift_x": float(data.shift_x),
            "shift_y": float(data.shift_y),
            "sensor_width": float(data.sensor_width),
            "sensor_height": float(data.sensor_height),
            "sensor_fit": str(data.sensor_fit),
            "lens_unit": str(data.lens_unit),
            "panorama_type": str(getattr(data, "panorama_type", "")),
            "matrix": _row(obj.matrix_world),
            "target_distance": float(obj.get("plinth_target_distance", 0.0) or 0.0),
            "plinth_locked": bool(obj.get("plinth_locked", False)),
            "lock_location": [bool(value) for value in obj.lock_location],
            "lock_rotation": [bool(value) for value in obj.lock_rotation],
            "saved_state": saved_state,
            "dof": {
                "use_dof": bool(data.dof.use_dof),
                "focus_distance": float(data.dof.focus_distance),
                "aperture_fstop": float(data.dof.aperture_fstop),
            },
            "parent": obj.parent.name if obj.parent is not None else None,
            "constraints": len(obj.constraints),
            "modifiers": len(getattr(obj, "modifiers", ())),
            "animation": bool(
                animation is not None
                and (len(animation.drivers) > 0 or animation.action is not None)
            ),
        }
    collection_cameras: list[str] = []
    collection = bpy.data.collections.get("Cameras")
    if collection is not None:
        collection_cameras = sorted(
            obj.name for obj in collection.objects if obj.type == "CAMERA"
        )
    emit(
        {
            "plinth_loaded": plinth_loaded,
            "scene_camera": scene.camera.name if scene.camera else None,
            "cameras": cameras,
            "collection_cameras": collection_cameras,
            "drivers": drivers_snapshot(),
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
