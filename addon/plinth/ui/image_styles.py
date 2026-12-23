# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Image styles: named sets of image settings, and the Basic / Photographic choice.

The active style is the scene itself: Blender's colour management and the Plinth Image node.
Choosing another style stores the current settings as JSON in the style being left and writes
the other style's settings to the scene, so stock Blender always renders the active style.
Add a Look adds a new style for a ready-made look from ``core.image_styles.LOOKS`` and keeps
the style that was active untouched.
"""

from __future__ import annotations

from typing import Any

import bpy

from ..core import image_rig as rig_core
from ..core import image_styles as core
from . import icons, image_rig

_VIEW_SETTINGS = (
    "view_transform",  # First: the looks on offer depend on it.
    "look",
    "exposure",
    "gamma",
    "use_white_balance",
    "white_balance_temperature",
    "white_balance_tint",
    "use_curve_mapping",
)
# What Basic switches off, and Photographic brings back.
_PHOTOGRAPHIC_VIEW = {"look": "None", "use_white_balance": False, "use_curve_mapping": False}
_PHOTOGRAPHIC_CONTROLS = ("contrast_on", "saturation_on", "vibrance_on")


def _studio_poll() -> bool:
    from . import studio_shell

    return bool(studio_shell.is_studio_mode())


# ---------------------------------------------------------------------------
# Reading and writing the scene's image settings


def _write_view(view: Any, values: dict[str, Any]) -> None:
    for name in _VIEW_SETTINGS:
        if name not in values:
            continue
        try:
            setattr(view, name, values[name])
        except TypeError:
            # A view transform or look from another colour configuration: keep the current one.
            continue


def _write_controls(scene: Any, controls: dict[str, float]) -> None:
    current = image_rig.image_controls(scene)
    for key, value in controls.items():
        # Nothing to write means no compositor nodes for a scene that doesn't use them.
        if key in current and abs(current[key] - float(value)) > 1.0e-6:
            image_rig.set_image_control(scene, key, value=float(value))


def _read_curves(view: Any) -> list[list[Any]]:
    return [
        [[*point.location, point.handle_type] for point in curve.points]
        for curve in view.curve_mapping.curves
    ]


def _write_curves(view: Any, curves: list[list[Any]]) -> None:
    mapping = view.curve_mapping
    for curve, stored in zip(mapping.curves, curves, strict=False):
        if len(stored) < 2:
            continue
        # Blender keeps at least two points and sorts them on update.
        while len(curve.points) > 2:
            curve.points.remove(curve.points[1])
        while len(curve.points) < len(stored):
            curve.points.new(0.5, 0.5)
        for point, (x, y, handle) in zip(curve.points, stored, strict=True):
            point.location = (x, y)
            point.handle_type = handle
    mapping.update()


def read_look(scene: Any) -> dict[str, Any]:
    """Everything an image style holds, read from the scene."""
    view = scene.view_settings
    settings = scene.plinth_image_styles
    look: dict[str, Any] = {
        "view": {name: getattr(view, name) for name in _VIEW_SETTINGS},
        "curves": _read_curves(view),
        "controls": image_rig.image_controls(scene),
        "basic": settings.basic,
        "photographic": core.load_look(settings.photographic),
    }
    if hasattr(scene, "cycles"):
        look["denoise"] = bool(scene.cycles.use_denoising)
    return look


def write_look(scene: Any, look: dict[str, Any]) -> None:
    view = scene.view_settings
    settings = scene.plinth_image_styles
    _write_curves(view, look.get("curves", []))
    _write_view(view, look.get("view", {}))
    _write_controls(scene, look.get("controls", {}))
    settings.basic = bool(look.get("basic", False))
    settings.photographic = core.dump_look(look.get("photographic", {}))
    if "denoise" in look and hasattr(scene, "cycles"):
        scene.cycles.use_denoising = bool(look["denoise"])


def reset_look(scene: Any) -> None:
    """Standard settings: a new style's starting point. The view transform stays."""
    image_rig.reset_curve_shortcuts(scene)
    write_look(
        scene,
        {
            "view": {
                "look": "None",
                "exposure": 0.0,
                "gamma": 1.0,
                "use_white_balance": False,
                "use_curve_mapping": False,
            },
            "curves": [[[0.0, 0.0, "AUTO"], [1.0, 1.0, "AUTO"]]] * 4,
            "controls": rig_core.default_image_controls(),
        },
    )


# ---------------------------------------------------------------------------
# Basic and Photographic


def _uses_photographic(scene: Any) -> bool:
    view = scene.view_settings
    if any(getattr(view, name) != off for name, off in _PHOTOGRAPHIC_VIEW.items()):
        return True
    controls = image_rig.image_controls(scene)
    return any(controls[key] > 0.5 for key in _PHOTOGRAPHIC_CONTROLS)


def image_mode(scene: Any) -> str:
    """Basic only while nothing photographic is on, so nothing that shows is ever hidden."""
    if scene.plinth_image_styles.basic and not _uses_photographic(scene):
        return core.MODE_BASIC
    return core.MODE_PHOTOGRAPHIC


def set_image_mode(scene: Any, mode: str) -> None:
    if mode == image_mode(scene):
        return
    settings = scene.plinth_image_styles
    view = scene.view_settings
    settings.basic = mode == core.MODE_BASIC
    if mode == core.MODE_BASIC:
        controls = image_rig.image_controls(scene)
        settings.photographic = core.dump_look(
            {
                "view": {name: getattr(view, name) for name in _PHOTOGRAPHIC_VIEW},
                "controls": {key: controls[key] for key in _PHOTOGRAPHIC_CONTROLS},
            }
        )
        _write_view(view, _PHOTOGRAPHIC_VIEW)
        _write_controls(scene, dict.fromkeys(_PHOTOGRAPHIC_CONTROLS, 0.0))
        return
    kept = core.load_look(settings.photographic)
    _write_view(view, kept.get("view", {}))
    _write_controls(scene, kept.get("controls", {}))


# ---------------------------------------------------------------------------
# The list of styles


def active_style(scene: Any) -> Any:
    settings = scene.plinth_image_styles
    if 0 <= settings.active < len(settings.styles):
        return settings.styles[settings.active]
    return None


def is_locked(scene: Any) -> bool:
    style = active_style(scene)
    return style is not None and bool(style.locked)


def _store_active(scene: Any) -> None:
    """Keep the scene's settings in the active style; a locked style stays as it was."""
    style = active_style(scene)
    if style is not None and not (style.locked and style.look):
        style.look = core.dump_look(read_look(scene))


def select_style(scene: Any, index: int) -> None:
    settings = scene.plinth_image_styles
    if index == settings.active or not 0 <= index < len(settings.styles):
        return
    _store_active(scene)
    settings.active = index
    write_look(scene, core.load_look(settings.styles[index].look))


def ensure_style(scene: Any) -> Any:
    """The active style; the scene's own settings become the first one when there is none."""
    settings = scene.plinth_image_styles
    if not settings.styles:
        settings.styles.add().name = core.DEFAULT_STYLE_NAME
        settings.active = 0
        _store_active(scene)
    return active_style(scene)


def add_style(scene: Any, *, copy_active: bool) -> Any:
    """Add a style and make it active: standard settings, or a copy of the active style."""
    settings = scene.plinth_image_styles
    ensure_style(scene)
    _store_active(scene)
    source = active_style(scene)
    wanted = source.name if copy_active and source is not None else f"{core.NEW_STYLE_NAME} 1"
    style = settings.styles.add()
    style.name = wanted
    settings.active = len(settings.styles) - 1
    if copy_active and source is not None:
        style.look_exposure = source.look_exposure
    if not copy_active:
        reset_look(scene)
    _store_active(scene)
    return style


def add_look(scene: Any, look_id: str) -> Any:
    """Add a new image style for a named look and make it active; the old style is kept.

    The lighting sets the exposure, so a look shifts it instead of replacing it. The shift of
    the look being left is taken off first, so looks don't add up.
    """
    data = core.LOOKS.get(str(look_id))
    if data is None:
        raise KeyError(f"unknown look {look_id!r}")
    left = active_style(scene)
    lighting_exposure = scene.view_settings.exposure - (left.look_exposure if left else 0.0)
    style = add_style(scene, copy_active=False)
    settings = scene.plinth_image_styles
    taken = {
        other.name for other in settings.styles if other.as_pointer() != style.as_pointer()
    }
    style.name = core.unique_name(str(data["name"]), taken)
    controls = rig_core.default_image_controls()
    controls.update({str(key): float(value) for key, value in data["controls"].items()})
    style.look_exposure = float(data["exposure"])
    view = {**data["view"], "exposure": lighting_exposure + style.look_exposure}
    write_look(scene, {"view": view, "controls": controls})
    _store_active(scene)
    return style


def delete_style(scene: Any) -> None:
    settings = scene.plinth_image_styles
    removed = settings.active
    settings.styles.remove(removed)
    settings.active = max(0, removed - 1)
    write_look(scene, core.load_look(settings.styles[settings.active].look))


# ---------------------------------------------------------------------------
# Properties


def _unique_name(self: Any, value: str, _current: str, _is_set: bool) -> str:
    taken = {
        style.name
        for style in self.id_data.plinth_image_styles.styles
        if style.as_pointer() != self.as_pointer()
    }
    return core.unique_name(value, taken)


def _lock_changed(self: Any, _context: Any) -> None:
    """Locking keeps the settings of that moment."""
    scene = self.id_data
    style = active_style(scene)
    if self.locked and style is not None and style.as_pointer() == self.as_pointer():
        self.look = core.dump_look(read_look(scene))


def _index_get(self: Any) -> int:
    return int(self.active)


def _index_set(self: Any, value: int) -> None:
    select_style(self.id_data, int(value))


_MODES = (
    (core.MODE_BASIC, "Basic", "Brightness and gamma only"),
    (core.MODE_PHOTOGRAPHIC, "Photographic", "Every setting: look, white balance, curves, colour"),
)


def _mode_get(self: Any) -> int:
    return [item[0] for item in _MODES].index(image_mode(self.id_data))


def _mode_set(self: Any, value: int) -> None:
    set_image_mode(self.id_data, _MODES[value][0])


class PLINTH_PG_image_style(bpy.types.PropertyGroup):
    """One image style; ``look`` is up to date for every style but the active one."""

    name: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Name", set_transform=_unique_name
    )
    locked: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Lock style",
        description="Keep the settings of this style from being changed",
        update=_lock_changed,
    )
    look: bpy.props.StringProperty()  # type: ignore[valid-type]
    # How far the ready-made look this style came from moved the exposure.
    look_exposure: bpy.props.FloatProperty()  # type: ignore[valid-type]
    # Set when a saved setup uses this style, so renaming it doesn't break the setup.
    uid: bpy.props.StringProperty()  # type: ignore[valid-type]


class PLINTH_PG_image_styles(bpy.types.PropertyGroup):
    styles: bpy.props.CollectionProperty(type=PLINTH_PG_image_style)  # type: ignore[valid-type]
    active: bpy.props.IntProperty()  # type: ignore[valid-type]
    index: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Image style", description="Use this style", get=_index_get, set=_index_set
    )
    basic: bpy.props.BoolProperty()  # type: ignore[valid-type]
    photographic: bpy.props.StringProperty()  # type: ignore[valid-type]
    mode: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Settings", items=_MODES, get=_mode_get, set=_mode_set
    )


# ---------------------------------------------------------------------------
# Operators


class _StyleOperator:
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: Any) -> bool:
        from . import plinth_props

        scene = context.scene
        return scene is not None and not plinth_props.scene_is_read_only(scene)


class PLINTH_OT_image_style_add(_StyleOperator, bpy.types.Operator):
    """Add an image style with standard settings"""

    bl_idname = "plinth.image_style_add"
    bl_label = "Add Image Style"

    def execute(self, context: Any):
        add_style(context.scene, copy_active=False)
        return {"FINISHED"}


class PLINTH_OT_image_style_duplicate(_StyleOperator, bpy.types.Operator):
    """Copy this image style to a new one"""

    bl_idname = "plinth.image_style_duplicate"
    bl_label = "Duplicate Image Style"

    def execute(self, context: Any):
        add_style(context.scene, copy_active=True)
        return {"FINISHED"}


class PLINTH_OT_image_look_add(_StyleOperator, bpy.types.Operator):
    """Add a new image style with a ready-made look and make it active"""

    bl_idname = "plinth.image_look_add"
    bl_label = "Add Look"

    look: bpy.props.StringProperty(name="Look", default="")  # type: ignore[valid-type]

    def execute(self, context: Any):
        try:
            add_look(context.scene, str(self.look))
        except KeyError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class PLINTH_MT_image_looks(bpy.types.Menu):
    """Add a Look: one click adds a new style with a ready-made look."""

    bl_idname = "PLINTH_MT_image_looks"
    bl_label = "Add a Look"

    def draw(self, _context: Any) -> None:
        for look_id, data in core.LOOKS.items():
            operator = self.layout.operator(
                PLINTH_OT_image_look_add.bl_idname, text=str(data["name"])
            )
            operator.look = look_id


class PLINTH_OT_image_style_delete(_StyleOperator, bpy.types.Operator):
    """Delete this image style. A locked style, and the last one, can't be deleted"""

    bl_idname = "plinth.image_style_delete"
    bl_label = "Delete Image Style"

    @classmethod
    def poll(cls, context: Any) -> bool:
        return (
            super().poll(context)
            and len(context.scene.plinth_image_styles.styles) > 1
            and not is_locked(context.scene)
        )

    def execute(self, context: Any):
        delete_style(context.scene)
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# Panel


class PLINTH_UL_image_styles(bpy.types.UIList):
    bl_idname = "PLINTH_UL_image_styles"

    def draw_item(
        self,
        _context: Any,
        layout: Any,
        _data: Any,
        item: Any,
        _icon: int,
        _active_data: Any,
        _active_property: str,
        _index: int = 0,
        _flt_flag: int = 0,
    ) -> None:
        row = layout.row(align=True)
        name = row.row(align=True)
        name.active = not item.locked
        name.prop(item, "name", text="", emboss=False, icon=icons.IMAGE_STYLE)
        lock_icon = icons.LOCK if item.locked else icons.UNLOCKED
        row.prop(item, "locked", text="", emboss=False, icon=lock_icon)


class PLINTH_PT_image_styles(bpy.types.Panel):
    """Image styles: the list, then Basic or Photographic for the active one."""

    bl_idname = "PLINTH_PT_image_styles"
    bl_label = "Image styles"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "output"
    bl_order = 5

    @classmethod
    def poll(cls, _context: Any) -> bool:
        return _studio_poll()

    def draw(self, context: Any) -> None:
        layout = self.layout
        scene = context.scene
        settings = scene.plinth_image_styles
        row = layout.row()
        if settings.styles:
            row.template_list(
                "PLINTH_UL_image_styles", "", settings, "styles", settings, "index", rows=3
            )
        else:
            row.box().label(text=core.DEFAULT_STYLE_NAME, icon=icons.IMAGE_STYLE)
        col = row.column(align=True)
        col.operator("plinth.image_style_add", text="", icon=icons.ADD)
        col.operator("plinth.image_style_duplicate", text="", icon=icons.DUPLICATE)
        col.operator("plinth.image_style_delete", text="", icon=icons.DELETE)
        layout.menu(PLINTH_MT_image_looks.bl_idname)
        modes = layout.row(align=True)
        modes.enabled = not is_locked(scene)
        modes.prop(settings, "mode", expand=True)


_CLASSES: tuple[type[Any], ...] = (
    PLINTH_PG_image_style,
    PLINTH_PG_image_styles,
    PLINTH_OT_image_style_add,
    PLINTH_OT_image_style_duplicate,
    PLINTH_OT_image_look_add,
    PLINTH_MT_image_looks,
    PLINTH_OT_image_style_delete,
    PLINTH_UL_image_styles,
    PLINTH_PT_image_styles,
)


def register() -> None:
    for cls in _CLASSES:
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    bpy.types.Scene.plinth_image_styles = bpy.props.PointerProperty(  # type: ignore[attr-defined]
        type=PLINTH_PG_image_styles
    )


def unregister() -> None:
    if hasattr(bpy.types.Scene, "plinth_image_styles"):
        del bpy.types.Scene.plinth_image_styles
    for cls in reversed(_CLASSES):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)
