# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender adapter for rounded edges (Stage 05b, moved from Stage 07 section 3).

Sets per-object metadata (``plinth_round_mm`` plus the metres value ``plinth_round_m``)
and keeps one idempotent node named ``Plinth Rounded Edges`` in each material used by a
rounded part:

    Attribute (type Object, attribute plinth_round_m) -> Factor -> Bevel Radius
    existing bump/normal map -> Bevel Normal -> BSDF Normal

The node is inserted into the material's node tree. Plinth Finish materials keep their
BSDF inside their shared ``PL_Type_*`` finish-type node group, so for those the node lives
in that group (the Attribute node still reads each rendered object's own radius, so parts
sharing the material render with different radii). The node is removed as soon as no part
using that material (or finish-type group) has rounding on. Built-in shader nodes only;
no Python drivers.
"""

from __future__ import annotations

from typing import Any

import bpy

from ..core import rounded_edges as core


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


def _ensure_rounding_node(tree, bsdf, samples: int):
    """Insert or update the named Attribute -> Bevel -> BSDF Normal chain (idempotent)."""
    bevel = tree.nodes.get(core.NODE_NAME)
    if bevel is None or bevel.bl_idname != "ShaderNodeBevel":
        bevel = tree.nodes.new("ShaderNodeBevel")
        bevel.name = core.NODE_NAME
    bevel.label = core.NODE_NAME
    bevel.samples = int(samples) if samples > 0 else core.QUALITY_SAMPLES[core.QUALITY_DEFAULT]
    attribute = tree.nodes.get(core.ATTRIBUTE_NODE_NAME)
    if attribute is None or attribute.bl_idname != "ShaderNodeAttribute":
        attribute = tree.nodes.new("ShaderNodeAttribute")
        attribute.name = core.ATTRIBUTE_NODE_NAME
    attribute.label = "Rounded Edges Radius"
    attribute.attribute_type = "OBJECT"
    attribute.attribute_name = core.ATTRIBUTE_NAME
    radius_socket = bevel.inputs["Radius"]
    if not any(link.from_node.name == attribute.name for link in radius_socket.links):
        for link in list(radius_socket.links):
            tree.links.remove(link)
        tree.links.new(attribute.outputs["Factor"], radius_socket)
    normal_input = bsdf.inputs.get("Normal")
    if normal_input is None:
        raise ValueError(f"{bsdf.name} has no Normal input")
    # Chain any existing bump/normal map into the Bevel's own Normal input. Blender
    # returns fresh RNA wrappers on each access, so nodes are compared by name.
    existing_source = None
    existing_source_name = ""
    existing_socket_name = ""
    for link in list(normal_input.links):
        if link.from_node.name == bevel.name:
            continue
        existing_source = link.from_socket
        existing_source_name = link.from_node.name
        existing_socket_name = link.from_socket.name
        tree.links.remove(link)
    bevel_normal = bevel.inputs["Normal"]
    if existing_source is not None:
        already = any(
            link.from_node.name == existing_source_name
            and link.from_socket.name == existing_socket_name
            for link in bevel_normal.links
        )
        if not already:
            for link in list(bevel_normal.links):
                tree.links.remove(link)
            tree.links.new(existing_source, bevel_normal)
    for link in list(normal_input.links):
        if link.from_node.name != bevel.name:
            tree.links.remove(link)
    if not any(link.from_node.name == bevel.name for link in normal_input.links):
        tree.links.new(bevel.outputs["Normal"], normal_input)
    try:
        base = bsdf.location
        attribute.location = (base[0] - 560.0, base[1] - 260.0)
        bevel.location = (base[0] - 280.0, base[1] - 260.0)
    except Exception:  # noqa: BLE001
        pass
    return bevel


def _remove_rounding_node(tree) -> bool:
    """Remove the named chain, reconnecting any bump/normal map to the BSDF Normal."""
    bevel = tree.nodes.get(core.NODE_NAME)
    attribute = tree.nodes.get(core.ATTRIBUTE_NODE_NAME)
    if bevel is None:
        if (
            attribute is not None
            and getattr(attribute, "attribute_name", "") == core.ATTRIBUTE_NAME
        ):
            tree.nodes.remove(attribute)
            return True
        return False
    normal_sources = []
    if bevel.inputs["Normal"].is_linked:
        normal_sources = [link.from_socket for link in bevel.inputs["Normal"].links]
    targets = []
    for output in bevel.outputs:
        for link in list(output.links):
            targets.append(link.to_socket)
    bevel_name = bevel.name
    for link in list(tree.links):
        if link.from_node.name == bevel_name or link.to_node.name == bevel_name:
            tree.links.remove(link)
    for target in targets:
        if normal_sources and not target.is_linked:
            tree.links.new(normal_sources[0], target)
    attribute = tree.nodes.get(core.ATTRIBUTE_NODE_NAME)
    if (
        attribute is not None
        and getattr(attribute, "attribute_name", "") == core.ATTRIBUTE_NAME
    ):
        try:
            tree.nodes.remove(attribute)
        except Exception:  # noqa: BLE001
            pass
    try:
        tree.nodes.remove(bevel)
    except Exception:  # noqa: BLE001
        pass
    return True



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
        had_node = tree.nodes.get(core.NODE_NAME) is not None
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
    sync: bool = True,
    scene=None,
) -> dict[str, Any]:
    """Write a part's radius (mm + metres) and quality, then sync the material nodes."""
    if quality is not None:
        obj[core.KEY_ROUND_QUALITY] = core.normalize_quality(quality)
    if radius_mm is not None:
        mm = core.clamp_radius_mm(radius_mm)
        if mm > 0.0:
            obj[core.KEY_ROUND_LAST_MM] = float(mm)
        obj[core.KEY_ROUND_MM] = float(mm)
        obj[core.KEY_ROUND_M] = core.radius_m(mm)
    if sync:
        sync_all_rounded_edges(scene)
    return part_info(obj)


def toggle_part_rounding(obj, *, sync: bool = True, scene=None) -> dict[str, Any]:
    """Turn rounded edges on (restoring the last radius) or off for one part."""
    info = part_info(obj)
    if info["on"]:
        obj[core.KEY_ROUND_LAST_MM] = float(info["radius_mm"] or core.DEFAULT_RADIUS_MM)
        set_part_rounding(obj, radius_mm=0.0, sync=False)
    else:
        last = float(obj.get(core.KEY_ROUND_LAST_MM, core.DEFAULT_RADIUS_MM) or 0.0)
        set_part_rounding(
            obj,
            radius_mm=last if last > 0.0 else core.DEFAULT_RADIUS_MM,
            sync=False,
        )
    if sync:
        sync_all_rounded_edges(scene)
    return part_info(obj)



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


rounded_edges_operator_classes: tuple[type[Any], ...] = (
    PLINTH_OT_round_set,
    PLINTH_OT_round_quality,
    PLINTH_OT_round_toggle,
)

