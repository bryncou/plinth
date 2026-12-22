# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Lighting tab: Studio presets, Lights list and LightMix (layout-spec §2.4, §5.2).

Reuses the reviewed ``staging/panels/lighting/lighting.py`` prototype and binds it to the
real Stage 05 data, never placeholder properties:

* **Studio** — the six Stage 05 presets, **Apply** (``plinth.apply_studio_preset``) and
  **Place Highlight** (``plinth.place_highlight``). The dropdown mirrors the active rig's
  ``plinth_preset_id``.
* **Lights** — a UIList over the scene's light objects, one row per light with checkbox,
  object name and **Power (EV)**, plus an expandable sub-panel per light with Size (mm),
  Kelvin, Spread (°) and Reflections only. Every per-light property proxies the real
  Blender light object/data (``light.energy`` ↔ EV, ``light.size``/``size_y``,
  ``use_temperature`` + ``temperature``, ``spread``, ``visible_camera`` and
  ``plinth_light_on`` / ``hide_render`` / ``hide_viewport``).
* **LightMix** — one **Mix (EV, after render)** number field per Stage 05 light group
  (``builder.light_group_names``), reading and writing the real ``PLINTH LightMix``
  compositor tree gains through ``builder.set_lightmix_gains``.

Blender's own Light Paths panels (with the presets menu) and Sampling stay in the tab via
the Studio whitelist. Signed values (LightMix EV delta) are plain number fields, not
sliders, and every Plinth row hides the keyframe decorator.
"""

from __future__ import annotations

import json
import math
from typing import Any

import bpy

from ..core import lighting as core
from ..core import units as units_core
from . import icons
from . import lighting_builder as builder

LIGHTMIX_EV_MIN = -6.0
LIGHTMIX_EV_MAX = 6.0

PRESET_ITEMS: tuple[tuple[str, str, str], ...] = tuple(
    (preset.id, preset.name, preset.description) for preset in core.PRESETS
)
PRESET_IDS: tuple[str, ...] = tuple(item[0] for item in PRESET_ITEMS)
DEFAULT_PRESET = PRESET_IDS[0] if PRESET_IDS else ""

_SYNCING = False
_LAST_RIG_PRESET = ""


def _studio_poll() -> bool:
    try:
        from . import studio_shell

        return bool(studio_shell.is_studio_mode())
    except Exception:  # noqa: BLE001
        return False


def _scene_lights(context: Any) -> list[Any]:
    try:
        return [obj for obj in context.scene.objects if obj.type == "LIGHT"]
    except Exception:  # noqa: BLE001
        return []


def _rig_preset_id(scene: Any) -> str:
    """Return the active Stage 05 rig's ``plinth_preset_id`` (or "")."""
    if scene is None:
        return ""
    try:
        for obj in builder.softbox_objects(scene):
            value = str(obj.get(core.KEY_PRESET_ID, "") or "")
            if value in PRESET_IDS:
                return value
        for obj in scene.objects:
            value = str(obj.get(core.KEY_PRESET_ID, "") or "")
            if value in PRESET_IDS:
                return value
    except Exception:  # noqa: BLE001
        return ""
    return ""


def sync_preset(context: Any) -> None:
    """Mirror the active rig's preset id into the Studio dropdown without clobbering choices."""
    global _LAST_RIG_PRESET
    try:
        scene = context.scene
        rig = _rig_preset_id(scene)
        if rig != _LAST_RIG_PRESET:
            _LAST_RIG_PRESET = rig
            if rig in PRESET_IDS:
                ui = context.window_manager.plinth_ui
                if str(ui.lighting_preset) != rig:
                    ui.lighting_preset = rig
    except Exception:  # noqa: BLE001
        pass


def sync_lights_index(context: Any) -> None:
    """Keep the Lights list's active index on a light object."""
    try:
        ui = context.window_manager.plinth_ui
        objects = list(context.scene.objects)
        index = int(ui.lights_index)
        if 0 <= index < len(objects) and objects[index].type == "LIGHT":
            return
        for position, obj in enumerate(objects):
            if obj.type == "LIGHT":
                ui.lights_index = position
                return
    except Exception:  # noqa: BLE001
        pass


def active_light(context: Any) -> Any:
    """Return the light object selected in the Lights list (or the first light)."""
    try:
        objects = list(context.scene.objects)
        index = int(context.window_manager.plinth_ui.lights_index)
    except Exception:  # noqa: BLE001
        return None
    if 0 <= index < len(objects) and objects[index].type == "LIGHT":
        return objects[index]
    lights = [obj for obj in objects if obj.type == "LIGHT"]
    return lights[0] if lights else None


def lightmix_gains(scene: Any) -> dict[str, float]:
    """Read the real Stage 05 LightMix gains (linear, 2 ** EV delta) from the tree."""
    tree = bpy.data.node_groups.get(builder.LIGHTMIX_TREE_NAME)
    if tree is None:
        return {}
    try:
        raw = json.loads(str(tree.get("plinth_lightmix_gains", "{}")))
    except Exception:  # noqa: BLE001
        return {}
    if not isinstance(raw, dict):
        return {}
    gains: dict[str, float] = {}
    for key, value in raw.items():
        try:
            gains[str(key)] = float(value)
        except Exception:  # noqa: BLE001
            continue
    return gains


def sync_lightmix(context: Any) -> None:
    """Fill the LightMix proxy rows from ``builder.light_group_names(scene)``."""
    global _SYNCING
    if _SYNCING:
        return
    try:
        scene = context.scene
        groups = builder.light_group_names(scene)
        proxy = context.window_manager.plinth_ui.lightmix_proxy
        existing = [str(item.group) for item in proxy]
        if existing == groups:
            return
        _SYNCING = True
        try:
            proxy.clear()
            for name in groups:
                item = proxy.add()
                item.group = name
        finally:
            _SYNCING = False
    except Exception:  # noqa: BLE001
        _SYNCING = False


# ---------------------------------------------------------------------------
# Per-light proxy (reads and writes the real Blender light data)


def _light_owner(props: Any) -> Any:
    obj = getattr(props, "id_data", None)
    if obj is not None and getattr(obj, "type", "") == "LIGHT":
        return obj
    return None


def _rig_scale(obj: Any) -> float:
    try:
        scale = float(obj.get(core.KEY_RIG_SCALE, 1.0) or 1.0)
    except Exception:  # noqa: BLE001
        scale = 1.0
    return scale if scale > 0.0 else 1.0


def _get_on(props: Any) -> bool:
    obj = _light_owner(props)
    if obj is None:
        return False
    if core.KEY_LIGHT_ON in obj:
        return bool(obj.get(core.KEY_LIGHT_ON))
    return not bool(obj.hide_render)


def _set_on(props: Any, value: bool) -> None:
    obj = _light_owner(props)
    if obj is None:
        return
    on = bool(value)
    try:
        obj[core.KEY_LIGHT_ON] = on
    except Exception:  # noqa: BLE001
        pass
    obj.hide_render = not on
    obj.hide_viewport = not on


def _get_ev(props: Any) -> float:
    obj = _light_owner(props)
    if obj is None or obj.data is None:
        return 0.0
    energy = float(getattr(obj.data, "energy", 0.0) or 0.0)
    ev = core.ev_from_energy(energy, _rig_scale(obj))
    return core.clamp_ev(ev)


def _set_ev(props: Any, value: float) -> None:
    obj = _light_owner(props)
    if obj is None or obj.data is None:
        return
    obj.data.energy = core.energy_from_ev(core.clamp_ev(float(value)), _rig_scale(obj))


def _get_size_mm(props: Any) -> float:
    obj = _light_owner(props)
    if obj is None or obj.data is None:
        return 0.0
    size = float(getattr(obj.data, "size", 0.0) or 0.0)
    return core.clamp_size_mm(units_core.m_to_mm(size))


def _set_size_mm(props: Any, value: float) -> None:
    obj = _light_owner(props)
    if obj is None or obj.data is None:
        return
    light = obj.data
    size_mm = core.clamp_size_mm(float(value))
    light.size = units_core.mm_to_m(size_mm)
    if getattr(light, "shape", "") != "DISK":
        try:
            aspect = float(obj.get(core.KEY_ASPECT, 1.0) or 1.0)
        except Exception:  # noqa: BLE001
            aspect = 1.0
        light.size_y = units_core.mm_to_m(size_mm * aspect)


def _get_kelvin(props: Any) -> float:
    obj = _light_owner(props)
    if obj is None or obj.data is None:
        return core.TEMPERATURE_DEFAULT
    light = obj.data
    if bool(getattr(light, "use_temperature", False)):
        temperature = float(getattr(light, "temperature", core.TEMPERATURE_DEFAULT))
        return core.clamp_temperature(temperature)
    return core.TEMPERATURE_DEFAULT


def _set_kelvin(props: Any, value: float) -> None:
    obj = _light_owner(props)
    if obj is None or obj.data is None:
        return
    light = obj.data
    try:
        light.use_temperature = True
        light.temperature = core.clamp_temperature(float(value))
    except Exception:  # noqa: BLE001
        pass


def _get_spread_deg(props: Any) -> float:
    obj = _light_owner(props)
    if obj is None or obj.data is None:
        return 0.0
    try:
        spread = float(obj.data.spread)
    except Exception:  # noqa: BLE001
        return 0.0
    return max(core.SPREAD_MIN, min(core.SPREAD_MAX, math.degrees(spread)))


def _set_spread_deg(props: Any, value: float) -> None:
    obj = _light_owner(props)
    if obj is None or obj.data is None:
        return
    degrees = max(core.SPREAD_MIN, min(core.SPREAD_MAX, float(value)))
    try:
        obj.data.spread = core.spread_radians(degrees)
    except Exception:  # noqa: BLE001
        pass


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
    try:
        obj["plinth_reflections_only"] = on
    except Exception:  # noqa: BLE001
        pass


class PLINTH_PG_light(bpy.types.PropertyGroup):
    """Per-light controls proxying the real Blender light object and data."""

    on: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="On",
        description="Light on/off (plinth_light_on, hide_render, hide_viewport)",
        get=_get_on,
        set=_set_on,
    )
    ev: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Power (EV)",
        description="Light power in EV; stored as ordinary light power in Watts",
        min=core.EV_MIN,
        max=core.EV_MAX,
        soft_min=core.EV_MIN,
        soft_max=core.EV_MAX,
        precision=2,
        get=_get_ev,
        set=_set_ev,
    )
    size_mm: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Size (mm)",
        description="Softbox width in millimetres; stored as light.size in metres",
        min=core.SIZE_MM_MIN,
        max=core.SIZE_MM_MAX,
        soft_min=50.0,
        soft_max=2000.0,
        precision=0,
        get=_get_size_mm,
        set=_set_size_mm,
    )
    kelvin: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Kelvin",
        description="Colour temperature in Kelvin (light.use_temperature + temperature)",
        min=core.TEMPERATURE_MIN,
        max=core.TEMPERATURE_MAX,
        soft_min=1000.0,
        soft_max=12000.0,
        precision=0,
        get=_get_kelvin,
        set=_set_kelvin,
    )
    spread_deg: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Spread (\u00b0)",
        description="Softbox spread angle in degrees; stored as light.spread in radians",
        min=core.SPREAD_MIN,
        max=core.SPREAD_MAX,
        soft_min=core.SPREAD_MIN,
        soft_max=core.SPREAD_MAX,
        precision=0,
        get=_get_spread_deg,
        set=_set_spread_deg,
    )
    reflections_only: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Reflections only",
        description="Hide the light from the camera; show it only in glossy reflections",
        get=_get_reflections_only,
        set=_set_reflections_only,
    )


# ---------------------------------------------------------------------------
# LightMix proxy (reads and writes the real PLINTH LightMix compositor gains)


def _get_mix_ev(props: Any) -> float:
    try:
        scene = bpy.context.scene
    except Exception:  # noqa: BLE001
        scene = None
    gains = lightmix_gains(scene) if scene is not None else {}
    gain = gains.get(str(props.group), 1.0)
    if gain <= 0.0:
        return LIGHTMIX_EV_MIN
    ev = math.log2(max(gain, 1.0e-9))
    return max(LIGHTMIX_EV_MIN, min(LIGHTMIX_EV_MAX, ev))


def _set_mix_ev(props: Any, value: float) -> None:
    try:
        scene = bpy.context.scene
    except Exception:  # noqa: BLE001
        scene = None
    group = str(props.group)
    if scene is None or not group:
        return
    ev = max(LIGHTMIX_EV_MIN, min(LIGHTMIX_EV_MAX, float(value)))
    try:
        if group not in builder.light_group_names(scene):
            return
        builder.set_lightmix_gains(scene, {group: core.remix_gain(ev)})
    except Exception:  # noqa: BLE001
        pass


class PLINTH_PG_lightmix_item(bpy.types.PropertyGroup):
    """One LightMix row: a Stage 05 light group and its real EV delta gain."""

    group: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Group",
        description="Stage 05 light group name (Cycles light group / LightMix Gain node)",
        default="",
    )
    mix_ev: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Mix (EV, after render)",
        description="LightMix gain in EV relative to the rendered group; gain = 2 ** EV",
        min=LIGHTMIX_EV_MIN,
        max=LIGHTMIX_EV_MAX,
        soft_min=-4.0,
        soft_max=4.0,
        precision=2,
        get=_get_mix_ev,
        set=_set_mix_ev,
    )


# ---------------------------------------------------------------------------
# UIList and panels


class PLINTH_UL_lights(bpy.types.UIList):
    """UIList over ``scene.objects`` filtered to lights: checkbox, name, Power (EV)."""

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
        light_props = obj.plinth_light
        layout.use_property_decorate = False
        row = layout.row(align=True)
        row.use_property_decorate = False
        row.prop(light_props, "on", text="")
        row.label(text=obj.name)
        row.prop(light_props, "ev", text="Power (EV)", slider=True)


class PLINTH_PT_studio(bpy.types.Panel):
    """Studio: preset dropdown, Apply and Place Highlight."""

    bl_idname = "PLINTH_PT_studio"
    bl_label = "Studio"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "render"
    bl_order = 0

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll()

    def draw(self, context: Any) -> None:
        layout = self.layout
        scene = context.scene
        ui = context.window_manager.plinth_ui
        sync_preset(context)
        row = layout.row(align=True)
        row.use_property_decorate = False
        row.prop(ui, "lighting_preset", text="")
        operator = row.operator("plinth.apply_studio_preset", text="Apply", icon=icons.APPLY)
        operator.preset_id = str(ui.lighting_preset)
        row = layout.row(align=True)
        row.use_property_decorate = False
        row.operator("plinth.place_highlight", text="Place Highlight", icon=icons.PLACE_HIGHLIGHT)
        if not builder.softbox_objects(scene):
            layout.label(text="No studio rig yet: choose a preset and Apply", icon=icons.INFO)


class PLINTH_PT_lights(bpy.types.Panel):
    """Lights: the lights list and one expandable sub-panel per light."""

    bl_idname = "PLINTH_PT_lights"
    bl_label = "Lights"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "render"
    bl_order = 10

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll()

    def draw(self, context: Any) -> None:
        layout = self.layout
        scene = context.scene
        ui = context.window_manager.plinth_ui
        sync_lights_index(context)
        row = layout.row()
        row.template_list(
            "PLINTH_UL_lights",
            "",
            scene,
            "objects",
            ui,
            "lights_index",
            rows=3,
            maxrows=4,
        )
        lights = _scene_lights(context)
        if not lights:
            layout.label(text="No lights in this scene", icon=icons.INFO)
            return
        active = active_light(context)
        for obj in lights:
            light_props = obj.plinth_light
            header, body = layout.panel(
                f"plinth_light_{obj.name}",
                default_closed=(obj != active),
            )
            header.use_property_decorate = False
            header.label(text=obj.name, icon=icons.LIGHT_AREA)
            if body is not None:
                col = body.column(align=True)
                col.use_property_split = True
                col.use_property_decorate = False
                col.active = bool(light_props.on)
                col.prop(light_props, "size_mm", slider=True)
                col.prop(light_props, "kelvin", slider=True)
                col.prop(light_props, "spread_deg", slider=True)
                col.prop(light_props, "reflections_only")


class PLINTH_PT_lightmix(bpy.types.Panel):
    """LightMix: one Mix (EV, after render) number field per Stage 05 light group."""

    bl_idname = "PLINTH_PT_lightmix"
    bl_label = "LightMix"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "render"
    bl_order = 20

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll()

    def draw_header_preset(self, _context: Any) -> None:
        # PANELS-review: name the LightMix control so it is not confused with Power (EV).
        row = self.layout.row(align=True)
        row.use_property_decorate = False
        row.label(text="Mix (EV, after render)")

    def draw(self, context: Any) -> None:
        layout = self.layout
        sync_lightmix(context)
        proxy = context.window_manager.plinth_ui.lightmix_proxy
        if len(proxy) == 0:
            layout.label(text="No light groups", icon=icons.INFO)
            return
        col = layout.column(align=True)
        col.use_property_split = True
        col.use_property_decorate = False
        for item in proxy:
            # Signed EV delta: a plain number field, not a slider.
            col.prop(item, "mix_ev", text=item.group)


_CLASSES: tuple[type[Any], ...] = (
    PLINTH_PG_light,
    PLINTH_PG_lightmix_item,
    PLINTH_UL_lights,
    PLINTH_PT_studio,
    PLINTH_PT_lights,
    PLINTH_PT_lightmix,
)

_OBJECT_PROPERTY = "plinth_light"


def register() -> None:
    for cls in _CLASSES:
        if not cls.is_registered:
            try:
                bpy.utils.register_class(cls)
            except Exception:  # noqa: BLE001
                pass
    if not hasattr(bpy.types.Object, _OBJECT_PROPERTY):
        bpy.types.Object.plinth_light = bpy.props.PointerProperty(  # type: ignore[attr-defined]
            type=PLINTH_PG_light
        )


def unregister() -> None:
    global _LAST_RIG_PRESET
    _LAST_RIG_PRESET = ""
    if hasattr(bpy.types.Object, _OBJECT_PROPERTY):
        try:
            delattr(bpy.types.Object, _OBJECT_PROPERTY)
        except Exception:  # noqa: BLE001
            pass
    for cls in reversed(_CLASSES):
        if cls.is_registered:
            try:
                bpy.utils.unregister_class(cls)
            except Exception:  # noqa: BLE001
                pass
