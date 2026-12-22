# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Image tab Region render panel and toolbar / top-bar draw functions.

Layout spec §2.4 (Image tab), §5.4 (Region render) and Stage 01b-v3 Step C
item 4 ("Region render panel (toggle, crop, and left/top/width/height in
pixels)"), Stage 06 §5 (Render region test render).

* ``PLINTH_PT_region_render`` — Image tab (Output context, unpinned) panel:
  header toggle, Crop to region checkbox, and the Left / Top / Width / Height
  pixel readout.
* ``draw_toolbar_region(layout, context)`` — the **Region** toggle in the
  toolbar strip (3D View header replacement; runs Blender's own
  ``view3d.render_border`` modal, depressed while ``render.use_border`` is on).
* ``draw_topbar_render_menu(layout, context)`` — the **Render region only**
  item for the top bar's Render dropdown (Stage 06 test-render flow; uses
  Blender's own border crop, never a custom renderer).
* ``PLINTH_STAGING_OT_region_render`` — renders the camera border region now
  with the current Output preset.

The placeholder group ``scene.plinth_staging_region_render``
(``PLINTH_PG_staging_region_render``) proxies the real Blender render border
settings (``scene.render.use_border``, ``use_crop_to_border``,
``border_min_*`` / ``border_max_*``) and resolution, so the panel works
standalone and stays in sync when the user draws a region with
``view3d.render_border``.  The README lists every data target.  No drivers,
no colour literals, built-in icons only, native Blender widgets.
"""

from __future__ import annotations

from typing import Any

import bpy

# Readout properties in display order (Left, Top, Width, Height) and their labels.
PIXEL_READOUTS: tuple[tuple[str, str], ...] = (
    ("plinth_region_left", "Left"),
    ("plinth_region_top", "Top"),
    ("plinth_region_width", "Width"),
    ("plinth_region_height", "Height"),
)


def _scene_of(props: Any) -> Any:
    """Return the scene that owns the placeholder group."""
    scene = getattr(props, "id_data", None)
    if scene is not None and getattr(scene, "render", None) is not None:
        return scene
    return bpy.context.scene


def _region_pixels(scene: Any) -> tuple[int, int, int, int]:
    """Return ``(left, top, width, height)`` of the render border in pixels.

    Blender's ``border_min_x/y`` and ``border_max_x/y`` are normalised 0..1
    with the origin at the bottom-left; the readout uses the top-left origin
    (``top = height - border_max_y * resolution_y``).  The effective
    resolution includes ``render.resolution_percentage``.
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


# --- Placeholder proxy getters / setters -----------------------------------


def _get_region_enabled(props: Any) -> bool:
    return bool(_scene_of(props).render.use_border)


def _set_region_enabled(props: Any, value: bool) -> None:
    # Turning the toggle off clears render.use_border, which restores the full
    # frame (Stage 06); the Crop to region preference is kept for next time.
    _scene_of(props).render.use_border = bool(value)


def _get_crop(props: Any) -> bool:
    return bool(_scene_of(props).render.use_crop_to_border)


def _set_crop(props: Any, value: bool) -> None:
    _scene_of(props).render.use_crop_to_border = bool(value)


def _get_left(props: Any) -> int:
    return _region_pixels(_scene_of(props))[0]


def _get_top(props: Any) -> int:
    return _region_pixels(_scene_of(props))[1]


def _get_width(props: Any) -> int:
    return _region_pixels(_scene_of(props))[2]


def _get_height(props: Any) -> int:
    return _region_pixels(_scene_of(props))[3]


class PLINTH_PG_staging_region_render(bpy.types.PropertyGroup):
    """Placeholder values for Region render (real wiring in the README)."""

    plinth_use_region_render: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Region render",
        description="Render only the region drawn in the camera view (render.use_border)",
        get=_get_region_enabled,
        set=_set_region_enabled,
    )
    plinth_crop_to_region: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Crop to region",
        description="Crop the output image to the region (render.use_crop_to_border)",
        get=_get_crop,
        set=_set_crop,
    )
    plinth_region_left: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Left",
        description="Left edge of the render region in pixels (top-left origin)",
        get=_get_left,
        min=0,
        max=100000,
    )
    plinth_region_top: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Top",
        description="Top edge of the render region in pixels (top-left origin)",
        get=_get_top,
        min=0,
        max=100000,
    )
    plinth_region_width: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Width",
        description="Width of the render region in pixels",
        get=_get_width,
        min=0,
        max=100000,
    )
    plinth_region_height: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Height",
        description="Height of the render region in pixels",
        get=_get_height,
        min=0,
        max=100000,
    )


class PLINTH_STAGING_OT_region_render(bpy.types.Operator):
    """Render only the camera border region with the current Output preset."""

    bl_idname = "plinth_staging.region_render"
    bl_label = "Render region only"
    bl_description = (
        "Render only the region drawn in the camera view, cropped to the "
        "region (render.use_border + render.use_crop_to_border)"
    )
    bl_options = {"REGISTER"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        return bool(context.scene.render.use_border)

    def execute(self, context: Any):
        render = context.scene.render
        if not render.use_border:
            self.report({"INFO"}, "Turn on Region render first")
            return {"CANCELLED"}
        # Stage 06 test render: crop the result to the border region and render
        # now in-process with the current Output preset.
        render.use_crop_to_border = True
        bpy.ops.render.render("INVOKE_DEFAULT")
        return {"FINISHED"}


def draw_toolbar_region(layout: Any, context: Any) -> None:
    """Draw the Region toggle in the toolbar strip (3D View header draw).

    Call this from the Studio's ``VIEW3D_HT_header.draw`` replacement where
    layout spec §2.2 puts **Region**: after the Camera selector and before
    Place highlight.  It runs Blender's own ``view3d.render_border`` modal
    (drag the box in camera view); the button is depressed while
    ``render.use_border`` is on.
    """
    use_border = bool(context.scene.render.use_border)
    row = layout.row(align=True)
    row.operator(
        "view3d.render_border",
        text="Region",
        icon="BORDERMOVE",
        depress=use_border,
    )


def draw_topbar_render_menu(layout: Any, context: Any) -> None:
    """Add Plinth's items to the top bar Render dropdown (spec §2.0).

    Call from the Render dropdown menu's draw after Blender's Render item;
    the operator is disabled while the region is off.
    """
    layout.operator(
        "plinth_staging.region_render",
        text="Render region only",
        icon="RENDER_STILL",
    )


class PLINTH_PT_region_render(bpy.types.Panel):
    """Region render: header toggle, Crop to region and the pixel readout."""

    bl_idname = "PLINTH_PT_region_render"
    bl_label = "Region render"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "output"

    def draw_header(self, context: Any) -> None:
        props = context.scene.plinth_staging_region_render
        self.layout.prop(props, "plinth_use_region_render", text="")

    def draw(self, context: Any) -> None:
        layout = self.layout
        props = context.scene.plinth_staging_region_render
        enabled = bool(props.plinth_use_region_render)

        col = layout.column(align=True)
        col.use_property_split = True
        col.use_property_decorate = False
        col.active = enabled
        col.prop(props, "plinth_crop_to_region")

        readout = layout.column(align=True)
        readout.active = enabled
        for prop_name, label in PIXEL_READOUTS:
            row = readout.row()
            split = row.split(factor=0.5, align=True)
            split.label(text=label)
            split.label(text=f"{int(getattr(props, prop_name))} px")


_CLASSES: tuple[type[Any], ...] = (
    PLINTH_PG_staging_region_render,
    PLINTH_STAGING_OT_region_render,
    PLINTH_PT_region_render,
)


def register() -> None:
    for cls in _CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.plinth_staging_region_render = bpy.props.PointerProperty(  # type: ignore[attr-defined]
        type=PLINTH_PG_staging_region_render
    )


def unregister() -> None:
    if hasattr(bpy.types.Scene, "plinth_staging_region_render"):
        del bpy.types.Scene.plinth_staging_region_render  # type: ignore[attr-defined]
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
