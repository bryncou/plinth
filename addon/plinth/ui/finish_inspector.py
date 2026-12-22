# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Finish Inspector for the "Part" context: model building, edits and operators (Stage 03).

The Studio Inspector is painted by :mod:`plinth.ui.studio_draw` from the pure layout in
:mod:`plinth.core.inspector`; this module is the bpy side. Every edit writes a socket
default value (or a material property): no node is added, removed or relinked, so changing a
Basic control never triggers a Cycles shader recompile. Plain Blender materials are shown
and edited through their own Principled BSDF sockets with
``bpy_extras.node_shader_utils.PrincipledBSDFWrapper``; selecting a material never rewrites
it and non-Plinth materials are never converted to a Plinth finish.
"""

from __future__ import annotations

from typing import Any

import bpy
from bpy_extras.node_shader_utils import PrincipledBSDFWrapper

from ..core import compat as compat_core
from ..core import finishes as core
from ..core import inspector as inspector_core
from ..core import studio as studio_core
from . import finish_builder

# Plain Blender Principled controls: (key, label, Principled socket, kind).
# ``gloss`` is derived from Roughness so designers see the same 0-100 gloss scale as a Finish.
PRINCIPLED_CONTROLS: tuple[tuple[str, str, str, str], ...] = (
    ("colour", "Colour", "Base Color", "colour"),
    ("gloss", "Gloss", "Roughness", "gloss"),
    ("metallic", "Metallic", "Metallic", "percent"),
    ("transmission", "Transmission", "Transmission Weight", "percent"),
    ("coat", "Coat", "Coat Weight", "percent"),
)
LINKED_NOTE = "from texture"
NO_FINISH_NOTE = "No finish on this part"

# Advanced section expansion is UI-session state, per material name.
_ADVANCED_EXPANDED: dict[str, bool] = {}


def active_object(context):
    """Return the active object in the view layer, or ``None``."""
    try:
        return context.view_layer.objects.active
    except Exception:  # noqa: BLE001
        return None


def material_slot_index(obj) -> int:
    """Return the active material slot index of ``obj`` (0 when unavailable)."""
    try:
        count = len(obj.material_slots)
        index = int(getattr(obj, "active_material_index", 0))
    except Exception:  # noqa: BLE001
        return 0
    if count <= 0:
        return 0
    return max(0, min(count - 1, index))


def active_material(context):
    """Return the Finish (material) on the active part's active slot, or ``None``."""
    obj = active_object(context)
    if obj is None or getattr(obj, "type", "") != "MESH":
        return None
    try:
        slots = obj.material_slots
        if not slots:
            return None
        return slots[material_slot_index(obj)].material
    except Exception:  # noqa: BLE001
        return None


def finish_type_of(material) -> core.FinishType | None:
    """Return the Plinth finish type a material is built on, else ``None``."""
    if material is None:
        return None
    node = finish_builder.finish_group_node(material)
    if node is None:
        return None
    return core.finish_type_for_node_tree(node.node_tree)


def principled_wrapper(material, *, is_readonly: bool = False):
    """Return a ``PrincipledBSDFWrapper`` when the material has a Principled BSDF."""
    if material is None:
        return None
    try:
        tree = material.node_tree
    except Exception:  # noqa: BLE001
        return None
    if tree is None:
        return None
    if not any(node.type == "BSDF_PRINCIPLED" for node in tree.nodes):
        return None
    try:
        wrapper = PrincipledBSDFWrapper(material, is_readonly=is_readonly)
    except Exception:  # noqa: BLE001
        return None
    if getattr(wrapper, "node_principled_bsdf", None) is None:
        return None
    return wrapper


def section_for(object_type: str | None) -> str:
    if object_type == "MESH":
        return "Finish"
    if object_type == "LIGHT":
        return "Light"
    return "Scene / Output"


def _finish_controls(material, finish: core.FinishType):
    node = finish_builder.finish_group_node(material)
    values = finish_builder.socket_values(node)
    basic = []
    for control in finish.inspector_controls:
        if control.kind == core.KIND_PRESET:
            value: Any = core.matching_preset(finish.name, values)
        else:
            value = values.get(control.socket, control.default)
        basic.append(inspector_core.control_from_spec(control, value))
    advanced = []
    for control in finish.advanced:
        if not control.is_socket or not control.show_in_inspector:
            continue
        value = values.get(control.socket, control.default)
        advanced.append(inspector_core.control_from_spec(control, value))
    return tuple(basic), tuple(advanced)


def _plain_controls(material) -> tuple[inspector_core.InspectorControl, ...] | None:
    wrapper = principled_wrapper(material)
    if wrapper is None:
        return None
    node = wrapper.node_principled_bsdf
    controls: list[inspector_core.InspectorControl] = []
    for key, label, socket_name, kind in PRINCIPLED_CONTROLS:
        socket = node.inputs.get(socket_name)
        if socket is None:
            continue
        linked = bool(socket.is_linked)
        note = LINKED_NOTE if linked else ""
        if kind == "colour":
            controls.append(
                inspector_core.colour_row(
                    key, label, tuple(socket.default_value), read_only=linked, note=note
                )
            )
            continue
        raw = float(socket.default_value)
        if kind == "gloss":
            # Gloss is the 0-100 designer scale derived from the Principled roughness.
            raw = 100.0 * (1.0 - max(0.0, min(1.0, raw)))
        else:
            raw = 100.0 * max(0.0, min(1.0, raw))
        controls.append(
            inspector_core.InspectorControl(
                key=key,
                label=label,
                kind=inspector_core.CONTROL_SLIDER,
                value=raw,
                text=LINKED_NOTE if linked else f"{raw:.0f} %",
                minimum=0.0,
                maximum=100.0,
                step=1.0,
                read_only=linked,
                note=note,
            )
        )
    return tuple(controls)


def build_model(context, material=None) -> inspector_core.InspectorModel:
    """Return the Inspector model for the active part (or the given material)."""
    obj = active_object(context)
    object_name = getattr(obj, "name", None)
    object_type = getattr(obj, "type", None)
    heading = studio_core.inspector_heading(object_name, object_type)
    section = section_for(object_type)
    if obj is None or object_type != "MESH":
        from . import camera_inspector, lighting_inspector

        if obj is not None and object_type == "CAMERA":
            return camera_inspector.build_model(context, obj)
        return lighting_inspector.build_model(context, obj)
    if material is None:
        material = active_material(context)
    if material is None:
        return inspector_core.InspectorModel(
            object_heading=heading, section=section, note=NO_FINISH_NOTE
        )
    finish = finish_type_of(material)
    if finish is not None:
        basic, advanced = _finish_controls(material, finish)
        name = str(material.get(core.KEY_FINISH_NAME, "") or material.name)
        return inspector_core.InspectorModel(
            object_heading=heading,
            section=section,
            finish_name=name,
            has_material=True,
            has_finish=True,
            type_label=finish.label,
            type_choices=tuple((item.name, item.label) for item in core.FINISH_TYPES),
            controls=basic,
            advanced=advanced,
            advanced_expanded=bool(_ADVANCED_EXPANDED.get(material.name, False)),
            can_make_unique=True,
            open_graph=True,
        )
    plain = _plain_controls(material)
    if plain is not None:
        return inspector_core.InspectorModel(
            object_heading=heading,
            section=section,
            finish_name=material.name,
            has_material=True,
            controls=plain,
            can_make_unique=True,
            note=compat_core.CUSTOM_FINISH_LABEL,
            open_graph=True,
        )
    return inspector_core.InspectorModel(
        object_heading=heading,
        section=section,
        finish_name=material.name,
        has_material=True,
        note=compat_core.BLENDER_MATERIAL_LABEL,
        open_graph=True,
    )


def toggle_advanced(material) -> bool:
    """Flip the Advanced section for ``material``; returns the new expanded state."""
    if material is None:
        return False
    state = not _ADVANCED_EXPANDED.get(material.name, False)
    _ADVANCED_EXPANDED[material.name] = state
    return state


def set_finish_control(
    material,
    key: str,
    *,
    value: float | None = None,
    colour: tuple[float, float, float] | None = None,
    choice: str = "",
) -> None:
    """Write one finish-type control as a socket default (never relinks the graph)."""
    finish = finish_type_of(material)
    node = finish_builder.finish_group_node(material)
    if finish is None or node is None:
        raise KeyError("material is not a Plinth finish")
    control = finish.control(key)
    if control is None:
        raise KeyError(f"unknown control {key!r} for finish type {finish.name}")
    if control.kind == core.KIND_PRESET:
        defaults = core.preset_socket_defaults(finish.name, str(choice))
        if not defaults:
            raise ValueError(f"unknown metal preset {choice!r}")
        finish_builder.set_group_socket_defaults(node, defaults)
        return
    if control.kind == core.KIND_COLOUR:
        if colour is None:
            raise ValueError(f"control {key!r} needs a colour")
        rgba = (float(colour[0]), float(colour[1]), float(colour[2]), 1.0)
        target: Any = core.clamp_control_value(control, rgba)
    elif control.kind == core.KIND_TOGGLE:
        target = bool(value)
    elif control.kind == core.KIND_CHOICE:
        keys = [item[0] for item in control.choices]
        if str(choice) not in keys:
            raise ValueError(f"unknown choice {choice!r} for control {key!r}")
        target = float(keys.index(str(choice)))
    else:
        if value is None:
            raise ValueError(f"control {key!r} needs a numeric value")
        target = core.clamp_control_value(control, float(value))
    if not finish_builder.set_group_socket_defaults(node, {control.socket: target}):
        raise ValueError(f"socket {control.socket!r} is not editable on {material.name}")


def set_plain_control(
    material,
    key: str,
    *,
    value: float | None = None,
    colour: tuple[float, float, float] | None = None,
    choice: str = "",
) -> None:
    """Edit a plain Blender Principled BSDF through its socket defaults (``choice`` unused)."""
    del choice
    wrapper = principled_wrapper(material, is_readonly=False)
    if wrapper is None:
        raise KeyError("material has no Principled BSDF")
    node = wrapper.node_principled_bsdf
    for row_key, _label, socket_name, kind in PRINCIPLED_CONTROLS:
        if row_key != key:
            continue
        socket = node.inputs.get(socket_name)
        if socket is None:
            raise KeyError(f"Principled BSDF has no {socket_name!r} socket")
        if socket.is_linked:
            raise ValueError(f"{socket_name} is driven by a link")
        if kind == "colour":
            if colour is None:
                raise ValueError("colour control needs a colour")
            wrapper.base_color = [max(0.0, min(1.0, float(item))) for item in colour[:3]]
            return
        if value is None:
            raise ValueError(f"control {key!r} needs a numeric value")
        unit = max(0.0, min(100.0, float(value))) / 100.0
        if key == "gloss":
            wrapper.roughness = 1.0 - unit
        elif key == "metallic":
            wrapper.metallic = unit
        elif key == "transmission":
            wrapper.transmission = unit
        else:
            socket.default_value = unit
        return
    raise KeyError(f"unknown Principled control {key!r}")


def set_type(material, type_name: str) -> None:
    """Switch the Finish type, keeping compatible control values (rebuilds the graph)."""
    if finish_type_of(material) is None:
        raise KeyError("material is not a Plinth finish")
    core.finish_type(type_name)
    finish_builder.rebuild_material_type(material, type_name)
    material[core.KEY_TYPE] = type_name


def make_unique(context) -> Any:
    """Give the active part its own single-user copy of its Finish; returns the copy."""
    obj = active_object(context)
    material = active_material(context)
    if obj is None or material is None:
        return None
    index = material_slot_index(obj)
    copy = material.copy()
    try:
        slots = obj.material_slots
        if index < len(slots):
            slots[index].material = copy
        else:
            obj.data.materials.append(copy)
    except Exception:  # noqa: BLE001
        obj.data.materials.append(copy)
    return copy


def _redraw_areas(context=None) -> None:
    try:
        for window in bpy.context.window_manager.windows:
            screen = window.screen
            if screen is None:
                continue
            for area in screen.areas:
                area.tag_redraw()
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------------------
# Open graph: the Shader Editor dock


def graph_area(screen):
    """Return the Studio dock that hosts the Shader Editor (the Library dock on the left)."""
    if screen is None:
        return None
    areas = [area for area in screen.areas if area.type == "VIEW_3D"]
    if len(areas) != 4:
        return None
    rects = [(area.x, area.y, area.width, area.height) for area in areas]
    roles = studio_core.assign_viewport_roles(rects)
    if any(role is None for role in roles):
        roles = [
            studio_core.ROLE_CENTER,
            studio_core.ROLE_BOTTOM,
            studio_core.ROLE_LEFT,
            studio_core.ROLE_RIGHT,
        ]
    for index, role in enumerate(roles):
        if role == studio_core.ROLE_LEFT:
            return areas[index]
    return None


def _studio_screens() -> list[Any]:
    """Screens of the Studio workspace (the only screens Open graph / Studio touch)."""
    try:
        workspace = bpy.data.workspaces.get(studio_core.STUDIO_NAME)
        if workspace is not None:
            return list(workspace.screens)
    except Exception:  # noqa: BLE001
        pass
    return []


def open_graph(context, material) -> bool:
    """Open ``material``'s node tree in a Shader Editor dock and lift the Studio shell.

    The Library dock (the left Studio viewport) becomes Blender's real Shader Editor focused
    on the material's node tree; the Studio override is lifted for the session so the node
    editor and its menus work. ``plinth.back_to_studio`` (or :func:`restore_studio_areas`)
    turns the dock back into a viewport and re-applies the Studio layout.
    """
    if material is None or getattr(material, "node_tree", None) is None:
        return False
    window = getattr(context, "window", None)
    screen = getattr(context, "screen", None)
    if window is None:
        try:
            window = bpy.context.window_manager.windows[0]
        except Exception:  # noqa: BLE001
            window = None
    if window is not None and screen is None:
        screen = window.screen
    if window is None or screen is None:
        return False
    area = graph_area(screen)
    if area is None:
        return False
    from . import studio_shell

    if studio_shell.is_studio_mode():
        studio_shell.set_studio_mode(False, context)
    region = next((item for item in area.regions if item.type == "WINDOW"), None)
    try:
        with bpy.context.temp_override(window=window, screen=screen, area=area, region=region):
            area.type = "NODE_EDITOR"
            space = area.spaces.active
            space.tree_type = "ShaderNodeTree"
            space.shader_type = "OBJECT"
            # Pin before assigning the tree: pinning afterwards makes Blender re-resolve the
            # tree from the active material instead of keeping the requested one.
            space.pin = True
            space.node_tree = material.node_tree
            space.show_region_ui = False
    except Exception:  # noqa: BLE001
        return False
    # Frame the graph so the material's output and group node are visible in the dock.
    window_region = next((item for item in area.regions if item.type == "WINDOW"), None)
    if window_region is not None:
        try:
            with bpy.context.temp_override(
                window=window, screen=screen, area=area, region=window_region
            ):
                bpy.ops.node.view_all()
        except Exception:  # noqa: BLE001
            pass
    _redraw_areas(context)
    return True


def restore_studio_areas() -> int:
    """Turn Shader Editor docks opened by Open graph back into the Studio viewports."""
    restored = 0
    for screen in _studio_screens():
        areas = list(screen.areas)
        viewports = [area for area in areas if area.type == "VIEW_3D"]
        editors = [area for area in areas if area.type == "NODE_EDITOR"]
        if len(viewports) + len(editors) != 4 or not editors:
            continue
        for area in editors:
            region = next((item for item in area.regions if item.type == "WINDOW"), None)
            try:
                window = None
                for candidate in bpy.context.window_manager.windows:
                    if candidate.screen == screen:
                        window = candidate
                        break
                override = {"screen": screen, "area": area, "region": region}
                if window is not None:
                    override["window"] = window
                with bpy.context.temp_override(**override):
                    area.type = "VIEW_3D"
                restored += 1
            except Exception:  # noqa: BLE001
                continue
    return restored


# ---------------------------------------------------------------------------
# Operators


def _apply_value(context, material, key: str, **changes: Any) -> None:
    """Apply one control edit to a Plinth finish or a plain Principled material."""
    if finish_type_of(material) is not None:
        set_finish_control(material, key, **changes)
    else:
        set_plain_control(material, key, **changes)
    _redraw_areas(context)


class PLINTH_OT_finish_set_control(bpy.types.Operator):
    """Write one Inspector control as a socket default (no relink, no recompile)."""

    bl_idname = "plinth.finish_set_control"
    bl_label = "Set Finish Control"
    bl_description = "Change a finish control; only socket default values are written"
    bl_options = {"REGISTER", "UNDO"}

    key: bpy.props.StringProperty(name="Control", default="colour")  # type: ignore[valid-type]
    value: bpy.props.FloatProperty(name="Value", default=0.0)  # type: ignore[valid-type]
    colour: bpy.props.FloatVectorProperty(  # type: ignore[valid-type]
        name="Colour", size=3, min=0.0, max=1.0, default=(0.5, 0.5, 0.5)
    )
    choice: bpy.props.StringProperty(name="Choice", default="")  # type: ignore[valid-type]

    @classmethod
    def poll(cls, context):
        return active_material(context) is not None

    def execute(self, context):
        material = active_material(context)
        if material is None:
            self.report({"ERROR"}, "Select a part with a finish first")
            return {"CANCELLED"}
        try:
            _apply_value(
                context,
                material,
                self.key,
                value=float(self.value),
                colour=(float(self.colour[0]), float(self.colour[1]), float(self.colour[2])),
                choice=str(self.choice),
            )
        except (KeyError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class PLINTH_OT_finish_set_type(bpy.types.Operator):
    """Switch the active finish to another finish type (rebuilds the node graph)."""

    bl_idname = "plinth.finish_set_type"
    bl_label = "Set Finish Type"
    bl_description = "Rebuild this finish on another finish type, keeping compatible values"
    bl_options = {"REGISTER", "UNDO"}

    type: bpy.props.StringProperty(name="Type", default="")  # type: ignore[valid-type]

    @classmethod
    def poll(cls, context):
        material = active_material(context)
        return material is not None and finish_type_of(material) is not None

    def execute(self, context):
        material = active_material(context)
        if material is None:
            self.report({"ERROR"}, "Select a part with a finish first")
            return {"CANCELLED"}
        try:
            set_type(material, str(self.type))
        except (KeyError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        _redraw_areas(context)
        return {"FINISHED"}


class PLINTH_OT_finish_make_unique(bpy.types.Operator):
    """Give the active part its own single-user copy of its finish."""

    bl_idname = "plinth.finish_make_unique"
    bl_label = "Make Unique"
    bl_description = "Copy this finish for the selected part so edits stay local"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return active_material(context) is not None

    def execute(self, context):
        copy = make_unique(context)
        if copy is None:
            self.report({"ERROR"}, "Select a part with a finish first")
            return {"CANCELLED"}
        self.report({"INFO"}, f"Made a unique finish: {copy.name}")
        _redraw_areas(context)
        return {"FINISHED"}


class PLINTH_OT_finish_edit_colour(bpy.types.Operator):
    """Edit a finish colour with Blender's colour picker (Hex, RGB, HSV and eyedropper)."""

    bl_idname = "plinth.finish_edit_colour"
    bl_label = "Finish Colour"
    bl_description = "Pick a colour with the colour wheel, hex field, RGB/HSV sliders or eyedropper"
    bl_options = {"REGISTER", "UNDO"}

    key: bpy.props.StringProperty(name="Control", default="colour")  # type: ignore[valid-type]
    srgb: bpy.props.FloatVectorProperty(  # type: ignore[valid-type]
        name="Colour", size=3, subtype="COLOR_GAMMA", min=0.0, max=1.0, default=(0.8, 0.8, 0.8)
    )

    def _target(self, context):
        material = active_material(context)
        if material is None:
            return None, None
        model = build_model(context, material)
        for control in (*model.controls, *model.advanced):
            if control.key == str(self.key) and control.kind == inspector_core.CONTROL_COLOUR:
                return material, control
        return material, None

    def invoke(self, context, event):
        _material, control = self._target(context)
        if control is None:
            return {"CANCELLED"}
        from ..core import colour as colour_core

        self.srgb = [colour_core.linear_to_srgb(component) for component in control.value[:3]]
        return context.window_manager.invoke_props_dialog(self, width=300)

    def draw(self, context):
        layout = self.layout
        layout.template_color_picker(self, "srgb", value_slider=True)
        layout.prop(self, "srgb", text="")

    def execute(self, context):
        from ..core import colour as colour_core

        material, control = self._target(context)
        if material is None or control is None:
            self.report({"ERROR"}, "This finish has no editable colour")
            return {"CANCELLED"}
        linear = tuple(colour_core.srgb_to_linear(component) for component in self.srgb)
        try:
            _apply_value(context, material, str(self.key), colour=linear)
        except (KeyError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class PLINTH_OT_open_graph(bpy.types.Operator):
    """Open the selected finish's node graph in Blender's Shader Editor."""

    bl_idname = "plinth.open_graph"
    bl_label = "Open Graph"
    bl_description = (
        "Open this finish in Blender's Shader Editor; Back to Studio restores the layout"
    )
    bl_options = {"REGISTER", "UNDO"}

    material: bpy.props.StringProperty(name="Material", default="")  # type: ignore[valid-type]

    @classmethod
    def poll(cls, context):
        return active_material(context) is not None

    def execute(self, context):
        material = active_material(context)
        if self.material:
            material = bpy.data.materials.get(self.material) or material
        if material is None:
            self.report({"ERROR"}, "Select a part with a finish first")
            return {"CANCELLED"}
        if not open_graph(context, material):
            self.report({"ERROR"}, "Open graph needs the Plinth Studio window layout")
            return {"CANCELLED"}
        self.report({"INFO"}, f"Opened {material.name} in the Shader Editor")
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# Inspector input: clicks, drags and popups over the GPU-drawn panel


def popup_type_menu(context) -> bool:
    """Open the finish-type dropdown as a Blender popup menu."""
    material = active_material(context)
    if material is None:
        return False
    current = finish_type_of(material)

    def draw(menu, _context):
        layout = menu.layout
        for finish_type in core.FINISH_TYPES:
            layout.operator(
                "plinth.finish_set_type",
                text=finish_type.label,
                depress=finish_type is current,
            ).type = finish_type.name

    context.window_manager.popup_menu(draw, title="Finish type", icon="NONE")
    return True


def popup_choice_menu(context, item) -> bool:
    """Open a choice or preset dropdown as a Blender popup menu."""
    control = item.control
    if control is None:
        return False

    def draw(menu, _context):
        layout = menu.layout
        for key, label in control.choices:
            operator = layout.operator(
                "plinth.finish_set_control", text=label, depress=label == control.text
            )
            operator.key = control.key
            operator.choice = str(key)

    context.window_manager.popup_menu(draw, title=control.label, icon="NONE")
    return True


def activate_item(context, item) -> bool:
    """Perform the click action for one Inspector item (toggles, menus, buttons)."""
    from . import camera_inspector, lighting_inspector

    if camera_inspector.is_camera_item(item):
        if camera_inspector.activate_item(context, item):
            _redraw_areas(context)
            return True
        return False
    material = active_material(context)
    if item.kind == inspector_core.ITEM_CONTROL and lighting_inspector.is_lighting_control(item):
        if lighting_inspector.activate_item(context, item):
            _redraw_areas(context)
            return True
        return False
    if item.kind == inspector_core.ITEM_DISCLOSURE:
        toggle_advanced(material)
        _redraw_areas(context)
        return True
    if item.kind == inspector_core.ITEM_TYPE:
        return popup_type_menu(context)
    if item.kind == inspector_core.ITEM_BUTTON:
        if item.key == inspector_core.KEY_OPEN_GRAPH:
            return bpy.ops.plinth.open_graph() == {"FINISHED"}
        if item.key == inspector_core.KEY_MAKE_UNIQUE:
            return bpy.ops.plinth.finish_make_unique() == {"FINISHED"}
        return False
    if item.kind == inspector_core.ITEM_CONTROL and item.control is not None:
        control = item.control
        if control.read_only or material is None:
            return False
        if control.kind == inspector_core.CONTROL_TOGGLE:
            toggled = 0.0 if control.value else 1.0
            result = bpy.ops.plinth.finish_set_control(key=control.key, value=toggled)
            return result == {"FINISHED"}
        if control.kind == inspector_core.CONTROL_CHOICE:
            return popup_choice_menu(context, item)
        if control.kind == inspector_core.CONTROL_COLOUR:
            result = bpy.ops.plinth.finish_edit_colour("INVOKE_DEFAULT", key=control.key)
            return result == {"FINISHED"}
    return False


def drag_slider(context, item, pointer_x: float) -> float:
    """Write the slider value for the pointer position during a drag; returns the value."""
    control = item.control
    if control is None:
        return 0.0
    from . import camera_inspector, lighting_inspector

    if camera_inspector.is_camera_key(str(control.key)):
        return camera_inspector.drag_slider(context, item, pointer_x)
    if lighting_inspector.is_lighting_key(str(control.key)):
        return lighting_inspector.drag_slider(context, item, pointer_x)
    fraction = inspector_core.slider_fraction_at(item, pointer_x)
    value = inspector_core.slider_value(control, fraction)
    material = active_material(context)
    if material is None:
        return value
    _apply_value(context, material, control.key, value=value)
    return value


def panel_hit(context, mouse_x: float, mouse_y: float) -> dict[str, Any] | None:
    """Return the right Inspector dock under the pointer, with panel-local coordinates."""
    window = getattr(context, "window", None)
    if window is None:
        try:
            window = bpy.context.window_manager.windows[0]
        except Exception:  # noqa: BLE001
            return None
    screen = window.screen
    if screen is None:
        return None
    areas = [area for area in screen.areas if area.type == "VIEW_3D"]
    if len(areas) != 4:
        return None
    rects = [(area.x, area.y, area.width, area.height) for area in areas]
    roles = studio_core.assign_viewport_roles(rects)
    right = None
    for index, role in enumerate(roles):
        if role == studio_core.ROLE_RIGHT:
            right = areas[index]
    if right is None:
        return None
    if not (
        right.x <= mouse_x < right.x + right.width
        and right.y <= mouse_y < right.y + right.height
    ):
        return None
    region = next((item for item in right.regions if item.type == "WINDOW"), None)
    if region is None or region.width <= 1 or region.height <= 1:
        return None
    # Region.x / Region.y are already window coordinates (the region's winrct origin).
    local_x = float(mouse_x) - region.x
    local_y = float(mouse_y) - region.y
    return {
        "x": local_x,
        "y_top": float(region.height) - local_y,
        "width": float(region.width),
        "height": float(region.height),
    }


_INPUT_ACTIVE = [False]


class PLINTH_OT_inspector_input(bpy.types.Operator):
    """Route clicks and drags over the GPU-drawn Inspector panel to the finish controls."""

    bl_idname = "plinth.inspector_input"
    bl_label = "Inspector Input"
    bl_description = "Internal: Inspector panel mouse input"
    bl_options = {"INTERNAL"}

    def invoke(self, context, event):
        from . import studio_shell

        if _INPUT_ACTIVE[0] or not studio_shell.is_studio_mode():
            return {"CANCELLED"}
        _INPUT_ACTIVE[0] = True
        self._drag = None
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def _item_at_pointer(self, context, panel):
        from . import studio_draw

        model = build_model(context, active_material(context))
        scale = studio_draw.ui_scale(context)
        items = inspector_core.layout(model, panel["width"], panel["height"], scale)
        return inspector_core.item_at(items, panel["x"], panel["y_top"])

    def _handle(self, context, event) -> bool:
        from . import library_panel

        if library_panel.handle_event(context, event):
            return True
        panel = panel_hit(context, event.mouse_x, event.mouse_y)
        if panel is None:
            self._drag = None
            return False
        if self._drag is not None:
            if event.type == "MOUSEMOVE":
                drag_slider(context, self._drag, panel["x"])
                return True
            if event.type == "LEFTMOUSE" and event.value == "RELEASE":
                drag_slider(context, self._drag, panel["x"])
                self._drag = None
                return True
            return False
        if event.type != "LEFTMOUSE" or event.value != "PRESS":
            return False
        item = self._item_at_pointer(context, panel)
        if item is None:
            return False
        control = item.control
        if (
            item.kind == inspector_core.ITEM_CONTROL
            and control is not None
            and control.kind == inspector_core.CONTROL_SLIDER
            and not control.read_only
        ):
            self._drag = item
            drag_slider(context, item, panel["x"])
            return True
        return bool(activate_item(context, item))

    def modal(self, context, event):
        from . import studio_shell

        if not studio_shell.is_studio_mode():
            _INPUT_ACTIVE[0] = False
            self._drag = None
            return {"FINISHED"}
        try:
            handled = self._handle(context, event)
        except Exception:  # noqa: BLE001 - never break the Studio input loop
            self._drag = None
            handled = False
        return {"RUNNING_MODAL"} if handled else {"PASS_THROUGH"}

    def cancel(self, context):
        _INPUT_ACTIVE[0] = False
        self._drag = None


def register_studio_input() -> bool:
    """Start the Inspector input modal operator (GUI only, idempotent)."""
    if bpy.app.background or _INPUT_ACTIVE[0]:
        return False
    from . import studio_shell

    if not studio_shell.is_studio_mode():
        return False
    try:
        bpy.ops.plinth.inspector_input("INVOKE_DEFAULT")
    except Exception:  # noqa: BLE001
        return False
    return True


inspector_operator_classes: tuple[type[Any], ...] = (
    PLINTH_OT_finish_set_control,
    PLINTH_OT_finish_set_type,
    PLINTH_OT_finish_make_unique,
    PLINTH_OT_finish_edit_colour,
    PLINTH_OT_open_graph,
    PLINTH_OT_inspector_input,
)
