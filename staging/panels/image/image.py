# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Image tab panels (layout spec §2.4, §5.4; Stage 05b requirement 5).

Prototype drop-in panels for the Plinth additions to Blender's Output tab:

* ``PLINTH_PT_image_curve`` — the five curve shortcut sliders (Shadows,
  Midtones, Lights, Whites, Highlights) and their Reset button above Blender's
  own curve widget (``template_curve_mapping`` on ``view_settings``), plus the
  Response curve choice.
* ``PLINTH_PT_image`` — the **Plinth Image** header, which carries the
  "Shows in renders" note, followed by one KeyShot-style section panel per
  compositor control, each with an on/off checkbox in its header:
  Contrast, Saturation, Vibrance, Denoise blend and Bloom (Intensity, Radius,
  Threshold).

All controls bind to the placeholder group ``scene.plinth_staging_image``
(``PLINTH_PG_staging_image``) so the UI works standalone.  The curve widget is
the one exception: ``CurveMapping`` cannot be a pointer on a PropertyGroup, so
the placeholder curve is the real ``scene.view_settings.curve_mapping`` that the
drop-in will drive too.  The README lists the real Blender data target for
every property and the "Shows in renders" viewport caveat.  No drivers, no
colour literals used as styling, built-in icons only, native Blender widgets.
"""

from __future__ import annotations

from typing import Any

import bpy

RESPONSE_LINEAR = "LINEAR"
RESPONSE_LOW_CONTRAST = "LOW_CONTRAST"
RESPONSE_HIGH_CONTRAST = "HIGH_CONTRAST"

_RESPONSE_ITEMS = (
    (
        RESPONSE_LINEAR,
        "Linear",
        "Use the view transform's default response (AgX look None); no contrast curve preset",
    ),
    (
        RESPONSE_LOW_CONTRAST,
        "Low contrast",
        "Use the low-contrast look on AgX, or the low-contrast curve preset otherwise",
    ),
    (
        RESPONSE_HIGH_CONTRAST,
        "High contrast",
        "Use the high-contrast look on AgX, or the high-contrast curve preset otherwise",
    ),
)

# The five fixed points on the composite curve (curves[3]) that the shortcut
# sliders move.  The x positions split the tone range into shadow, midtone,
# light, white and highlight zones; only y changes.
CURVE_POINTS: tuple[tuple[str, float], ...] = (
    ("plinth_curve_shadows", 0.10),
    ("plinth_curve_midtones", 0.30),
    ("plinth_curve_lights", 0.50),
    ("plinth_curve_whites", 0.70),
    ("plinth_curve_highlights", 0.90),
)

# A shortcut of +100% moves its point half the curve height up, -100% half down.
_CURVE_TRAVEL = 0.5


def _rebuild_curve_shortcuts(props: Any, context: Any) -> None:
    """Move the five fixed points on ``view_settings.curve_mapping``.

    Uses an update callback instead of drivers so the render never depends on
    Python (Stage 01c rule, layout spec §0 rule 5).  Any interior points the
    user added by hand are replaced by the five fixed points; the two endpoints
    stay where they are.
    """
    scene = getattr(context, "scene", None)
    if scene is None:
        return
    view = scene.view_settings
    mapping = view.curve_mapping
    curve = mapping.curves[3]  # 0=R, 1=G, 2=B, 3=combined curve
    # Removing a point invalidates the other references into the array, so
    # remove by index (always the first interior point) until only the two
    # endpoints are left.
    while len(curve.points) > 2:
        curve.points.remove(curve.points[1])
    for prop_name, x in CURVE_POINTS:
        value = float(getattr(props, prop_name))
        y = min(1.0, max(0.0, x + value / 100.0 * _CURVE_TRAVEL))
        curve.points.new(x, y)
    mapping.update()
    if not view.use_curve_mapping and any(
        abs(float(getattr(props, prop_name))) > 1e-6 for prop_name, _x in CURVE_POINTS
    ):
        # KeyShot's shortcut sliders imply "curves on"; do it once, without a
        # second update loop.
        view.use_curve_mapping = True


def _update_curve_shortcuts(self: Any, context: Any) -> None:
    _rebuild_curve_shortcuts(self, context)


class PLINTH_PG_staging_image(bpy.types.PropertyGroup):
    """Placeholder values for the Image tab (real wiring in the README)."""

    # --- Curve shortcuts ---------------------------------------------------
    plinth_curve_shadows: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Shadows",
        description="Move the curve's shadow point (10% tone) up or down",
        default=0.0,
        min=-100.0,
        max=100.0,
        soft_min=-100.0,
        soft_max=100.0,
        precision=0,
        subtype="PERCENTAGE",
        update=_update_curve_shortcuts,
    )
    plinth_curve_midtones: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Midtones",
        description="Move the curve's dark-midtone point (30% tone) up or down",
        default=0.0,
        min=-100.0,
        max=100.0,
        soft_min=-100.0,
        soft_max=100.0,
        precision=0,
        subtype="PERCENTAGE",
        update=_update_curve_shortcuts,
    )
    plinth_curve_lights: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Lights",
        description="Move the curve's light-midtone point (50% tone) up or down",
        default=0.0,
        min=-100.0,
        max=100.0,
        soft_min=-100.0,
        soft_max=100.0,
        precision=0,
        subtype="PERCENTAGE",
        update=_update_curve_shortcuts,
    )
    plinth_curve_whites: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Whites",
        description="Move the curve's white point (70% tone) up or down",
        default=0.0,
        min=-100.0,
        max=100.0,
        soft_min=-100.0,
        soft_max=100.0,
        precision=0,
        subtype="PERCENTAGE",
        update=_update_curve_shortcuts,
    )
    plinth_curve_highlights: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Highlights",
        description="Move the curve's highlight point (90% tone) up or down",
        default=0.0,
        min=-100.0,
        max=100.0,
        soft_min=-100.0,
        soft_max=100.0,
        precision=0,
        subtype="PERCENTAGE",
        update=_update_curve_shortcuts,
    )

    # --- Response curve -----------------------------------------------------
    plinth_response_curve: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Response",
        description="Contrast response: AgX look, or a curve preset when the view transform has no looks",
        items=_RESPONSE_ITEMS,
        default=RESPONSE_LINEAR,
    )

    # --- Plinth Image compositor sections ----------------------------------
    plinth_use_contrast: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Contrast",
        description="Enable the Plinth Image contrast grade (compositor)",
        default=True,
    )
    plinth_contrast: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Contrast",
        description="Continuous contrast in the Plinth Image compositor group (0% = neutral)",
        default=0.0,
        min=-100.0,
        max=100.0,
        soft_min=-100.0,
        soft_max=100.0,
        precision=0,
        subtype="PERCENTAGE",
    )
    plinth_use_saturation: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Saturation",
        description="Enable the Plinth Image saturation grade (compositor)",
        default=True,
    )
    plinth_saturation: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Saturation",
        description="Saturation in the Plinth Image compositor group (100% = unchanged)",
        default=100.0,
        min=0.0,
        max=200.0,
        soft_min=0.0,
        soft_max=200.0,
        precision=0,
        subtype="PERCENTAGE",
    )
    plinth_use_vibrance: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Vibrance",
        description="Enable the Plinth Image vibrance approximation (compositor)",
        default=True,
    )
    plinth_vibrance: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Vibrance",
        description="Saturation weighted by (1 - current saturation); approximation (0% = off)",
        default=0.0,
        min=0.0,
        max=100.0,
        soft_min=0.0,
        soft_max=100.0,
        precision=0,
        subtype="PERCENTAGE",
    )
    plinth_use_denoise_blend: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Denoise blend",
        description="Enable Cycles denoising and blend it with the Noisy Image pass (compositor)",
        default=True,
    )
    plinth_denoise_blend: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Blend",
        description="Mix between the denoised image and the Noisy Image pass (100% = fully denoised)",
        default=50.0,
        min=0.0,
        max=100.0,
        soft_min=0.0,
        soft_max=100.0,
        precision=0,
        subtype="PERCENTAGE",
    )
    plinth_use_bloom: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Bloom",
        description="Enable the Glare (Bloom) node in the Plinth Image compositor group",
        default=False,
    )
    plinth_bloom_intensity: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Intensity",
        description="Glare Strength in the Plinth Image Bloom node (100% = Blender's default 1.0)",
        default=50.0,
        min=0.0,
        max=100.0,
        soft_min=0.0,
        soft_max=100.0,
        precision=0,
        subtype="PERCENTAGE",
    )
    plinth_bloom_radius: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Radius",
        description="Glare Size in the Plinth Image Bloom node (100% = 1.0, twice Blender's default 0.5)",
        default=50.0,
        min=0.0,
        max=100.0,
        soft_min=0.0,
        soft_max=100.0,
        precision=0,
        subtype="PERCENTAGE",
    )
    plinth_bloom_threshold: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Threshold",
        description="Glare Threshold in scene-linear values (100% = Blender's default 1.0)",
        default=100.0,
        min=0.0,
        max=200.0,
        soft_min=0.0,
        soft_max=200.0,
        precision=0,
        subtype="PERCENTAGE",
    )


class PLINTH_OT_staging_curve_reset(bpy.types.Operator):
    """Reset the curve shortcut sliders and their five points to the identity curve."""

    bl_idname = "plinth_staging.curve_reset"
    bl_label = "Reset"
    bl_description = "Reset Shadows, Midtones, Lights, Whites and Highlights to 0% and the curve to identity"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: Any) -> set[str]:
        props = context.scene.plinth_staging_image
        for prop_name, _x in CURVE_POINTS:
            setattr(props, prop_name, 0.0)
        # Rebuild explicitly so Reset also works when every slider is already 0.
        _rebuild_curve_shortcuts(props, context)
        return {"FINISHED"}


class PLINTH_PT_image_curve(bpy.types.Panel):
    """Curve shortcut sliders above Blender's curve widget, plus Response curve."""

    bl_idname = "PLINTH_PT_image_curve"
    bl_label = "Curve"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "output"

    def draw_header(self, context: Any) -> None:
        # Blender's own Curves panel header: the checkbox that turns the curve
        # mapping on (`view_settings.use_curve_mapping`).
        self.layout.prop(context.scene.view_settings, "use_curve_mapping", text="")

    def draw_header_preset(self, context: Any) -> None:
        # Blender's own panel-header operator button, with its label visible:
        # resets the five shortcut sliders and their curve points.
        self.layout.operator("plinth_staging.curve_reset", text="Reset", icon="LOOP_BACK")

    def draw(self, context: Any) -> None:
        layout = self.layout
        view = context.scene.view_settings
        props = context.scene.plinth_staging_image
        col = layout.column(align=True)
        col.use_property_split = True
        col.use_property_decorate = False  # Curve shortcut sliders drive curve points, not keyframes.
        col.active = view.use_curve_mapping
        for prop_name, _x in CURVE_POINTS:
            col.prop(props, prop_name, slider=True)
        col.prop(props, "plinth_response_curve")

        # Blender's own curve widget, on the real `view_settings.curve_mapping`
        # that the drop-in will drive.  Slightly shorter than the native height
        # so the whole Image tab fits the screenshot without scrolling; the
        # drop-in uses the default height.
        curve = layout.column()
        curve.scale_y = 0.5
        curve.template_curve_mapping(view, "curve_mapping", type="COLOR", levels=True)


class PLINTH_PT_image(bpy.types.Panel):
    """Plinth Image header that carries the "Shows in renders" note.

    The sections themselves are the sibling ``PLINTH_PT_image_*`` panels below.
    The note is in the header (``draw_header_preset``) so the whole Image tab
    fits the screenshot without scrolling; the real drop-in puts the same
    label under the header when Stage 05b's spike 2 shows the viewport
    compositor cannot preview these compositor effects.
    """

    bl_idname = "PLINTH_PT_image"
    bl_label = "Plinth Image"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "output"

    def draw_header_preset(self, context: Any) -> None:
        # Stage 05b requirement 5: the compositor effects only show in the live
        # view if the viewport compositor can show them (spike 2); keep this
        # note conditional on that result in the real drop-in.
        self.layout.label(text="Shows in renders")

    def draw(self, context: Any) -> None:
        pass


class _PLINTH_PT_image_section(bpy.types.Panel):
    """Shared base for the Plinth Image sections (header checkbox + sliders)."""

    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "output"

    #: Placeholder bool shown as the header checkbox.
    plinth_toggle = ""
    #: Placeholder float properties shown as sliders in the body.
    plinth_amounts: tuple[str, ...] = ()

    def draw_header(self, context: Any) -> None:
        props = context.scene.plinth_staging_image
        self.layout.prop(props, self.plinth_toggle, text="")

    def draw(self, context: Any) -> None:
        props = context.scene.plinth_staging_image
        col = self.layout.column(align=True)
        col.use_property_split = True
        col.use_property_decorate = True
        col.active = bool(getattr(props, self.plinth_toggle))
        for prop_name in self.plinth_amounts:
            col.prop(props, prop_name, slider=True)


class PLINTH_PT_image_contrast(_PLINTH_PT_image_section):
    """Plinth Image: continuous contrast (Color Balance)."""

    bl_idname = "PLINTH_PT_image_contrast"
    bl_label = "Contrast"
    plinth_toggle = "plinth_use_contrast"
    plinth_amounts = ("plinth_contrast",)


class PLINTH_PT_image_saturation(_PLINTH_PT_image_section):
    """Plinth Image: saturation (Hue/Saturation)."""

    bl_idname = "PLINTH_PT_image_saturation"
    bl_label = "Saturation"
    plinth_toggle = "plinth_use_saturation"
    plinth_amounts = ("plinth_saturation",)


class PLINTH_PT_image_vibrance(_PLINTH_PT_image_section):
    """Plinth Image: vibrance approximation (weighted saturation)."""

    bl_idname = "PLINTH_PT_image_vibrance"
    bl_label = "Vibrance"
    plinth_toggle = "plinth_use_vibrance"
    plinth_amounts = ("plinth_vibrance",)


class PLINTH_PT_image_denoise_blend(_PLINTH_PT_image_section):
    """Plinth Image: denoise blend (denoised image mixed with the Noisy Image pass)."""

    bl_idname = "PLINTH_PT_image_denoise_blend"
    bl_label = "Denoise blend"
    plinth_toggle = "plinth_use_denoise_blend"
    plinth_amounts = ("plinth_denoise_blend",)


class PLINTH_PT_image_bloom(_PLINTH_PT_image_section):
    """Plinth Image: Bloom (compositor Glare node, Type = Bloom)."""

    bl_idname = "PLINTH_PT_image_bloom"
    bl_label = "Bloom"
    plinth_toggle = "plinth_use_bloom"
    plinth_amounts = ("plinth_bloom_intensity", "plinth_bloom_radius", "plinth_bloom_threshold")


_CLASSES: tuple[type[Any], ...] = (
    PLINTH_PG_staging_image,
    PLINTH_OT_staging_curve_reset,
    PLINTH_PT_image_curve,
    PLINTH_PT_image,
    PLINTH_PT_image_contrast,
    PLINTH_PT_image_saturation,
    PLINTH_PT_image_vibrance,
    PLINTH_PT_image_denoise_blend,
    PLINTH_PT_image_bloom,
)


def register() -> None:
    for cls in _CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.plinth_staging_image = bpy.props.PointerProperty(  # type: ignore[attr-defined]
        type=PLINTH_PG_staging_image
    )


def unregister() -> None:
    if hasattr(bpy.types.Scene, "plinth_staging_image"):
        del bpy.types.Scene.plinth_staging_image  # type: ignore[attr-defined]
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
