# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""GPU/blf drawing for the Stage 01 Studio placeholder panels and HUD."""

from __future__ import annotations

import blf
import bpy
import gpu
from gpu_extras.batch import batch_for_shader

from ..core import compat as compat_core
from ..core import studio as studio_core
from . import defaults, plinth_props, theme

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


def _scale(context) -> float:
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
    _text(text, x, y, 12.0 * scale, theme.PANEL_MUTED)


def _draw_panel_frame(width: float, height: float) -> None:
    _rect(0.0, 0.0, width, height, theme.PANEL_BACKGROUND)
    _rect(0.0, height - 1.0, width, 1.0, theme.PANEL_BORDER)


def scene_tree_objects(scene) -> list:
    """Return every object in the scene tree, regardless of Blender object type."""
    if scene is None:
        return []
    try:
        return sorted(scene.objects, key=lambda obj: obj.name)
    except Exception:  # noqa: BLE001
        return []


def _draw_left_panel(context, width: float, height: float, scale: float) -> None:
    _draw_panel_frame(width, height)
    pad = 16.0 * scale
    _text("Library", pad, height - pad - 12.0 * scale, 15.0 * scale, theme.PANEL_HEADING)

    tab_y = height - pad - 46.0 * scale
    tab_size = 11.0 * scale
    x = pad
    for index, label in enumerate(studio_core.LIBRARY_TABS):
        label_w = _text_width(label, tab_size)
        tab_w = label_w + 12.0 * scale
        if index == 0:
            _rect(x - 4.0 * scale, tab_y - 5.0 * scale, tab_w, 22.0 * scale, theme.PANEL_TAB_ACTIVE)
            _rect(
                x - 4.0 * scale,
                tab_y - 6.0 * scale,
                tab_w,
                2.0 * scale,
                theme.PANEL_TAB_UNDERLINE,
            )
        color = theme.PANEL_HEADING if index == 0 else theme.PANEL_TEXT
        _text(label, x + 2.0 * scale, tab_y, tab_size, color)
        x += tab_w + 4.0 * scale

    content_y = tab_y - 28.0 * scale
    if content_y > pad + 60.0 * scale:
        _draw_empty_state(studio_core.EMPTY_STATE_TEXT, pad, content_y, scale)

    # Scene tree: live list of the objects in the scene.
    tree_top = min(content_y - 18.0 * scale, height * 0.42)
    _rect(pad, tree_top, width - 2.0 * pad, 1.0, theme.PANEL_BORDER)
    _text("Scene tree", pad, tree_top - 24.0 * scale, 13.0 * scale, theme.PANEL_HEADING)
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
                theme.PANEL_ROW_BACKGROUND,
            )
        _text(obj.name, pad + 4.0 * scale, y, 11.0 * scale, theme.PANEL_TEXT)
        y -= row_h


def _draw_right_panel(context, width: float, height: float, scale: float) -> None:
    _draw_panel_frame(width, height)
    pad = 16.0 * scale
    _text("Inspector", pad, height - pad - 12.0 * scale, 15.0 * scale, theme.PANEL_HEADING)

    active = None
    try:
        active = context.view_layer.objects.active
    except Exception:  # noqa: BLE001
        active = None
    object_name = active.name if active is not None else None
    object_type = active.type if active is not None else None
    heading = studio_core.inspector_heading(object_name, object_type)

    heading_y = height - pad - 52.0 * scale
    _text(heading, pad, heading_y, 15.0 * scale, theme.PANEL_HEADING)
    if object_type == "MESH":
        section = "Finish"
    elif object_type == "LIGHT":
        section = "Light"
    else:
        section = "Scene / Output"
    _text(section, pad, heading_y - 28.0 * scale, 12.0 * scale, theme.PANEL_TEXT)
    _rect(pad, heading_y - 42.0 * scale, width - 2.0 * pad, 1.0, theme.PANEL_BORDER)
    detail_y = heading_y - 68.0 * scale
    if object_type == "MESH" and active is not None:
        material = None
        try:
            slots = active.material_slots
            if slots and slots[0].material is not None:
                material = slots[0].material
        except Exception:  # noqa: BLE001
            material = None
        if material is not None:
            label = plinth_props.material_finish_label(material)
            _text(label, pad, detail_y, 12.0 * scale, theme.PANEL_TEXT)
            detail_y -= 28.0 * scale
    _draw_empty_state(studio_core.EMPTY_STATE_TEXT, pad, detail_y, scale)


def _draw_bottom_bar(context, width: float, height: float, scale: float) -> None:
    _draw_panel_frame(width, height)
    pad = 16.0 * scale
    middle = width * 0.5
    row_y = height - pad - 12.0 * scale
    for index, title in enumerate((studio_core.SHOTS_TITLE, studio_core.VARIANTS_TITLE)):
        x = pad + index * middle
        title_w = _text_width(title, 14.0 * scale)
        _text(title, x, row_y, 14.0 * scale, theme.PANEL_HEADING)
        _text(">", x + title_w + 8.0 * scale, row_y, 14.0 * scale, theme.PANEL_MUTED)
        # Disabled "+" button placeholder.
        button_x = x + title_w + 28.0 * scale
        button_y = row_y - 3.0 * scale
        button_w = 20.0 * scale
        button_h = 20.0 * scale
        _rect(button_x, button_y, button_w, button_h, theme.PANEL_ROW_BACKGROUND)
        _rect(button_x, button_y, button_w, 1.0, theme.DISABLED_BORDER)
        _rect(button_x, button_y + button_h - 1.0, button_w, 1.0, theme.DISABLED_BORDER)
        _rect(button_x, button_y, 1.0, button_h, theme.DISABLED_BORDER)
        _rect(button_x + button_w - 1.0, button_y, 1.0, button_h, theme.DISABLED_BORDER)
        plus_size = 13.0 * scale
        _text("+", button_x + 7.0 * scale, button_y + 4.0 * scale, plus_size, theme.DISABLED_TEXT)
        if height > 70.0 * scale:
            _text(
                studio_core.EMPTY_STATE_TEXT,
                x,
                row_y - 24.0 * scale,
                11.0 * scale,
                theme.PANEL_MUTED,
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
    _rect(x, y, box_w, box_h, theme.HUD_BACKGROUND)
    _text(text, x + pad, y + 7.0 * scale, text_size, theme.HUD_TEXT)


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
    _rect(x, y, box_w, box_h, theme.HUD_BACKGROUND)
    _rect(x, y, box_w, 1.0 * scale, theme.PANEL_TAB_UNDERLINE)
    _text(text, x + pad, y + 8.0 * scale, text_size, theme.HUD_TEXT)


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
    scale = _scale(context)
    if role == studio_core.ROLE_CENTER:
        _draw_engine_banner(context, width, height, scale)
        _draw_hud(context, width, height, scale)
    elif role == studio_core.ROLE_LEFT:
        _draw_left_panel(context, width, height, scale)
    elif role == studio_core.ROLE_RIGHT:
        _draw_right_panel(context, width, height, scale)
    elif role == studio_core.ROLE_BOTTOM:
        _draw_bottom_bar(context, width, height, scale)
