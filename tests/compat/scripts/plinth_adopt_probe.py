# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Open an ordinary .blend in Plinth Studio, report its state, optionally save untouched."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, emit, enable_plinth_from_env, plinth_module


def main() -> int:
    args = cli_args()
    if not args:
        raise SystemExit("usage: plinth_adopt_probe.py -- <in.blend> [out.blend]")
    source = args[0]
    target = args[1] if len(args) > 1 else ""

    import bpy

    module = enable_plinth_from_env()
    compat_core = plinth_module("core.compat")
    studio_core = plinth_module("core.studio")
    file_compat = plinth_module("ui.file_compat")
    plinth_props = plinth_module("ui.plinth_props")
    studio_draw = plinth_module("ui.studio_draw")
    studio_result = bpy.ops.plinth.open_studio()
    if studio_result != {"FINISHED"}:
        raise RuntimeError(f"open_studio failed: {studio_result}")
    open_result = bpy.ops.plinth.open_blend(filepath=source)
    if open_result != {"FINISHED"}:
        raise RuntimeError(f"open_blend failed: {open_result}")

    scene = bpy.context.scene
    objects = sorted((obj.name, obj.type) for obj in bpy.data.objects)
    tree_objects = [obj.name for obj in studio_draw.scene_tree_objects(scene)]
    inspector = {}
    for obj in bpy.data.objects:
        inspector[obj.name] = studio_core.inspector_heading(obj.name, obj.type)
    finish_labels = {}
    for material in bpy.data.materials:
        finish_labels[material.name] = plinth_props.material_finish_label(material)
    try:
        active_workspace = bpy.context.window.workspace.name if bpy.context.window else ""
    except Exception:  # noqa: BLE001
        active_workspace = ""
    schema_before_save = plinth_props.scene_schema_version(scene) if scene else 0
    warnings_before_save = file_compat.active_warnings()
    saved = False
    if target:
        result = bpy.ops.wm.save_as_mainfile(filepath=target, copy=False)
        if result != {"FINISHED"}:
            raise RuntimeError(f"save failed: {result}")
        saved = True
    schema_after_save = plinth_props.scene_schema_version(scene) if scene else 0
    emit(
        {
            "module": module,
            "file": source,
            "saved": saved,
            "target": target,
            "scene": scene.name if scene else "",
            "render_engine": scene.render.engine if scene else "",
            "schema_version": schema_before_save,
            "schema_after_save": schema_after_save,
            "active_workspace": active_workspace,
            "workspaces": sorted(str(w.name) for w in bpy.data.workspaces),
            "objects": objects,
            "scene_tree_objects": tree_objects,
            "inspector_headings": inspector,
            "finish_labels": finish_labels,
            "switch_label": compat_core.SWITCH_TO_CYCLES_LABEL,
            "warnings_before_save": warnings_before_save,
            "warnings": file_compat.active_warnings(),
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
