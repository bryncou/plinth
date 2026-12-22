# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Image tab: Resolution, Tone mapping, Curves, Denoise, Region render, Format / Output.

Layout-spec §2.4 (Image tab, ``space.context = "OUTPUT"``, unpinned), Step C item 4 and
Gap G7:

* **Resolution** at the very top: Blender's own ``render.resolution_x`` / ``_y`` and
  Blender's render presets menu (``RENDER_PT_format_presets``).
* **Tone mapping**: Blender's colour-management widgets on the real ``scene.view_settings``
  (view transform, look, exposure, gamma, white balance).
* **Curves** (Blender's own colour-management curve widget, collapsed by default): the
  header ``use_curve_mapping`` checkbox and ``template_curve_mapping`` on ``view_settings``.
* **Denoise** (collapsed by default): Cycles ``scene.cycles.use_denoising`` with its header
  checkbox plus the real ``denoiser`` / ``denoising_prefilter`` / ``denoising_quality``.
* **Region render**: the real ``scene.render`` border settings with Draw Region / Clear
  and the Left / Top / Width / Height px readout.
* Blender's own **Format** (``RENDER_PT_format``) and **Output** (``RENDER_PT_output``)
  panels are collapsed at the end.

No placeholder properties are stored: every control reads and writes real scene data.
"""

from __future__ import annotations

from typing import Any

import bpy

from . import icons


def _studio_poll() -> bool:
    try:
        from . import studio_shell

        return bool(studio_shell.is_studio_mode())
    except Exception:  # noqa: BLE001
        return False


# G7 order after the Plinth panels: Blender's Format then Output, collapsed at the end.
STOCK_PANEL_ORDER: tuple[tuple[str, int], ...] = (
    ("RENDER_PT_format", 50),
    ("RENDER_PT_output", 60),
)
_SAVED_STOCK: dict[str, tuple[bool, Any, bool, Any]] = {}


def ensure_panel_order() -> None:
    """Order and collapse Blender's Format / Output panels at the end in Studio."""
    if not _studio_poll():
        return
    entries: list[tuple[Any, int]] = []
    for name, order in STOCK_PANEL_ORDER:
        cls = getattr(bpy.types, name, None)
        if cls is None or not getattr(cls, "is_registered", False):
            continue
        options = set(getattr(cls, "bl_options", set()) or set())
        if getattr(cls, "bl_order", None) == order and "DEFAULT_CLOSED" in options:
            continue
        entries.append((cls, order))
    if not entries:
        return
    for cls, _order in reversed(entries):
        name = str(getattr(cls, "__name__", ""))
        if name not in _SAVED_STOCK:
            _SAVED_STOCK[name] = (
                "bl_order" in cls.__dict__,
                cls.__dict__.get("bl_order"),
                "bl_options" in cls.__dict__,
                cls.__dict__.get("bl_options"),
            )
        try:
            bpy.utils.unregister_class(cls)
        except Exception:  # noqa: BLE001
            pass
    for cls, order in entries:
        original = _SAVED_STOCK.get(str(getattr(cls, "__name__", "")))
        try:
            cls.bl_order = int(order)
            options = set(getattr(cls, "bl_options", set()) or set())
            options.add("DEFAULT_CLOSED")
            cls.bl_options = options
            bpy.utils.register_class(cls)
        except Exception:  # noqa: BLE001
            try:
                if original is not None:
                    if original[0]:
                        cls.bl_order = original[1]
                    elif "bl_order" in cls.__dict__:
                        delattr(cls, "bl_order")
                    if original[2]:
                        cls.bl_options = original[3]
                    elif "bl_options" in cls.__dict__:
                        delattr(cls, "bl_options")
                bpy.utils.register_class(cls)
            except Exception:  # noqa: BLE001
                pass


def restore_panel_options() -> None:
    """Put Blender's stock Format / Output panel options/orders back."""
    if not _SAVED_STOCK:
        return
    saved = list(_SAVED_STOCK.items())
    _SAVED_STOCK.clear()
    for name, (had_order, order, had_options, options) in saved:
        cls = getattr(bpy.types, name, None)
        if cls is None:
            continue
        was_registered = bool(getattr(cls, "is_registered", False))
        if was_registered:
            try:
                bpy.utils.unregister_class(cls)
            except Exception:  # noqa: BLE001
                pass
        try:
            if had_order:
                cls.bl_order = order
            elif "bl_order" in cls.__dict__:
                delattr(cls, "bl_order")
            if had_options:
                cls.bl_options = options
            elif "bl_options" in cls.__dict__:
                delattr(cls, "bl_options")
        except Exception:  # noqa: BLE001
            pass
        if was_registered:
            try:
                bpy.utils.register_class(cls)
            except Exception:  # noqa: BLE001
                pass


# ---------------------------------------------------------------------------
# Real render-border readout


def region_pixels(scene: Any) -> tuple[int, int, int, int]:
    """Return ``(left, top, width, height)`` of the render border in pixels.

    Blender's ``border_min_x/y`` and ``border_max_x/y`` are normalised 0..1 with the
    origin at the bottom-left; the readout uses the top-left origin
    (``top = height - border_max_y * resolution_y``). The effective resolution includes
    ``render.resolution_percentage``.
    """
    render = scene.render
    scale = float(render.resolution_percentage) / 100.0
    res_x = max(1, int(round(float(render.resolution_x) * scale)))
    res_y = max(1, int(round(float(render.resolution_y) * scale)))
    min_x = max(0.0, min(float(render.border_min_x), float(render.border_max_x)))
    max_x = min(1.0, max(float(render.border_min_x), float(render.border_max_x)))
    min_y = max(0.0, min(float(render.border_min_y), float(render.border_max_y)))
    max_y = min(1.0, max(float(render.border_min_y), float(render.border_max_y)))
    x0 = int(round(min_x * res_x))
    x1 = int(round(max_x * res_x))
    y0 = int(round(min_y * res_y))
    y1 = int(round(max_y * res_y))
    return x0, res_y - y1, max(0, x1 - x0), max(0, y1 - y0)


# ---------------------------------------------------------------------------
# Region render operators


def find_view3d(context: Any) -> tuple[Any, Any, Any] | None:
    """Return ``(window, area, region)`` of a 3D Viewport to draw the border in."""
    window = getattr(context, "window", None)
    if window is None:
        try:
            windows = list(bpy.context.window_manager.windows)
        except Exception:  # noqa: BLE001
            windows = []
        window = windows[0] if windows else None
    if window is None:
        return None
    screen = getattr(context, "screen", None) or getattr(window, "screen", None)
    if screen is None:
        return None
    for area in screen.areas:
        if area.type != "VIEW_3D":
            continue
        region = next((item for item in area.regions if item.type == "WINDOW"), None)
        if region is not None:
            return window, area, region
    return None


class PLINTH_OT_region_draw(bpy.types.Operator):
    """Draw Region: drag a render-region box in the camera view."""

    bl_idname = "plinth.region_draw"
    bl_label = "Draw Region"
    bl_description = (
        "Draw the render region in the camera view (Blender's view3d.render_border)"
    )
    bl_options = {"REGISTER"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll()

    def execute(self, context: Any):
        found = find_view3d(context)
        if found is None:
            self.report({"INFO"}, "No 3D View to draw the render region in")
            return {"CANCELLED"}
        window, area, region = found
        space = area.spaces.active
        try:
            with context.temp_override(
                window=window,
                screen=getattr(window, "screen", None) or getattr(context, "screen", None),
                area=area,
                region=region,
                space_data=space,
            ):
                return bpy.ops.view3d.render_border("INVOKE_DEFAULT")
        except Exception as exc:  # noqa: BLE001
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class PLINTH_OT_region_clear(bpy.types.Operator):
    """Clear the render region and restore the full frame."""

    bl_idname = "plinth.region_clear"
    bl_label = "Clear"
    bl_description = "Turn Region render off and reset the border to the full frame"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll()

    def execute(self, context: Any):
        render = context.scene.render
        render.use_border = False
        render.border_min_x = 0.0
        render.border_max_x = 1.0
        render.border_min_y = 0.0
        render.border_max_y = 1.0
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# Panels


class PLINTH_PT_image_resolution(bpy.types.Panel):
    """Resolution at the top: real render.resolution_x / _y and Blender's presets menu."""

    bl_idname = "PLINTH_PT_image_resolution"
    bl_label = "Resolution"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "output"
    bl_order = 0

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll()

    def draw_header_preset(self, _context: Any) -> None:
        presets = getattr(bpy.types, "RENDER_PT_format_presets", None)
        if presets is not None:
            try:
                presets.draw_panel_header(self.layout)
            except Exception:  # noqa: BLE001
                pass

    def draw(self, context: Any) -> None:
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        render = context.scene.render
        row = layout.row(align=True)
        row.prop(render, "resolution_x", text="X")
        row.prop(render, "resolution_y", text="Y")


class PLINTH_PT_image_tone(bpy.types.Panel):
    """Tone mapping: Blender's own colour-management widgets on view_settings."""

    bl_idname = "PLINTH_PT_image_tone"
    bl_label = "Tone mapping"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "output"
    bl_order = 10

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll()

    def draw(self, context: Any) -> None:
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        view = context.scene.view_settings
        col = layout.column(align=True)
        col.prop(view, "view_transform", text="View")
        col.prop(view, "look", text="Look")
        col.prop(view, "exposure")
        col.prop(view, "gamma")
        col.separator()
        col.prop(view, "use_white_balance")
        sub = col.column(align=True)
        sub.active = bool(view.use_white_balance)
        sub.prop(view, "white_balance_temperature", text="Temperature")
        sub.prop(view, "white_balance_tint", text="Tint")


class PLINTH_PT_image_curves(bpy.types.Panel):
    """Curves: Blender's own view_settings curve widget, collapsed by default."""

    bl_idname = "PLINTH_PT_image_curves"
    bl_label = "Curves"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "output"
    bl_options = {"DEFAULT_CLOSED"}
    bl_order = 20

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll()

    def draw_header(self, context: Any) -> None:
        self.layout.use_property_decorate = False
        self.layout.prop(context.scene.view_settings, "use_curve_mapping", text="")

    def draw(self, context: Any) -> None:
        layout = self.layout
        view = context.scene.view_settings
        layout.use_property_split = False
        layout.use_property_decorate = False
        layout.active = bool(view.use_curve_mapping)
        layout.template_curve_mapping(view, "curve_mapping", type="COLOR", levels=True)


class PLINTH_PT_image_denoise(bpy.types.Panel):
    """Denoise: Cycles scene.cycles.use_denoising with its header checkbox."""

    bl_idname = "PLINTH_PT_image_denoise"
    bl_label = "Denoise"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "output"
    bl_options = {"DEFAULT_CLOSED"}
    bl_order = 30

    @classmethod
    def poll(cls, context: Any) -> bool:
        scene = getattr(context, "scene", None)
        return _studio_poll() and scene is not None and hasattr(scene, "cycles")

    def draw_header(self, context: Any) -> None:
        cycles = getattr(context.scene, "cycles", None)
        if cycles is not None:
            self.layout.prop(cycles, "use_denoising", text="")

    def draw(self, context: Any) -> None:
        layout = self.layout
        cycles = getattr(context.scene, "cycles", None)
        if cycles is None:
            layout.label(text="Cycles is not available", icon=icons.INFO)
            return
        layout.use_property_split = True
        layout.use_property_decorate = False
        col = layout.column(align=True)
        col.active = bool(cycles.use_denoising)
        col.prop(cycles, "denoiser", text="Denoiser")
        col.prop(cycles, "denoising_prefilter", text="Prefilter")
        col.prop(cycles, "denoising_quality", text="Quality")


class PLINTH_PT_region_render(bpy.types.Panel):
    """Region render: toggle, Draw Region / Clear, Crop to region and pixel readout."""

    bl_idname = "PLINTH_PT_region_render"
    bl_label = "Region render"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "output"
    bl_order = 40

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll()

    def draw_header(self, context: Any) -> None:
        self.layout.use_property_decorate = False
        self.layout.prop(context.scene.render, "use_border", text="")

    def draw(self, context: Any) -> None:
        layout = self.layout
        scene = context.scene
        render = scene.render
        enabled = bool(render.use_border)

        row = layout.row(align=True)
        row.use_property_decorate = False
        row.operator("plinth.region_draw", text="Draw Region", icon=icons.REGION_DRAW)
        row.operator("plinth.region_clear", text="Clear", icon=icons.CLEAR)

        col = layout.column(align=True)
        col.use_property_split = True
        col.use_property_decorate = False
        col.active = enabled
        col.prop(render, "use_crop_to_border", text="Crop to region")

        readout = layout.column(align=True)
        readout.active = enabled
        left, top, width, height = region_pixels(scene)
        for label, value in (
            ("Left", left),
            ("Top", top),
            ("Width", width),
            ("Height", height),
        ):
            split = readout.row().split(factor=0.5, align=True)
            split.use_property_decorate = False
            split.label(text=label)
            split.label(text=f"{value} px")


_CLASSES: tuple[type[Any], ...] = (
    PLINTH_OT_region_draw,
    PLINTH_OT_region_clear,
    PLINTH_PT_image_resolution,
    PLINTH_PT_image_tone,
    PLINTH_PT_image_curves,
    PLINTH_PT_image_denoise,
    PLINTH_PT_region_render,
)


def register() -> None:
    for cls in _CLASSES:
        if not cls.is_registered:
            try:
                bpy.utils.register_class(cls)
            except Exception:  # noqa: BLE001
                pass


def unregister() -> None:
    restore_panel_options()
    for cls in reversed(_CLASSES):
        if cls.is_registered:
            try:
                bpy.utils.unregister_class(cls)
            except Exception:  # noqa: BLE001
                pass