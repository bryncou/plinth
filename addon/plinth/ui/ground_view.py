# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Take the Ground away while the camera is below it, so the product shows from underneath.

Each Ground plane carries a small Geometry Nodes modifier that compares the scene camera with
the plane. From above the plane is passed through untouched. From below it is emptied, not just
hidden from the camera: a plane that only the camera ignores would still press against the
product's underside and keep every light off it.

It is ordinary Blender data, so renders, queued renders and stock Blender follow each camera
without Plinth running, and none of the Ground's own settings are touched.
"""

from __future__ import annotations

from typing import Any

import bpy

from ..core import lighting as core

NAME = "Plinth Ground From Above"


def _node_group() -> Any:
    group = bpy.data.node_groups.get((NAME, None))
    if group is not None and group.bl_idname == "GeometryNodeTree":
        return group
    group = bpy.data.node_groups.new(NAME, "GeometryNodeTree")
    group.is_modifier = True
    interface = group.interface
    interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")

    def add(kind: str, x: float, y: float) -> Any:
        node = group.nodes.new(kind)
        node.location = (x, y)
        return node

    camera = add("GeometryNodeInputActiveCamera", -640.0, -120.0)
    place = add("GeometryNodeObjectInfo", -440.0, -120.0)
    # Measured from the plane itself; a scene with no camera reads 0 and keeps its Ground.
    place.transform_space = "RELATIVE"
    height = add("ShaderNodeSeparateXYZ", -240.0, -120.0)
    below = add("FunctionNodeCompare", -40.0, -120.0)
    below.label = "Camera is below the Ground"
    below.data_type = "FLOAT"
    below.operation = "LESS_THAN"
    below.inputs["B"].default_value = 0.0
    switch = add("GeometryNodeSwitch", 180.0, 60.0)
    switch.input_type = "GEOMETRY"
    source = add("NodeGroupInput", -40.0, 60.0)
    output = add("NodeGroupOutput", 380.0, 60.0)
    links = group.links
    links.new(camera.outputs[0], place.inputs["Object"])
    links.new(place.outputs["Location"], height.inputs[0])
    links.new(height.outputs["Z"], below.inputs["A"])
    links.new(below.outputs[0], switch.inputs["Switch"])
    links.new(source.outputs[0], switch.inputs["False"])
    links.new(switch.outputs[0], output.inputs[0])
    return group


def ensure(obj: Any) -> None:
    """Give a Ground plane the modifier (idempotent)."""
    modifier = obj.modifiers.get(NAME)
    if modifier is None:
        modifier = obj.modifiers.new(NAME, "NODES")
        modifier.show_expanded = False
    if modifier.node_group is None:
        modifier.node_group = _node_group()


def upgrade_scene(scene: Any) -> None:
    """Add the modifier to Ground planes saved before it existed."""
    for obj in scene.objects:
        if obj.type == "MESH" and obj.get(core.KEY_GROUND_ROLE) and obj.is_editable:
            ensure(obj)
