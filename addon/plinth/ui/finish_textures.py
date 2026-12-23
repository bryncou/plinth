# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Material tab, Textures: images on the controls of a finish or a Principled material.

A texture is a short chain of Blender's own nodes in the material: Texture Coordinate,
Mapping, Image Texture and, for a value control, a Map Range (a Bump for the bump channel).
The panel finds the chain by following the links, so a texture added in the Shader Editor
shows here too, and stock Blender renders the same image.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import bpy

from ..core import finishes as core
from . import finish_builder, finish_inspector, icons

COLOUR = "colour"
VALUE = "value"
BUMP = "bump"

MAPPING_BOX = "BOX"
MAPPING_UV = "FLAT"
DEFAULT_SIZE_M = 0.1
BOX_BLEND = 0.2
BUMP_DISTANCE_M = 0.0005

_MAIN_COLOURS = ("colour", "base_colour", "tint")
_PRINCIPLED_CHANNELS = (
    ("base_colour", "Colour", "Base Color", COLOUR),
    ("roughness", "Roughness", "Roughness", VALUE),
    ("metallic", "Metallic", "Metallic", VALUE),
    ("opacity", "Opacity", "Alpha", VALUE),
    ("bump", "Bump", "Normal", BUMP),
)


@dataclass(frozen=True)
class Channel:
    """One control that can take an image."""

    key: str
    label: str
    kind: str
    socket: Any
    low: float = 0.0
    high: float = 1.0


@dataclass(frozen=True)
class TextureSettings:
    """What survives a change of finish type."""

    image: Any
    projection: str
    scale: tuple[float, float, float]
    rotation: tuple[float, float, float]


def channels(material: Any) -> list[Channel]:
    """The controls of ``material`` that can take an image, in panel order."""
    node = finish_builder.finish_group_node(material)
    finish = finish_builder.finish_type_of_material(material)
    if node is not None and finish is not None:
        found = []
        for control in (*finish.basic, *finish.advanced):
            socket = node.inputs.get(control.socket) if control.is_socket else None
            if socket is None:
                continue
            if control.kind == core.KIND_COLOUR:
                found.append(Channel(control.key, control.label, COLOUR, socket))
            elif control.subtype == "PERCENTAGE":
                low, high = float(control.minimum), float(control.maximum)
                found.append(Channel(control.key, control.label, VALUE, socket, low, high))
        return found
    principled = _principled_node(material)
    if principled is None:
        return []
    return [
        Channel(key, label, kind, principled.inputs[name])
        for key, label, name, kind in _PRINCIPLED_CHANNELS
        if name in principled.inputs
    ]


def _principled_node(material: Any) -> Any:
    tree = getattr(material, "node_tree", None)
    if tree is None:
        return None
    return next((node for node in tree.nodes if node.type == "BSDF_PRINCIPLED"), None)


def channel(material: Any, key: str) -> Channel | None:
    return next((item for item in channels(material) if item.key == key), None)


def _source_node(socket: Any) -> Any:
    return socket.links[0].from_node if socket is not None and socket.is_linked else None


def _converter_input(node: Any) -> Any:
    """The socket the image enters, for the nodes that may sit between it and the control."""
    if node.type == "MAP_RANGE":
        return node.inputs["Value"]
    if node.type == "BUMP":
        return node.inputs["Height"]
    return None


def texture_node(item: Channel) -> Any:
    """The Image Texture node feeding ``item``, or ``None``."""
    node = _source_node(item.socket)
    if node is not None and node.type != "TEX_IMAGE":
        entry = _converter_input(node)
        node = _source_node(entry)
    return node if node is not None and node.type == "TEX_IMAGE" else None


def mapping_node(texture: Any) -> Any:
    node = _source_node(texture.inputs["Vector"])
    return node if node is not None and node.type == "MAPPING" else None


def _ensure_mapping(texture: Any) -> Any:
    """The texture's Mapping node, adding it (on the UV map, as before) when missing."""
    node = mapping_node(texture)
    if node is not None:
        return node
    tree = texture.id_data
    node = tree.nodes.new("ShaderNodeMapping")
    node.location = (texture.location.x - 220.0, texture.location.y)
    coordinates = tree.nodes.new("ShaderNodeTexCoord")
    coordinates.location = (texture.location.x - 420.0, texture.location.y)
    tree.links.new(coordinates.outputs["UV"], node.inputs["Vector"])
    tree.links.new(node.outputs["Vector"], texture.inputs["Vector"])
    return node


def texture_mapping(texture: Any) -> str:
    return MAPPING_BOX if texture.projection == "BOX" else MAPPING_UV


def set_texture_mapping(texture: Any, mapping: str) -> None:
    """Box: from all sides, sized in the scene's units. UV: along the part's UV map."""
    if mapping == texture_mapping(texture):
        return
    node = _ensure_mapping(texture)
    coordinates = _source_node(node.inputs["Vector"])
    if coordinates is None or coordinates.type != "TEX_COORD":
        coordinates = texture.id_data.nodes.new("ShaderNodeTexCoord")
        coordinates.location = (node.location.x - 200.0, node.location.y)
    box = mapping == MAPPING_BOX
    texture.projection = mapping
    texture.projection_blend = BOX_BLEND if box else 0.0
    texture.id_data.links.new(
        coordinates.outputs["Object" if box else "UV"], node.inputs["Vector"]
    )
    scale = 1.0 / DEFAULT_SIZE_M if box else 1.0
    node.inputs["Scale"].default_value = (scale, scale, scale)


def add_texture(material: Any, key: str, image: Any) -> Any:
    """Put ``image`` on one control; an image already there is replaced."""
    item = channel(material, key)
    if item is None:
        raise KeyError(f"{material.name} has no control {key!r} for a texture")
    existing = texture_node(item)
    if existing is not None:
        existing.image = image
        return existing
    tree = material.node_tree
    owner = item.socket.node
    row = [entry.key for entry in channels(material)].index(key)
    x, y = owner.location.x, owner.location.y - 320.0 * row
    texture = tree.nodes.new("ShaderNodeTexImage")
    texture.image = image
    texture.label = item.label
    texture.location = (x - 560.0, y)
    output = texture.outputs["Color"]
    if item.kind == VALUE:
        convert = tree.nodes.new("ShaderNodeMapRange")
        convert.location = (x - 240.0, y)
        convert.inputs["To Min"].default_value = item.low
        convert.inputs["To Max"].default_value = item.high
        tree.links.new(output, convert.inputs["Value"])
        output = convert.outputs["Result"]
    elif item.kind == BUMP:
        convert = tree.nodes.new("ShaderNodeBump")
        convert.location = (x - 240.0, y)
        convert.inputs["Distance"].default_value = BUMP_DISTANCE_M
        tree.links.new(output, convert.inputs["Height"])
        output = convert.outputs["Normal"]
    tree.links.new(output, item.socket)
    set_texture_mapping(texture, MAPPING_BOX)
    return texture


def remove_texture(material: Any, key: str) -> bool:
    """Take the image off one control; the control's own value shows again."""
    item = channel(material, key)
    node = _source_node(item.socket) if item is not None else None
    if item is None or node is None or texture_node(item) is None:
        return False
    tree = material.node_tree
    tree.links.remove(item.socket.links[0])
    # Remove the chain upwards, stopping at a node something else still uses.
    while node is not None and not any(output.is_linked for output in node.outputs):
        entry = _converter_input(node) or node.inputs.get("Vector")
        above = _source_node(entry)
        tree.nodes.remove(node)
        node = above
    return True


def read_textures(material: Any) -> dict[str, TextureSettings]:
    found = {}
    for item in channels(material):
        texture = texture_node(item)
        if texture is None or texture.image is None:
            continue
        mapping = mapping_node(texture)
        found[item.key] = TextureSettings(
            texture.image,
            texture_mapping(texture),
            tuple(mapping.inputs["Scale"].default_value) if mapping else (1.0, 1.0, 1.0),
            tuple(mapping.inputs["Rotation"].default_value) if mapping else (0.0, 0.0, 0.0),
        )
    return found


def write_textures(material: Any, textures: dict[str, TextureSettings]) -> None:
    """Put textures back on the controls that ``material`` still has."""
    keys = [item.key for item in channels(material)]
    for wanted, settings in textures.items():
        # The main colour has another name in some finish types.
        same = _MAIN_COLOURS if wanted in _MAIN_COLOURS else (wanted,)
        key = wanted if wanted in keys else next((item for item in same if item in keys), None)
        if key is None:
            continue
        texture = add_texture(material, key, settings.image)
        set_texture_mapping(texture, settings.projection)
        mapping = _ensure_mapping(texture)
        mapping.inputs["Scale"].default_value = settings.scale
        mapping.inputs["Rotation"].default_value = settings.rotation


# ---------------------------------------------------------------------------
# Views on the Image Texture node


def _mapping_get(self: Any) -> int:
    return 0 if texture_mapping(self) == MAPPING_BOX else 1


def _mapping_set(self: Any, value: int) -> None:
    set_texture_mapping(self, MAPPING_BOX if value == 0 else MAPPING_UV)


def _scale(texture: Any) -> float:
    mapping = mapping_node(texture)
    return float(mapping.inputs["Scale"].default_value[0]) if mapping is not None else 1.0


def _size_get(self: Any) -> float:
    return 1.0 / max(1.0e-6, abs(_scale(self)))


def _repeat_get(self: Any) -> float:
    return _scale(self)


def _repeat_set(self: Any, value: float) -> None:
    _ensure_mapping(self).inputs["Scale"].default_value = (value, value, value)


def _size_set(self: Any, value: float) -> None:
    _repeat_set(self, 1.0 / value)


def _rotation_get(self: Any) -> float:
    mapping = mapping_node(self)
    return float(mapping.inputs["Rotation"].default_value[2]) if mapping is not None else 0.0


def _rotation_set(self: Any, value: float) -> None:
    _ensure_mapping(self).inputs["Rotation"].default_value = (value, value, value)


_NODE_PROPERTIES = {
    "plinth_mapping": lambda: bpy.props.EnumProperty(
        name="Mapping",
        items=(
            (MAPPING_BOX, "Box", "Project the image from all sides. Needs no UV map"),
            (MAPPING_UV, "UV", "Lay the image along the part's UV map"),
        ),
        get=_mapping_get,
        set=_mapping_set,
    ),
    "plinth_size": lambda: bpy.props.FloatProperty(
        name="Size",
        description="Width of one copy of the image on the part",
        subtype="DISTANCE",
        min=1.0e-5,
        soft_max=1.0,
        max=1000.0,
        get=_size_get,
        set=_size_set,
    ),
    "plinth_repeat": lambda: bpy.props.FloatProperty(
        name="Repeat",
        description="How many times the image repeats across the UV map",
        min=0.001,
        soft_max=20.0,
        max=10000.0,
        get=_repeat_get,
        set=_repeat_set,
    ),
    "plinth_rotation": lambda: bpy.props.FloatProperty(
        name="Rotation", subtype="ANGLE", get=_rotation_get, set=_rotation_set
    ),
}


# ---------------------------------------------------------------------------
# Operators and panel


class PLINTH_OT_texture_add(bpy.types.Operator):
    """Choose an image for this control"""

    bl_idname = "plinth.texture_add"
    bl_label = "Add Image"
    bl_options = {"REGISTER", "UNDO"}

    channel: bpy.props.StringProperty(options={"HIDDEN"})  # type: ignore[valid-type]
    filepath: bpy.props.StringProperty(subtype="FILE_PATH")  # type: ignore[valid-type]
    filter_image: bpy.props.BoolProperty(  # type: ignore[valid-type]
        default=True, options={"HIDDEN"}
    )
    filter_folder: bpy.props.BoolProperty(  # type: ignore[valid-type]
        default=True, options={"HIDDEN"}
    )

    @classmethod
    def poll(cls, context: Any) -> bool:
        return finish_inspector.active_material(context) is not None

    def invoke(self, context: Any, _event: Any):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context: Any):
        material = finish_inspector.active_material(context)
        item = channel(material, self.channel)
        if item is None:
            self.report({"ERROR"}, "This material has no such control")
            return {"CANCELLED"}
        try:
            image = bpy.data.images.load(self.filepath, check_existing=True)
        except RuntimeError:
            self.report({"ERROR"}, f"Could not open {Path(self.filepath).name} as an image")
            return {"CANCELLED"}
        if item.kind != COLOUR and image.users == 0:
            image.colorspace_settings.name = "Non-Color"
        add_texture(material, self.channel, image)
        return {"FINISHED"}


class PLINTH_OT_texture_remove(bpy.types.Operator):
    """Remove the image from this control"""

    bl_idname = "plinth.texture_remove"
    bl_label = "Remove Image"
    bl_options = {"REGISTER", "UNDO"}

    channel: bpy.props.StringProperty(options={"HIDDEN"})  # type: ignore[valid-type]

    @classmethod
    def poll(cls, context: Any) -> bool:
        return finish_inspector.active_material(context) is not None

    def execute(self, context: Any):
        material = finish_inspector.active_material(context)
        return {"FINISHED"} if remove_texture(material, self.channel) else {"CANCELLED"}


class PLINTH_PT_material_textures(bpy.types.Panel):
    """Textures: an image for each control that can take one."""

    bl_idname = "PLINTH_PT_material_textures"
    bl_label = "Textures"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "material"
    bl_order = 12
    bl_options = {"HIDE_HEADER"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        from . import material_tab

        return material_tab.page_is(context, material_tab.PAGE_TEXTURES)

    def draw(self, context: Any) -> None:
        layout = self.layout
        material = finish_inspector.active_material(context)
        items = channels(material) if material is not None else []
        if not items:
            layout.label(text="Open the graph to add textures to this material", icon=icons.INFO)
            return
        for item in items:
            texture = texture_node(item)
            if texture is None:
                split = layout.split(factor=0.4)
                label = split.row()
                label.alignment = "RIGHT"
                label.label(text=item.label)
                split.operator(
                    PLINTH_OT_texture_add.bl_idname, text="Add Image\u2026", icon=icons.TEXTURE
                ).channel = item.key
                continue
            box = layout.box()
            header = box.row()
            header.label(text=item.label, icon=icons.TEXTURE)
            header.operator(
                PLINTH_OT_texture_remove.bl_idname, text="", icon=icons.DELETE, emboss=False
            ).channel = item.key
            box.template_ID(texture, "image", open="image.open")
            col = box.column(align=True)
            col.use_property_split = True
            col.use_property_decorate = False
            col.prop(texture, "plinth_mapping")
            box_mapped = texture_mapping(texture) == MAPPING_BOX
            col.prop(texture, "plinth_size" if box_mapped else "plinth_repeat")
            col.prop(texture, "plinth_rotation")
            if item.kind == BUMP:
                bump = _source_node(item.socket)
                col.prop(bump.inputs["Strength"], "default_value", text="Strength", slider=True)


_CLASSES: tuple[type[Any], ...] = (
    PLINTH_OT_texture_add,
    PLINTH_OT_texture_remove,
    PLINTH_PT_material_textures,
)


def register() -> None:
    for cls in _CLASSES:
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    for name, make in _NODE_PROPERTIES.items():
        setattr(bpy.types.ShaderNodeTexImage, name, make())


def unregister() -> None:
    for name in _NODE_PROPERTIES:
        if hasattr(bpy.types.ShaderNodeTexImage, name):
            delattr(bpy.types.ShaderNodeTexImage, name)
    for cls in reversed(_CLASSES):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)
