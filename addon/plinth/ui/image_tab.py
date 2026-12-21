# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Image tab: Tone mapping, Blender's Format panel and Region render.

Layout-spec §2.4 (Image tab, ``space.context = "OUTPUT"``, unpinned) and Step C item 4.

* **Tone mapping** draws Blender's own colour-management widgets through
  ``template_colormanaged_view_settings(scene, "view_settings")``: view transform, look,
  exposure, gamma, white balance and the curves (the same real ``scene.view_settings``
  Stage 05 writes for exposure, white balance and view transform).
* Blender's own **Format** panel (``RENDER_PT_format``) and **Output** panel stay in the
  tab through the Studio whitelist.
* **Region render** reuses the reviewed ``staging/panels/region_render/region_render.py``
  prototype bound directly to the real ``scene.render`` border settings
  (``use_border``, ``use_crop_to_border``, ``border_min/max_*``) with the Left / Top /
  Width / Height pixel readout and the review fix-up: **Draw Region** and **Clear**
  operator buttons.

No placeholder properties are stored: the panel reads and writes ``scene.render``.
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


class PLINTH_PT_image_tone(bpy.types.Panel):
    """Tone mapping: Blender's own colour-management widgets on view_settings."""

    bl_idname = "PLINTH_PT_image_tone"
    bl_label = "Tone mapping"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "output"
    bl_order = 20

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll()

    def draw(self, context: Any) -> None:
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        layout.template_colormanaged_view_settings(context.scene, "view_settings")


class PLINTH_PT_region_render(bpy.types.Panel):
    """Region render: toggle, Draw Region / Clear, Crop to region and pixel readout."""

    bl_idname = "PLINTH_PT_region_render"
    bl_label = "Region render"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "output"
    bl_order = 30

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
    PLINTH_PT_image_tone,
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
    for cls in reversed(_CLASSES):
        if cls.is_registered:
            try:
                bpy.utils.unregister_class(cls)
            except Exception:  # noqa: BLE001
                pass