# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Open a newer-schema .blend in Plinth: warning, read-only flag, Blender data editable."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, emit, enable_plinth_from_env, metadata_snapshot, plinth_module


def main() -> int:
    args = cli_args()
    if not args:
        raise SystemExit("usage: plinth_schema_guard_probe.py -- <newer.blend> [out.blend]")
    source = args[0]
    target = args[1] if len(args) > 1 else ""

    import bpy

    module = enable_plinth_from_env()
    file_compat = plinth_module("ui.file_compat")
    plinth_props = plinth_module("ui.plinth_props")
    if bpy.ops.wm.open_mainfile(filepath=source, load_ui=True) != {"FINISHED"}:
        raise RuntimeError(f"could not open {source}")
    scene = bpy.context.scene
    schema_before_save = plinth_props.scene_schema_version(scene)
    read_only = plinth_props.scene_is_read_only(scene)
    warnings_before_save = file_compat.active_warnings()
    studio_defaults_poll = bool(bpy.ops.plinth.studio_defaults.poll())
    edit_ok = False
    try:
        obj = next(iter(bpy.data.objects), None)
        if obj is not None:
            old_x = float(obj.location.x)
            obj.location.x = old_x + 0.25
            edit_ok = abs(float(obj.location.x) - (old_x + 0.25)) < 1e-5
    except Exception:  # noqa: BLE001
        edit_ok = False
    saved = False
    if target:
        if bpy.ops.wm.save_as_mainfile(filepath=target, copy=False) != {"FINISHED"}:
            raise RuntimeError(f"could not save {target}")
        saved = True
    emit(
        {
            "module": module,
            "file": source,
            "saved": saved,
            "target": target,
            "schema_before_save": schema_before_save,
            "read_only": read_only,
            "studio_defaults_poll": studio_defaults_poll,
            "warnings_before_save": warnings_before_save,
            "warnings": file_compat.active_warnings(),
            "blender_edit_ok": edit_ok,
            "metadata": metadata_snapshot(),
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
