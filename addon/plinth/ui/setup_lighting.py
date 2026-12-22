# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The lighting of a saved setup: its environment, lights, ground and light mix.

Lights and ground are kept as plain values and written back to ordinary Blender data. The
environment and the LightMix tree are node trees, so a setup keeps a hidden copy of each and
puts a copy of that back. LightMix is never rebuilt here: that takes a small render.

Every function works on the scene it is given, without a window or an active scene.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

import bpy
from mathutils import Matrix

from ..core import lighting as core
from ..core.camera import snapshot_matches
from . import environment_rig, scene_collections
from . import lighting_builder as builder

KEY_RIG_COLLECTION = "plinth_rig_collection"

_PLAIN_TYPES = frozenset({"BOOLEAN", "INT", "FLOAT", "ENUM", "STRING"})
_ID_FIELDS = frozenset({"name", "use_fake_user", "use_extra_user", "tag"})
_LIGHT_SWITCHES = (
    "hide_render",
    "hide_viewport",
    "visible_camera",
    "visible_diffuse",
    "visible_glossy",
    "visible_transmission",
    "visible_volume_scatter",
    "lightgroup",
)


# ---------------------------------------------------------------------------
# Plain values of Blender data


def _plain(value: Any) -> Any:
    if isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, set):
        return sorted(value)
    return [_plain(item) for item in value]


def _plain_values(struct: Any, skip: frozenset[str] = _ID_FIELDS) -> dict[str, Any]:
    """Every plain setting of ``struct`` that can be written back."""
    return {
        prop.identifier: _plain(getattr(struct, prop.identifier))
        for prop in struct.bl_rna.properties
        if prop.type in _PLAIN_TYPES and not prop.is_readonly and prop.identifier not in skip
    }


def _write_values(struct: Any, values: dict[str, Any]) -> None:
    for name, value in values.items():
        try:
            if _plain(getattr(struct, name)) != value:
                setattr(struct, name, value)
        except (AttributeError, TypeError):
            # A setting that this version of Blender doesn't have.
            continue


def _plinth_keys(owner: Any) -> dict[str, Any]:
    return {key: _plain(owner[key]) for key in owner.keys() if key.startswith("plinth_")}


def _write_keys(owner: Any, keys: dict[str, Any]) -> None:
    for key in _plinth_keys(owner):
        if key not in keys:
            del owner[key]
    for key, value in keys.items():
        owner[key] = value


# ---------------------------------------------------------------------------
# Environment


def _node_values(node: Any) -> dict[str, Any]:
    base = frozenset(prop.identifier for prop in bpy.types.Node.bl_rna.properties)
    values: dict[str, Any] = {
        "type": node.bl_idname,
        "mute": node.mute,
        "settings": _plain_values(node, base),
        "inputs": {
            socket.identifier: _plain(socket.default_value)
            for socket in node.inputs
            if hasattr(socket, "default_value") and not socket.is_linked
        },
        "data": {
            prop.identifier: getattr(node, prop.identifier).name_full
            for prop in node.bl_rna.properties
            if prop.identifier not in base
            and isinstance(getattr(node, prop.identifier, None), bpy.types.ID)
        },
    }
    ramp = getattr(node, "color_ramp", None)
    if ramp is not None:
        values["ramp"] = [[stop.position, *stop.color] for stop in ramp.elements]
    return values


def _world_values(world: Any) -> dict[str, Any]:
    """Everything that shows in the picture, to tell whether ``world`` was changed."""
    tree = world.node_tree
    return {
        "colour": list(world.color),
        "lightgroup": world.lightgroup,
        "cycles": _plain_values(world.cycles),
        "nodes": {node.name: _node_values(node) for node in tree.nodes} if tree else {},
        "links": sorted(
            [
                link.from_node.name,
                link.from_socket.identifier,
                link.to_node.name,
                link.to_socket.identifier,
            ]
            for link in (tree.links if tree else ())
        ),
    }


def _world_changed(world: Any, kept: Any) -> bool:
    return not snapshot_matches(_world_values(world), _world_values(kept))


def _forget_copy(item: Any, name: str, blocks: Any) -> None:
    """Delete a hidden copy ``item`` keeps, unless a duplicate of the scene uses it too."""
    block = getattr(item, name)
    setattr(item, name, None)
    if block is not None and block.users == 0:
        blocks.remove(block)


def _keep_world(scene: Any, item: Any) -> None:
    world = scene.world
    _forget_copy(item, "environment_copy", bpy.data.worlds)
    item.environment = world
    if world is not None:
        world.use_fake_user = True  # Applying a studio preset deletes one that isn't kept.
        item.environment_copy = world.copy()
        item.environment_copy.name = f".{world.name}"
        item.environment_copy.use_fake_user = False


def _apply_world(scene: Any, item: Any) -> None:
    kept = item.environment_copy
    if kept is None:
        scene.world = None
        return
    world = item.environment
    if world is None or _world_changed(world, kept):
        fresh = kept.copy()
        name = kept.name.removeprefix(".")
        if world is not None:
            # The scene, the other setups and the pinned Environment tab move to the copy.
            name = world.name
            world.user_remap(fresh)
            bpy.data.worlds.remove(world)
        fresh.name = name
        item.environment = fresh
    environment_rig.activate(scene, item.environment)
    # Activating puts it in the light mix of the lighting that is being replaced.
    item.environment.lightgroup = kept.lightgroup


# ---------------------------------------------------------------------------
# Lights


def _lights(scene: Any) -> dict[str, Any]:
    return {obj.name: obj for obj in scene.objects if obj.type == "LIGHT"}


def _light_values(obj: Any) -> dict[str, Any]:
    return {
        "matrix": _plain(obj.matrix_basis),
        "object": {name: getattr(obj, name) for name in _LIGHT_SWITCHES},
        "light": _plain_values(obj.data),
        "cycles": _plain_values(obj.data.cycles),
        "keys": _plinth_keys(obj),
    }


def _write_light(obj: Any, values: dict[str, Any]) -> None:
    # The type comes first: a light only has the settings of its own type.
    obj.data.type = values["light"]["type"]
    _write_values(obj.data, values["light"])
    _write_values(obj.data.cycles, values["cycles"])
    _write_values(obj, values["object"])
    _write_keys(obj, values["keys"])
    obj.matrix_basis = Matrix(values["matrix"])


def _rig_collection(scene: Any) -> Any:
    return next(
        (item for item in scene.collection.children_recursive if item.get(KEY_RIG_COLLECTION)),
        None,
    )


def _rig_values(scene: Any) -> dict[str, Any] | None:
    """The studio lighting in the scene, or ``None`` when nothing of it is left."""
    collection = _rig_collection(scene)
    if collection is None or not any(
        obj.get(core.KEY_RIG_OBJECT) for obj in collection.all_objects
    ):
        return None
    return {"name": collection.name, "keys": _plinth_keys(collection)}


def _ensure_rig_collection(scene: Any, values: dict[str, Any] | None) -> Any:
    """The collection the studio lights are in, named after their preset."""
    collection = _rig_collection(scene)
    if values is None:
        return collection or scene.collection
    if collection is None:
        collection = bpy.data.collections.new(values["name"])
        scene_collections.place_rig_in_studio(scene, collection)
    if collection.name != values["name"]:
        collection.name = values["name"]
    _write_keys(collection, values["keys"])
    return collection


def _remove_empty_rig(scene: Any) -> None:
    collection = _rig_collection(scene)
    if collection is not None and not collection.all_objects:
        bpy.data.collections.remove(collection)


def _apply_lights(scene: Any, wanted: dict[str, Any], rig: Any) -> None:
    lights = _lights(scene)
    for name, obj in lights.items():
        if name in wanted:
            continue
        if obj.get(core.KEY_RIG_OBJECT):
            light = obj.data
            bpy.data.objects.remove(obj)
            if light.users == 0:
                bpy.data.lights.remove(light)
        else:
            # A light someone added by hand is turned off, never deleted.
            obj.hide_render = obj.hide_viewport = True
    for name, values in wanted.items():
        obj = lights.get(name)
        if obj is None:
            light = bpy.data.lights.new(name, values["light"]["type"])
            obj = bpy.data.objects.new(name, light)
            in_rig = bool(values["keys"].get(core.KEY_RIG_OBJECT))
            (rig if in_rig else scene.collection).objects.link(obj)
            obj.rename(name, mode="ALWAYS")
        _write_light(obj, values)


# ---------------------------------------------------------------------------
# Ground


def _contact_reach(planes: dict[str, Any]) -> Any:
    """The setting for how far the contact shadow reaches, or ``None``.

    It isn't in the ground's settings: it was set from the height the model had then.
    """
    plane = planes.get(core.GROUND_ROLE_OCCLUSION)
    material = plane.active_material if plane is not None else None
    node = material.node_tree.nodes.get(builder.GROUND_AO_NODE) if material is not None else None
    return node.inputs["Distance"] if node is not None else None


def _ground_values(scene: Any) -> dict[str, Any] | None:
    planes = builder.ground_objects(scene)
    ground = planes.get(core.GROUND_ROLE_SHADOW)
    if ground is None:
        return None
    reach = _contact_reach(planes)
    return {
        "spec": asdict(builder.ground_spec_from_object(ground)),
        "bounce": bool(ground.visible_diffuse),
        "contact_reach": reach.default_value if reach is not None else None,
        "places": {role: _plain(obj.matrix_basis) for role, obj in planes.items()},
    }


def _apply_ground(scene: Any, wanted: dict[str, Any] | None, rig: Any) -> None:
    planes = builder.ground_objects(scene)
    if wanted is None:
        for obj in planes.values():
            bpy.data.objects.remove(obj)
        return
    builder.apply_ground_settings(
        scene, core.GroundSpec(**wanted["spec"]), collection=None if planes else rig
    )
    planes = builder.ground_objects(scene)
    planes[core.GROUND_ROLE_SHADOW].visible_diffuse = wanted["bounce"]
    reach = _contact_reach(planes)
    if reach is not None and wanted["contact_reach"] is not None:
        reach.default_value = wanted["contact_reach"]
    for role, matrix in wanted["places"].items():
        planes[role].matrix_basis = Matrix(matrix)


# ---------------------------------------------------------------------------
# LightMix


def _light_mix_tree(scene: Any) -> Any:
    tree = scene.compositing_node_group
    return tree if tree is not None and core.KEY_LIGHTMIX_GROUPS in tree else None


def _mix_values(scene: Any) -> dict[str, Any]:
    tree = _light_mix_tree(scene)
    return {
        "groups": builder.light_group_names(scene) if tree is not None else [],
        "gains": builder.stored_lightmix_gains(tree),
        "shadow": float(scene.get(core.KEY_SHADOW_STRENGTH_APPLIED, 1.0)),
    }


def _keep_mix(scene: Any, item: Any) -> None:
    _forget_copy(item, "light_mix", bpy.data.node_groups)
    tree = _light_mix_tree(scene)
    if tree is not None:
        item.light_mix = tree.copy()
        item.light_mix.name = f".{tree.name}"
        item.light_mix.use_fake_user = False


def _apply_mix(scene: Any, item: Any, wanted: dict[str, Any]) -> None:
    old = _light_mix_tree(scene)
    builder.remove_light_groups(scene)
    if item.light_mix is not None:
        builder.ensure_light_groups(scene, wanted["groups"])
        tree = item.light_mix.copy()
        tree.use_fake_user = True
        scene.compositing_node_group = tree
        if old is not None:
            bpy.data.node_groups.remove(old)
        tree.name = builder.LIGHTMIX_TREE_NAME
    elif old is not None:
        scene.compositing_node_group = None
    scene[core.KEY_SHADOW_STRENGTH_APPLIED] = wanted["shadow"]


# ---------------------------------------------------------------------------
# All of it


def _read(scene: Any) -> dict[str, Any]:
    return {
        "lights": {name: _light_values(obj) for name, obj in _lights(scene).items()},
        "rig": _rig_values(scene),
        "ground": _ground_values(scene),
        "mix": _mix_values(scene),
    }


def keep(scene: Any, item: Any) -> dict[str, Any]:
    """Keep the scene's lighting for ``item``; returns the values to store."""
    _keep_world(scene, item)
    _keep_mix(scene, item)
    return _read(scene)


def forget(item: Any) -> None:
    """Delete the hidden copies ``item`` keeps."""
    _forget_copy(item, "environment_copy", bpy.data.worlds)
    _forget_copy(item, "light_mix", bpy.data.node_groups)


def differs(scene: Any, item: Any, wanted: dict[str, Any]) -> bool:
    """Whether the scene's lighting is not what ``item`` keeps."""
    kept = item.environment_copy
    if (scene.world is None) != (kept is None) or scene.world != item.environment:
        return True
    if kept is not None and _world_changed(scene.world, kept):
        return True
    current = _read(scene)
    for name, values in list(current["lights"].items()):
        if name not in wanted["lights"] and values["object"]["hide_render"]:
            del current["lights"][name]
    return not snapshot_matches(current, wanted)


def apply(scene: Any, item: Any, wanted: dict[str, Any]) -> None:
    """Bring back the lighting ``item`` keeps."""
    _apply_world(scene, item)
    rig = _ensure_rig_collection(scene, wanted["rig"])
    _apply_lights(scene, wanted["lights"], rig)
    if not snapshot_matches(_ground_values(scene), wanted["ground"]):
        _apply_ground(scene, wanted["ground"], rig)
    if wanted["rig"] is None:
        _remove_empty_rig(scene)
    if not snapshot_matches(_mix_values(scene), wanted["mix"]):
        _apply_mix(scene, item, wanted["mix"])
