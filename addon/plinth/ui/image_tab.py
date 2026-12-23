# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Image tab: Resolution, Tone mapping, Curves, Denoise, Region render, Output.

Layout-spec §2.4 (Image tab, ``space.context = "OUTPUT"``, unpinned), Step C item 4 and
Gap G7:

* **Resolution** at the very top: views on ``render.resolution_x`` / ``_y`` that can be linked
  and locked, common sizes, and Blender's render presets menu (``RENDER_PT_format_presets``).
  A Scale row appears only when ``render.resolution_percentage`` is not 100 and the pixel
  aspect X / Y only when they are not both 1, so a file saved small or stretched is never
  hidden once Blender's Format panel is gone from Studio.
* **Image styles** (:mod:`plinth.ui.image_styles`): named sets of the settings below. Basic
  hides the photographic settings; a locked style greys them all out.
* **Adjustments**: Blender's colour-management widgets on the real ``scene.view_settings``
  (view transform, look, exposure, gamma, white balance).
* **Curves** (Blender's own colour-management curve widget, collapsed by default): the
  header ``use_curve_mapping`` checkbox, the response curve, ``template_curve_mapping`` on
  ``view_settings`` and five sliders that move fixed points on that same curve.
* **Denoise** (collapsed by default): Cycles ``scene.cycles.use_denoising`` with its header
  checkbox plus the real ``denoiser`` / ``denoising_prefilter`` / ``denoising_quality``.
* **Look** (Layout-spec §5.4): Contrast, Saturation and Vibrance on the ``Plinth Image``
  compositor group, with **Bloom**, **Vignette** and **Chromatic aberration** on the same
  group below it, and the Denoise blend in the Denoise panel. The compositor runs in the
  Studio live view and the final render.
* **Region render**: the real ``scene.render`` border settings with Draw Region / Clear
  and the Left / Top / Width / Height px readout.
* Blender's own **Output** (``RENDER_PT_output``) panel is collapsed at the end. Blender's
  Format panel is hidden in Studio (its options live in Resolution) and returns on Open in
  Blender.

Every image control reads and writes real scene data; only the size link and lock are stored.
"""

from __future__ import annotations

from typing import Any

import bpy

from ..core import image_rig as image_core
from ..core import image_styles as styles_core
from . import icons, image_rig, image_styles


def _studio_poll() -> bool:
    try:
        from . import studio_shell

        return bool(studio_shell.is_studio_mode())
    except Exception:  # noqa: BLE001
        return False


# G7 order after the Plinth panels: Blender's Output, collapsed at the end.
STOCK_PANEL_ORDER: tuple[tuple[str, int], ...] = (("RENDER_PT_output", 60),)
_SAVED_STOCK: dict[str, tuple[bool, Any, bool, Any]] = {}


def ensure_panel_order() -> None:
    """Order and collapse Blender's Output panel at the end in Studio."""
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
    """Put Blender's stock Output panel options/orders back."""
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
# Image controls: sliders that read and write the curve and the Plinth Image node


def _control_get(key: str):
    return lambda self: image_rig.image_controls(self.id_data)[key]


def _control_set(key: str, on_key: str = ""):
    """Write a control; a slider with ``on_key`` also switches its section on."""

    def setter(self: Any, value: float) -> None:
        image_rig.set_image_control(self.id_data, key, value=float(value))
        if on_key:
            image_rig.set_image_control(self.id_data, on_key, value=1.0)

    return setter


def _control(key: str, name: str, description: str, *, on_key: str = "") -> Any:
    control = image_core.IMAGE_CONTROL_BY_KEY[key]
    return bpy.props.FloatProperty(
        name=name,
        description=description,
        min=control.minimum,
        max=control.maximum,
        default=control.default,
        step=1,
        precision=2,
        get=_control_get(key),
        set=_control_set(key, on_key),
    )


def _shortcut(key: str) -> Any:
    def setter(self: Any, value: float) -> None:
        image_rig.set_curve_shortcut(self.id_data, key, float(value))

    label = image_core.CURVE_SHORTCUT_LABELS[key]
    return bpy.props.FloatProperty(
        name=label,
        description=f"Lift or lower the {label.lower()} by moving one point on the curve",
        min=image_core.CURVE_SHORTCUT_MIN,
        max=image_core.CURVE_SHORTCUT_MAX,
        default=0.0,
        step=1,
        precision=2,
        get=lambda self: image_rig.curve_shortcut_values(self.id_data)[key],
        set=setter,
    )


_RESPONSE_ITEMS: tuple[tuple[str, str, str], ...] = tuple(
    (key.upper(), image_core.RESPONSE_LABELS[key], f"{image_core.RESPONSE_LABELS[key]} response")
    for key in image_core.RESPONSE_CURVES
)


def _response_get(self: Any) -> int:
    return image_core.RESPONSE_CURVES.index(image_rig.response_curve(self.id_data))


def _response_set(self: Any, value: int) -> None:
    image_rig.set_response_curve(self.id_data, image_core.RESPONSE_CURVES[int(value)])


def _switch(key: str, name: str, description: str, *, strength_key: str = "") -> Any:
    def setter(self: Any, value: bool) -> None:
        scene = self.id_data
        image_rig.set_image_control(scene, key, value=1.0 if value else 0.0)
        if value and strength_key:
            if abs(image_rig.image_controls(scene)[strength_key]) <= 1.0e-9:
                default = image_core.IMAGE_CONTROL_BY_KEY[strength_key].default
                image_rig.set_image_control(scene, strength_key, value=default)

    return bpy.props.BoolProperty(
        name=name,
        description=description,
        get=lambda self: image_rig.image_controls(self.id_data)[key] > 0.5,
        set=setter,
    )


def _size_get(axis: str) -> Any:
    return lambda self: getattr(self.id_data.render, f"resolution_{axis}")


def _size_set(axis: str) -> Any:
    """Write one side of the image; the linked other side follows."""

    def setter(self: Any, value: int) -> None:
        if self.size_locked:
            return
        render = self.id_data.render
        if self.size_linked:
            aspect = styles_core.aspect_of(
                render.resolution_x, render.resolution_y, self.size_aspect
            )
            self.size_aspect = aspect
            if axis == "x":
                render.resolution_y = styles_core.clamp_size(value / aspect)
            else:
                render.resolution_x = styles_core.clamp_size(value * aspect)
        setattr(render, f"resolution_{axis}", int(value))

    return setter


def _size(axis: str, name: str) -> Any:
    return bpy.props.IntProperty(
        name=name,
        description=f"{name} of the image in pixels",
        subtype="PIXEL",
        min=styles_core.SIZE_MIN,
        max=styles_core.SIZE_MAX,
        get=_size_get(axis),
        set=_size_set(axis),
    )


class PLINTH_PG_image(bpy.types.PropertyGroup):
    """Image tab controls on the scene; every value lives in the curve or the compositor."""

    width: _size("x", "Width")  # type: ignore[valid-type]
    height: _size("y", "Height")  # type: ignore[valid-type]
    size_linked: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Link width and height",
        description="Keep the shape of the image when one side changes",
        default=True,
    )
    size_locked: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Lock size", description="Keep the size from being changed"
    )
    size_aspect: bpy.props.FloatProperty()  # type: ignore[valid-type]
    response: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Response",
        description="Overall contrast: Blender's look where the view has one, else a curve",
        items=_RESPONSE_ITEMS,
        get=_response_get,
        set=_response_set,
    )
    shadows: _shortcut("shadows")  # type: ignore[valid-type]
    midtones: _shortcut("midtones")  # type: ignore[valid-type]
    lights: _shortcut("lights")  # type: ignore[valid-type]
    whites: _shortcut("whites")  # type: ignore[valid-type]
    highlights: _shortcut("highlights")  # type: ignore[valid-type]
    contrast: _control(  # type: ignore[valid-type]
        "contrast", "Contrast", "Contrast of the image", on_key="contrast_on"
    )
    saturation: _control(  # type: ignore[valid-type]
        "saturation", "Saturation", "Colour strength of the image", on_key="saturation_on"
    )
    vibrance: _control(  # type: ignore[valid-type]
        "vibrance",
        "Vibrance",
        "Colour strength of the duller colours only",
        on_key="vibrance_on",
    )
    denoise_blend: _control(  # type: ignore[valid-type]
        "denoise_blend",
        "Noise mix",
        "Only shows in the final render",
        on_key="denoise_on",
    )
    bloom: _switch(  # type: ignore[valid-type]
        "bloom_on",
        "Bloom",
        "Glow around the bright parts of the image",
        strength_key="bloom_intensity",
    )
    bloom_intensity: _control(  # type: ignore[valid-type]
        "bloom_intensity", "Intensity", "Strength of the glow", on_key="bloom_on"
    )
    bloom_radius: _control(  # type: ignore[valid-type]
        "bloom_radius", "Radius", "Size of the glow", on_key="bloom_on"
    )
    bloom_threshold: _control(  # type: ignore[valid-type]
        "bloom_threshold",
        "Threshold",
        "Only parts brighter than this glow",
        on_key="bloom_on",
    )
    vignette: _switch(  # type: ignore[valid-type]
        "vignette_on",
        "Vignette",
        "Darken the image towards its corners",
        strength_key="vignette_strength",
    )
    vignette_strength: _control(  # type: ignore[valid-type]
        "vignette_strength", "Strength", "How dark the corners become", on_key="vignette_on"
    )
    vignette_size: _control(  # type: ignore[valid-type]
        "vignette_size",
        "Size",
        "How much of the middle stays clear",
        on_key="vignette_on",
    )
    aberration: _switch(  # type: ignore[valid-type]
        "aberration_on",
        "Chromatic aberration",
        "Coloured edges towards the corners, like a lens",
        strength_key="aberration",
    )
    aberration_strength: _control(  # type: ignore[valid-type]
        "aberration",
        "Strength",
        "How far the colours are pulled apart",
        on_key="aberration_on",
    )


# ---------------------------------------------------------------------------
# Panels


def shows_scale_row(render: Any) -> bool:
    """Whether the Resolution panel shows the Scale row (only when not at 100 %)."""
    return int(render.resolution_percentage) != 100


def shows_pixel_aspect_row(render: Any) -> bool:
    """Whether the Resolution panel shows pixel aspect X / Y (only when not both 1)."""
    return (
        abs(float(render.pixel_aspect_x) - 1.0) > 1.0e-6
        or abs(float(render.pixel_aspect_y) - 1.0) > 1.0e-6
    )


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
        layout.use_property_split = False
        image = context.scene.plinth_image
        row = layout.row(align=True)
        sizes = row.row(align=True)
        sizes.enabled = not image.size_locked
        sizes.prop(image, "width", text="W")
        sizes.prop(
            image,
            "size_linked",
            text="",
            icon=icons.LINKED if image.size_linked else icons.UNLINK,
        )
        sizes.prop(image, "height", text="H")
        row.prop(
            image,
            "size_locked",
            text="",
            icon=icons.LOCK if image.size_locked else icons.UNLOCKED,
        )
        render = context.scene.render
        if shows_scale_row(render):
            scale_row = layout.row()
            scale_row.enabled = not image.size_locked
            scale_row.prop(render, "resolution_percentage", text="Scale")
        if shows_pixel_aspect_row(render):
            aspect_row = layout.row(align=True)
            aspect_row.enabled = not image.size_locked
            aspect_row.prop(render, "pixel_aspect_x", text="Aspect X")
            aspect_row.prop(render, "pixel_aspect_y", text="Aspect Y")
        presets = layout.row()
        presets.enabled = not image.size_locked
        presets.menu(PLINTH_MT_image_sizes.bl_idname)


class PLINTH_MT_image_sizes(bpy.types.Menu):
    """Common sizes; Blender's own presets stay in the panel header."""

    bl_idname = "PLINTH_MT_image_sizes"
    bl_label = "Common Sizes"

    def draw(self, _context: Any) -> None:
        for preset in styles_core.SIZE_PRESETS:
            if preset is None:
                self.layout.separator()
                continue
            label, width, height = preset
            operator = self.layout.operator(
                PLINTH_OT_image_size_set.bl_idname, text=f"{label}  ({width} \u00d7 {height})"
            )
            operator.width = width
            operator.height = height


class PLINTH_OT_image_size_set(bpy.types.Operator):
    """Set the size of the image"""

    bl_idname = "plinth.image_size_set"
    bl_label = "Set Image Size"
    bl_options = {"REGISTER", "UNDO"}

    width: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Width", default=1920, min=styles_core.SIZE_MIN, max=styles_core.SIZE_MAX
    )
    height: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Height", default=1080, min=styles_core.SIZE_MIN, max=styles_core.SIZE_MAX
    )

    @classmethod
    def poll(cls, context: Any) -> bool:
        return context.scene is not None and not context.scene.plinth_image.size_locked

    def execute(self, context: Any):
        render = context.scene.render
        render.resolution_x = self.width
        render.resolution_y = self.height
        render.resolution_percentage = 100
        return {"FINISHED"}


class PLINTH_PT_image_tone(bpy.types.Panel):
    """Adjustments: Blender's own colour-management widgets on view_settings."""

    bl_idname = "PLINTH_PT_image_tone"
    bl_label = "Adjustments"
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
        layout.enabled = not image_styles.is_locked(context.scene)
        view = context.scene.view_settings
        photographic = image_styles.image_mode(context.scene) == styles_core.MODE_PHOTOGRAPHIC
        col = layout.column(align=True)
        if photographic:
            col.prop(view, "view_transform", text="View")
            col.prop(view, "look", text="Look")
        col.prop(view, "exposure", text="Exposure" if photographic else "Brightness", slider=True)
        col.prop(view, "gamma", slider=True)
        if not photographic:
            return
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
        return (
            _studio_poll()
            and image_styles.image_mode(context.scene) == styles_core.MODE_PHOTOGRAPHIC
        )

    def draw_header(self, context: Any) -> None:
        self.layout.enabled = not image_styles.is_locked(context.scene)
        self.layout.use_property_decorate = False
        self.layout.prop(context.scene.view_settings, "use_curve_mapping", text="")

    def draw(self, context: Any) -> None:
        layout = self.layout
        layout.enabled = not image_styles.is_locked(context.scene)
        view = context.scene.view_settings
        layout.use_property_split = False
        layout.use_property_decorate = False
        image = context.scene.plinth_image
        # The response and the sliders switch the curve on themselves, so they stay lit.
        layout.row(align=True).prop(image, "response", expand=True)
        curve = layout.column()
        curve.active = bool(view.use_curve_mapping)
        curve.template_curve_mapping(view, "curve_mapping", type="COLOR", levels=True)
        col = layout.column(align=True)
        col.use_property_split = True
        for key in image_core.CURVE_SHORTCUT_KEYS:
            col.prop(image, key, slider=True)
        layout.operator("plinth.curve_shortcut_reset", icon=icons.CLEAR)


class PLINTH_PT_image_look(bpy.types.Panel):
    """Look: contrast, saturation and vibrance of the image."""

    bl_idname = "PLINTH_PT_image_look"
    bl_label = "Look"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "output"
    bl_order = 22

    @classmethod
    def poll(cls, context: Any) -> bool:
        return (
            _studio_poll()
            and image_styles.image_mode(context.scene) == styles_core.MODE_PHOTOGRAPHIC
        )

    def draw(self, context: Any) -> None:
        layout = self.layout
        layout.enabled = not image_styles.is_locked(context.scene)
        layout.use_property_split = True
        layout.use_property_decorate = False
        image = context.scene.plinth_image
        col = layout.column(align=True)
        for key in ("contrast", "saturation", "vibrance"):
            col.prop(image, key, slider=True)
        layout.operator("plinth.image_reset", text="Reset Image Effects", icon=icons.CLEAR)


class PLINTH_PT_image_bloom(bpy.types.Panel):
    """Bloom: glow around bright parts of the image."""

    bl_idname = "PLINTH_PT_image_bloom"
    bl_label = "Bloom"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "output"
    bl_options = {"DEFAULT_CLOSED"}
    bl_order = 24

    @classmethod
    def poll(cls, context: Any) -> bool:
        return _studio_poll()

    def draw_header(self, context: Any) -> None:
        self.layout.enabled = not image_styles.is_locked(context.scene)
        self.layout.use_property_decorate = False
        self.layout.prop(context.scene.plinth_image, "bloom", text="")

    def draw(self, context: Any) -> None:
        layout = self.layout
        layout.enabled = not image_styles.is_locked(context.scene)
        layout.use_property_split = True
        layout.use_property_decorate = False
        image = context.scene.plinth_image
        col = layout.column(align=True)
        for key in ("bloom_intensity", "bloom_radius", "bloom_threshold"):
            col.prop(image, key, slider=key != "bloom_threshold")


class _EffectPanel:
    """An image effect with its switch in the header."""

    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "output"
    bl_options = {"DEFAULT_CLOSED"}
    switch = ""
    settings: tuple[str, ...] = ()

    @classmethod
    def poll(cls, _context: Any) -> bool:
        return _studio_poll()

    def draw_header(self, context: Any) -> None:
        layout = self.layout  # type: ignore[attr-defined]
        layout.enabled = not image_styles.is_locked(context.scene)
        layout.prop(context.scene.plinth_image, self.switch, text="")

    def draw(self, context: Any) -> None:
        layout = self.layout  # type: ignore[attr-defined]
        layout.enabled = not image_styles.is_locked(context.scene)
        layout.use_property_split = True
        layout.use_property_decorate = False
        image = context.scene.plinth_image
        col = layout.column(align=True)
        for key in self.settings:
            col.prop(image, key, slider=True)


class PLINTH_PT_image_vignette(_EffectPanel, bpy.types.Panel):
    bl_idname = "PLINTH_PT_image_vignette"
    bl_label = "Vignette"
    bl_order = 26
    switch = "vignette"
    settings = ("vignette_strength", "vignette_size")


class PLINTH_PT_image_aberration(_EffectPanel, bpy.types.Panel):
    bl_idname = "PLINTH_PT_image_aberration"
    bl_label = "Chromatic aberration"
    bl_order = 28
    switch = "aberration"
    settings = ("aberration_strength",)


class PLINTH_PT_image_denoise(bpy.types.Panel):
    """Denoise: Cycles scene.cycles.use_denoising with its header checkbox."""

    bl_idname = "PLINTH_PT_image_denoise"
    bl_label = "Denoise"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "output"
    bl_options = {"DEFAULT_CLOSED"}
    bl_order = 23

    @classmethod
    def poll(cls, context: Any) -> bool:
        scene = getattr(context, "scene", None)
        return _studio_poll() and scene is not None and hasattr(scene, "cycles")

    def draw_header(self, context: Any) -> None:
        self.layout.enabled = not image_styles.is_locked(context.scene)
        cycles = getattr(context.scene, "cycles", None)
        if cycles is not None:
            self.layout.prop(cycles, "use_denoising", text="")

    def draw(self, context: Any) -> None:
        layout = self.layout
        layout.enabled = not image_styles.is_locked(context.scene)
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
        col.prop(context.scene.plinth_image, "denoise_blend", slider=True)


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
    PLINTH_PG_image,
    PLINTH_OT_image_size_set,
    PLINTH_MT_image_sizes,
    PLINTH_OT_region_draw,
    PLINTH_OT_region_clear,
    PLINTH_PT_image_resolution,
    PLINTH_PT_image_tone,
    PLINTH_PT_image_curves,
    PLINTH_PT_image_look,
    PLINTH_PT_image_bloom,
    PLINTH_PT_image_vignette,
    PLINTH_PT_image_aberration,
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
    if not hasattr(bpy.types.Scene, "plinth_image"):
        bpy.types.Scene.plinth_image = bpy.props.PointerProperty(  # type: ignore[attr-defined]
            type=PLINTH_PG_image
        )


def unregister() -> None:
    restore_panel_options()
    if hasattr(bpy.types.Scene, "plinth_image"):
        del bpy.types.Scene.plinth_image
    for cls in reversed(_CLASSES):
        if cls.is_registered:
            try:
                bpy.utils.unregister_class(cls)
            except Exception:  # noqa: BLE001
                pass