# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Inspector model and input hooks for the Studio Camera panel (Stage 05c Part B)."""

from __future__ import annotations

from ..core import camera as core
from ..core import inspector as inspector_core
from . import camera_builder as builder

CAMERA_KEY_PREFIX = "camera:"
CAMERA_SECTION = "Camera"


def is_camera_key(key: str) -> bool:
    return str(key).startswith(CAMERA_KEY_PREFIX)


def is_camera_control(item) -> bool:
    control = getattr(item, "control", None)
    return control is not None and is_camera_key(str(control.key))


def is_camera_item(item) -> bool:
    return is_camera_control(item) or (
        getattr(item, "kind", "") == inspector_core.ITEM_BUTTON
        and is_camera_key(str(getattr(item, "key", "")))
    )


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


def _toggle(key, label, on, *, read_only=False, note=""):
    return inspector_core.InspectorControl(
        key=key,
        label=label,
        kind=inspector_core.CONTROL_TOGGLE,
        value=bool(on),
        text="On" if on else "Off",
        read_only=bool(read_only),
        note=note,
    )


def _choice(key, label, current, choices, *, text=None):
    keys = [str(item) for item, _label in choices]
    index = keys.index(str(current)) if str(current) in keys else 0
    label_text = text if text is not None else dict(choices).get(str(current), str(current))
    return inspector_core.InspectorControl(
        key=key,
        label=label,
        kind=inspector_core.CONTROL_CHOICE,
        value=float(index),
        text=str(label_text),
        choices=tuple((str(item), str(label)) for item, label in choices),
    )


def build_model(context, obj=None) -> inspector_core.InspectorModel:
    """Return the Camera Inspector model for the active camera (or ``obj``)."""
    scene = context.scene
    camera = obj if builder.is_camera(obj) else builder.panel_camera(context)
    if camera is None:
        return inspector_core.InspectorModel(
            object_heading=CAMERA_SECTION,
            section=CAMERA_SECTION,
            note="No camera in this scene",
        )
    builder.ensure_free_camera(scene, context=context)
    entries = builder.camera_list(scene, context=context)
    entry_by_name = {entry.name: entry for entry in entries}
    current_entry = entry_by_name.get(camera.name)
    current_label = (
        current_entry.label
        if current_entry is not None
        else core.camera_row_label(camera.name)
    )
    camera_choices = tuple((entry.name, entry.label) for entry in entries)
    controls: list[inspector_core.InspectorControl] = [
        _choice("camera:select", "Camera", camera.name, camera_choices, text=current_label),
        _toggle(
            "camera:locked",
            "Lock camera",
            builder.is_locked(camera),
            read_only=builder.is_free_camera(camera),
            note="Free camera can't be locked" if builder.is_free_camera(camera) else "",
        ),
    ]
    mode = builder.current_mode(camera)
    controls.append(_choice("camera:mode", "Mode", mode, core.MODE_CHOICES))
    data = camera.data
    if mode == core.MODE_SPHERICAL:
        values = builder.spherical_values(camera, scene)
        distance_mm = values["distance"] * 1000.0
        controls.append(
            _slider(
                "camera:distance",
                "Distance",
                distance_mm,
                0.1,
                100000.0,
                1.0,
                f"{distance_mm:.0f} mm",
            )
        )
        azimuth = values["azimuth"]
        controls.append(
            _slider(
                "camera:azimuth", "Azimuth", azimuth, -180.0, 180.0, 0.1, f"{azimuth:.1f}\u00b0"
            )
        )
        inclination = values["inclination"]
        minimum_inc = 0.0 if builder.stay_above_ground(camera) else -90.0
        controls.append(
            _slider(
                "camera:inclination",
                "Inclination",
                inclination,
                minimum_inc,
                90.0,
                0.1,
                f"{inclination:.1f}\u00b0",
            )
        )
        twist = values["twist"]
        controls.append(
            _slider(
                "camera:twist", "Twist", twist, -180.0, 180.0, 0.1, f"{twist:.1f}\u00b0"
            )
        )
    else:
        position = core.position_from_matrix(builder.matrix_of(camera))
        target = core.target_from_matrix(
            builder.matrix_of(camera), builder.get_distance(camera, scene)
        )
        for axis, name in enumerate(("X", "Y", "Z")):
            millimetres = position[axis] * 1000.0
            controls.append(
                _slider(
                    f"camera:position_{name.lower()}",
                    f"Position {name}",
                    millimetres,
                    -100000.0,
                    100000.0,
                    0.1,
                    f"{millimetres:.1f} mm",
                )
            )
        for axis, name in enumerate(("X", "Y", "Z")):
            millimetres = target[axis] * 1000.0
            controls.append(
                _slider(
                    f"camera:target_{name.lower()}",
                    f"Target {name}",
                    millimetres,
                    -100000.0,
                    100000.0,
                    0.1,
                    f"{millimetres:.1f} mm",
                )
            )
        controls.append(
            _toggle(
                "camera:keep_view_direction",
                "Keep view direction",
                builder.keep_view_direction(camera),
            )
        )
    controls.append(
        _toggle(
            "camera:stay_above_ground",
            "Stay above ground",
            builder.stay_above_ground(camera),
        )
    )
    controls.append(_choice("camera:view", "Standard view", "", core.VIEW_CHOICES, text="Choose"))
    lens_type = str(data.type)
    controls.append(_choice("camera:lens_type", "Lens", lens_type, core.LENS_TYPE_CHOICES))
    lens_unit = str(data.lens_unit) if str(data.lens_unit) in {
        item for item, _label in core.LENS_UNIT_CHOICES
    } else core.LENS_UNIT_MM
    controls.append(_choice("camera:lens_unit", "Lens unit", lens_unit, core.LENS_UNIT_CHOICES))
    sensor = core.sensor_effective(
        float(data.sensor_width), float(data.sensor_height), str(data.sensor_fit)
    )
    if lens_unit == core.LENS_UNIT_FOV:
        fov = builder.fov_degrees(camera)
        minimum_fov = core.fov_from_lens(core.LENS_MM_MAX, sensor)
        maximum_fov = core.fov_from_lens(core.LENS_MM_MIN, sensor)
        controls.append(
            _slider(
                "camera:fov",
                "Field of view",
                fov,
                minimum_fov,
                maximum_fov,
                0.1,
                f"{fov:.1f}\u00b0",
            )
        )
    else:
        lens = float(data.lens)
        controls.append(
            _slider(
                "camera:focal_length",
                "Focal length",
                lens,
                core.LENS_MM_MIN,
                core.LENS_MM_MAX,
                0.5,
                f"{lens:.1f} mm",
            )
        )
    controls.append(
        _slider(
            "camera:shift_x",
            "Shift X",
            float(data.shift_x),
            core.SHIFT_MIN,
            core.SHIFT_MAX,
            0.001,
            f"{float(data.shift_x):.3f}",
        )
    )
    controls.append(
        _slider(
            "camera:shift_y",
            "Shift Y",
            float(data.shift_y),
            core.SHIFT_MIN,
            core.SHIFT_MAX,
            0.001,
            f"{float(data.shift_y):.3f}",
        )
    )
    return inspector_core.InspectorModel(
        object_heading=f"Camera: {camera.name}",
        section=CAMERA_SECTION,
        controls=tuple(controls),
        action_buttons=(
            ("camera:add", "Add camera"),
            ("camera:save", "Save"),
            ("camera:reset", "Reset"),
            ("camera:delete", "Delete camera"),
        ),
        full_buttons=(("camera:level_shift", "Level and estimate vertical shift"),),
    )


def apply_key(
    context,
    key: str,
    *,
    value: float | None = None,
    choice: str = "",
) -> bool:
    """Apply one Camera Inspector control; returns True when handled."""
    try:
        return builder.apply_inspector_key(
            context, str(key), value=value, choice=str(choice)
        )
    except (KeyError, ValueError, TypeError) as exc:
        message = str(exc)
        try:
            context.window_manager.popup_menu(
                lambda menu, _ctx: menu.layout.label(text=message),
                title=CAMERA_SECTION,
                icon="ERROR",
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
    """Open a camera dropdown (camera list, mode, lens, unit, standard view)."""
    control = item.control
    if control is None:
        return False
    key = str(control.key)
    if key == "camera:select":
        entries = builder.camera_list(context.scene, context=context)
        current = getattr(context.scene, "camera", None)
        current_name = current.name if current is not None and builder.is_camera(current) else ""

        def draw_cameras(menu, _context):
            for entry in entries:
                operator = menu.layout.operator(
                    "plinth.camera_set_control",
                    text=entry.label,
                    icon="LOCKED" if entry.locked else "UNLOCKED",
                    depress=entry.name == current_name,
                )
                operator.key = "camera:select"
                operator.choice = entry.name

        context.window_manager.popup_menu(draw_cameras, title="Camera", icon="NONE")
        return True

    def draw_choice(menu, _context):
        for choice_key, label in control.choices:
            operator = menu.layout.operator(
                "plinth.camera_set_control",
                text=label,
                depress=label == control.text,
            )
            operator.key = key
            operator.choice = str(choice_key)

    context.window_manager.popup_menu(draw_choice, title=control.label, icon="NONE")
    return True


def activate_item(context, item) -> bool:
    """Perform the click action for one Camera Inspector item."""
    if getattr(item, "kind", "") == inspector_core.ITEM_BUTTON:
        if is_camera_key(str(getattr(item, "key", ""))):
            return apply_key(context, str(item.key))
        return False
    control = getattr(item, "control", None)
    if control is None or not is_camera_key(control.key):
        return False
    if control.read_only:
        return False
    if control.kind == inspector_core.CONTROL_TOGGLE:
        toggled = 0.0 if control.value else 1.0
        return apply_key(context, control.key, value=toggled)
    if control.kind == inspector_core.CONTROL_CHOICE:
        return popup_choice_menu(context, item)
    return False


def register() -> None:
    """Nothing to register: wired into finish_inspector like the Lighting inspector."""
    return None


def unregister() -> None:
    return None
