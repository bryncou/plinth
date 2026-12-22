# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Operators for the Stage 05 Lighting studio: presets, Softboxes, Place Highlight, LightMix."""

from __future__ import annotations

from typing import Any

import bpy

from ..core import lighting as core
from . import lighting_builder as builder
from . import lighting_gizmo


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


def _scene_read_only(context) -> bool:
    from . import plinth_props

    scene = getattr(context, "scene", None)
    return bool(scene is not None and plinth_props.scene_is_read_only(scene))


class PLINTH_OT_apply_studio_preset(bpy.types.Operator):
    """Apply a studio preset, replacing the current lighting rig in one undo step."""

    bl_idname = "plinth.apply_studio_preset"
    bl_label = "Apply Studio Preset"
    bl_description = (
        "Replace the lighting rig with this studio preset, auto-scaled to the model"
    )
    bl_options = {"REGISTER", "UNDO"}

    preset_id: bpy.props.StringProperty(name="Preset", default="clean_white")  # type: ignore[valid-type]

    @classmethod
    def poll(cls, context):
        return not _scene_read_only(context)

    def execute(self, context):
        try:
            info = builder.apply_studio_preset(context, str(self.preset_id))
        except (KeyError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        from . import studio_shell

        studio_shell.pivot_studio_views(context)
        redraw_areas(context)
        self.report(
            {"INFO"},
            f"Applied {info['preset_name']} ({info['softbox_count']} softboxes, "
            f"scale {info['scale']:.2f})",
        )
        return {"FINISHED"}


class PLINTH_OT_light_set_control(bpy.types.Operator):
    """Change one Softbox control (size, brightness EV, Kelvin, spread, shape...)."""

    bl_idname = "plinth.light_set_control"
    bl_label = "Set Light Control"
    bl_description = "Change a Softbox control as ordinary Blender light data"
    bl_options = {"REGISTER", "UNDO"}

    light: bpy.props.StringProperty(name="Light", default="")  # type: ignore[valid-type]
    key: bpy.props.StringProperty(name="Control", default="ev")  # type: ignore[valid-type]
    value: bpy.props.FloatProperty(name="Value", default=0.0)  # type: ignore[valid-type]
    choice: bpy.props.StringProperty(name="Choice", default="")  # type: ignore[valid-type]

    @classmethod
    def poll(cls, context):
        return not _scene_read_only(context) and builder.active_softbox(context) is not None

    def execute(self, context):
        obj = bpy.data.objects.get(str(self.light)) if self.light else None
        if obj is None or not obj.get(core.KEY_SOFTBOX):
            obj = builder.active_softbox(context)
        if obj is None:
            self.report({"ERROR"}, "Select a Softbox first")
            return {"CANCELLED"}
        try:
            builder.set_softbox_control(
                obj, str(self.key), value=float(self.value), choice=str(self.choice)
            )
        except (KeyError, ValueError, TypeError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        redraw_areas(context)
        return {"FINISHED"}


class PLINTH_OT_lightmix_set_gain(bpy.types.Operator):
    """Set the LightMix compositor gain (EV delta) of one light group."""

    bl_idname = "plinth.lightmix_set_gain"
    bl_label = "Set LightMix Gain"
    bl_description = "Scale one light group in the LightMix compositor tree"
    bl_options = {"REGISTER", "UNDO"}

    group: bpy.props.StringProperty(name="Group", default="")  # type: ignore[valid-type]
    ev_delta: bpy.props.FloatProperty(name="EV delta", default=0.0)  # type: ignore[valid-type]

    def execute(self, context):
        scene = context.scene
        group = core.sanitize_group_name(str(self.group))
        if group not in builder.light_group_names(scene):
            self.report({"ERROR"}, f"No light group {group!r}")
            return {"CANCELLED"}
        builder.set_lightmix_gains(scene, {group: core.remix_gain(float(self.ev_delta))})
        redraw_areas(context)
        return {"FINISHED"}


class PLINTH_OT_scene_set_control(bpy.types.Operator):
    """Change Exposure (EV), white balance (Kelvin) or the view transform."""

    bl_idname = "plinth.scene_set_control"
    bl_label = "Set Scene Control"
    bl_description = "Change exposure, white balance or the view transform"
    bl_options = {"REGISTER", "UNDO"}

    key: bpy.props.StringProperty(name="Control", default="exposure")  # type: ignore[valid-type]
    value: bpy.props.FloatProperty(name="Value", default=0.0)  # type: ignore[valid-type]
    choice: bpy.props.StringProperty(name="Choice", default="")  # type: ignore[valid-type]

    def execute(self, context):
        try:
            handled = builder.apply_inspector_key(
                context, str(self.key), value=float(self.value), choice=str(self.choice)
            )
        except (KeyError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        if not handled:
            self.report({"ERROR"}, f"Unknown control {self.key!r}")
            return {"CANCELLED"}
        redraw_areas(context)
        return {"FINISHED"}


class PLINTH_OT_ground_set_control(bpy.types.Operator):
    """Change one Ground setting (shadows, shadow strength, reflections, colour...)."""

    bl_idname = "plinth.ground_set_control"
    bl_label = "Set Ground Control"
    bl_description = "Change the Ground plane shadows, reflections, colour or transparency"
    bl_options = {"REGISTER", "UNDO"}

    key: bpy.props.StringProperty(name="Control", default="shadow_strength")  # type: ignore[valid-type]
    value: bpy.props.FloatProperty(name="Value", default=0.0)  # type: ignore[valid-type]
    choice: bpy.props.StringProperty(name="Choice", default="")  # type: ignore[valid-type]

    def execute(self, context):
        try:
            builder.set_ground_control(
                context.scene, str(self.key), value=float(self.value), choice=str(self.choice)
            )
        except (KeyError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        redraw_areas(context)
        return {"FINISHED"}


class PLINTH_OT_place_highlight(bpy.types.Operator):
    """Click the model to move the active Softbox so a highlight lands there.

    Alt+click places the Softbox along the surface normal ("Illuminate here",
    diffuse mode). Drag to slide the highlight live. Uses the interpolated
    smooth/custom split normal at the raycast hit, not the face normal.
    """

    bl_idname = "plinth.place_highlight"
    bl_label = "Place Highlight"
    bl_description = (
        "Click the model to place the active Softbox so a highlight appears there; "
        "Alt+click to illuminate the point; drag to slide"
    )
    bl_options = {"REGISTER", "UNDO"}

    x: bpy.props.FloatProperty(name="X", default=-1.0)  # type: ignore[valid-type]
    y: bpy.props.FloatProperty(name="Y", default=-1.0)  # type: ignore[valid-type]
    illuminate: bpy.props.BoolProperty(name="Illuminate", default=False)  # type: ignore[valid-type]

    @classmethod
    def poll(cls, context):
        return not _scene_read_only(context)

    def _place(self, context, x, y, illuminate=False) -> bool:
        result = builder.place_highlight_at(context, x, y, illuminate=illuminate)
        if result is None:
            return False
        mode = "Illuminate" if result["illuminate"] else "Highlight"
        self.report(
            {"INFO"},
            f"{mode} placed {result['light']} at {result['object']} "
            f"({result['distance'] * 1000.0:.0f} mm)",
        )
        redraw_areas(context)
        return True

    def invoke(self, context, event):
        if builder.active_softbox(context) is None:
            self.report({"ERROR"}, "Apply a studio preset before placing a highlight")
            return {"CANCELLED"}
        if builder.view3d_under_pointer(context) is None or event is None:
            return self.execute(context)
        if getattr(event, "type", "") != "LEFTMOUSE" or getattr(event, "value", "") != "PRESS":
            self.report({"INFO"}, "Place Highlight: click on the model")
            return {"CANCELLED"}
        self._drag = (float(event.mouse_x), float(event.mouse_y))
        self._illuminate = bool(getattr(event, "alt", False))
        self._place(context, event.mouse_x, event.mouse_y, self._illuminate)
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        if event.type == "MOUSEMOVE":
            self._place(context, event.mouse_x, event.mouse_y, self._illuminate)
            return {"RUNNING_MODAL"}
        if event.type == "LEFTMOUSE" and event.value == "RELEASE":
            self._place(context, event.mouse_x, event.mouse_y, self._illuminate)
            return {"FINISHED"}
        if event.type in {"RIGHTMOUSE", "ESC"} and event.value == "PRESS":
            return {"CANCELLED"}
        return {"PASS_THROUGH"}

    def execute(self, context):
        if builder.active_softbox(context) is None:
            self.report({"INFO"}, "Apply a studio preset before placing a highlight")
            return {"FINISHED"}
        if self.x >= 0.0 and self.y >= 0.0:
            if self._place(context, float(self.x), float(self.y), bool(self.illuminate)):
                return {"FINISHED"}
            self.report({"INFO"}, "Place Highlight: click on the model")
            return {"CANCELLED"}
        if builder.view3d_under_pointer(context) is None:
            self.report({"INFO"}, "Place Highlight: click the model in the 3D Viewport")
            return {"FINISHED"}
        self.report({"INFO"}, "Place Highlight: click on the model")
        return {"CANCELLED"}


def _picked_softbox(context):
    """The active or selected Softbox, never the rig's fallback Softbox."""
    try:
        obj = context.view_layer.objects.active
    except Exception:  # noqa: BLE001
        obj = None
    if obj is not None and obj.get(core.KEY_SOFTBOX) and obj.select_get():
        return obj
    try:
        selected = [item for item in context.selected_objects if item.get(core.KEY_SOFTBOX)]
    except Exception:  # noqa: BLE001
        selected = []
    return selected[0] if selected else None


class _LightScrollBase:
    """Shared execute for the scroll-wheel Softbox adjusters."""

    _direction = 1
    _size = False

    @classmethod
    def poll(cls, context):
        # Only a Softbox the user picked takes the wheel; otherwise the wheel stays Blender's
        # zoom (active_softbox falls back to the rig's first Softbox, which hijacked zoom).
        return not _scene_read_only(context) and _picked_softbox(context) is not None

    def execute(self, context):
        obj = _picked_softbox(context)
        if obj is None:
            return {"CANCELLED"}
        step = 1.0 if self._direction >= 0 else -1.0
        if self._size:
            current_mm = float(obj.data.size) * 1000.0
            new_mm = current_mm * (1.1 if step > 0 else 1.0 / 1.1)
            builder.set_softbox_control(
                obj, "size", value=max(core.SIZE_MM_MIN, min(core.SIZE_MM_MAX, new_mm))
            )
        else:
            ev = builder.softbox_ev(obj) + 0.1 * step
            builder.set_softbox_control(obj, "ev", value=core.clamp_ev(ev))
        redraw_areas(context)
        return {"FINISHED"}


class PLINTH_OT_light_scroll_up(_LightScrollBase, bpy.types.Operator):
    """Wheel up: brighten the selected Softbox by 0.1 EV."""

    bl_idname = "plinth.light_scroll_up"
    bl_label = "Brighten Softbox"
    bl_description = "Scroll to brighten the selected Softbox (0.1 EV)"
    bl_options = {"REGISTER", "UNDO"}
    _direction = 1


class PLINTH_OT_light_scroll_down(_LightScrollBase, bpy.types.Operator):
    """Wheel down: dim the selected Softbox by 0.1 EV."""

    bl_idname = "plinth.light_scroll_down"
    bl_label = "Dim Softbox"
    bl_description = "Scroll to dim the selected Softbox (0.1 EV)"
    bl_options = {"REGISTER", "UNDO"}
    _direction = -1


class PLINTH_OT_light_scroll_size_up(_LightScrollBase, bpy.types.Operator):
    """Ctrl + wheel up: enlarge the selected Softbox."""

    bl_idname = "plinth.light_scroll_size_up"
    bl_label = "Enlarge Softbox"
    bl_description = "Ctrl+scroll to enlarge the selected Softbox"
    bl_options = {"REGISTER", "UNDO"}
    _direction = 1
    _size = True


class PLINTH_OT_light_scroll_size_down(_LightScrollBase, bpy.types.Operator):
    """Ctrl + wheel down: shrink the selected Softbox."""

    bl_idname = "plinth.light_scroll_size_down"
    bl_label = "Shrink Softbox"
    bl_description = "Ctrl+scroll to shrink the selected Softbox"
    bl_options = {"REGISTER", "UNDO"}
    _direction = -1
    _size = True


lighting_operator_classes: tuple[type[Any], ...] = (
    PLINTH_OT_apply_studio_preset,
    PLINTH_OT_light_set_control,
    PLINTH_OT_lightmix_set_gain,
    PLINTH_OT_scene_set_control,
    PLINTH_OT_ground_set_control,
    PLINTH_OT_place_highlight,
    PLINTH_OT_light_scroll_up,
    PLINTH_OT_light_scroll_down,
    PLINTH_OT_light_scroll_size_up,
    PLINTH_OT_light_scroll_size_down,
)


def register() -> None:
    """Register the bundled Lighting asset library and the Softbox Gizmos."""
    builder.ensure_asset_library()
    lighting_gizmo.register()


def unregister() -> None:
    """Remove the Softbox Gizmos (the asset library stays in preferences)."""
    lighting_gizmo.unregister()
