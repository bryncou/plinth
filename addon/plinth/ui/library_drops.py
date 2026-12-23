# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""What the Studio does with a colour, environment, backplate or model from the Library.

The assets are ordinary Blender ones: in plain Blender a colour is a material, an environment
or backplate is a world, and a model is an object. In the Studio, Blender's own drop comes
first and :mod:`plinth.ui.drop_adapter` then hands the result to this module:

* a **colour** recolours the finish that was on the part instead of replacing it;
* an **environment** changes the lighting HDRI and keeps the background and other settings;
* a **backplate** changes only the picture behind the model;
* a **model** joins the active model set, shares the finishes already in the scene and, when
  it was dropped in mid-air, comes down to the ground.
"""

from __future__ import annotations

from typing import Any

import bpy
from mathutils import Vector

from ..core import catalog as catalog_core
from ..core import drops as drops_core
from ..core import finishes as finishes_core
from . import environment_rig as rig
from . import finish_builder, finish_inspector, library, part_slots, scene_collections

KEY_COLOUR_NAME = "plinth_colour_name"
KEY_RECOLOURED_FROM = "plinth_recoloured_from"
# The finish a part without one gets when a colour lands on it.
DEFAULT_FINISH = "plastic_white_satin"
# A model this close above something stands on it (metres).
TOUCHING = 0.002


def asset_kind(block: Any) -> str:
    """The ``plinth_asset_kind`` of a datablock that came from the Library (or "")."""
    if block is None:
        return ""
    value = block.get(catalog_core.KEY_ASSET_KIND, "")
    return value if isinstance(value, str) else ""


def clear_kind(block: Any) -> None:
    """From here on the block is the user's own, not a fresh drop."""
    if catalog_core.KEY_ASSET_KIND in block:
        del block[catalog_core.KEY_ASSET_KIND]


def unfinished(scene: Any) -> set[tuple[str, str]]:
    """What Blender has dropped into ``scene`` and the Studio has not dealt with yet.

    Blender records its own half of a drop as an undo step, so an undo can land here.
    """
    found = {("object", obj.name) for obj in scene.objects if asset_kind(obj)}
    if asset_kind(scene.world):
        found.add(("world", scene.world.name))
    for obj in scene.objects:
        if obj.type == "MESH":
            for index, material in enumerate(part_slots.slot_materials(obj)):
                if is_swatch(material):
                    found.add((f"{obj.name}:{index}", material.name))
    return found


# ---------------------------------------------------------------------------
# Colours


def is_swatch(material: Any) -> bool:
    return asset_kind(material) == catalog_core.KIND_COLOUR


def swatch_colour(material: Any) -> tuple[float, float, float]:
    return tuple(material.diffuse_color)[:3]


def _colour_control(material: Any) -> str:
    """The key of the finish's main colour, or "" when it has none or a picture sets it."""
    finish = finish_inspector.finish_type_of(material)
    node = finish_builder.finish_group_node(material)
    if finish is None or node is None:
        return ""
    for control in (*finish.basic, *finish.advanced):
        if control.kind == finishes_core.KIND_COLOUR and control.is_socket:
            socket = node.inputs.get(control.socket)
            return control.key if socket is not None and not socket.is_linked else ""
    return ""


def can_recolour(material: Any) -> bool:
    if material is None:
        return False
    if finish_inspector.finish_type_of(material) is not None:
        return bool(_colour_control(material))
    wrapper = finish_inspector.principled_wrapper(material)
    if wrapper is None:
        return False
    return not wrapper.node_principled_bsdf.inputs["Base Color"].is_linked


def set_colour(material: Any, colour: tuple[float, float, float]) -> None:
    if finish_inspector.finish_type_of(material) is not None:
        finish_inspector.set_finish_control(material, _colour_control(material), colour=colour)
    else:
        finish_inspector.set_plain_control(material, "colour", colour=colour)
    material.diffuse_color = (*colour, 1.0)


def _recoloured(material: Any, colour: tuple[float, float, float], colour_name: str) -> Any:
    """``material`` in another colour: a copy, or the one made for the last part."""
    source = str(material.get(KEY_RECOLOURED_FROM, "") or library.material_identity(material))
    for other in bpy.data.materials:
        if (
            other.get(KEY_RECOLOURED_FROM) == source
            and other.get(KEY_COLOUR_NAME) == colour_name
            and other.library is None
        ):
            return other
    copy = material.copy()
    name = drops_core.recoloured_name(
        library.material_finish_name(material),
        colour_name,
        str(material.get(KEY_COLOUR_NAME, "") or ""),
    )
    copy.name = name
    copy[finishes_core.KEY_FINISH_NAME] = name
    copy[library.KEY_UNIQUE_COPY] = True
    copy[KEY_RECOLOURED_FROM] = source
    copy[KEY_COLOUR_NAME] = colour_name
    if copy.asset_data is not None:
        copy.asset_clear()
    set_colour(copy, colour)
    return copy


def recolour(
    context: Any, obj: Any, slot: int, swatch: Any, previous: Any, mode: str
) -> dict[str, Any]:
    """Put ``previous`` back on the slot in the swatch's colour.

    With the Library set to "All parts with the same finish" every part that uses the finish
    follows; otherwise only this one does.
    """
    from . import finish_rules, multi_material

    colour, name = swatch_colour(swatch), swatch.name.split(".")[0]
    result: dict[str, Any] = {"part": obj.name, "slot": slot, "colour": name, "applied": False}
    base = previous if previous is not None else library.ensure_finish_material(DEFAULT_FINISH)
    if not can_recolour(base):
        part_slots.assign(obj, slot, base)
        _drop_unused(swatch)
        library.say(f"{library.material_finish_name(base)} has no plain colour to change")
        return result
    changed = _recoloured(base, colour, name)
    if mode == drops_core.MODE_LINKED and previous is not None:
        multi_material.replace_in_scene(context.scene, previous, changed)
    part_slots.assign(obj, slot, changed)
    for part in context.scene.objects:
        if changed in part_slots.slot_materials(part):
            finish_rules.set_part_locked(part, True)
    _drop_unused(swatch)
    result.update(applied=True, material=changed.name)
    return result


def _drop_unused(block: Any) -> None:
    """Remove a dropped datablock that nothing uses after the Studio took what it needed."""
    if block.users - int(block.use_fake_user) <= 0:
        bpy.data.batch_remove([block])


# ---------------------------------------------------------------------------
# Environments and backplates


def adopt_world(scene: Any, dropped: Any, previous: Any) -> str:
    """Take the HDRI or picture out of a dropped world and keep the scene's own environment.

    A locked environment, or one with custom nodes, is left alone; the dropped world then
    becomes a new entry in the Environments list. Returns what was applied.
    """
    kind = asset_kind(dropped)
    clear_kind(dropped)
    if dropped.asset_data is not None:
        dropped.asset_clear()
    keep = previous is None or previous.library is not None
    if keep or rig.is_locked(previous) or rig.background_node(previous) is None:
        scene.world = previous
        rig.activate(scene, dropped)
        return kind
    scene.world = previous
    if kind == catalog_core.KIND_BACKPLATE:
        rig.set_backplate_image(scene, previous, rig.backplate_image(dropped))
    else:
        rig.set_hdri(scene, rig.hdri_image(dropped))
    _drop_unused(dropped)
    return kind


# ---------------------------------------------------------------------------
# Models


def _ground_height(scene: Any, obj: Any) -> float:
    from . import environment_tab, lighting_builder

    ground = environment_tab.ground_object(scene)
    if ground is not None:
        return float(ground.matrix_world.translation.z)
    others = [item for item in lighting_builder.model_mesh_objects(scene) if item != obj]
    corners = [item.matrix_world @ Vector(corner) for item in others for corner in item.bound_box]
    return min((corner.z for corner in corners), default=0.0)


def _stands_on_something(context: Any, obj: Any) -> bool:
    depsgraph = context.evaluated_depsgraph_get()
    hidden = obj.hide_viewport
    obj.hide_viewport = True
    context.view_layer.update()
    try:
        start = obj.matrix_world.translation + Vector((0.0, 0.0, TOUCHING))
        return context.scene.ray_cast(
            depsgraph, start, Vector((0.0, 0.0, -1.0)), distance=2.0 * TOUCHING
        )[0]
    finally:
        obj.hide_viewport = hidden
        context.view_layer.update()


def stand_on_ground(context: Any, obj: Any) -> bool:
    """Move a model that hangs in the air to the ground, under the same spot in the picture."""
    if _stands_on_something(context, obj):
        return False
    scene = context.scene
    height = _ground_height(scene, obj)
    place = obj.matrix_world.translation.copy()
    target = Vector((place.x, place.y, height))
    camera = scene.camera
    if camera is not None and camera.data.type == "PERSP":
        eye = camera.matrix_world.translation
        ray = place - eye
        reach = (height - eye.z) / ray.z if abs(ray.z) > 1.0e-6 else -1.0
        # Near or above the horizon the ray lands far away, or never.
        if 0.0 < reach < 3.0:
            target = eye + ray * reach
    if (target - place).length <= 1.0e-6:
        return False
    obj.matrix_world.translation = target
    return True


def share_finishes(obj: Any) -> None:
    """Use the scene's own copy of a finish instead of the one that came with the model."""
    for index, slot in enumerate(obj.material_slots):
        material = slot.material
        if material is None:
            continue
        finish = str(material.get(finishes_core.KEY_FINISH_ID, "") or "")
        known = library.find_material_by_finish_id(finish)
        if known is not None and known != material:
            part_slots.assign(obj, index, known)
            _drop_unused(material)


def is_model(obj: Any) -> bool:
    return asset_kind(obj) == catalog_core.KIND_MODEL


def adopt_model(context: Any, obj: Any) -> None:
    clear_kind(obj)
    if obj.asset_data is not None:
        obj.asset_clear()
    share_finishes(obj)
    scene_collections.place_imported(context.scene, [obj])
    stand_on_ground(context, obj)
    # Changing collections drops the selection; the new model stays picked, ready to move.
    obj.select_set(True)
    context.view_layer.objects.active = obj
