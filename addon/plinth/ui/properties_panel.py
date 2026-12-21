# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage 01b Properties panel: the Inspector laid out with Blender's own widgets.

Requirement 7. In the task workspaces the right-hand dock is a real 3D Viewport sidebar
(``bl_region_type = 'UI'``, floating thanks to region overlap) whose single panel is built like
a section of Blender's own Properties editor: a normal panel header, ``use_property_split``, a
header row (``template_icon`` thumbnail, selection type, family colour-tag icon), the main
fields, a "Settings" sub-panel, a collapsed "Advanced" sub-panel (``layout.panel()``) and an
"Open graph" button that switches to the Graph workspace.

The Stage 01 Studio workspace keeps its GPU Inspector (``studio_draw._draw_right_panel``) so the
Stage 03/05 Inspector input and drop behaviour is unchanged; the same models drive both.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import bpy

from ..core import inspector as inspector_core
from . import finish_inspector, icons, lighting_inspector

# Finish name keywords -> Blender colour-tag icon concepts (Blender's own COLORSET_* icons).
FAMILY_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("glass", "lens", "acrylic", "clear pc", "frosted pc"), "family_glass"),
    (("paint", "lacquer"), "family_paint"),
    (("wood", "veneer", "oak", "walnut", "rosewood", "beech"), "family_wood"),
    (("fabric", "denim", "cloth", "textile", "felt"), "family_fabric"),
    (("rubber", "silicone"), "family_rubber"),
    (("led", "glow", "emissive", "display"), "family_emissive"),
    (
        (
            "aluminium",
            "aluminum",
            "metal",
            "brass",
            "chrome",
            "copper",
            "gold",
            "steel",
            "iron",
            "gunmetal",
            "silver",
            "zinc",
            "nickel",
            "titanium",
            "bronze",
        ),
        "family_metal",
    ),
    (("plastic", "abs", "nylon", "poly", "satin", "matte", "gloss"), "family_plastic"),
)


def family_concept(finish_name: str) -> str:
    """Pick the finish-family concept for a finish name (its Blender colour-tag icon)."""
    text = str(finish_name or "").lower()
    for keywords, concept in FAMILY_RULES:
        if any(keyword in text for keyword in keywords):
            return concept
    return "family_other"


def _thumbnail_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "assets" / "thumbnails"


def thumbnail_icon(finish_name: str) -> int:
    """Preview icon id for a finish's rendered thumbnail, or 0 when there is none."""
    identifier = str(finish_name or "").strip().lower().replace(" ", "_").replace("-", "_")
    if not identifier:
        return 0
    path = _thumbnail_dir() / f"{identifier}.png"
    if not path.is_file():
        return 0
    try:
        store = _previews()
        if identifier not in store:
            store.load(identifier, str(path), "IMAGE")
        return int(store[identifier].icon_id)
    except Exception:  # noqa: BLE001
        return 0


_THUMB_PREVIEWS: Any = None


def _previews():
    global _THUMB_PREVIEWS
    if _THUMB_PREVIEWS is None:
        import bpy.utils.previews

        _THUMB_PREVIEWS = bpy.utils.previews.new()
    return _THUMB_PREVIEWS


def unload_previews() -> None:
    """Free the thumbnail previews (called on unregister)."""
    global _THUMB_PREVIEWS
    if _THUMB_PREVIEWS is not None:
        try:
            import bpy.utils.previews

            bpy.utils.previews.remove(_THUMB_PREVIEWS)
        except Exception:  # noqa: BLE001
            pass
        _THUMB_PREVIEWS = None


def _find_control(model: inspector_core.InspectorModel, key: str):
    for control in (*model.controls, *model.advanced):
        if control.key == key:
            return control
    return None


def _item_for(control):
    return SimpleNamespace(kind=inspector_core.ITEM_CONTROL, control=control, key=control.key)


_FOCUSED_SECTION = "selection"


def focused_section() -> str:
    """The Properties section the active task workspace focuses (selection/finish/lights/scene)."""
    return _FOCUSED_SECTION


def set_focused_section(section: str) -> str:
    """Set the focused Properties section (used when a task workspace opens)."""
    global _FOCUSED_SECTION
    _FOCUSED_SECTION = str(section or "selection")
    return _FOCUSED_SECTION


def _section_models(context) -> list[inspector_core.InspectorModel]:
    """Every model the Properties panel can edit: selection/finish, Lights and Scene/Output."""
    return [
        finish_inspector.build_model(context),
        lighting_inspector.lights_model(context),
        lighting_inspector.scene_model(context),
    ]


def _find_control_any(context, key: str):
    for model in _section_models(context):
        control = _find_control(model, key)
        if control is not None:
            return control
    return None


# --- Operators (Blender's own widgets drive the edits) ---------------------------------


class PLINTH_OT_properties_row(bpy.types.Operator):
    """Activate one Properties row (toggle, menu, colour picker or slider dialog)."""

    bl_idname = "plinth.properties_row"
    bl_label = "Properties Row"
    bl_description = "Edit this finish or lighting control"
    bl_options = {"REGISTER", "UNDO"}

    key: bpy.props.StringProperty(name="Control", default="")  # type: ignore[valid-type]

    def execute(self, context):
        control = _find_control_any(context, str(self.key))
        if control is None or control.read_only:
            return {"CANCELLED"}
        if control.kind == inspector_core.CONTROL_SLIDER:
            return bpy.ops.plinth.properties_slider("INVOKE_DEFAULT", key=control.key)
        item = _item_for(control)
        if finish_inspector.activate_item(context, item):
            return {"FINISHED"}
        return {"CANCELLED"}


class PLINTH_OT_properties_slider(bpy.types.Operator):
    """Edit a slider control with Blender's own slider widget in a small dialog."""

    bl_idname = "plinth.properties_slider"
    bl_label = "Finish Control"
    bl_description = "Set this control"
    bl_options = {"REGISTER", "UNDO"}

    key: bpy.props.StringProperty(name="Control", default="")  # type: ignore[valid-type]
    fraction: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Value", default=0.0, min=0.0, max=1.0, subtype="FACTOR"
    )

    def _control(self, context):
        return _find_control_any(context, str(self.key))

    def invoke(self, context, event):
        control = self._control(context)
        if control is None:
            return {"CANCELLED"}
        span = float(control.maximum) - float(control.minimum)
        if span <= 0.0:
            span = 1.0
        self.fraction = max(0.0, min(1.0, (float(control.value) - float(control.minimum)) / span))
        return context.window_manager.invoke_props_dialog(self, width=280)

    def draw(self, context):
        control = self._control(context)
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        row = layout.row(align=True)
        row.label(text=control.label if control is not None else "Value")
        row.prop(self, "fraction", text="", slider=True)
        if control is not None:
            row.label(text=control.text)

    def execute(self, context):
        control = self._control(context)
        if control is None:
            return {"CANCELLED"}
        value = float(control.minimum) + float(self.fraction) * (
            float(control.maximum) - float(control.minimum)
        )
        if lighting_inspector.is_lighting_key(control.key):
            if lighting_inspector.apply_key(context, control.key, value=value):
                return {"FINISHED"}
            return {"CANCELLED"}
        return bpy.ops.plinth.finish_set_control(key=control.key, value=value)


class PLINTH_OT_properties_type(bpy.types.Operator):
    """Open the finish-type dropdown from the Properties panel."""

    bl_idname = "plinth.properties_type"
    bl_label = "Finish Type"
    bl_description = "Change this part's finish type"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return finish_inspector.active_material(context) is not None

    def execute(self, context):
        if finish_inspector.popup_type_menu(context):
            return {"FINISHED"}
        return {"CANCELLED"}


# --- Panel ------------------------------------------------------------------------------


def _draw_controls(layout, controls) -> None:
    """Draw the main fields of the Properties panel with Blender's own widgets."""
    for control in controls:
        row = layout.row(align=True)
        row.enabled = not control.read_only
        if control.kind == inspector_core.CONTROL_TOGGLE:
            operator = row.operator(
                PLINTH_OT_properties_row.bl_idname,
                text=control.label,
                icon=icons.icon("rule_enabled" if control.value else "rule_disabled"),
                depress=bool(control.value),
            )
            operator.key = control.key
            continue
        if control.kind == inspector_core.CONTROL_COLOUR:
            operator = row.operator(
                PLINTH_OT_properties_row.bl_idname,
                text=control.label,
                icon=icons.icon("rail_finishes"),
            )
            operator.key = control.key
            row.label(text=control.text)
            continue
        operator = row.operator(
            PLINTH_OT_properties_row.bl_idname,
            text=control.label,
            icon=icons.icon("advanced" if control.read_only else "select"),
        )
        operator.key = control.key
        row.label(text=control.text)


class PLINTH_PT_properties(bpy.types.Panel):
    """Properties for the selection, built with Blender's own widgets and icons."""

    bl_idname = "PLINTH_PT_properties"
    bl_label = "Properties"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Properties"

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        model = finish_inspector.build_model(context)
        # Header row: part thumbnail (template_icon), selection type, family colour-tag icon.
        header = layout.row(align=True)
        icon_value = thumbnail_icon(model.finish_name)
        if icon_value:
            header.template_icon(icon_value=icon_value, scale=1.6)
        else:
            header.label(text="", icon=icons.icon("part"))
        column = header.column(align=True)
        column.label(text=model.object_heading)
        row = column.row(align=True)
        row.label(text=model.section)
        row.label(text="", icon=icons.icon(family_concept(model.finish_name)))
        if model.finish_name:
            layout.label(text=model.finish_name, icon=icons.icon("rail_finishes"))
        if model.type_label:
            row = layout.row(align=True)
            row.operator(
                PLINTH_OT_properties_type.bl_idname,
                text=model.type_label,
                icon=icons.icon("preset"),
            )
        if model.note:
            layout.label(text=model.note, icon=icons.icon("info"))
        focus = focused_section()
        if model.controls:
            panel_header, body = layout.panel(
                "plinth_properties_settings", default_closed=focus == "lights"
            )
            panel_header.label(text="Settings")
            if body is not None:
                body.use_property_split = True
                body.use_property_decorate = False
                _draw_controls(body, model.controls)
        panel_header, body = layout.panel("plinth_properties_advanced", default_closed=True)
        panel_header.label(text="Advanced")
        if body is not None:
            body.use_property_split = True
            body.use_property_decorate = False
            _draw_controls(body, model.advanced)
            if model.can_make_unique:
                body.operator(
                    "plinth.finish_make_unique",
                    text="Make Unique",
                    icon=icons.icon("finished"),
                )
        lights = lighting_inspector.lights_model(context)
        if lights.controls and model.section != lights.section:
            panel_header, body = layout.panel(
                "plinth_properties_lights", default_closed=focus != "lights"
            )
            panel_header.label(text="Lights")
            if body is not None:
                body.use_property_split = True
                body.use_property_decorate = False
                _draw_controls(body, lights.controls)
        scene = lighting_inspector.scene_model(context)
        if scene.controls and model.section != scene.section:
            panel_header, body = layout.panel(
                "plinth_properties_scene", default_closed=focus != "scene"
            )
            panel_header.label(text="Scene / Output")
            if body is not None:
                body.use_property_split = True
                body.use_property_decorate = False
                _draw_controls(body, scene.controls)
        if model.open_graph:
            layout.separator()
            layout.operator(
                "plinth.open_graph_workspace",
                text="Open graph",
                icon=icons.icon("open_graph"),
            )


properties_panel_classes: tuple[type[Any], ...] = (
    PLINTH_OT_properties_row,
    PLINTH_OT_properties_slider,
    PLINTH_OT_properties_type,
    PLINTH_PT_properties,
)
