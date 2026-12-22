# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender adapter for rounded edges (Stage 05b, moved from Stage 07 section 3).

Sets per-object metadata (``plinth_round_mm`` plus the metres value ``plinth_round_m``)
and keeps one idempotent node named ``Plinth Rounded Edges`` in each material used by a
rounded part:

    Attribute (type Object, attribute plinth_round_m) -> Factor -> Bevel Radius
    existing bump/normal map -> Bevel Normal -> Mix -> BSDF Normal

The Mix keeps the unrounded normal at edges shallower than the part's minimum edge angle.

Every BSDF in the tree is rounded, and so is its clearcoat (Coat Normal). An input whose
bump differs from the main one gets its own numbered Bevel node, so a smooth clearcoat over
a bumpy base stays smooth.

The node is inserted into the material's node tree. Plinth Finish materials keep their
BSDF inside their shared ``PL_Type_*`` finish-type node group, so for those the node lives
in that group (the Attribute node still reads each rendered object's own radius, so parts
sharing the material render with different radii). The node is removed as soon as no part
using that material (or finish-type group) has rounding on. Built-in shader nodes only;
no Python drivers.

The Scene tab's Rounded edges panel edits the same values through Blender's own widgets.
"""

from __future__ import annotations

from typing import Any

import bpy

from ..core import rounded_edges as core
from . import icons


def redraw_areas(context=None) -> None:
    """Tag every 3D Viewport for redraw (safe headlessly)."""
    try:
        for window in bpy.context.window_manager.windows:
            screen = window.screen
            if screen is None:
                continue
            for area in screen.areas:
                if area.type == "VIEW_3D":
                    area.tag_redraw()
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------------------
# Finding the BSDF whose Normal input receives the rounded normals


def _is_bsdf(node) -> bool:
    if not str(getattr(node, "bl_idname", "")).startswith("ShaderNodeBsdf"):
        return False
    return node.inputs.get("Normal") is not None


def _primary_bsdf(tree, bsdfs):
    """Return the BSDF that feeds the tree output (or the first BSDF as a fallback)."""
    starts = [
        node
        for node in tree.nodes
        if node.bl_idname in ("ShaderNodeOutputMaterial", "NodeGroupOutput")
    ]
    seen: set[str] = set()
    queue = list(starts)
    bsdf_by_name = {node.name: node for node in bsdfs}
    while queue:
        node = queue.pop(0)
        if node.name in seen:
            continue
        seen.add(node.name)
        if node.name in bsdf_by_name:
            return bsdf_by_name[node.name]
        for socket in node.inputs:
            for link in socket.links:
                queue.append(link.from_node)
    return bsdfs[0]


def material_target_tree(material):
    """Return ``(node_tree, bsdf)`` that carries this material's rounded-edges chain."""
    if material is None:
        return None, None
    tree = getattr(material, "node_tree", None)
    if tree is None:
        return None, None
    bsdfs = [node for node in tree.nodes if _is_bsdf(node)]
    if bsdfs:
        return tree, _primary_bsdf(tree, bsdfs)
    try:
        from . import finish_builder

        group_node = finish_builder.finish_group_node(material)
    except Exception:  # noqa: BLE001
        group_node = None
    if group_node is not None and group_node.node_tree is not None:
        group_tree = group_node.node_tree
        if getattr(group_tree, "library", None) is None:
            group_bsdfs = [node for node in group_tree.nodes if _is_bsdf(node)]
            if group_bsdfs:
                return group_tree, _primary_bsdf(group_tree, group_bsdfs)
    return None, None


def _bevel_nodes(tree) -> list[Any]:
    """Plinth's own Bevel nodes in a tree, the main one first."""
    nodes = [
        node
        for node in tree.nodes
        if node.bl_idname == "ShaderNodeBevel" and core.is_bevel_node_name(node.name)
    ]
    return sorted(nodes, key=lambda node: node.name)


def _normal_sockets(tree, primary) -> list[Any]:
    """Every normal input to round: each BSDF's Normal and Coat Normal, primary first.

    A clearcoat is a separate layer with its own normal. Left alone, it keeps reflecting a
    knife-sharp edge over the rounded base.
    """
    bsdfs = [primary] + [
        node for node in tree.nodes if _is_bsdf(node) and node.name != primary.name
    ]
    sockets = []
    for bsdf in bsdfs:
        for name in ("Normal", "Coat Normal"):
            socket = bsdf.inputs.get(name)
            if socket is not None:
                sockets.append(socket)
    return sockets


def _link_source(socket):
    """The output socket linked into ``socket``, or ``None``."""
    return socket.links[0].from_socket if socket.is_linked else None


def _mix_nodes(tree) -> list[Any]:
    """Plinth's Mix nodes, which sit between a Bevel node and the inputs it feeds."""
    return [node for node in tree.nodes if node.name.startswith(core.MIX_NODE_NAME)]


def _original_source(socket, bevel_names: set[str], mix_names: set[str]):
    """The bump/normal map behind ``socket``, looking through Plinth's own nodes."""
    source = _link_source(socket)
    if source is not None and source.node.name in mix_names:
        source = _link_source(_socket(source.node.inputs, "B_Vector"))
    if source is not None and source.node.name in bevel_names:
        return _link_source(source.node.inputs["Normal"])
    return source


def _socket(sockets, identifier: str):
    """Find a socket by identifier (a Mix node has several sockets named A and B)."""
    return next(socket for socket in sockets if socket.identifier == identifier)


def _socket_key(source) -> tuple[str, str]:
    # Blender returns fresh RNA wrappers on each access, so sockets are compared by name.
    return ("", "") if source is None else (source.node.name, source.identifier)


def _set_source(tree, socket, source) -> None:
    """Link ``source`` into ``socket`` (or unlink it), leaving a correct link untouched."""
    if _socket_key(_link_source(socket)) == _socket_key(source):
        return
    for link in list(socket.links):
        tree.links.remove(link)
    if source is not None:
        tree.links.new(source, socket)


def _build_angle_group():
    """Build the ``Plinth Edge Angle`` node group: Keep is 1 at edges sharp enough to round.

    The Bevel node has no angle setting, so the group measures the edge itself. The rounded
    normal tilts straight across the nearest edge. One radius away in that direction (and the
    opposite one, for inside corners) a ray is cast down onto the surface. If it lands on a
    face that joins this one at less than the minimum angle, the edge is left alone. A wall or
    a drop is never found there, so those edges are always rounded.
    """
    tree = bpy.data.node_groups.new(core.ANGLE_GROUP_NAME, "ShaderNodeTree")
    for name, kind in (
        ("Rounded Normal", "NodeSocketVector"),
        ("Radius", "NodeSocketFloat"),
        ("Minimum Angle", "NodeSocketFloat"),
    ):
        tree.interface.new_socket(name, in_out="INPUT", socket_type=kind)
    tree.interface.new_socket("Keep", in_out="OUTPUT", socket_type="NodeSocketFloat")

    def connect(value, socket) -> None:
        if isinstance(value, (int, float)):
            socket.default_value = float(value)
        else:
            tree.links.new(value, socket)

    def math(operation: str, *values):
        node = tree.nodes.new("ShaderNodeMath")
        node.operation = operation
        for value, socket in zip(values, node.inputs, strict=False):
            connect(value, socket)
        return node.outputs["Value"]

    def vector(operation: str, *values, scale=None):
        node = tree.nodes.new("ShaderNodeVectorMath")
        node.operation = operation
        for value, socket in zip(values, node.inputs, strict=False):
            connect(value, socket)
        if scale is not None:
            connect(scale, node.inputs["Scale"])
        return node.outputs["Value" if operation == "DOT_PRODUCT" else "Vector"]

    group_input = tree.nodes.new("NodeGroupInput")
    group_output = tree.nodes.new("NodeGroupOutput")
    geometry = tree.nodes.new("ShaderNodeNewGeometry")
    normal = geometry.outputs["Normal"]
    radius = group_input.outputs["Radius"]
    minimum = group_input.outputs["Minimum Angle"]

    # Direction across the edge, within the surface.
    tilt = vector("SUBTRACT", group_input.outputs["Rounded Normal"], normal)
    along_normal = vector("SCALE", normal, scale=vector("DOT_PRODUCT", tilt, normal))
    across = vector("NORMALIZE", vector("SUBTRACT", tilt, along_normal))
    # Start high enough to clear an inside corner that rises at the minimum angle.
    height = math(
        "MULTIPLY", radius, math("ADD", math("TANGENT", math("MINIMUM", minimum, 1.5)), 0.1)
    )
    lifted = vector("ADD", geometry.outputs["Position"], vector("SCALE", normal, scale=height))
    down = vector("SCALE", normal, scale=-1.0)
    shallow = []
    for side in (1.0, -1.0):
        ray = tree.nodes.new("ShaderNodeRaycast")
        ray.only_local = True
        step = vector("SCALE", across, scale=math("MULTIPLY", radius, side))
        connect(vector("ADD", lifted, step), ray.inputs["Position"])
        connect(down, ray.inputs["Direction"])
        connect(math("MULTIPLY", height, 2.0), ray.inputs["Length"])
        facing = math("ABSOLUTE", vector("DOT_PRODUCT", ray.outputs["Hit Normal"], normal))
        angle = math("ARCCOSINE", math("MINIMUM", facing, 1.0))
        # The two faces only meet at this edge if the drop fits the angle between them. A
        # parallel face on another level is a step, not a shallow edge.
        drop = math("ABSOLUTE", math("SUBTRACT", ray.outputs["Hit Distance"], height))
        limit = math(
            "MULTIPLY",
            radius,
            math("ADD", math("MULTIPLY", math("TANGENT", angle), 1.05), 0.03),
        )
        joined = math("MULTIPLY", ray.outputs["Is Hit"], math("LESS_THAN", drop, limit))
        shallow.append(math("MULTIPLY", joined, math("LESS_THAN", angle, minimum)))
    connect(math("SUBTRACT", 1.0, math("MULTIPLY", *shallow)), group_output.inputs["Keep"])
    for index, node in enumerate(tree.nodes):
        node.location = (220.0 * (index // 5), -180.0 * (index % 5))
    return tree


def _ensure_node(tree, name: str, bl_idname: str):
    node = tree.nodes.get(name)
    if node is None or node.bl_idname != bl_idname:
        node = tree.nodes.new(bl_idname)
        node.name = name
    return node


def _ensure_attribute(tree, name: str, attribute: str, label: str):
    node = _ensure_node(tree, name, "ShaderNodeAttribute")
    node.label = label
    node.attribute_type = "OBJECT"
    node.attribute_name = attribute
    return node


def _ensure_rounding_node(tree, bsdf, samples: int):
    """Insert or update the named Attribute -> Bevel -> Mix -> BSDF chain (idempotent).

    Normal inputs fed by the same bump/normal map share one Bevel node. A second Bevel
    (``Plinth Rounded Edges 2``) is added only when another input has a different source,
    such as a smooth clearcoat over a bumpy base.
    """
    old_bevels = {node.name for node in _bevel_nodes(tree)}
    old_mixes = {node.name for node in _mix_nodes(tree)}
    sockets = _normal_sockets(tree, bsdf)
    if not sockets:
        raise ValueError(f"{bsdf.name} has no Normal input")
    wanted = [(socket, _original_source(socket, old_bevels, old_mixes)) for socket in sockets]
    x, y = bsdf.location
    radius = _ensure_attribute(
        tree, core.ATTRIBUTE_NODE_NAME, core.ATTRIBUTE_NAME, "Rounded Edges Radius"
    )
    radius.location = (x - 1000.0, y - 260.0)
    minimum = _ensure_attribute(
        tree,
        core.ANGLE_ATTRIBUTE_NODE_NAME,
        core.ANGLE_ATTRIBUTE_NAME,
        "Rounded Edges Minimum Angle",
    )
    minimum.location = (x - 1000.0, y - 460.0)
    surface = _ensure_node(tree, core.SURFACE_NODE_NAME, "ShaderNodeNewGeometry")
    surface.location = (x - 500.0, y - 660.0)
    angle = _ensure_node(tree, core.ANGLE_NODE_NAME, "ShaderNodeGroup")
    if angle.node_tree is None:
        angle.node_tree = (
            bpy.data.node_groups.get((core.ANGLE_GROUP_NAME, None)) or _build_angle_group()
        )
    angle.label = "Minimum Edge Angle"
    angle.location = (x - 500.0, y - 460.0)

    # The angle is measured from the plain surface, so one Bevel always has no bump.
    sources: dict[tuple[str, str], Any] = {}
    for source in [*(source for _input, source in wanted), None]:
        sources.setdefault(_socket_key(source), source)
    mixes: dict[tuple[str, str], Any] = {}
    for index, (key, source) in enumerate(sources.items()):
        bevel = _ensure_node(tree, core.bevel_node_name(index), "ShaderNodeBevel")
        bevel.label = bevel.name
        bevel.samples = (
            int(samples) if samples > 0 else core.QUALITY_SAMPLES[core.QUALITY_DEFAULT]
        )
        bevel.location = (x - 750.0, y - 260.0 - 180.0 * index)
        _set_source(tree, bevel.inputs["Radius"], radius.outputs["Factor"])
        _set_source(tree, bevel.inputs["Normal"], source)
        if source is None:
            _set_source(tree, angle.inputs["Rounded Normal"], bevel.outputs["Normal"])
        mix = _ensure_node(tree, core.mix_node_name(index), "ShaderNodeMix")
        mix.data_type = "VECTOR"
        mix.location = (x - 250.0, y - 260.0 - 180.0 * index)
        _set_source(tree, _socket(mix.inputs, "Factor_Float"), angle.outputs["Keep"])
        _set_source(tree, _socket(mix.inputs, "A_Vector"), source or surface.outputs["Normal"])
        _set_source(tree, _socket(mix.inputs, "B_Vector"), bevel.outputs["Normal"])
        mixes[key] = mix
    _set_source(tree, angle.inputs["Radius"], radius.outputs["Factor"])
    _set_source(tree, angle.inputs["Minimum Angle"], minimum.outputs["Factor"])
    for socket, source in wanted:
        _set_source(tree, socket, _socket(mixes[_socket_key(source)].outputs, "Result_Vector"))
    used = {core.bevel_node_name(index) for index in range(len(sources))}
    used |= {core.mix_node_name(index) for index in range(len(sources))}
    for name in (old_bevels | old_mixes) - used:
        tree.nodes.remove(tree.nodes[name])
    return tree.nodes[core.NODE_NAME]


def _remove_rounding_node(tree) -> bool:
    """Remove the named chain, reconnecting any bump/normal map to the BSDF inputs."""
    bevels = _bevel_nodes(tree)
    mixes = _mix_nodes(tree)
    bevel_names = {node.name for node in bevels}
    mix_names = {node.name for node in mixes}
    own = bevel_names | mix_names | {core.ANGLE_NODE_NAME}
    targets = [
        link.to_socket
        for link in tree.links
        if link.from_node.name in bevel_names | mix_names and link.to_node.name not in own
    ]
    for target, source in [
        (target, _original_source(target, bevel_names, mix_names)) for target in targets
    ]:
        _set_source(tree, target, source)
    extras = [
        tree.nodes.get(name)
        for name in (
            core.ATTRIBUTE_NODE_NAME,
            core.ANGLE_ATTRIBUTE_NODE_NAME,
            core.ANGLE_NODE_NAME,
            core.SURFACE_NODE_NAME,
        )
    ]
    nodes = [*bevels, *mixes, *(node for node in extras if node is not None)]
    for node in nodes:
        tree.nodes.remove(node)
    group = bpy.data.node_groups.get((core.ANGLE_GROUP_NAME, None))
    if group is not None and group.users == 0:
        bpy.data.node_groups.remove(group)
    return bool(nodes)


# ---------------------------------------------------------------------------
# Syncing materials from the parts that use them


def _mesh_parts():
    return [obj for obj in bpy.data.objects if getattr(obj, "type", "") == "MESH"]


def _part_materials(obj) -> list[Any]:
    materials = []
    for slot in getattr(obj, "material_slots", []):
        material = getattr(slot, "material", None)
        if material is not None:
            materials.append(material)
    return materials


def sync_all_rounded_edges(scene=None) -> dict[str, list[str]]:
    """Insert, update or remove ``Plinth Rounded Edges`` for every material in the file.

    A material needs the node while any mesh part using it has ``plinth_round_mm > 0``.
    Parts sharing a material (or sharing a Plinth finish-type group) are aggregated: the
    Bevel samples take the highest quality among the active parts.
    """
    tree_bsdf: dict[Any, Any] = {}
    for material in bpy.data.materials:
        tree, bsdf = material_target_tree(material)
        if tree is None or bsdf is None:
            continue
        tree_bsdf.setdefault(tree, bsdf)
    active_qualities: dict[Any, list[str]] = {tree: [] for tree in tree_bsdf}
    for obj in _mesh_parts():
        radius = core.radius_from_props(obj)
        if not core.is_rounding_on(radius):
            continue
        quality = core.quality_from_props(obj)
        for material in _part_materials(obj):
            tree, _bsdf = material_target_tree(material)
            if tree in active_qualities:
                active_qualities[tree].append(quality)
    result: dict[str, list[str]] = {"inserted": [], "updated": [], "removed": []}
    for tree, bsdf in tree_bsdf.items():
        qualities = active_qualities[tree]
        had_node = bool(_bevel_nodes(tree))
        if qualities:
            samples = core.combined_samples(qualities)
            _ensure_rounding_node(tree, bsdf, samples)
            result["updated" if had_node else "inserted"].append(str(tree.name))
        elif had_node or tree.nodes.get(core.ATTRIBUTE_NODE_NAME) is not None:
            if _remove_rounding_node(tree):
                result["removed"].append(str(tree.name))
    return result


# ---------------------------------------------------------------------------
# Part metadata helpers


def part_round_mm(obj) -> float:
    """Radius of one part in millimetres (0 when rounded edges are off)."""
    return core.radius_from_props(obj)


def part_round_quality(obj) -> str:
    """Quality choice of one part (Draft / Standard / High)."""
    return core.quality_from_props(obj)


def part_rounding_on(obj) -> bool:
    """Whether rounded edges are on for this part."""
    return core.is_rounding_on(part_round_mm(obj))


def part_display_radius_mm(obj) -> float:
    """Radius the panel shows: the current one, or the one that switching on would restore."""
    radius = part_round_mm(obj)
    if core.is_rounding_on(radius):
        return radius
    last = float(obj.get(core.KEY_ROUND_LAST_MM, 0.0) or 0.0)
    return last if last > 0.0 else core.DEFAULT_RADIUS_MM


def part_min_angle(obj) -> float:
    """Minimum edge angle of one part in radians (0 rounds every edge)."""
    if part_rounding_on(obj) or core.KEY_ROUND_MIN_ANGLE in obj:
        return core.clamp_min_angle(obj.get(core.KEY_ROUND_MIN_ANGLE, 0.0) or 0.0)
    return core.DEFAULT_MIN_ANGLE


def part_supports_rounding(obj) -> bool:
    """Whether at least one of the part's materials has a BSDF that can be rounded."""
    return any(material_target_tree(material)[0] for material in _part_materials(obj))


def part_info(obj) -> dict[str, Any]:
    """Return the stored rounded-edges values of a part."""
    radius_mm = part_round_mm(obj)
    return {
        "radius_mm": radius_mm,
        "radius_m": core.radius_m(radius_mm),
        "quality": part_round_quality(obj),
        "on": core.is_rounding_on(radius_mm),
    }


def set_part_rounding(
    obj,
    *,
    radius_mm: float | None = None,
    quality: str | None = None,
    min_angle: float | None = None,
    sync: bool = True,
    scene=None,
) -> dict[str, Any]:
    """Write a part's radius (mm + metres), quality and minimum edge angle (radians).

    A part rounded for the first time gets the default minimum angle.
    """
    if min_angle is None and radius_mm is not None and core.clamp_radius_mm(radius_mm) > 0.0:
        min_angle = part_min_angle(obj)
    if min_angle is not None:
        obj[core.KEY_ROUND_MIN_ANGLE] = core.clamp_min_angle(min_angle)
        obj.update_tag()
    if quality is not None:
        obj[core.KEY_ROUND_QUALITY] = core.normalize_quality(quality)
    if radius_mm is not None:
        mm = core.clamp_radius_mm(radius_mm)
        if mm > 0.0:
            obj[core.KEY_ROUND_LAST_MM] = float(mm)
        obj[core.KEY_ROUND_MM] = float(mm)
        obj[core.KEY_ROUND_M] = core.radius_m(mm)
        # Python writes to custom properties do not tell the live render to refresh.
        obj.update_tag()
    if sync:
        sync_all_rounded_edges(scene)
    return part_info(obj)


def toggle_part_rounding(obj, *, sync: bool = True, scene=None) -> dict[str, Any]:
    """Turn rounded edges on (restoring the last radius) or off for one part."""
    info = part_info(obj)
    radius = 0.0 if info["on"] else part_display_radius_mm(obj)
    set_part_rounding(obj, radius_mm=radius, sync=False)
    if sync:
        sync_all_rounded_edges(scene)
    return part_info(obj)


# ---------------------------------------------------------------------------
# Keeping rounding when a part's finish changes


def missing_rounding() -> bool:
    """Whether a rounded part uses a material that has no Bevel node yet."""
    for obj in _mesh_parts():
        if not part_rounding_on(obj):
            continue
        for material in _part_materials(obj):
            tree, _bsdf = material_target_tree(material)
            if tree is not None and tree.nodes.get(core.NODE_NAME) is None:
                return True
    return False


@bpy.app.handlers.persistent
def _on_depsgraph_update(scene, depsgraph=None) -> None:
    """Round the new finish when a rounded part is given one (drop, link, change type)."""
    if depsgraph is None or not _studio_poll() or bpy.app.is_job_running("RENDER"):
        return
    changed = any(
        isinstance(update.id, bpy.types.Material)
        or (isinstance(update.id, bpy.types.Object) and update.is_updated_geometry)
        for update in depsgraph.updates
    )
    # Syncing adds the node, so the update it causes finds nothing missing and stops here.
    if changed and missing_rounding():
        sync_all_rounded_edges(scene)


# ---------------------------------------------------------------------------
# Operators


def _scene_read_only(context) -> bool:
    from . import plinth_props

    scene = getattr(context, "scene", None)
    return bool(scene is not None and plinth_props.scene_is_read_only(scene))


def _target_parts(context) -> list[Any]:
    """Selected mesh parts, or the active mesh part when nothing is selected."""
    selected = [
        obj
        for obj in getattr(context, "selected_objects", [])
        if getattr(obj, "type", "") == "MESH"
    ]
    if selected:
        return selected
    view_layer = getattr(context, "view_layer", None)
    active = getattr(getattr(view_layer, "objects", None), "active", None)
    if active is None:
        active = getattr(context, "active_object", None)
    if active is not None and getattr(active, "type", "") == "MESH":
        return [active]
    return []


class PLINTH_OT_round_set(bpy.types.Operator):
    """Set rounded-edge radius (mm) and optional Quality on the selected parts."""

    bl_idname = "plinth.round_set"
    bl_label = "Set Rounded Edges"
    bl_description = "Set the rounded-edge radius in millimetres on every selected part"
    bl_options = {"REGISTER", "UNDO"}

    radius_mm: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Radius (mm)",
        description="Rounded-edge radius in millimetres (0 turns it off)",
        default=0.0,
        min=core.RADIUS_MM_MIN,
        max=core.RADIUS_MM_MAX,
    )
    quality: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Quality", description="Draft, Standard or High", default=""
    )

    @classmethod
    def poll(cls, context):
        return not _scene_read_only(context)

    def execute(self, context):
        parts = _target_parts(context)
        if not parts:
            self.report({"ERROR"}, "Select a part first")
            return {"CANCELLED"}
        quality = str(self.quality) or None
        try:
            for obj in parts:
                set_part_rounding(
                    obj, radius_mm=float(self.radius_mm), quality=quality, sync=False
                )
            sync_all_rounded_edges(context.scene)
        except ValueError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        redraw_areas(context)
        self.report(
            {"INFO"}, f"Rounded edges {float(self.radius_mm):.2f} mm on {len(parts)} part(s)"
        )
        return {"FINISHED"}


class PLINTH_OT_round_quality(bpy.types.Operator):
    """Set the rounded-edges Quality (Draft 4 / Standard 8 / High 16) on selected parts."""

    bl_idname = "plinth.round_quality"
    bl_label = "Set Rounded Edges Quality"
    bl_description = "Set the Bevel sample quality for rounded edges on the selected parts"
    bl_options = {"REGISTER", "UNDO"}

    quality: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Quality", description="Draft, Standard or High", default="standard"
    )

    @classmethod
    def poll(cls, context):
        return not _scene_read_only(context)

    def execute(self, context):
        parts = _target_parts(context)
        if not parts:
            self.report({"ERROR"}, "Select a part first")
            return {"CANCELLED"}
        try:
            quality = core.normalize_quality(str(self.quality))
        except ValueError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        for obj in parts:
            set_part_rounding(obj, quality=quality, sync=False)
        sync_all_rounded_edges(context.scene)
        redraw_areas(context)
        self.report({"INFO"}, f"Rounded edges quality: {core.QUALITY_LABELS[quality]}")
        return {"FINISHED"}


class PLINTH_OT_round_toggle(bpy.types.Operator):
    """Toggle rounded edges on or off for the selected parts."""

    bl_idname = "plinth.round_toggle"
    bl_label = "Toggle Rounded Edges"
    bl_description = "Turn rounded edges on (restoring the last radius) or off"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return not _scene_read_only(context)

    def execute(self, context):
        parts = _target_parts(context)
        if not parts:
            self.report({"ERROR"}, "Select a part first")
            return {"CANCELLED"}
        states = [toggle_part_rounding(obj, sync=False)["on"] for obj in parts]
        sync_all_rounded_edges(context.scene)
        redraw_areas(context)
        state = "On" if any(states) else "Off"
        self.report({"INFO"}, f"Rounded edges {state} on {len(parts)} part(s)")
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# Scene tab panel


def _studio_poll() -> bool:
    try:
        from . import studio_shell

        return bool(studio_shell.is_studio_mode())
    except Exception:  # noqa: BLE001
        return False


def _panel_parts(obj) -> list[Any]:
    """Parts a panel edit applies to: every selected part when ``obj`` is one of them."""
    selected = [
        part
        for part in getattr(bpy.context, "selected_objects", None) or []
        if part.type == "MESH" and part.is_editable
    ]
    return selected if obj in selected else [obj]


def _panel_set(obj, **values: Any) -> None:
    for part in _panel_parts(obj):
        set_part_rounding(part, sync=False, **values)
    sync_all_rounded_edges()
    redraw_areas()


def _get_on(self) -> bool:
    return part_rounding_on(self.id_data)


def _set_on(self, value: bool) -> None:
    for part in _panel_parts(self.id_data):
        if part_rounding_on(part) != bool(value):
            toggle_part_rounding(part, sync=False)
    sync_all_rounded_edges()
    redraw_areas()


def _get_radius(self) -> float:
    return part_display_radius_mm(self.id_data)


def _set_radius(self, value: float) -> None:
    _panel_set(self.id_data, radius_mm=float(value))


def _get_quality(self) -> int:
    return core.QUALITIES.index(part_round_quality(self.id_data))


def _set_quality(self, value: int) -> None:
    _panel_set(self.id_data, quality=core.QUALITIES[int(value)])


_QUALITY_ITEMS = tuple(
    (quality, core.QUALITY_LABELS[quality], f"{core.QUALITY_SAMPLES[quality]} samples")
    for quality in core.QUALITIES
)


def _get_min_angle(self) -> float:
    return part_min_angle(self.id_data)


def _set_min_angle(self, value: float) -> None:
    _panel_set(self.id_data, min_angle=float(value))


class PLINTH_PG_rounded_edges(bpy.types.PropertyGroup):
    """Panel view of the part's ``plinth_round_*`` custom properties; stores nothing itself."""

    on: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Rounded edges",
        description="Round the edges of every selected part in renders. The mesh is not changed",
        get=_get_on,
        set=_set_on,
    )
    radius_mm: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Radius (mm)",
        description="Rounded-edge radius in millimetres",
        min=0.01,
        max=core.RADIUS_MM_MAX,
        soft_min=0.01,
        soft_max=5.0,
        precision=2,
        get=_get_radius,
        set=_set_radius,
    )
    min_angle: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Minimum Edge Angle",
        description="Edges that bend less than this stay as they are",
        subtype="ANGLE",
        min=0.0,
        max=core.MIN_ANGLE_MAX,
        precision=0,
        step=100,
        get=_get_min_angle,
        set=_set_min_angle,
    )
    quality: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Quality",
        description="How many samples the rounding uses. Higher is smoother and slower",
        items=_QUALITY_ITEMS,
        get=_get_quality,
        set=_set_quality,
    )


class PLINTH_PT_rounded_edges(bpy.types.Panel):
    """Rounded edges: on/off, Radius, Minimum Edge Angle and Quality for every selected part."""

    bl_idname = "PLINTH_PT_rounded_edges"
    bl_label = "Rounded edges"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "object"
    # Between the Part panel (0) and Blender's Transform, shown as "Position" (10).
    bl_order = 5

    @classmethod
    def poll(cls, context) -> bool:
        obj = getattr(context, "object", None)
        return _studio_poll() and obj is not None and obj.type == "MESH"

    def draw_header(self, context) -> None:
        obj = context.object
        self.layout.enabled = obj.is_editable and not _scene_read_only(context)
        self.layout.prop(obj.plinth_rounded_edges, "on", text="")

    def draw(self, context) -> None:
        layout = self.layout
        obj = context.object
        props = obj.plinth_rounded_edges
        layout.use_property_split = True
        layout.use_property_decorate = False
        layout.enabled = obj.is_editable and not _scene_read_only(context)
        col = layout.column()
        col.active = props.on
        col.prop(props, "radius_mm", slider=True)
        col.prop(props, "min_angle", slider=True)
        col.row().prop(props, "quality", expand=True)
        count = len(_panel_parts(obj))
        if count > 1:
            layout.label(text=f"Applies to {count} selected parts", icon=icons.INFO)
        if not part_supports_rounding(obj):
            layout.label(text="This part's material can't be rounded", icon=icons.INFO)


rounded_edges_operator_classes: tuple[type[Any], ...] = (
    PLINTH_OT_round_set,
    PLINTH_OT_round_quality,
    PLINTH_OT_round_toggle,
)

_PANEL_CLASSES: tuple[type[Any], ...] = (PLINTH_PG_rounded_edges, PLINTH_PT_rounded_edges)


def register() -> None:
    for cls in _PANEL_CLASSES:
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    if not hasattr(bpy.types.Object, "plinth_rounded_edges"):
        bpy.types.Object.plinth_rounded_edges = bpy.props.PointerProperty(  # type: ignore[attr-defined]
            type=PLINTH_PG_rounded_edges
        )
    handlers = bpy.app.handlers.depsgraph_update_post
    if _on_depsgraph_update not in handlers:
        handlers.append(_on_depsgraph_update)


def unregister() -> None:
    handlers = bpy.app.handlers.depsgraph_update_post
    if _on_depsgraph_update in handlers:
        handlers.remove(_on_depsgraph_update)
    if hasattr(bpy.types.Object, "plinth_rounded_edges"):
        del bpy.types.Object.plinth_rounded_edges  # type: ignore[attr-defined]
    for cls in reversed(_PANEL_CLASSES):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)
