# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""GPU/blf drawing for the Studio panels, the Finish Inspector and the HUD."""

from __future__ import annotations

import blf
import bpy
import gpu
from gpu_extras.batch import batch_for_shader

from ..core import colour as colour_core
from ..core import compat as compat_core
from ..core import inspector as inspector_core
from ..core import studio as studio_core
from . import defaults, finish_inspector, style

_FONT_ID = 0


def viewport_areas(screen) -> list:
    if screen is None:
        return []
    return [area for area in screen.areas if area.type == "VIEW_3D"]


def area_role(screen, area) -> str | None:
    """Return ``center``/``left``/``right``/``bottom`` for a Studio viewport area."""
    areas = viewport_areas(screen)
    if area is None or area not in areas:
        return None
    rects = [(item.x, item.y, item.width, item.height) for item in areas]
    if len(areas) == 4 and any(rect[2] <= 0 or rect[3] <= 0 for rect in rects):
        # Headless/background screens can have zero-sized geometry; the saved order is
        # [centre, bottom, left, right] from tools/make_startup.py.
        return (
            studio_core.ROLE_CENTER,
            studio_core.ROLE_BOTTOM,
            studio_core.ROLE_LEFT,
            studio_core.ROLE_RIGHT,
        )[areas.index(area)]
    roles = studio_core.assign_viewport_roles(rects)
    return roles[areas.index(area)]


def ui_scale(context) -> float:
    """Approximate UI scale (2 on Retina macOS, 1 on most Windows/Linux displays)."""
    try:
        screen = context.screen
        window = context.window
        width = max((area.width for area in screen.areas), default=0)
        if window is not None and window.width > 0 and width > 0:
            return max(1.0, width / float(window.width))
    except Exception:  # noqa: BLE001
        pass
    return 1.0


def _rect(x: float, y: float, width: float, height: float, color) -> None:
    shader = gpu.shader.from_builtin("UNIFORM_COLOR")
    batch = batch_for_shader(
        shader,
        "TRIS",
        {
            "pos": [
                (x, y),
                (x + width, y),
                (x + width, y + height),
                (x, y),
                (x + width, y + height),
                (x, y + height),
            ]
        },
    )
    gpu.state.blend_set("ALPHA")
    shader.bind()
    shader.uniform_float("color", color)
    batch.draw(shader)
    gpu.state.blend_set("NONE")


def _text(text: str, x: float, y: float, size: float, color) -> None:
    blf.position(_FONT_ID, x, y, 0.0)
    blf.size(_FONT_ID, size)
    blf.color(_FONT_ID, *color)
    blf.draw(_FONT_ID, text)


def _text_width(text: str, size: float) -> float:
    blf.size(_FONT_ID, size)
    return float(blf.dimensions(_FONT_ID, text)[0])


def _draw_empty_state(text: str, x: float, y: float, scale: float) -> None:
    _text(text, x, y, 12.0 * scale, style.panel_muted())


def _draw_panel_frame(width: float, height: float) -> None:
    _rect(0.0, 0.0, width, height, style.panel_background())
    _rect(0.0, height - 1.0, width, 1.0, style.panel_border())


def scene_tree_objects(scene) -> list:
    """Return every object in the scene tree, regardless of Blender object type."""
    if scene is None:
        return []
    try:
        return sorted(scene.objects, key=lambda obj: obj.name)
    except Exception:  # noqa: BLE001
        return []


def _draw_left_panel(context, width: float, height: float, scale: float) -> None:
    """Left dock: the Stage 04 Library panel (Stage 01 simple list as a fallback)."""
    try:
        from . import library_panel

        library_panel.draw_panel(context, width, height, scale)
        return
    except Exception:  # noqa: BLE001 - never break viewport drawing
        pass
    _draw_left_panel_simple(context, width, height, scale)


def _draw_left_panel_simple(context, width: float, height: float, scale: float) -> None:
    _draw_panel_frame(width, height)
    pad = 16.0 * scale
    _text("Library", pad, height - pad - 12.0 * scale, 15.0 * scale, style.panel_heading())

    tab_y = height - pad - 46.0 * scale
    tab_size = 11.0 * scale
    x = pad
    for index, label in enumerate(studio_core.LIBRARY_TABS):
        label_w = _text_width(label, tab_size)
        tab_w = label_w + 12.0 * scale
        if index == 0:
            _rect(
                x - 4.0 * scale, tab_y - 5.0 * scale, tab_w, 22.0 * scale, style.panel_tab_active()
            )
            _rect(
                x - 4.0 * scale,
                tab_y - 6.0 * scale,
                tab_w,
                2.0 * scale,
                style.panel_tab_underline(),
            )
        color = style.panel_heading() if index == 0 else style.panel_text()
        _text(label, x + 2.0 * scale, tab_y, tab_size, color)
        x += tab_w + 4.0 * scale

    content_y = tab_y - 28.0 * scale
    if content_y > pad + 60.0 * scale:
        _draw_empty_state(studio_core.EMPTY_STATE_TEXT, pad, content_y, scale)

    # Scene tree: live list of the objects in the scene.
    tree_top = min(content_y - 18.0 * scale, height * 0.42)
    _rect(pad, tree_top, width - 2.0 * pad, 1.0, style.panel_border())
    _text("Scene tree", pad, tree_top - 24.0 * scale, 13.0 * scale, style.panel_heading())
    try:
        objects = scene_tree_objects(context.scene)
    except Exception:  # noqa: BLE001
        objects = []
    y = tree_top - 46.0 * scale
    if not objects:
        _draw_empty_state(studio_core.EMPTY_STATE_TEXT, pad, y, scale)
        return
    row_h = 20.0 * scale
    active = None
    try:
        active = context.view_layer.objects.active
    except Exception:  # noqa: BLE001
        active = None
    for obj in objects:
        if y < pad:
            break
        if active is not None and obj == active:
            _rect(
                pad - 4.0 * scale,
                y - 4.0 * scale,
                width - 2.0 * pad + 8.0 * scale,
                row_h,
                style.panel_row_background(),
            )
        _text(obj.name, pad + 4.0 * scale, y, 11.0 * scale, style.panel_text())
        y -= row_h


def _fit_text(text: str, size: float, max_width: float) -> str:
    """Trim text with an ellipsis so it fits ``max_width`` pixels."""
    if max_width <= 0.0 or _text_width(text, size) <= max_width:
        return text
    trimmed = text
    while len(trimmed) > 1 and _text_width(trimmed + "\u2026", size) > max_width:
        trimmed = trimmed[:-1]
    return trimmed + "\u2026"


def _draw_inspector_item(item, height: float, scale: float) -> None:
    """Draw one laid-out Inspector row (rects are top-left pixels of the panel)."""
    x, y_top, w, h = item.rect
    y_bottom = height - y_top - h
    text_size = 11.0 * scale
    baseline = y_bottom + (h - text_size * 0.72) * 0.5
    pad = 6.0 * scale
    if item.kind == inspector_core.ITEM_NOTE:
        _text(_fit_text(item.text, text_size, w), x, baseline, text_size, style.panel_muted())
        return
    if item.kind == inspector_core.ITEM_LABEL:
        _text(
            _fit_text(item.text, 12.0 * scale, w), x, baseline, 12.0 * scale, style.panel_heading()
        )
        return
    if item.kind == inspector_core.ITEM_DISCLOSURE:
        _text(item.text, x, baseline, text_size, style.panel_heading())
        return
    if item.kind == inspector_core.ITEM_BUTTON:
        _rect(x, y_bottom, w, h, style.inspector_button())
        _rect(x, y_bottom, w, 1.0, style.inspector_button_border())
        _rect(x, y_bottom + h - 1.0, w, 1.0, style.inspector_button_border())
        _rect(x, y_bottom, 1.0, h, style.inspector_button_border())
        _rect(x + w - 1.0, y_bottom, 1.0, h, style.inspector_button_border())
        text_w = _text_width(item.text, text_size)
        _text(
            item.text, x + max(pad, (w - text_w) * 0.5), baseline, text_size, style.panel_heading()
        )
        return
    if item.kind == inspector_core.ITEM_TYPE:
        _rect(x, y_bottom, w, h, style.inspector_row_background())
        _text("Type", x + pad, baseline, text_size, style.panel_muted())
        value = _fit_text(item.text + " \u25be", text_size, w * 0.6)
        _text(
            value,
            x + w - _text_width(value, text_size) - pad,
            baseline,
            text_size,
            style.panel_heading(),
        )
        return
    if item.kind != inspector_core.ITEM_CONTROL or item.control is None:
        return
    control = item.control
    value_color = style.panel_muted() if control.read_only else style.panel_heading()
    # Row backgrounds are painted first so the label text stays visible on top.
    if control.kind == inspector_core.CONTROL_SLIDER and not control.read_only:
        _rect(x, y_bottom, w, h, style.inspector_row_background())
        fraction = inspector_core.slider_fraction(control)
        if fraction > 0.0:
            _rect(x, y_bottom, max(1.0, w * fraction), h, style.inspector_slider_fill())
    elif control.kind == inspector_core.CONTROL_CHOICE:
        _rect(x, y_bottom, w, h, style.inspector_row_background())
    label = _fit_text(control.label, text_size, w * 0.5)
    _text(label, x + pad, baseline, text_size, style.panel_text())
    if control.kind == inspector_core.CONTROL_SLIDER:
        value = _fit_text(control.text, text_size, w * 0.45)
        _text(value, x + w - _text_width(value, text_size) - pad, baseline, text_size, value_color)
        return
    if control.kind == inspector_core.CONTROL_COLOUR:
        swatch_w = 36.0 * scale
        swatch_h = max(8.0 * scale, h - 8.0 * scale)
        sx = x + w - swatch_w
        sy = y_bottom + (h - swatch_h) * 0.5
        red, green, blue = (float(component) for component in control.value[:3])
        display = (
            colour_core.linear_to_srgb(red),
            colour_core.linear_to_srgb(green),
            colour_core.linear_to_srgb(blue),
            1.0,
        )
        _rect(sx, sy, swatch_w, swatch_h, display)
        _rect(sx, sy, swatch_w, 1.0, style.inspector_swatch_border())
        _rect(sx, sy + swatch_h - 1.0, swatch_w, 1.0, style.inspector_swatch_border())
        _rect(sx, sy, 1.0, swatch_h, style.inspector_swatch_border())
        _rect(sx + swatch_w - 1.0, sy, 1.0, swatch_h, style.inspector_swatch_border())
        if not control.read_only:
            value = _fit_text(control.text, text_size, w - swatch_w - 3.0 * pad)
            _text(
                value,
                sx - _text_width(value, text_size) - pad,
                baseline,
                text_size,
                value_color,
            )
        return
    if control.kind == inspector_core.CONTROL_TOGGLE:
        box = 14.0 * scale
        bx = x + w - box
        by = y_bottom + (h - box) * 0.5
        fill = style.inspector_slider_fill() if control.value else style.inspector_row_background()
        _rect(bx, by, box, box, fill)
        _rect(bx, by, box, 1.0, style.inspector_button_border())
        _rect(bx, by + box - 1.0, box, 1.0, style.inspector_button_border())
        _rect(bx, by, 1.0, box, style.inspector_button_border())
        _rect(bx + box - 1.0, by, 1.0, box, style.inspector_button_border())
        value = _fit_text(control.text, text_size, w * 0.3)
        _text(value, bx - _text_width(value, text_size) - pad, baseline, text_size, value_color)
        return
    value = _fit_text(control.text + " \u25be", text_size, w * 0.55)
    _text(value, x + w - _text_width(value, text_size) - pad, baseline, text_size, value_color)


def _draw_right_panel(context, width: float, height: float, scale: float) -> None:
    _draw_panel_frame(width, height)
    pad = 16.0 * scale
    _text("Inspector", pad, height - pad - 12.0 * scale, 15.0 * scale, style.panel_heading())

    model = finish_inspector.build_model(context)
    heading_y = height - pad - 52.0 * scale
    _text(model.object_heading, pad, heading_y, 15.0 * scale, style.panel_heading())
    _text(model.section, pad, heading_y - 28.0 * scale, 12.0 * scale, style.panel_text())
    _rect(pad, heading_y - 42.0 * scale, width - 2.0 * pad, 1.0, style.panel_border())

    items = inspector_core.layout(model, width, height, scale)
    if not items:
        _draw_empty_state(studio_core.EMPTY_STATE_TEXT, pad, heading_y - 68.0 * scale, scale)
        return
    for item in items:
        _draw_inspector_item(item, height, scale)


def _draw_bottom_bar(context, width: float, height: float, scale: float) -> None:
    _draw_panel_frame(width, height)
    pad = 16.0 * scale
    middle = width * 0.5
    row_y = height - pad - 12.0 * scale
    for index, title in enumerate((studio_core.SHOTS_TITLE, studio_core.VARIANTS_TITLE)):
        x = pad + index * middle
        title_w = _text_width(title, 14.0 * scale)
        _text(title, x, row_y, 14.0 * scale, style.panel_heading())
        _text(">", x + title_w + 8.0 * scale, row_y, 14.0 * scale, style.panel_muted())
        # Disabled "+" button placeholder.
        button_x = x + title_w + 28.0 * scale
        button_y = row_y - 3.0 * scale
        button_w = 20.0 * scale
        button_h = 20.0 * scale
        _rect(button_x, button_y, button_w, button_h, style.panel_row_background())
        _rect(button_x, button_y, button_w, 1.0, style.disabled_border())
        _rect(button_x, button_y + button_h - 1.0, button_w, 1.0, style.disabled_border())
        _rect(button_x, button_y, 1.0, button_h, style.disabled_border())
        _rect(button_x + button_w - 1.0, button_y, 1.0, button_h, style.disabled_border())
        plus_size = 13.0 * scale
        _text("+", button_x + 7.0 * scale, button_y + 4.0 * scale, plus_size, style.disabled_text())
        if height > 70.0 * scale:
            _text(
                studio_core.EMPTY_STATE_TEXT,
                x,
                row_y - 24.0 * scale,
                11.0 * scale,
                style.panel_muted(),
            )


def _draw_hud(context, width: float, height: float, scale: float) -> None:
    """Draw the GPU/blf part of the HUD next to Blender's live viewport sample line.

    Blender 5.2 does not expose Cycles' live viewport sample counter to Python, so the Studio
    keeps the viewport's native engine-info text enabled (view name and selected-object info are
    suppressed) for ``Sample current/max`` and draws EV and device alongside it.
    """
    scene = context.scene
    ev = 0.0
    try:
        ev = float(scene.view_settings.exposure)
    except Exception:  # noqa: BLE001
        pass
    device = defaults.device_label(context, scene)
    text = studio_core.hud_status_text(ev, device)
    pad = 10.0 * scale
    text_size = 12.0 * scale
    box_w = _text_width(text, text_size) + 2.0 * pad
    box_h = 26.0 * scale
    x = 16.0 * scale
    y = height - 14.0 * scale - box_h
    _rect(x, y, box_w, box_h, style.hud_background())
    _text(text, x + pad, y + 7.0 * scale, text_size, style.hud_text())


def _draw_engine_banner(context, width: float, height: float, scale: float) -> None:
    """Draw a non-Cycles engine banner; the scene is never switched silently."""
    try:
        engine = str(context.scene.render.engine)
    except Exception:  # noqa: BLE001
        return
    if engine == "CYCLES":
        return
    text = f"Scene uses {engine}. {compat_core.SWITCH_TO_CYCLES_LABEL}"
    text_size = 12.0 * scale
    pad = 10.0 * scale
    box_w = _text_width(text, text_size) + 2.0 * pad
    box_h = 28.0 * scale
    x = (width - box_w) * 0.5
    y = height - 18.0 * scale - box_h
    _rect(x, y, box_w, box_h, style.hud_background())
    _rect(x, y, box_w, 1.0 * scale, style.panel_tab_underline())
    _text(text, x + pad, y + 8.0 * scale, text_size, style.hud_text())


def _active_task(context) -> str:
    """The Plinth task key of the active workspace (``studio`` when unknown)."""
    try:
        from . import workspaces

        return workspaces.active_task(context)
    except Exception:  # noqa: BLE001
        return studio_core.STUDIO_TASK


def _draw_left_placeholder(width: float, height: float, scale: float, title: str, text: str):
    """Draw the left dock placeholder for a task workspace without a library yet."""
    _draw_panel_frame(width, height)
    pad = 16.0 * scale
    _text(title, pad, height - pad - 12.0 * scale, 15.0 * scale, style.panel_heading())
    _rect(pad, height - pad - 42.0 * scale, width - 2.0 * pad, 1.0, style.panel_border())
    _text(text, pad, height - pad - 70.0 * scale, style.text_size(12.0), style.panel_muted())


def draw_studio_overlay() -> None:
    """SpaceView3D POST_PIXEL draw callback: docked panels and centre HUD."""
    try:
        context = bpy.context
        area = context.area
        region = context.region
        screen = context.screen
    except Exception:  # noqa: BLE001
        return
    if area is None or region is None or screen is None or region.type != "WINDOW":
        return
    if area.type != "VIEW_3D":
        return
    role = area_role(screen, area)
    if role is None:
        return
    width = float(region.width)
    height = float(region.height)
    if width <= 1.0 or height <= 1.0:
        return
    scale = ui_scale(context)
    task = _active_task(context)
    if role == studio_core.ROLE_CENTER:
        _draw_engine_banner(context, width, height, scale)
        _draw_hud(context, width, height, scale)
    elif role == studio_core.ROLE_LEFT:
        if task == "graph":
            # The left dock is the Graph workspace's small live preview: HUD only.
            _draw_hud(context, width, height, scale)
        elif task == "shots":
            _draw_left_placeholder(
                width,
                height,
                scale,
                "Shots & Output",
                studio_core.SHOTS_PLACEHOLDER,
            )
        else:
            _draw_left_panel(context, width, height, scale)
    elif role == studio_core.ROLE_RIGHT:
        if task == studio_core.STUDIO_TASK:
            _draw_right_panel(context, width, height, scale)
        # Task workspaces draw the Properties panel with Blender's own widgets
        # (properties_panel.PLINTH_PT_properties in the viewport's UI sidebar).
    elif role == studio_core.ROLE_BOTTOM:
        _draw_bottom_bar(context, width, height, scale)
