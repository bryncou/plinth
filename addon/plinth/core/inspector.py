# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure Inspector model, layout and hit-testing for the Stage 03 Finish controls.

The Studio Inspector is drawn with GPU/blf, so its layout has to be computed in Python.
This module holds the framework-free half: a model of what the Inspector shows, the row
rectangles (top-left origin, pixels, already scaled), hit-testing and slider value mapping.
``plinth.ui.finish_inspector`` builds the model from a Blender material and applies edits;
``plinth.ui.studio_draw`` paints the returned items. Unit tests cover the layout here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from . import colour as colour_core
from . import finishes as finishes_core

# Unscaled layout constants (multiplied by the UI scale in :func:`layout`).
PANEL_PAD = 16.0
HEADER_TOP = 16.0
CONTENT_TOP = 92.0
ROW_HEIGHT = 24.0
ROW_GAP = 5.0
SECTION_HEIGHT = 20.0
SECTION_GAP = 6.0
BUTTON_HEIGHT = 26.0
LABEL_WIDTH = 0.5  # fraction of the row width reserved for the label text

# Item kinds.
ITEM_LABEL = "label"
ITEM_NOTE = "note"
ITEM_TYPE = "type"
ITEM_CONTROL = "control"
ITEM_DISCLOSURE = "disclosure"
ITEM_BUTTON = "button"

# Control kinds shown in the Inspector.
CONTROL_COLOUR = "colour"
CONTROL_SLIDER = "slider"
CONTROL_TOGGLE = "toggle"
CONTROL_CHOICE = "choice"

# Non-control keys.
KEY_TYPE = "__type__"
KEY_ADVANCED = "__advanced__"
KEY_OPEN_GRAPH = "open_graph"
KEY_MAKE_UNIQUE = "make_unique"

ADVANCED_CLOSED = "Advanced \u25b8"
ADVANCED_OPEN = "Advanced \u25be"


def _clamp(value: float, minimum: float, maximum: float) -> float:
    return max(minimum, min(maximum, value))


def _number_text(value: float, control: Any) -> str:
    """Format a numeric control the way designers expect (%, °, K, plain)."""
    subtype = str(getattr(control, "subtype", "NONE") or "NONE")
    if subtype == "PERCENTAGE":
        return f"{value:.0f} %"
    if subtype == "ANGLE":
        return f"{value:.0f}\u00b0"
    if subtype == "COLOR_TEMPERATURE":
        return f"{value:.0f} K"
    maximum = float(getattr(control, "maximum", 1.0) or 1.0)
    if maximum <= 10.0:
        return f"{value:.2f}"
    return f"{value:.1f}"


def _number_step(control: Any) -> float:
    subtype = str(getattr(control, "subtype", "NONE") or "NONE")
    if subtype in {"PERCENTAGE", "ANGLE"}:
        return 1.0
    if subtype == "COLOR_TEMPERATURE":
        return 50.0
    minimum = float(getattr(control, "minimum", 0.0) or 0.0)
    maximum = float(getattr(control, "maximum", 1.0) or 1.0)
    return (maximum - minimum) / 200.0


@dataclass(frozen=True)
class InspectorControl:
    """One editable row of the Inspector (a Basic or Advanced control)."""

    key: str
    label: str
    kind: str
    value: Any
    text: str = ""
    minimum: float = 0.0
    maximum: float = 1.0
    choices: tuple[tuple[str, str], ...] = ()
    step: float = 0.0
    read_only: bool = False
    note: str = ""


@dataclass(frozen=True)
class InspectorModel:
    """Everything the right-hand Inspector shows for the active part."""

    object_heading: str
    section: str = "Finish"
    finish_name: str = ""
    has_material: bool = False
    has_finish: bool = False
    type_label: str = ""
    type_choices: tuple[tuple[str, str], ...] = ()
    controls: tuple[InspectorControl, ...] = ()
    advanced: tuple[InspectorControl, ...] = ()
    advanced_expanded: bool = False
    can_make_unique: bool = False
    note: str = ""
    open_graph: bool = False
    action_buttons: tuple[tuple[str, str], ...] = ()
    full_buttons: tuple[tuple[str, str], ...] = ()
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class InspectorItem:
    """A laid-out Inspector row: what it is and where it is (top-left pixels)."""

    kind: str
    key: str
    rect: tuple[float, float, float, float]
    text: str = ""
    control: InspectorControl | None = None

    @property
    def interactive(self) -> bool:
        if self.kind == ITEM_BUTTON:
            return True
        if self.kind in {ITEM_TYPE, ITEM_DISCLOSURE}:
            return True
        if self.kind == ITEM_CONTROL and self.control is not None:
            return not self.control.read_only
        return False

    def contains(self, x: float, y: float) -> bool:
        rx, ry, rw, rh = self.rect
        return rx <= x <= rx + rw and ry <= y <= ry + rh


def colour_row(
    key: str,
    label: str,
    linear_rgba: Any,
    *,
    read_only: bool = False,
    note: str = "",
) -> InspectorControl:
    """Build a colour control; ``text`` is the display (sRGB) hex value."""
    values = list(linear_rgba)[:3]
    display = colour_core.linear_rgba_to_hex(linear_rgba) if not (read_only and note) else note
    return InspectorControl(
        key=key,
        label=label,
        kind=CONTROL_COLOUR,
        value=(float(values[0]), float(values[1]), float(values[2])),
        text=display,
        read_only=read_only,
        note=note,
    )


def control_from_spec(
    control: Any,
    value: Any,
    *,
    read_only: bool = False,
    note: str = "",
) -> InspectorControl:
    """Build an Inspector control from a :class:`plinth.core.finishes.Control` and its value."""
    kind = control.kind
    if kind == finishes_core.KIND_COLOUR:
        return colour_row(control.key, control.label, value, read_only=read_only, note=note)
    if kind == finishes_core.KIND_TOGGLE:
        return InspectorControl(
            key=control.key,
            label=control.label,
            kind=CONTROL_TOGGLE,
            value=bool(value),
            text="On" if value else "Off",
            read_only=read_only,
            note=note,
        )
    if kind == finishes_core.KIND_CHOICE:
        choices = tuple(control.choices)
        index = int(round(float(value or 0.0)))
        index = max(0, min(len(choices) - 1, index)) if choices else 0
        label = choices[index][1] if choices else str(value)
        return InspectorControl(
            key=control.key,
            label=control.label,
            kind=CONTROL_CHOICE,
            value=float(index),
            text=label,
            choices=choices,
            read_only=read_only,
            note=note,
        )
    if kind == finishes_core.KIND_PRESET:
        choices = tuple(control.choices)
        text = dict(choices).get(str(value), finishes_core.CUSTOM_PRESET_LABEL)
        custom_choice = (finishes_core.CUSTOM_PRESET_KEY, finishes_core.CUSTOM_PRESET_LABEL)
        if str(value) == finishes_core.CUSTOM_PRESET_KEY and custom_choice not in choices:
            choices = choices + (custom_choice,)
        return InspectorControl(
            key=control.key,
            label=control.label,
            kind=CONTROL_CHOICE,
            value=str(value),
            text=text,
            choices=choices,
            read_only=read_only,
            note=note,
        )
    number = float(value)
    return InspectorControl(
        key=control.key,
        label=control.label,
        kind=CONTROL_SLIDER,
        value=number,
        text=_number_text(number, control),
        minimum=float(control.minimum),
        maximum=float(control.maximum),
        step=_number_step(control),
        read_only=read_only,
        note=note,
    )


def slider_value(control: InspectorControl, fraction: float) -> float:
    """Map a 0..1 pointer fraction across a slider row to the control value."""
    fraction = _clamp(float(fraction), 0.0, 1.0)
    value = control.minimum + fraction * (control.maximum - control.minimum)
    step = float(control.step or 0.0)
    if step > 0.0:
        steps = round((value - control.minimum) / step)
        value = control.minimum + steps * step
    decimals = 6
    return round(_clamp(value, control.minimum, control.maximum), decimals)


def slider_fraction(control: InspectorControl) -> float:
    """Return where the slider handle sits (0..1) for the control's current value."""
    span = control.maximum - control.minimum
    if span <= 0.0:
        return 0.0
    return _clamp((float(control.value) - control.minimum) / span, 0.0, 1.0)


def layout(
    model: InspectorModel,
    width: float,
    height: float,
    scale: float = 1.0,
) -> tuple[InspectorItem, ...]:
    """Lay the Inspector content out below the fixed heading area (top-left pixels)."""
    pad = PANEL_PAD * scale
    x = pad
    w = max(1.0, float(width) - 2.0 * pad)
    y = CONTENT_TOP * scale
    bottom = float(height) - pad
    items: list[InspectorItem] = []

    def add(kind: str, key: str, row_h: float, text: str = "", control=None) -> None:
        nonlocal y
        if y + row_h > bottom:
            return
        items.append(InspectorItem(kind, key, (x, y, w, row_h), text, control))
        y += row_h + ROW_GAP * scale

    if model.note:
        add(ITEM_NOTE, "", SECTION_HEIGHT * scale, model.note)
    if model.finish_name:
        add(ITEM_LABEL, "", SECTION_HEIGHT * scale, model.finish_name)
    if model.type_choices:
        add(ITEM_TYPE, KEY_TYPE, ROW_HEIGHT * scale, model.type_label)
    for control in model.controls:
        add(ITEM_CONTROL, control.key, ROW_HEIGHT * scale, control.text, control)
    if model.advanced:
        disclosure = ADVANCED_OPEN if model.advanced_expanded else ADVANCED_CLOSED
        add(ITEM_DISCLOSURE, KEY_ADVANCED, SECTION_HEIGHT * scale, disclosure)
        if model.advanced_expanded:
            for control in model.advanced:
                add(ITEM_CONTROL, control.key, ROW_HEIGHT * scale, control.text, control)
    y += SECTION_GAP * scale
    button_w = (w - ROW_GAP * scale) * 0.5
    for key, label in model.full_buttons:
        add(ITEM_BUTTON, key, BUTTON_HEIGHT * scale, label)
    pending = list(model.action_buttons)
    while len(pending) >= 2:
        (left_key, left_label) = pending.pop(0)
        (right_key, right_label) = pending.pop(0)
        if y + BUTTON_HEIGHT * scale <= bottom:
            items.append(
                InspectorItem(
                    ITEM_BUTTON, left_key, (x, y, button_w, BUTTON_HEIGHT * scale), left_label
                )
            )
            items.append(
                InspectorItem(
                    ITEM_BUTTON,
                    right_key,
                    (x + button_w + ROW_GAP * scale, y, button_w, BUTTON_HEIGHT * scale),
                    right_label,
                )
            )
            y += BUTTON_HEIGHT * scale + ROW_GAP * scale
    for key, label in pending:
        add(ITEM_BUTTON, key, BUTTON_HEIGHT * scale, label)
    if model.open_graph and model.can_make_unique:
        if y + BUTTON_HEIGHT * scale <= bottom:
            items.append(
                InspectorItem(
                    ITEM_BUTTON,
                    KEY_OPEN_GRAPH,
                    (x, y, button_w, BUTTON_HEIGHT * scale),
                    "Open graph",
                )
            )
            items.append(
                InspectorItem(
                    ITEM_BUTTON,
                    KEY_MAKE_UNIQUE,
                    (x + button_w + ROW_GAP * scale, y, button_w, BUTTON_HEIGHT * scale),
                    "Make unique",
                )
            )
            y += BUTTON_HEIGHT * scale + ROW_GAP * scale
    elif model.open_graph:
        add(ITEM_BUTTON, KEY_OPEN_GRAPH, BUTTON_HEIGHT * scale, "Open graph")
    elif model.can_make_unique:
        add(ITEM_BUTTON, KEY_MAKE_UNIQUE, BUTTON_HEIGHT * scale, "Make unique")
    return tuple(items)


def item_at(
    items: tuple[InspectorItem, ...] | list[InspectorItem], x: float, y: float
) -> InspectorItem | None:
    """Return the interactive item under ``(x, y)`` (top-left pixels), if any."""
    for item in reversed(items):
        if item.interactive and item.contains(x, y):
            return item
    return None


def slider_fraction_at(item: InspectorItem, pointer_x: float) -> float:
    """Return the 0..1 slider fraction for a pointer x inside a slider row."""
    rx, _ry, rw, _rh = item.rect
    if rw <= 0.0:
        return 0.0
    return _clamp((float(pointer_x) - rx) / rw, 0.0, 1.0)
