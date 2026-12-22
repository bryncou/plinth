# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Lighting tab panels (layout spec §2.4, §5.2; Stage 01b-v3 Step C; Stage 05).

Prototype drop-in panels for the Plinth additions to the Lighting tab
(``bl_context = "render"``, unpinned):

* ``PLINTH_PT_studio`` — **Studio**: studio preset dropdown, **Apply** and
  **Place Highlight** (Stage 05 preset rigs and click-to-place tool).
* ``PLINTH_PT_lights`` — **Lights**: a UIList with one row per light
  ``[checkbox] name [EV slider]``, plus an expandable ``layout.panel()`` per
  light for Size (mm), Kelvin, Spread (°) and Reflections only.
* ``PLINTH_PT_lightmix`` — **LightMix**: one EV-delta slider per Stage 05
  light group (compositor gain ``2 ** EV delta`` without re-rendering).

The panel binds to the placeholder group
``scene.plinth_staging_lighting`` (``PLINTH_PG_staging_lighting``) for the
selected preset, active light row and LightMix group items, and to a per-light
proxy group ``object.plinth_staging_light``
(``PLINTH_PG_staging_light``) that reads/writes the real Blender light data
(``light.energy`` ↔ EV, ``size``/``size_y`` ↔ mm, ``use_temperature`` +
``temperature``, ``spread`` ↔ degrees, ``visible_camera`` for Reflections only,
and ``plinth_light_on`` + ``hide_render``/``hide_viewport`` for the on/off
checkbox).  Everything is native Blender light data, so stock Blender renders
the same rig with no Python.  The README lists every target.  No drivers, no
colour literals, built-in icons only, native Blender widgets.
"""

from __future__ import annotations

import math
from typing import Any

import bpy

# Stage 05 lighting model constants (addon/plinth/core/lighting.py).
EV_REFERENCE_W = 0.25
EV_MIN = 0.0
EV_MAX = 10.0
TEMPERATURE_MIN = 800.0
TEMPERATURE_MAX = 20000.0
TEMPERATURE_DEFAULT = 6500.0
SPREAD_MIN = 0.0
SPREAD_MAX = 180.0
SIZE_MM_MIN = 10.0
SIZE_MM_MAX = 3000.0
MM_PER_M = 1000.0
LIGHTMIX_EV_MIN = -6.0
LIGHTMIX_EV_MAX = 6.0

# Stage 05 studio presets (id, name, description), in the order of
# addon/plinth/core/lighting.py PRESETS.
STUDIO_PRESETS: tuple[tuple[str, str, str], ...] = (
    (
        "clean_white",
        "Clean white",
        "Bright white seamless studio: big soft key and fill with a soft shadow",
    ),
    (
        "soft_grey",
        "Soft grey",
        "Soft grey studio with a gentle key, fill and rim on a neutral sweep",
    ),
    (
        "dark_dramatic",
        "Dark dramatic",
        "Near-black studio: one strong warm key and a cool rim, deep shadows",
    ),
    (
        "gradient_sweep",
        "Gradient sweep",
        "Smooth light-to-dark gradient sweep backdrop with a warm key and cool fill",
    ),
    (
        "high_key_ecommerce",
        "High-key e-commerce",
        "Even high-key e-commerce lighting on a seamless near-white sweep",
    ),
    (
        "glossy_product",
        "Glossy product (strip lights)",
        "Near-black studio with long strip lights for crisp glossy reflections",
    ),
)


def _mm_to_m(value: float) -> float:
    return value / MM_PER_M


def _m_to_mm(value: float) -> float:
    return value * MM_PER_M


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, float(value)))


def _rig_scale(obj: Any) -> float:
    """Stage 05 rig scale stored on each Softbox (default 1.0)."""
    try:
        scale = float(obj.get("plinth_rig_scale", 1.0) or 1.0)
    except Exception:  # noqa: BLE001
        scale = 1.0
    return scale if scale > 0.0 else 1.0


def _energy_from_ev(ev: float, scale: float) -> float:
    return (2.0 ** float(ev)) * EV_REFERENCE_W * float(scale) * float(scale)


def _ev_from_energy(energy: float, scale: float) -> float:
    reference = EV_REFERENCE_W * float(scale) * float(scale)
    if reference <= 0.0:
        reference = EV_REFERENCE_W
    return math.log2(max(float(energy), 1.0e-9) / reference)


def _scene_lights(context: Any) -> list[Any]:
    return [obj for obj in context.scene.objects if obj.type == "LIGHT"]


def _active_light(context: Any) -> Any:
    """Return the light object at ``plinth_active_light`` (scene.objects index)."""
    props = context.scene.plinth_staging_lighting
    objects = list(context.scene.objects)
    try:
        index = int(props.plinth_active_light)
    except Exception:  # noqa: BLE001
        return None
    if 0 <= index < len(objects):
        obj = objects[index]
        if obj.type == "LIGHT":
            return obj
    return None


def _light_owner(props: Any) -> Any:
    """Return the LIGHT object owning a per-light placeholder group."""
    obj = getattr(props, "id_data", None)
    if obj is not None and getattr(obj, "type", "") == "LIGHT":
        return obj
    return None


# --- Per-light proxy getters / setters (native light data) ------------------


def _get_on(props: Any) -> bool:
    obj = _light_owner(props)
    if obj is None:
        return False
    if "plinth_light_on" in obj:
        return bool(obj["plinth_light_on"])
    return not bool(obj.hide_render)


def _set_on(props: Any, value: bool) -> None:
    obj = _light_owner(props)
    if obj is None:
        return
    on = bool(value)
    obj["plinth_light_on"] = on
    obj.hide_render = not on
    obj.hide_viewport = not on


def _get_ev(props: Any) -> float:
    obj = _light_owner(props)
    if obj is None or obj.data is None:
        return 0.0
    ev = _ev_from_energy(float(obj.data.energy), _rig_scale(obj))
    return _clamp(ev, EV_MIN, EV_MAX)


def _set_ev(props: Any, value: float) -> None:
    obj = _light_owner(props)
    if obj is None or obj.data is None:
        return
    ev = _clamp(float(value), EV_MIN, EV_MAX)
    obj.data.energy = _energy_from_ev(ev, _rig_scale(obj))


def _get_size_mm(props: Any) -> float:
    obj = _light_owner(props)
    if obj is None or obj.data is None:
        return 0.0
    return _clamp(_m_to_mm(float(obj.data.size)), SIZE_MM_MIN, SIZE_MM_MAX)


def _set_size_mm(props: Any, value: float) -> None:
    obj = _light_owner(props)
    if obj is None or obj.data is None:
        return
    size_mm = _clamp(float(value), SIZE_MM_MIN, SIZE_MM_MAX)
    light = obj.data
    light.size = _mm_to_m(size_mm)
    if light.shape != "DISK":
        aspect = float(obj.get("plinth_softbox_aspect", 1.0) or 1.0)
        light.size_y = _mm_to_m(size_mm * aspect)


def _get_kelvin(props: Any) -> float:
    obj = _light_owner(props)
    if obj is None or obj.data is None:
        return TEMPERATURE_DEFAULT
    light = obj.data
    if getattr(light, "use_temperature", False):
        return _clamp(float(light.temperature), TEMPERATURE_MIN, TEMPERATURE_MAX)
    return TEMPERATURE_DEFAULT


def _set_kelvin(props: Any, value: float) -> None:
    obj = _light_owner(props)
    if obj is None or obj.data is None:
        return
    light = obj.data
    light.use_temperature = True
    light.temperature = _clamp(float(value), TEMPERATURE_MIN, TEMPERATURE_MAX)


def _get_spread_deg(props: Any) -> float:
    obj = _light_owner(props)
    if obj is None or obj.data is None:
        return 0.0
    return _clamp(math.degrees(float(obj.data.spread)), SPREAD_MIN, SPREAD_MAX)


def _set_spread_deg(props: Any, value: float) -> None:
    obj = _light_owner(props)
    if obj is None or obj.data is None:
        return
    obj.data.spread = math.radians(_clamp(float(value), SPREAD_MIN, SPREAD_MAX))


def _get_reflections_only(props: Any) -> bool:
    obj = _light_owner(props)
    if obj is None:
        return False
    return not bool(obj.visible_camera)


def _set_reflections_only(props: Any, value: bool) -> None:
    obj = _light_owner(props)
    if obj is None:
        return
    on = bool(value)
    obj.visible_camera = not on
    obj.visible_glossy = True
    obj.visible_diffuse = True
    obj["plinth_reflections_only"] = on


class PLINTH_PG_staging_light(bpy.types.PropertyGroup):
    """Per-light controls: proxy the real Blender light object and data."""

    plinth_on: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="On",
        description="Light on/off (plinth_light_on, hide_render, hide_viewport)",
        get=_get_on,
        set=_set_on,
    )
    plinth_ev: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="EV",
        description="Light brightness in EV; stored as ordinary light power in Watts",
        min=EV_MIN,
        max=EV_MAX,
        soft_min=EV_MIN,
        soft_max=EV_MAX,
        precision=2,
        get=_get_ev,
        set=_set_ev,
    )
    plinth_size_mm: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Size (mm)",
        description="Softbox width in millimetres; stored as light.size in metres",
        min=SIZE_MM_MIN,
        max=SIZE_MM_MAX,
        soft_min=50.0,
        soft_max=2000.0,
        precision=0,
        get=_get_size_mm,
        set=_set_size_mm,
    )
    plinth_kelvin: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Kelvin",
        description="Colour temperature in Kelvin (light.use_temperature + temperature)",
        min=TEMPERATURE_MIN,
        max=TEMPERATURE_MAX,
        soft_min=1000.0,
        soft_max=12000.0,
        precision=0,
        get=_get_kelvin,
        set=_set_kelvin,
    )
    plinth_spread_deg: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Spread (°)",
        description="Softbox spread angle in degrees; stored as light.spread in radians",
        min=SPREAD_MIN,
        max=SPREAD_MAX,
        soft_min=SPREAD_MIN,
        soft_max=SPREAD_MAX,
        precision=0,
        get=_get_spread_deg,
        set=_set_spread_deg,
    )
    plinth_reflections_only: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Reflections only",
        description="Hide the light from the camera; show it only in glossy reflections (visible_camera)",
        get=_get_reflections_only,
        set=_set_reflections_only,
    )


class PLINTH_PG_staging_lightmix(bpy.types.PropertyGroup):
    """One LightMix row: a Stage 05 light group and its EV delta gain."""

    plinth_group: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Group",
        description="Stage 05 light group name (Cycles light group / compositor Gain node)",
        default="",
    )
    plinth_ev_delta: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="EV delta",
        description="LightMix gain in EV relative to the rendered group; gain = 2 ** EV delta",
        default=0.0,
        min=LIGHTMIX_EV_MIN,
        max=LIGHTMIX_EV_MAX,
        soft_min=-4.0,
        soft_max=4.0,
        precision=2,
    )


class PLINTH_PG_staging_lighting(bpy.types.PropertyGroup):
    """Placeholder values for the Lighting tab panels (real wiring in README)."""

    plinth_studio_preset: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Preset",
        description="Stage 05 studio preset to apply to the lighting rig",
        items=STUDIO_PRESETS,
        default="clean_white",
    )
    plinth_applied_preset: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Applied preset",
        description="Prototype record of the last applied preset (real target: plinth_preset_id on the rig)",
        default="",
    )
    plinth_active_light: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Active light",
        description="Active Lights list row: index of a light object in scene.objects",
        default=0,
        min=0,
    )
    plinth_lightmix: bpy.props.CollectionProperty(  # type: ignore[valid-type]
        type=PLINTH_PG_staging_lightmix,
    )


class PLINTH_STAGING_OT_studio_preset_apply(bpy.types.Operator):
    """Apply the selected Stage 05 studio preset to the lighting rig."""

    bl_idname = "plinth_staging.studio_preset_apply"
    bl_label = "Apply"
    bl_description = (
        "Apply the selected studio preset: replace the rig, Softboxes, backdrop and LightMix "
        "(Stage 05 plinth.apply_studio_preset)"
    )
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Any):
        props = context.scene.plinth_staging_lighting
        preset_id = str(props.plinth_studio_preset)
        try:
            result = bpy.ops.plinth.apply_studio_preset(preset_id=preset_id)
            props.plinth_applied_preset = preset_id
            return result
        except Exception:  # noqa: BLE001 - Stage 05 builder is not loaded in the prototype
            props.plinth_applied_preset = preset_id
            self.report(
                {"INFO"},
                f"Apply studio preset {preset_id} (Stage 05 rig builder not loaded in this prototype)",
            )
            return {"FINISHED"}


class PLINTH_STAGING_OT_place_highlight(bpy.types.Operator):
    """Click the model to place the active light's highlight (Stage 05 tool)."""

    bl_idname = "plinth_staging.place_highlight"
    bl_label = "Place Highlight"
    bl_description = (
        "Click the model to place the active Softbox so a highlight lands there "
        "(Stage 05 plinth.place_highlight)"
    )
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _active_light(context) is not None

    def execute(self, context: Any):
        try:
            return bpy.ops.plinth.place_highlight("INVOKE_DEFAULT")
        except Exception:  # noqa: BLE001 - Stage 05 tool is not loaded in the prototype
            self.report(
                {"INFO"},
                "Place Highlight: Stage 05 click-to-place tool not loaded in this prototype",
            )
            return {"CANCELLED"}


class PLINTH_UL_lights(bpy.types.UIList):
    """UIList over scene.objects filtered to lights: checkbox, name, EV slider."""

    bl_idname = "PLINTH_UL_lights"

    def filter_items(self, context: Any, data: Any, propname: str) -> tuple[list[int], list[int]]:
        objects = getattr(data, propname)
        flags = [
            self.bitflag_filter_item if getattr(obj, "type", "") == "LIGHT" else 0
            for obj in objects
        ]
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
        obj = item
        if getattr(obj, "type", "") != "LIGHT":
            return
        light_props = obj.plinth_staging_light
        row = layout.row(align=True)
        row.prop(light_props, "plinth_on", text="")
        row.label(text=obj.name)
        row.prop(light_props, "plinth_ev", text="EV", slider=True)


class PLINTH_PT_studio(bpy.types.Panel):
    """Studio: preset dropdown, Apply, Place Highlight."""

    bl_idname = "PLINTH_PT_studio"
    bl_label = "Studio"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "render"

    def draw(self, context: Any) -> None:
        layout = self.layout
        props = context.scene.plinth_staging_lighting

        row = layout.row(align=True)
        row.prop(props, "plinth_studio_preset", text="")
        row.operator(
            "plinth_staging.studio_preset_apply",
            text="Apply",
            icon="CHECKMARK",
        )

        row = layout.row(align=True)
        row.operator(
            "plinth_staging.place_highlight",
            text="Place Highlight",
            icon="LIGHT",
        )


class PLINTH_PT_lights(bpy.types.Panel):
    """Lights: UIList of lights and an expandable layout.panel per light."""

    bl_idname = "PLINTH_PT_lights"
    bl_label = "Lights"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "render"

    def draw(self, context: Any) -> None:
        layout = self.layout
        scene = context.scene
        props = scene.plinth_staging_lighting

        row = layout.row()
        row.template_list(
            "PLINTH_UL_lights",
            "",
            scene,
            "objects",
            props,
            "plinth_active_light",
            rows=3,
            maxrows=4,
        )

        lights = _scene_lights(context)
        if not lights:
            layout.label(text="No lights in this scene", icon="INFO")
            return
        active = _active_light(context)
        for obj in lights:
            light_props = obj.plinth_staging_light
            header, body = layout.panel(
                f"plinth_light_{obj.name}",
                default_closed=(obj != active),
            )
            header.label(text=obj.name, icon="LIGHT_AREA")
            if body is not None:
                col = body.column(align=True)
                col.use_property_split = True
                col.use_property_decorate = False
                col.active = bool(light_props.plinth_on)
                col.prop(light_props, "plinth_size_mm", slider=True)
                col.prop(light_props, "plinth_kelvin", slider=True)
                col.prop(light_props, "plinth_spread_deg", slider=True)
                col.prop(light_props, "plinth_reflections_only")


class PLINTH_PT_lightmix(bpy.types.Panel):
    """LightMix: one EV-delta gain slider per Stage 05 light group."""

    bl_idname = "PLINTH_PT_lightmix"
    bl_label = "LightMix"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "render"

    def draw(self, context: Any) -> None:
        layout = self.layout
        props = context.scene.plinth_staging_lighting
        if not props.plinth_lightmix:
            layout.label(text="No light groups", icon="INFO")
            return
        col = layout.column(align=True)
        col.use_property_split = True
        col.use_property_decorate = False
        for item in props.plinth_lightmix:
            col.prop(
                item,
                "plinth_ev_delta",
                text=f"{item.plinth_group} (EV)",
                slider=True,
            )


_CLASSES: tuple[type[Any], ...] = (
    PLINTH_PG_staging_lightmix,
    PLINTH_PG_staging_light,
    PLINTH_PG_staging_lighting,
    PLINTH_STAGING_OT_studio_preset_apply,
    PLINTH_STAGING_OT_place_highlight,
    PLINTH_UL_lights,
    PLINTH_PT_studio,
    PLINTH_PT_lights,
    PLINTH_PT_lightmix,
)


def register() -> None:
    for cls in _CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.plinth_staging_lighting = bpy.props.PointerProperty(  # type: ignore[attr-defined]
        type=PLINTH_PG_staging_lighting
    )
    bpy.types.Object.plinth_staging_light = bpy.props.PointerProperty(  # type: ignore[attr-defined]
        type=PLINTH_PG_staging_light
    )


def unregister() -> None:
    if hasattr(bpy.types.Object, "plinth_staging_light"):
        del bpy.types.Object.plinth_staging_light  # type: ignore[attr-defined]
    if hasattr(bpy.types.Scene, "plinth_staging_lighting"):
        del bpy.types.Scene.plinth_staging_lighting  # type: ignore[attr-defined]
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
