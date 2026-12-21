# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Open a legacy Stage 05 file in Plinth Studio, record the migration, save and reopen."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import cli_args, emit, enable_plinth_from_env, plinth_module  # noqa: E402


def _state(builder, core, props, scene, file_compat) -> dict:
    import bpy

    world = scene.world
    tree = world.node_tree if world is not None else None
    output = None
    mask = None
    if tree is not None:
        for node in tree.nodes:
            if node.bl_idname == "ShaderNodeOutputWorld":
                output = node
        mask = tree.nodes.get(builder.FLOOR_REFLECTION_MASK_NODE)
    mask_linked = bool(
        output is not None
        and output.inputs["Surface"].is_linked
        and output.inputs["Surface"].links[0].from_node == mask
    )
    grounds = []
    for obj in sorted(
        (item for item in bpy.data.objects if item.get(core.KEY_GROUND)),
        key=lambda item: str(item.get(core.KEY_GROUND_ROLE, "")),
    ):
        grounds.append(
            {
                "name": obj.name,
                "role": str(obj.get(core.KEY_GROUND_ROLE, "")),
                "vertices": len(obj.data.vertices),
                "polygons": len(obj.data.polygons),
                "shadow_catcher": bool(obj.is_shadow_catcher),
                "materials": [
                    slot.material.name for slot in obj.material_slots if slot.material
                ],
            }
        )
    shadow = builder.ground_objects(scene).get(core.GROUND_ROLE_SHADOW)
    spec = builder.ground_spec_from_object(shadow) if shadow is not None else None
    ground_spec = None
    if spec is not None:
        ground_spec = {
            "shadows": bool(spec.shadows),
            "shadow_strength": round(float(spec.shadow_strength), 4),
            "roughness": round(float(spec.roughness), 4),
            "reflections": round(float(spec.reflections), 4),
            "occlusion": bool(spec.occlusion),
        }
    designed = None
    ramp = None
    if tree is not None:
        node = tree.nodes.get("Designed Backdrop")
        if node is not None:
            designed = [round(float(value), 6) for value in node.inputs["Color"].default_value]
        ramp_node = tree.nodes.get("Backdrop Gradient")
        if ramp_node is not None:
            ramp = [
                [round(float(value), 6) for value in element.color]
                for element in ramp_node.color_ramp.elements
            ]
    return {
        "schema_version": props.scene_schema_version(scene),
        "cyclorama_mesh": bpy.data.meshes.get("Cyclorama") is not None,
        "cyclorama_object": bpy.data.objects.get("Cyclorama") is not None,
        "legacy_ground_object": bpy.data.objects.get("Ground") is not None,
        "legacy_ground_material": bpy.data.materials.get("Ground") is not None,
        "stock_holder": bpy.data.objects.get("Stock Cyc Holder") is not None,
        "grounds": grounds,
        "ground_spec": ground_spec,
        "world_mask": mask is not None,
        "world_mask_linked": mask_linked,
        "designed_colour": designed,
        "designed_gradient": ramp,
        "lights": sorted(obj.name for obj in scene.objects if obj.type == "LIGHT"),
        "warnings": file_compat.active_warnings(),
    }


def main() -> int:
    args = cli_args()
    if len(args) < 2:
        raise SystemExit(
            "usage: plinth_stage05_migration_probe.py -- <legacy.blend> <resaved.blend>"
        )
    source, saved = args[0], args[1]

    import bpy

    enable_plinth_from_env()
    core = plinth_module("core.lighting")
    builder = plinth_module("ui.lighting_builder")
    props = plinth_module("ui.plinth_props")
    file_compat = plinth_module("ui.file_compat")
    if bpy.ops.wm.open_mainfile(filepath=source, load_ui=True) != {"FINISHED"}:
        raise RuntimeError(f"could not open {source}")
    scene = bpy.context.scene
    after_open = _state(builder, core, props, scene, file_compat)
    repeated = builder.migrate_stage05_backdrop(scene)
    after_repeat = _state(builder, core, props, scene, file_compat)
    if bpy.ops.wm.save_as_mainfile(filepath=saved, check_existing=False) != {"FINISHED"}:
        raise RuntimeError(f"could not save {saved}")
    if bpy.ops.wm.open_mainfile(filepath=saved, load_ui=True) != {"FINISHED"}:
        raise RuntimeError(f"could not reopen {saved}")
    scene = bpy.context.scene
    after_reopen = _state(builder, core, props, scene, file_compat)
    repeat_reopen = builder.migrate_stage05_backdrop(scene)
    emit(
        {
            "source": source,
            "saved": saved,
            "after_open": after_open,
            "repeat_result": {
                "migrated": bool(repeated.get("migrated")),
                "preset_id": str(repeated.get("preset_id", "")),
            },
            "after_repeat": after_repeat,
            "after_reopen": after_reopen,
            "repeat_reopen": {
                "migrated": bool(repeat_reopen.get("migrated")),
                "preset_id": str(repeat_reopen.get("preset_id", "")),
            },
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
