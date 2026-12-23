# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Material tab: the material, its Properties or Textures, and the materials of the scene.

Layout-spec §2.4 (Material tab, ``space.context = "MATERIAL"``, unpinned) and Step C item 4.
Reuses the reviewed ``staging/panels/part/part.py`` prototype (link/unlink operators and the
shared-count logic) and the Stage 03 Finish Inspector model (:mod:`plinth.ui.finish_inspector`)
through native ``bpy.types.Panel`` widgets bound to the real material sockets.

The only proxy is UI state on ``wm.plinth_ui.finish_proxy``: its properties are generated from
the finish-type specs and every update writes straight into the real socket default through
``finish_inspector.set_finish_control`` / ``set_plain_control``; nothing is stored for the
render and the panel values are re-read from the material on every draw.
"""

from __future__ import annotations

import time
from typing import Any

import bpy

from ..core import colour as colour_core
from ..core import finishes as finishes_core
from ..core import inspector as inspector_core
from . import finish_inspector, icons, lighting_builder, part_slots

_SYNCING = False


def _studio_poll() -> bool:
    try:
        from . import studio_shell

        return bool(studio_shell.is_studio_mode())
    except Exception:  # noqa: BLE001
        return False


# ---------------------------------------------------------------------------
# Active-part helpers (real material slots)


def _selected_mesh_parts(context: Any) -> list[Any]:
    return [obj for obj in context.selected_objects if obj.type == "MESH"]


def _active_part(context: Any) -> Any:
    try:
        obj = context.view_layer.objects.active
    except Exception:  # noqa: BLE001
        return None
    if obj is None or obj.type != "MESH":
        return None
    return obj


VIEW_LIST = "LIST"
VIEW_GRID = "GRID"
VIEW_ITEMS = (
    (VIEW_LIST, "List", "Show the materials as a list", icons.SHOW_LIST, 0),
    (VIEW_GRID, "Thumbnails", "Show the materials as thumbnails", icons.SHOW_GRID, 1),
)
PAGE_PROPERTIES = "PROPERTIES"
PAGE_TEXTURES = "TEXTURES"
PAGE_ITEMS = (
    (PAGE_PROPERTIES, "Properties", "The controls of this material"),
    (PAGE_TEXTURES, "Textures", "Images on the controls of this material"),
)


def page_is(context: Any, page: str) -> bool:
    """Whether the Material tab shows ``page`` for a part that has a material."""
    return (
        _studio_poll()
        and _active_material(context) is not None
        and context.window_manager.plinth_ui.material_page == page
    )


def _active_material(context: Any) -> Any:
    return finish_inspector.active_material(context)


def _shared_part_count(context: Any, material: Any) -> int:
    """Count the scene's mesh parts that use ``material`` in any slot."""
    if material is None:
        return 0
    count = 0
    for obj in context.scene.objects:
        if obj.type != "MESH":
            continue
        if any(slot.material == material for slot in obj.material_slots):
            count += 1
    return count


def _materials_used_in_scene(context: Any) -> list[Any]:
    """Materials on the scene's parts, in first-use order; not those of the ground."""
    seen: list[Any] = []
    ground = set(lighting_builder.ground_objects(context.scene).values())
    for obj in context.scene.objects:
        if obj in ground:
            continue
        for slot in getattr(obj, "material_slots", ()):
            material = slot.material
            if material is not None and material not in seen:
                seen.append(material)
    return seen


def _redraw(context: Any) -> None:
    try:
        finish_inspector._redraw_areas(context)
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------------------
# Proxy properties (UI only; every update writes the real material socket)


def _make_finish_update(attr: str, key: str, kind: str):
    def update(self, context) -> None:
        global _SYNCING
        if _SYNCING:
            return
        material = finish_inspector.active_material(context)
        if material is None:
            return
        try:
            if kind == inspector_core.CONTROL_COLOUR:
                value = getattr(self, attr)
                colour = (float(value[0]), float(value[1]), float(value[2]))
                finish_inspector.set_finish_control(material, key, colour=colour)
            elif kind == inspector_core.CONTROL_TOGGLE:
                finish_inspector.set_finish_control(material, key, value=bool(getattr(self, attr)))
            else:
                finish_inspector.set_finish_control(material, key, value=float(getattr(self, attr)))
        except Exception:  # noqa: BLE001
            return
        _redraw(context)

    return update


def _make_plain_update(attr: str, key: str, kind: str):
    def update(self, context) -> None:
        global _SYNCING
        if _SYNCING:
            return
        material = finish_inspector.active_material(context)
        if material is None:
            return
        try:
            if kind == inspector_core.CONTROL_COLOUR:
                value = getattr(self, attr)
                colour = (float(value[0]), float(value[1]), float(value[2]))
                finish_inspector.set_plain_control(material, key, colour=colour)
            else:
                finish_inspector.set_plain_control(material, key, value=float(getattr(self, attr)))
        except Exception:  # noqa: BLE001
            return
        _redraw(context)

    return update


def _build_proxy_annotations() -> dict[str, Any]:
    annotations: dict[str, Any] = {}
    for finish in finishes_core.FINISH_TYPES:
        for control in (*finish.basic, *finish.advanced):
            if not control.show_in_inspector or control.kind == finishes_core.KIND_PRESET:
                continue
            if control.kind == finishes_core.KIND_CHOICE:
                continue  # drawn as a dropdown menu button
            attr = f"c_{finish.name}_{control.key}"
            if control.kind == finishes_core.KIND_COLOUR:
                default = tuple(control.default)[:4]
                if len(default) == 3:
                    default = (*default, 1.0)
                annotations[attr] = bpy.props.FloatVectorProperty(  # type: ignore[valid-type]
                    name=control.label,
                    subtype="COLOR",
                    size=4,
                    min=0.0,
                    max=1.0,
                    default=default,
                    update=_make_finish_update(attr, control.key, inspector_core.CONTROL_COLOUR),
                )
            elif control.kind == finishes_core.KIND_TOGGLE:
                annotations[attr] = bpy.props.BoolProperty(  # type: ignore[valid-type]
                    name=control.label,
                    default=bool(control.default),
                    update=_make_finish_update(attr, control.key, inspector_core.CONTROL_TOGGLE),
                )
            else:
                numeric: dict[str, Any] = {}
                if control.subtype == "PERCENTAGE":
                    # Percent values are 0-100: show "70 %" (PERCENTAGE, precision 0).
                    numeric["subtype"] = "PERCENTAGE"
                    numeric["precision"] = 0
                annotations[attr] = bpy.props.FloatProperty(  # type: ignore[valid-type]
                    name=control.label,
                    default=float(control.default),
                    min=float(control.minimum),
                    max=float(control.maximum),
                    update=_make_finish_update(attr, control.key, inspector_core.CONTROL_SLIDER),
                    **numeric,
                )
    for key, label, _socket, kind in finish_inspector.PRINCIPLED_CONTROLS:
        attr = f"p_{key}"
        if kind == "colour":
            annotations[attr] = bpy.props.FloatVectorProperty(  # type: ignore[valid-type]
                name=label,
                subtype="COLOR",
                size=4,
                min=0.0,
                max=1.0,
                default=colour_core.DEFAULT_SOCKET_RGBA,
                update=_make_plain_update(attr, key, inspector_core.CONTROL_COLOUR),
            )
        else:
            annotations[attr] = bpy.props.FloatProperty(  # type: ignore[valid-type]
                name=label,
                subtype="PERCENTAGE",
                precision=0,
                default=0.0,
                min=0.0,
                max=100.0,
                update=_make_plain_update(attr, key, inspector_core.CONTROL_SLIDER),
            )
    return annotations


PLINTH_PG_finish_proxy = type(
    "PLINTH_PG_finish_proxy",
    (bpy.types.PropertyGroup,),
    {
        "__annotations__": _build_proxy_annotations(),
        "__doc__": "UI proxy for the active finish controls; updates write the real sockets.",
    },
)


def _control_attr(material: Any, control: Any) -> str | None:
    """Proxy attribute holding ``control`` for ``material`` (``None`` for menu choices)."""
    if control.kind == inspector_core.CONTROL_CHOICE:
        return None
    finish = finish_inspector.finish_type_of(material)
    if finish is not None:
        attr = f"c_{finish.name}_{control.key}"
    else:
        attr = f"p_{control.key}"
    # RNA-defined PropertyGroup properties are not class attributes (``hasattr`` is
    # always False on the class); they are listed in ``bl_rna.properties``.
    rna = getattr(PLINTH_PG_finish_proxy, "bl_rna", None)
    return attr if rna is not None and attr in rna.properties else None


def _sync_proxy(proxy: Any, material: Any, model: Any) -> None:
    """Copy the real material's control values into the UI proxy without firing updates."""
    global _SYNCING
    _SYNCING = True
    try:
        for control in (*model.controls, *model.advanced):
            if control.read_only:
                continue
            attr = _control_attr(material, control)
            if attr is None:
                continue
            try:
                if control.kind == inspector_core.CONTROL_COLOUR:
                    target = tuple(control.value[:3]) + (1.0,)
                    current = tuple(getattr(proxy, attr))
                    if any(
                        abs(a - b) > 1e-4
                        for a, b in zip(current, target, strict=False)
                    ):
                        setattr(proxy, attr, target)
                elif control.kind == inspector_core.CONTROL_TOGGLE:
                    if bool(getattr(proxy, attr)) != bool(control.value):
                        setattr(proxy, attr, bool(control.value))
                else:
                    value = float(control.value)
                    if abs(float(getattr(proxy, attr)) - value) > 1e-4:
                        setattr(proxy, attr, value)
            except Exception:  # noqa: BLE001
                continue
    finally:
        _SYNCING = False


def _unit_suffix(material: Any, key: str) -> str:
    finish = finish_inspector.finish_type_of(material)
    if finish is None:
        return "%"  # plain Principled controls are 0-100 percent
    spec = finish.control(key)
    if spec is None:
        return ""
    if spec.subtype == "PERCENTAGE":
        return "%"
    if spec.subtype == "ANGLE":
        return "\u00b0"
    if spec.subtype == "COLOR_TEMPERATURE":
        return "K"
    return ""


def _control_label(material: Any, control: Any) -> str:
    suffix = (
        _unit_suffix(material, control.key)
        if control.kind == inspector_core.CONTROL_SLIDER
        else ""
    )
    return f"{control.label} ({suffix})" if suffix else control.label


def _draw_controls(layout: Any, proxy: Any, material: Any, controls: Any) -> None:
    col = layout.column(align=True)
    col.use_property_split = True
    col.use_property_decorate = False
    for control in controls:
        label = _control_label(material, control)
        attr = _control_attr(material, control)
        if attr is None:
            row = col.row(align=True)
            row.active = not control.read_only
            operator = row.operator(
                "plinth.finish_control_choice",
                text=f"{label}: {control.text}"
                if control.kind == inspector_core.CONTROL_CHOICE
                else label,
            )
            operator.key = control.key
            continue
        if control.read_only:
            split = col.split(factor=0.4)
            split.active = False
            name = split.row()
            name.alignment = "RIGHT"
            name.label(text=label)
            split.label(text=control.text or "From texture")
            continue
        if control.kind == inspector_core.CONTROL_COLOUR:
            col.prop(proxy, attr, text=label)
        elif control.kind == inspector_core.CONTROL_TOGGLE:
            col.prop(proxy, attr, text=label)
        else:
            col.prop(proxy, attr, text=label, slider=True)


# ---------------------------------------------------------------------------
# Operators


class PLINTH_OT_finish_control_choice(bpy.types.Operator):
    """Open the dropdown for a finish choice or metal preset control."""

    bl_idname = "plinth.finish_control_choice"
    bl_label = "Choose Finish Option"
    bl_description = "Choose this finish control's option"

    key: bpy.props.StringProperty(name="Control", default="")  # type: ignore[valid-type]

    @classmethod
    def poll(cls, context: Any) -> bool:
        return finish_inspector.active_material(context) is not None

    def invoke(self, context: Any, _event: Any):
        material = finish_inspector.active_material(context)
        if material is None:
            return {"CANCELLED"}
        model = finish_inspector.build_model(context, material)
        control = next(
            (item for item in (*model.controls, *model.advanced) if item.key == self.key), None
        )
        if control is None or not control.choices:
            return {"CANCELLED"}

        def draw(menu: Any, _context: Any) -> None:
            for choice_key, label in control.choices:
                operator = menu.layout.operator("plinth.finish_set_control", text=label)
                operator.key = self.key
                operator.choice = str(choice_key)

        context.window_manager.popup_menu(draw, title=control.label, icon="NONE")
        return {"FINISHED"}


class PLINTH_OT_finish_control_popup(bpy.types.Operator):
    """Open the finish-type dropdown menu (same choices as the Stage 03 Inspector)."""

    bl_idname = "plinth.finish_control_popup"
    bl_label = "Finish Type"
    bl_description = "Choose the finish type for the active part's finish"

    @classmethod
    def poll(cls, context: Any) -> bool:
        return finish_inspector.active_material(context) is not None

    def invoke(self, context: Any, _event: Any):
        material = finish_inspector.active_material(context)
        if material is None:
            return {"CANCELLED"}
        current = finish_inspector.finish_type_of(material)

        def draw(menu: Any, _context: Any) -> None:
            for finish_type in finishes_core.FINISH_TYPES:
                menu.layout.operator(
                    "plinth.finish_set_type",
                    text=finish_type.label,
                    depress=finish_type is current,
                ).type = finish_type.name

        context.window_manager.popup_menu(draw, title="Finish Type", icon="NONE")
        return {"FINISHED"}


class PLINTH_OT_material_use_in_scene(bpy.types.Operator):
    """Assign the selected In this scene material to the active part's active slot."""

    bl_idname = "plinth.material_use_in_scene"
    bl_label = "Use on Active Part"
    bl_description = "Put this material in the active part's active material slot"
    bl_options = {"REGISTER", "UNDO"}

    material: bpy.props.StringProperty(name="Material", default="")  # type: ignore[valid-type]

    @classmethod
    def poll(cls, context: Any) -> bool:
        obj = _active_part(context)
        return obj is not None and len(obj.material_slots) > 0

    def execute(self, context: Any):
        obj = _active_part(context)
        material = bpy.data.materials.get(str(self.material or ""))
        if obj is None or material is None:
            return {"CANCELLED"}
        index = finish_inspector.material_slot_index(obj)
        if index >= len(obj.material_slots):
            return {"CANCELLED"}
        part_slots.assign(obj, index, material)
        finish_inspector._redraw_areas(context)
        return {"FINISHED"}


class PLINTH_OT_material_edit(bpy.types.Operator):
    """Select the parts with this material and edit it in the Material tab"""

    bl_idname = "plinth.material_edit"
    bl_label = "Edit Material"
    bl_options = {"REGISTER", "UNDO"}

    material: bpy.props.StringProperty(name="Material", default="")  # type: ignore[valid-type]

    def execute(self, context: Any):
        material = bpy.data.materials.get(self.material)
        parts = [
            obj
            for obj in context.view_layer.objects
            if obj.type == "MESH"
            and not obj.hide_select
            and obj.visible_get()
            and material in part_slots.slot_materials(obj)
        ]
        if material is None or not parts:
            self.report({"INFO"}, "No visible part uses this material")
            return {"CANCELLED"}
        for obj in context.view_layer.objects:
            obj.select_set(obj in parts)
        active = context.view_layer.objects.active
        part = active if active in parts else parts[0]
        context.view_layer.objects.active = part
        part.active_material_index = part_slots.slot_materials(part).index(material)
        _open_material_tab(context)
        return {"FINISHED"}


def _open_material_tab(context: Any) -> None:
    from . import project_tabs

    project_tabs.set_tab(context, project_tabs.TAB_MATERIAL)


class PLINTH_OT_material_edit_at(bpy.types.Operator):
    """Edit the material under the pointer (double-click a part in the view)"""

    bl_idname = "plinth.material_edit_at"
    bl_label = "Edit Material Here"
    bl_options = {"INTERNAL", "UNDO"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll() and context.area is not None and context.area.type == "VIEW_3D"

    def invoke(self, context: Any, event: Any):
        from . import drops

        # The first click of the two has picked the part.
        part = _active_part(context)
        if part is None or not part.select_get():
            return {"PASS_THROUGH"}
        hit = drops._hit_under_mouse(context, event)
        if hit is not None and hit["object"] == part and part.material_slots:
            part.active_material_index = drops.slot_from_face(part, hit["face_index"])
        _open_material_tab(context)
        return {"FINISHED"}


# The material clicked last and when: Blender's buttons do not tell a double-click.
_LAST_CLICK = ("", 0.0)


class PLINTH_OT_material_choose(bpy.types.Operator):
    """Click to choose this material. Double-click to edit it"""

    bl_idname = "plinth.material_choose"
    bl_label = "Choose Material"
    bl_options = {"INTERNAL"}

    material: bpy.props.StringProperty(name="Material", default="")  # type: ignore[valid-type]

    def invoke(self, context: Any, _event: Any):
        global _LAST_CLICK
        name, clicked = _LAST_CLICK
        now = time.monotonic()
        _LAST_CLICK = (self.material, now)
        self.execute(context)
        limit = context.preferences.inputs.mouse_double_click_time / 1000.0
        if name == self.material and now - clicked <= limit:
            _LAST_CLICK = ("", 0.0)
            bpy.ops.plinth.material_edit("EXEC_DEFAULT", True, material=self.material)
        return {"FINISHED"}

    def execute(self, context: Any):
        index = bpy.data.materials.find(self.material)
        if index < 0:
            return {"CANCELLED"}
        context.window_manager.plinth_ui.in_scene_material_index = index
        return {"FINISHED"}


def unlink_finishes(context: Any, parts: list[Any]) -> int:
    """Give each of ``parts`` its own copy of every shared material; returns the slot count."""
    shared = {
        slot.material
        for obj in parts
        for slot in obj.material_slots
        if slot.material is not None and _shared_part_count(context, slot.material) > 1
    }
    changed = 0
    for obj in parts:
        copies: dict[Any, Any] = {}
        for index, slot in enumerate(obj.material_slots):
            material = slot.material
            if material not in shared:
                continue
            if material not in copies:
                copies[material] = material.copy()
                copies[material].name = f"{material.name} ({obj.name})"
            part_slots.assign(obj, index, copies[material])
            changed += 1
    return changed


class PLINTH_OT_part_finish_unlink(bpy.types.Operator):
    """Unlink Finish: give each selected part its own single-user finish copy.

    Reused from the reviewed ``staging/panels/part/part.py`` prototype: each selected part
    gets its own copy of every shared material in its slots, named ``<material> (<part>)``.
    """

    bl_idname = "plinth.part_finish_unlink"
    bl_label = "Unlink Finish"
    bl_description = (
        "Give each selected part its own single-user copy of its finish, "
        "named <material> (<part>)"
    )
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        material = _active_material(context)
        if material is None or not _selected_mesh_parts(context):
            return False
        return _shared_part_count(context, material) > 1

    def execute(self, context: Any):
        parts = _selected_mesh_parts(context)
        if not parts:
            self.report({"INFO"}, "Select one or more parts")
            return {"CANCELLED"}
        if not unlink_finishes(context, parts):
            self.report({"INFO"}, "Nothing to unlink")
            return {"CANCELLED"}
        return {"FINISHED"}


class PLINTH_OT_part_finish_link(bpy.types.Operator):
    """Link Finish: give every selected part the active part's finish, slot by slot."""

    bl_idname = "plinth.part_finish_link"
    bl_label = "Link Finish"
    bl_description = "Give every selected part the active part's finish, slot by slot"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        active = _active_part(context)
        if active is None or not active.material_slots:
            return False
        if not any(slot.material for slot in active.material_slots):
            return False
        return any(obj != active for obj in _selected_mesh_parts(context))

    def execute(self, context: Any):
        active = _active_part(context)
        if active is None or not active.material_slots:
            self.report({"INFO"}, "Make a part with a finish active")
            return {"CANCELLED"}
        source = [slot.material for slot in active.material_slots]
        if not any(source):
            self.report({"INFO"}, "The active part has no finish")
            return {"CANCELLED"}
        targets = [obj for obj in _selected_mesh_parts(context) if obj != active]
        if not targets:
            self.report({"INFO"}, "Select two or more parts")
            return {"CANCELLED"}
        changed = 0
        for obj in targets:
            for index, slot in enumerate(obj.material_slots):
                material = source[min(index, len(source) - 1)]
                if material is not None and slot.material != material:
                    part_slots.assign(obj, index, material)
                    changed += 1
        if not changed:
            self.report({"INFO"}, "Already sharing the active finish")
            return {"CANCELLED"}
        return {"FINISHED"}


class PLINTH_MT_finish_type(bpy.types.Menu):
    """Finish-type dropdown menu for the Material tab Finish panel."""

    bl_idname = "PLINTH_MT_finish_type"
    bl_label = "Finish Type"

    def draw(self, context: Any) -> None:
        layout = self.layout
        material = finish_inspector.active_material(context)
        current = finish_inspector.finish_type_of(material) if material is not None else None
        for finish_type in finishes_core.FINISH_TYPES:
            layout.operator(
                "plinth.finish_set_type",
                text=finish_type.label,
                depress=finish_type is current,
            ).type = finish_type.name


# ---------------------------------------------------------------------------
# Panels (Material tab, space.context = "MATERIAL", unpinned)


class PLINTH_UL_scene_materials(bpy.types.UIList):
    """The In this scene list: materials used by scene objects (not the Library)."""

    bl_idname = "PLINTH_UL_scene_materials"

    def filter_items(self, context: Any, data: Any, propname: str) -> tuple[list[int], list[int]]:
        materials = getattr(data, propname)
        used = _materials_used_in_scene(context)
        flags = bpy.types.UI_UL_list.filter_items_by_name(
            self.filter_name, self.bitflag_filter_item, materials, "name"
        ) or [self.bitflag_filter_item] * len(materials)
        flags = [flag if item in used else 0 for flag, item in zip(flags, materials, strict=True)]
        return flags, []

    def draw_item(
        self,
        context: Any,
        layout: Any,
        data: Any,
        item: Any,
        icon: int,
        active_data: Any,
        active_propname: str,
        index: int,
    ) -> None:
        row = layout.row(align=True)
        name = row.row()
        name.alignment = "LEFT"
        name.operator(
            PLINTH_OT_material_choose.bl_idname,
            text=item.name,
            icon_value=layout.icon(item),
            emboss=False,
        ).material = item.name
        count = 0
        for obj in context.scene.objects:
            if obj.type == "MESH" and any(slot.material == item for slot in obj.material_slots):
                count += 1
        parts = row.row()
        parts.alignment = "RIGHT"
        parts.label(text="1 part" if count == 1 else f"{count} parts")


class _MaterialPanel:
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "material"


class PLINTH_PT_part(_MaterialPanel, bpy.types.Panel):
    """Material: name, preview, graph, alternatives and type, then the page to show."""

    bl_idname = "PLINTH_PT_material_part"
    bl_label = "Material"
    # Blender puts headerless panels of equal order as registered; the tab buttons have 0.
    bl_order = 1
    bl_options = {"HIDE_HEADER"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll()

    def draw(self, context: Any) -> None:
        layout = self.layout
        obj = _active_part(context)
        material = _active_material(context)
        if obj is None:
            layout.label(text="Double-click a part to edit its material", icon=icons.INFO)
            return
        if len(obj.material_slots) > 1:
            layout.template_list(
                "MATERIAL_UL_matslots", "", obj, "material_slots", obj, "active_material_index",
                rows=2,
            )
        if material is None:
            layout.label(text="Drag a material from the Library onto this part", icon=icons.INFO)
            return
        split = layout.split(factor=0.68)
        col = split.column()
        row = col.row(align=True)
        row.prop(material, "name", text="")
        row.operator("plinth.library_save_finish", text="", icon=icons.SAVE_TO_LIBRARY)
        col.operator("plinth.open_graph", icon=icons.OPEN_GRAPH)
        col.operator("plinth.multi_material_create", icon=icons.MULTI_MATERIAL)
        split.template_icon(icon_value=layout.icon(material), scale=3.7)

        split = layout.split(factor=0.4)
        label = split.row()
        label.alignment = "RIGHT"
        label.label(text="Type")
        finish = finish_inspector.finish_type_of(material)
        if finish is not None:
            split.menu(PLINTH_MT_finish_type.bl_idname, text=finish.label)
        else:
            split.label(text="Custom")
        count = _shared_part_count(context, material)
        if count > 1:
            split = layout.split(factor=0.4)
            label = split.row()
            label.alignment = "RIGHT"
            label.label(text=f"On {count} parts")
            split.operator("plinth.part_finish_unlink", icon=icons.UNLINK)
        layout.row(align=True).prop(
            context.window_manager.plinth_ui, "material_page", expand=True
        )


class PLINTH_PT_finish(_MaterialPanel, bpy.types.Panel):
    """Properties: the at most six basic controls of the finish type."""

    bl_idname = "PLINTH_PT_finish"
    bl_label = "Properties"
    bl_order = 10
    bl_options = {"HIDE_HEADER"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        return page_is(context, PAGE_PROPERTIES)

    def draw(self, context: Any) -> None:
        layout = self.layout
        material = _active_material(context)
        model = finish_inspector.build_model(context, material)
        # Each proxy property writes straight into the real socket and is re-read from it.
        proxy = context.window_manager.plinth_ui.finish_proxy
        _sync_proxy(proxy, material, model)
        _draw_controls(layout, proxy, material, model.controls)
        if not (model.controls or model.advanced):
            layout.label(text="Edit this material in the Material Graph", icon=icons.INFO)


class PLINTH_PT_finish_advanced(_MaterialPanel, bpy.types.Panel):
    """Advanced: the finish type's advanced controls, collapsed by default."""

    bl_idname = "PLINTH_PT_finish_advanced"
    bl_label = "Advanced"
    bl_order = 30
    bl_options = {"DEFAULT_CLOSED"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        if not page_is(context, PAGE_PROPERTIES):
            return False
        return bool(finish_inspector.build_model(context, _active_material(context)).advanced)

    def draw(self, context: Any) -> None:
        material = _active_material(context)
        model = finish_inspector.build_model(context, material)
        proxy = context.window_manager.plinth_ui.finish_proxy
        _sync_proxy(proxy, material, model)
        _draw_controls(self.layout, proxy, material, model.advanced)


class PLINTH_PT_in_this_scene(_MaterialPanel, bpy.types.Panel):
    """In this scene: the materials used in this file, separate from the Library."""

    bl_idname = "PLINTH_PT_in_this_scene"
    bl_label = "In this scene"
    bl_order = 40

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll()

    def draw(self, context: Any) -> None:
        layout = self.layout
        ui = context.window_manager.plinth_ui
        used = _materials_used_in_scene(context)
        if not used:
            layout.label(text="No materials in this scene", icon=icons.INFO)
            return
        grid = ui.material_view == VIEW_GRID
        if grid:
            self._draw_grid(layout, ui, used)
        else:
            layout.template_list(
                "PLINTH_UL_scene_materials",
                "",
                bpy.data,
                "materials",
                ui,
                "in_scene_material_index",
                rows=4,
                maxrows=8,
            )
        row = layout.row()
        row.row(align=True).prop(ui, "material_view", expand=True, icon_only=True)
        if grid:
            row.prop(ui, "material_filter", text="", icon=icons.SEARCH)
            row.prop(ui, "material_icon_size", text="", slider=True)
        index = int(ui.in_scene_material_index)
        materials = list(bpy.data.materials)
        active = materials[index] if 0 <= index < len(materials) else None
        row = layout.row()
        row.enabled = active is not None and active in used
        row.operator(
            "plinth.material_use_in_scene", text="Use on Picked Part", icon=icons.USE_MATERIAL
        ).material = active.name if active is not None else ""

    def _draw_grid(self, layout: Any, ui: Any, used: list[Any]) -> None:
        wanted = ui.material_filter.casefold()
        size = ui.material_icon_size
        chosen = ui.in_scene_material_index
        grid = layout.grid_flow(
            row_major=True, columns=max(1, round(16.0 / size)), even_columns=True
        )
        for material in used:
            if wanted not in material.name.casefold():
                continue
            cell = grid.column(align=True)
            # The button is as tall as the whole tile but takes no room in the column, so the
            # picture and the name are drawn on top of it and the tile is one big button.
            button = cell.column()
            button.ui_units_y = 0.01
            button.scale_y = size + 1.0
            button.operator(
                PLINTH_OT_material_choose.bl_idname,
                text="",
                depress=bpy.data.materials.find(material.name) == chosen,
            ).material = material.name
            cell.template_icon(icon_value=layout.icon(material), scale=size)
            name = cell.row()
            name.alignment = "CENTER"
            name.label(text=material.name)


_CLASSES: tuple[type[Any], ...] = (
    PLINTH_PG_finish_proxy,
    PLINTH_OT_finish_control_choice,
    PLINTH_OT_finish_control_popup,
    PLINTH_OT_material_use_in_scene,
    PLINTH_OT_material_edit,
    PLINTH_OT_material_edit_at,
    PLINTH_OT_material_choose,
    PLINTH_OT_part_finish_unlink,
    PLINTH_OT_part_finish_link,
    PLINTH_MT_finish_type,
    PLINTH_UL_scene_materials,
    PLINTH_PT_part,
    PLINTH_PT_finish,
    PLINTH_PT_finish_advanced,
    PLINTH_PT_in_this_scene,
)


def register() -> None:
    for cls in _CLASSES:
        if not cls.is_registered:
            try:
                bpy.utils.register_class(cls)
            except Exception:  # noqa: BLE001
                pass


def unregister() -> None:
    for cls in reversed(_CLASSES):
        if cls.is_registered:
            try:
                bpy.utils.unregister_class(cls)
            except Exception:  # noqa: BLE001
                pass
