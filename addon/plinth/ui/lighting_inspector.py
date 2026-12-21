# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Inspector models for the Lights (Softbox + LightMix) and Scene / Output sections."""

from __future__ import annotations

import math

import bpy

from ..core import inspector as inspector_core
from ..core import lighting as core
from ..core import studio as studio_core
from . import icons
from . import lighting_builder as builder

GROUND_COLOUR_CHOICES: tuple[tuple[str, str], ...] = (
    ("FFFFFF", "White"),
    ("D9D9D9", "Light grey"),
    ("808080", "Mid grey"),
    ("3A3A3A", "Charcoal"),
    ("101418", "Studio black"),
)
LIGHTING_KEY_PREFIXES = ("light:", "ground:", "backdrop:")
LIGHTING_SCENE_KEYS = {"exposure", "white_balance_kelvin", "view_transform"}


def is_lighting_control(item) -> bool:
    """True when an Inspector item belongs to Stage 05 (Lights or Scene / Output)."""
    control = getattr(item, "control", None)
    if control is None:
        return False
    return is_lighting_key(str(control.key))


def is_lighting_key(key: str) -> bool:
    return key.startswith(LIGHTING_KEY_PREFIXES) or key in LIGHTING_SCENE_KEYS


def _slider(key, label, value, minimum, maximum, step, text):
    return inspector_core.InspectorControl(
        key=key,
        label=label,
        kind=inspector_core.CONTROL_SLIDER,
        value=float(value),
        text=text,
        minimum=float(minimum),
        maximum=float(maximum),
        step=float(step),
    )


def _toggle(key, label, on):
    return inspector_core.InspectorControl(
        key=key,
        label=label,
        kind=inspector_core.CONTROL_TOGGLE,
        value=bool(on),
        text="On" if on else "Off",
    )


def _lightmix_controls(scene, active_key: str | None) -> list[inspector_core.InspectorControl]:
    controls: list[inspector_core.InspectorControl] = []
    for obj in builder.softbox_objects(scene):
        label = str(obj.get(core.KEY_GROUP, "") or obj.name)
        ev = builder.softbox_ev(obj)
        if obj.name != active_key:
            controls.append(
                _slider(
                    f"light:{obj.name}:ev",
                    label,
                    ev,
                    core.EV_MIN,
                    core.EV_MAX,
                    core.EV_STEP,
                    f"{ev:.2f} EV",
                )
            )
        controls.append(_toggle(f"light:{obj.name}:on", f"{label} on", not obj.hide_render))
    world = getattr(scene, "world", None)
    if world is not None and world.get(core.KEY_BACKDROP):
        backdrop_ev = float(world.get(core.KEY_BACKDROP_EV, 0.0) or 0.0)
        controls.append(
            _slider(
                "backdrop:ev",
                "Backdrop",
                backdrop_ev,
                core.EV_MIN,
                core.EV_MAX,
                core.EV_STEP,
                f"{backdrop_ev:.2f} EV",
            )
        )
        controls.append(_toggle("backdrop:on", "Backdrop on", builder.backdrop_on(scene)))
    return controls


def _softbox_model(context, obj) -> inspector_core.InspectorModel:
    scene = context.scene
    heading = studio_core.inspector_heading(obj.name, "LIGHT")
    light = obj.data
    name = obj.name
    size_mm = float(light.size) * 1000.0
    kelvin = (
        float(light.temperature)
        if getattr(light, "use_temperature", False)
        else core.TEMPERATURE_DEFAULT
    )
    spread_deg = math.degrees(float(getattr(light, "spread", math.radians(120.0))))
    ev = builder.softbox_ev(obj)
    controls: list[inspector_core.InspectorControl] = [
        _slider(
            f"light:{name}:ev",
            "Brightness",
            ev,
            core.EV_MIN,
            core.EV_MAX,
            core.EV_STEP,
            f"{ev:.2f} EV",
        ),
        _slider(
            f"light:{name}:size",
            "Size",
            size_mm,
            core.SIZE_MM_MIN,
            core.SIZE_MM_MAX,
            5.0,
            f"{size_mm:.0f} mm",
        ),
        _slider(
            f"light:{name}:kelvin",
            "Kelvin",
            kelvin,
            core.TEMPERATURE_MIN,
            core.TEMPERATURE_MAX,
            core.TEMPERATURE_STEP,
            f"{kelvin:.0f} K",
        ),
        _slider(
            f"light:{name}:spread",
            "Spread",
            spread_deg,
            core.SPREAD_MIN,
            core.SPREAD_MAX,
            1.0,
            f"{spread_deg:.0f}\u00b0",
        ),
        _toggle(f"light:{name}:reflections_only", "Reflections only", not obj.visible_camera),
    ]
    controls.extend(_lightmix_controls(scene, name))
    return inspector_core.InspectorModel(
        object_heading=heading,
        section="Lights",
        controls=tuple(controls),
    )


def _scene_model(context) -> inspector_core.InspectorModel:
    scene = context.scene
    view = scene.view_settings
    controls: list[inspector_core.InspectorControl] = []
    exposure = float(view.exposure)
    controls.append(
        _slider(
            "exposure",
            "Exposure",
            exposure,
            core.EXPOSURE_MIN,
            core.EXPOSURE_MAX,
            core.EXPOSURE_STEP,
            f"{exposure:+.2f} EV",
        )
    )
    white_balance = (
        float(view.white_balance_temperature)
        if getattr(view, "use_white_balance", False)
        else core.TEMPERATURE_DEFAULT
    )
    controls.append(
        _slider(
            "white_balance_kelvin",
            "White balance",
            white_balance,
            core.WHITE_BALANCE_MIN,
            core.WHITE_BALANCE_MAX,
            core.WHITE_BALANCE_STEP,
            f"{white_balance:.0f} K",
        )
    )
    transforms = core.VIEW_TRANSFORMS
    current = str(view.view_transform)
    index = transforms.index(current) if current in transforms else 0
    controls.append(
        inspector_core.InspectorControl(
            key="view_transform",
            label="View transform",
            kind=inspector_core.CONTROL_CHOICE,
            value=float(index),
            text=current,
            choices=tuple((name, name) for name in transforms),
        )
    )
    if builder.softbox_objects(scene):
        controls.extend(_lightmix_controls(scene, None))
    ground_obj = bpy.data.objects.get(builder.GROUND_OBJECT_NAME)
    if ground_obj is not None and ground_obj.get(core.KEY_GROUND):
        ground = builder.ground_spec_from_object(ground_obj)
        controls.append(_toggle("ground:shadows", "Ground shadows", ground.shadows))
        controls.append(
            _slider(
                "ground:shadow_strength",
                "Shadow strength",
                ground.shadow_strength,
                0.0,
                1.0,
                0.01,
                f"{ground.shadow_strength * 100.0:.0f} %",
            )
        )
        controls.append(
            _slider(
                "ground:reflections",
                "Ground reflections",
                ground.reflections * 100.0,
                0.0,
                100.0,
                1.0,
                f"{ground.reflections * 100.0:.0f} %",
            )
        )
        controls.append(
            _slider(
                "ground:roughness",
                "Ground roughness",
                ground.roughness,
                0.0,
                1.0,
                0.01,
                f"{ground.roughness * 100.0:.0f} %",
            )
        )
        controls.append(_toggle("ground:transparent", "Transparent ground", ground.transparent))
        controls.append(
            inspector_core.colour_row(
                "ground:colour",
                "Ground colour",
                (ground.colour[0], ground.colour[1], ground.colour[2], 1.0),
            )
        )
    return inspector_core.InspectorModel(
        object_heading="Scene",
        section="Scene / Output",
        controls=tuple(controls),
    )


def build_model(context, obj=None) -> inspector_core.InspectorModel:
    """Return the Lights model for a Softbox, the Scene / Output model otherwise."""
    if obj is not None and getattr(obj, "type", "") == "LIGHT" and obj.get(core.KEY_SOFTBOX):
        return _softbox_model(context, obj)
    if obj is not None and getattr(obj, "type", "") == "LIGHT":
        heading = studio_core.inspector_heading(obj.name, "LIGHT")
        return inspector_core.InspectorModel(
            object_heading=heading, section="Lights", note="Plain Blender light"
        )
    return _scene_model(context)


def lights_model(context) -> inspector_core.InspectorModel:
    """Return the Lights section model for the Properties panel (softbox or LightMix)."""
    try:
        obj = context.view_layer.objects.active
    except Exception:  # noqa: BLE001
        obj = None
    if obj is not None and getattr(obj, "type", "") == "LIGHT" and obj.get(core.KEY_SOFTBOX):
        return _softbox_model(context, obj)
    return inspector_core.InspectorModel(
        object_heading="Lights",
        section="Lights",
        controls=tuple(_lightmix_controls(context.scene, None)),
    )


def scene_model(context) -> inspector_core.InspectorModel:
    """Return the Scene / Output section model for the Properties panel."""
    return _scene_model(context)


# ---------------------------------------------------------------------------
# Inspector input hooks (called from finish_inspector)


def apply_key(
    context,
    key: str,
    *,
    value: float | None = None,
    choice: str = "",
) -> bool:
    """Apply one Lighting Inspector control; returns True when handled."""
    try:
        return builder.apply_inspector_key(context, key, value=value, choice=choice)
    except (KeyError, ValueError) as exc:
        message = str(exc)
        try:
            context.window_manager.popup_menu(
                lambda menu, _ctx: menu.layout.label(text=message),
                title="Lighting",
                icon=icons.icon("warning"),
            )
        except Exception:  # noqa: BLE001
            pass
        return False


def drag_slider(context, item, pointer_x: float) -> float:
    """Write the slider value for the pointer position during a drag."""
    control = item.control
    if control is None:
        return 0.0
    fraction = inspector_core.slider_fraction_at(item, pointer_x)
    value = inspector_core.slider_value(control, fraction)
    apply_key(context, control.key, value=value)
    return value


def popup_choice_menu(context, item) -> bool:
    """Open a choice dropdown (view transform) or the ground-colour palette."""
    control = item.control
    if control is None:
        return False
    if control.key == "ground:colour":

        def draw_colour(menu, _context):
            for hex_value, label in GROUND_COLOUR_CHOICES:
                operator = menu.layout.operator(
                    "plinth.ground_set_control", text=f"{label}  #{hex_value}"
                )
                operator.key = "colour"
                operator.choice = hex_value

        context.window_manager.popup_menu(
            draw_colour, title="Ground colour", icon=icons.icon("none")
        )
        return True

    def draw_choice(menu, _context):
        for key, label in control.choices:
            operator = menu.layout.operator("plinth.scene_set_control", text=label)
            operator.key = control.key
            operator.choice = str(key)

    context.window_manager.popup_menu(draw_choice, title=control.label, icon=icons.icon("none"))
    return True


def activate_item(context, item) -> bool:
    """Perform the click action for one Lighting Inspector item."""
    control = item.control
    if control is None or control.read_only:
        return False
    if control.kind == inspector_core.CONTROL_TOGGLE:
        toggled = 0.0 if control.value else 1.0
        return apply_key(context, control.key, value=toggled)
    if control.kind in {inspector_core.CONTROL_CHOICE, inspector_core.CONTROL_COLOUR}:
        return popup_choice_menu(context, item)
    return False


def register() -> None:
    """Nothing to register: the models and hooks are wired into finish_inspector."""
    return None


def unregister() -> None:
    return None
