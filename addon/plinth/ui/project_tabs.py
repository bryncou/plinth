# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The Project tabs at the top of the Properties area (layout-spec §2.4).

``wm.plinth_ui.project_tab`` is a WindowManager property (so it is not a render input). The
Studio Project column keeps the Scene Outliner at the top on every tab (a fixed 30% of the
column height, set in ``tools/make_startup.py``). Directly under it, the first thing in the
Properties area, a Studio-only headerless panel draws six tabs with an icon AND a text
label each, using Blender's own enum buttons and icons from :mod:`plinth.ui.icons`. At the
1440x900 Project column width the six labels do not fit in one row, so they are laid out as two
rows of three (never truncated). Render Queue, the seventh, has the full width under them,
because its text also tells how far the queue is. Studio hides Blender's
Properties navigation/search row (header + vertical tab bar) for this; the stock Properties
header and navigation bar are untouched outside Studio and in plain Blender. Each tab sets
every Studio Properties editor's ``space.context`` and ``space.pin_id`` exactly as the spec
table says:

============  ============================================  =========================
Tab           ``space.context``                             Pin
============  ============================================  =========================
Scene         ``OBJECT`` (``SCENE`` when nothing is active)  none
Material      ``MATERIAL``                                  none
Camera        ``DATA``                                      ``scene.camera`` (Object)
Environment   ``WORLD``                                     ``scene.world``
Lighting      ``RENDER``                                    none
Image         ``OUTPUT``                                    none
Render Queue  ``VIEW_LAYER``                                none
============  ============================================  =========================
"""

from __future__ import annotations

import bpy

from ..core import studio as studio_core
from . import (
    asset_browser,
    camera_tab,
    environment_tab,
    icons,
    image_tab,
    lighting_tab,
    material_tab,
    render_tab,
    screen_choices,
)

TAB_SCENE = "SCENE"
TAB_MATERIAL = "MATERIAL"
TAB_CAMERA = "CAMERA"
TAB_ENVIRONMENT = "ENVIRONMENT"
TAB_LIGHTING = "LIGHTING"
TAB_IMAGE = "IMAGE"
TAB_RENDER = "RENDER"

TAB_ORDER: tuple[str, ...] = (
    TAB_SCENE,
    TAB_MATERIAL,
    TAB_CAMERA,
    TAB_ENVIRONMENT,
    TAB_LIGHTING,
    TAB_IMAGE,
    TAB_RENDER,
)

# Blender EnumProperty items: (identifier, name, description, icon, unique number).
_TAB_ITEMS = (
    (
        TAB_SCENE,
        "Scene",
        "What is in this scene: the active part and its position",
        icons.TAB_SCENE,
        0,
    ),
    (
        TAB_MATERIAL,
        "Material",
        "The active part's finish and the materials in this scene",
        icons.TAB_MATERIAL,
        1,
    ),
    (
        TAB_CAMERA,
        "Camera",
        "Cameras, lens, depth of field and camera position",
        icons.TAB_CAMERA,
        2,
    ),
    (
        TAB_ENVIRONMENT,
        "Environment",
        "World and environment settings",
        icons.TAB_ENVIRONMENT,
        3,
    ),
    (
        TAB_LIGHTING,
        "Lighting",
        "Studio presets, lights and light paths",
        icons.TAB_LIGHTING,
        4,
    ),
    (
        TAB_IMAGE,
        "Image",
        "Tone mapping, output format and region render",
        icons.TAB_IMAGE,
        5,
    ),
    (
        TAB_RENDER,
        render_tab.TITLE,
        "Renders that wait here and then run one after another",
        icons.TAB_RENDER,
        6,
    ),
)

# Context per tab when nothing special applies (Scene depends on the active object).
TAB_CONTEXT: dict[str, str] = {
    TAB_SCENE: "OBJECT",
    TAB_MATERIAL: "MATERIAL",
    TAB_CAMERA: "DATA",
    TAB_ENVIRONMENT: "WORLD",
    TAB_LIGHTING: "RENDER",
    TAB_IMAGE: "OUTPUT",
    TAB_RENDER: "VIEW_LAYER",
}

# Blender 5.2 gates each Properties context on a ``SpaceProperties.show_properties_*`` flag:
# the ``space.context`` enum only accepts contexts whose flag is on (the navigation-bar tab
# visibility toggles). The Studio template leaves most off, so the Plinth tabs turn on
# exactly the contexts they drive and turn every other stock context off.
_TAB_FLAGS: dict[str, bool] = {
    "show_properties_tool": False,
    "show_properties_render": True,
    "show_properties_output": True,
    "show_properties_view_layer": True,
    "show_properties_scene": True,
    "show_properties_world": True,
    "show_properties_collection": False,
    "show_properties_object": True,
    "show_properties_modifiers": False,
    "show_properties_effects": False,
    "show_properties_particles": False,
    "show_properties_physics": False,
    "show_properties_constraints": False,
    "show_properties_data": True,
    "show_properties_bone": False,
    "show_properties_bone_constraints": False,
    "show_properties_material": True,
    "show_properties_texture": False,
    "show_properties_strip": False,
    "show_properties_strip_modifier": False,
}

# Tab text label and icon (every tab always shows both, KeyShot gap G1b).
_TAB_LABELS: dict[str, str] = {
    identifier: name for identifier, name, _desc, _icon, _n in _TAB_ITEMS
}
_TAB_ICONS: dict[str, str] = {identifier: icon for identifier, _name, _desc, icon, _n in _TAB_ITEMS}

# Height scale for the tab buttons: taller than a normal row so they are impossible to miss.
TAB_ROW_SCALE_Y = 1.4

_UPDATING = False
_RETRY_PENDING = False
_RETRY_RUNNING = False
_RETRY_ATTEMPTS = 0
_RETRY_INTERVAL = 0.1
_RETRY_MAX = 8
_REFRESH_PENDING = False
_REFRESH_INTERVAL = 0.05


def _context_window(context):
    window = getattr(context, "window", None)
    if window is not None:
        return window
    try:
        windows = bpy.context.window_manager.windows
        return windows[0] if len(windows) else None
    except Exception:  # noqa: BLE001
        return None


def _active_scene(context):
    scene = getattr(context, "scene", None)
    if scene is not None:
        return scene
    window = _context_window(context)
    if window is not None:
        try:
            return window.scene
        except Exception:  # noqa: BLE001
            pass
    try:
        return bpy.context.scene
    except Exception:  # noqa: BLE001
        return None


def _active_view_layer(context):
    view_layer = getattr(context, "view_layer", None)
    if view_layer is not None:
        return view_layer
    window = _context_window(context)
    if window is not None:
        try:
            return window.view_layer
        except Exception:  # noqa: BLE001
            pass
    try:
        return bpy.context.view_layer
    except Exception:  # noqa: BLE001
        return None


def _has_active_object(context) -> bool:
    view_layer = _active_view_layer(context)
    if view_layer is None:
        return False
    try:
        return view_layer.objects.active is not None
    except Exception:  # noqa: BLE001
        return False


def tab_target(tab: str, context) -> tuple[str, object | None]:
    """Return ``(space_context, pin_id)`` for ``tab`` from the spec table."""
    scene = _active_scene(context)
    if tab == TAB_SCENE:
        if _has_active_object(context):
            return "OBJECT", None
        return "SCENE", None
    if tab == TAB_MATERIAL:
        return "MATERIAL", None
    if tab == TAB_CAMERA:
        camera = getattr(scene, "camera", None) if scene is not None else None
        if camera is not None and getattr(camera, "type", "") == "CAMERA":
            # Blender's Properties editor pins to the camera Object; its DATA context then
            # shows that camera's data (lens, DOF, sensor) and our camera panels.
            return "DATA", camera
        return "DATA", None
    if tab == TAB_ENVIRONMENT:
        return "WORLD", getattr(scene, "world", None) if scene is not None else None
    if tab == TAB_LIGHTING:
        return "RENDER", None
    if tab == TAB_IMAGE:
        return "OUTPUT", None
    if tab == TAB_RENDER:
        return "VIEW_LAYER", None
    return "OBJECT", None


def studio_screens() -> list:
    """Screens laid out as the Plinth Studio."""
    from . import screen_contract

    return screen_contract.studio_screens()


def is_studio_screen(screen) -> bool:
    if screen is None:
        return False
    try:
        return any(item == screen for item in studio_screens())
    except Exception:  # noqa: BLE001
        return False


def is_project_area(screen, area) -> bool:
    """Whether ``area`` is the Studio Project column (the Properties editor)."""
    if not is_studio_screen(screen) or area is None:
        return False
    return getattr(area, "type", "") == "PROPERTIES" or getattr(area, "ui_type", "") == "PROPERTIES"


def is_scene_outliner(screen, area) -> bool:
    """Whether ``area`` is the Studio Project column's Outliner (the Scene tree, top right).

    The Library is an Asset Browser in the GUI (and an OUTLINER placeholder in the headless
    startup file), so the area is classified with the screen contract's roles rather than by
    editor type alone.
    """
    if not is_studio_screen(screen) or area is None:
        return False
    if getattr(area, "type", "") != "OUTLINER" and getattr(area, "ui_type", "") != "OUTLINER":
        return False
    try:
        from . import screen_contract

        return screen_contract.area_role(screen, area) == screen_contract.ROLE_SCENE
    except Exception:  # noqa: BLE001
        return False


def _apply_tab_flags(space) -> bool:
    """Enable exactly the Properties context tabs the Plinth tabs use."""
    changed = False
    for attr, value in _TAB_FLAGS.items():
        try:
            if hasattr(space, attr) and bool(getattr(space, attr)) != value:
                setattr(space, attr, value)
                changed = True
        except Exception:  # noqa: BLE001
            pass
    return changed


def _apply_space(space, context_str: str, pin) -> bool:
    """Enable the context tab flags, set the pin, then set ``space.context``.

    Blender's ``SpaceProperties.context`` enum is dynamic: the contexts it accepts depend on
    the ``show_properties_*`` tab flags and on the ID type of the current pin (or the active
    object when unpinned). Enabling the flags and pinning the camera object or world before
    switching context is therefore what makes ``DATA`` / ``WORLD`` settable; unpinning first
    is what allows ``OBJECT`` / ``MATERIAL`` / ``SCENE`` again. ``pin_id`` also refuses a
    new ID type while it still holds the previous one, so clear it before re-pinning.
    """
    changed = _apply_tab_flags(space)
    if pin is not None:
        try:
            if space.pin_id != pin:
                if space.use_pin_id:
                    space.use_pin_id = False
                    changed = True
                if space.pin_id is not None:
                    space.pin_id = None
                    changed = True
                space.pin_id = pin
                changed = True
            if not space.use_pin_id:
                space.use_pin_id = True
                changed = True
        except Exception:  # noqa: BLE001
            pass
    else:
        try:
            if space.use_pin_id:
                space.use_pin_id = False
                changed = True
            if space.pin_id is not None:
                space.pin_id = None
                changed = True
        except Exception:  # noqa: BLE001
            pass
    try:
        if space.context != context_str:
            space.context = context_str
            changed = True
    except Exception:  # noqa: BLE001
        pass
    return changed


def _refresh_project_areas():
    """Re-init each Project area so Blender 5.2.2 redraws the newly selected context.

    In 5.2.2 assigning ``space.context`` updates the RNA value but the Properties region keeps
    drawing the previous context's panels; 5.2.6 redraws on its own. Cycling the area type
    away and straight back preserves the same ``SpaceProperties`` (context and pin intact)
    while forcing the region to rebuild its panels, and ``spacedata_cleanup`` drops the
    temporary space so the area is left exactly as it was.
    """
    global _REFRESH_PENDING
    _REFRESH_PENDING = False
    if bpy.app.background:
        return None
    context = bpy.context
    window = _context_window(context)
    if window is None:
        return None
    for screen in studio_screens():
        for area in getattr(screen, "areas", ()):
            if not is_project_area(screen, area):
                continue
            space = getattr(area.spaces, "active", None)
            if space is None or getattr(space, "type", "") != "PROPERTIES":
                continue
            try:
                with context.temp_override(window=window, screen=screen, area=area):
                    bpy.ops.screen.space_type_set_or_cycle(space_type="VIEW_3D")
                    bpy.ops.screen.space_type_set_or_cycle(space_type="PROPERTIES")
                    bpy.ops.screen.spacedata_cleanup()
                    area.tag_redraw()
            except Exception:  # noqa: BLE001
                try:
                    if getattr(area, "type", "") != "PROPERTIES":
                        area.type = "PROPERTIES"
                except Exception:  # noqa: BLE001
                    pass
    return None


def _request_refresh() -> None:
    """Schedule the Properties area refresh for the next event-loop tick."""
    global _REFRESH_PENDING
    if bpy.app.background or _REFRESH_PENDING:
        return
    _REFRESH_PENDING = True
    try:
        bpy.app.timers.register(
            _refresh_project_areas, first_interval=_REFRESH_INTERVAL, persistent=True
        )
    except Exception:  # noqa: BLE001
        _REFRESH_PENDING = False


def apply_panel_order() -> None:
    """Apply the Studio ``bl_order`` / default-collapse of the tabs' stock panels (G5-G7).

    Stock panel classes cannot be edited in ``studio_shell`` from these tabs, so each tab
    module re-tunes the Blender panels it shows after the shell has retuned the whitelist.
    Idempotent and Studio-only; the original values are restored on Open in Blender.
    """
    for module in (camera_tab, environment_tab, image_tab):
        try:
            ensure = getattr(module, "ensure_panel_order", None)
            if ensure is not None:
                ensure()
        except Exception:  # noqa: BLE001
            pass


def apply_screen(screen, context, tab: str | None = None) -> None:
    """Set ``context`` and the pin on every Properties area of ``screen``."""
    if screen is None:
        return
    apply_panel_order()
    if tab is None:
        tab = current_tab(context)
    context_str, pin = tab_target(tab, context)
    needs_retry = False
    for area in getattr(screen, "areas", ()):
        if not is_project_area(screen, area):
            continue
        space = getattr(area.spaces, "active", None)
        if space is None or getattr(space, "type", "") != "PROPERTIES":
            continue
        if _apply_space(space, context_str, pin):
            try:
                area.tag_redraw()
            except Exception:  # noqa: BLE001
                pass
            _request_refresh()
        if getattr(space, "context", None) != context_str:
            needs_retry = True
    if needs_retry:
        # In the GUI the Properties context table is refreshed one event-loop tick after an
        # object becomes active. Programmatic flows that select a part and switch tab in the
        # same callback therefore see the Object/Material/Data contexts rejected once; retry
        # on a timer to pick them up as soon as Blender has refreshed the table.
        _request_retry()


def current_tab(context) -> str:
    """The selected Project tab (defaults to Scene when the property is unavailable)."""
    try:
        tab = str(context.window_manager.plinth_ui.project_tab)
        if tab in TAB_ORDER:
            return tab
    except Exception:  # noqa: BLE001
        pass
    return TAB_SCENE


def apply(context, tab: str | None = None) -> None:
    """Apply the selected tab to every Studio screen (idempotent)."""
    resolved = tab if tab in TAB_ORDER else current_tab(context)
    for screen in studio_screens():
        apply_screen(screen, context, resolved)


def set_tab(context, tab: str) -> None:
    """Select ``tab`` on ``wm.plinth_ui`` and apply it (used by Edit buttons/tests)."""
    if tab not in TAB_ORDER:
        return
    try:
        wm = context.window_manager
        if wm.plinth_ui.project_tab != tab:
            wm.plinth_ui.project_tab = tab
            # the property update callback also applies the tab; apply again so a stale
            # context enum or a callback without a window can never leave the tab unapplied
    except Exception:  # noqa: BLE001
        pass
    apply(context, tab)


def _request_retry() -> None:
    """Schedule a deferred re-apply after a transient context-enum rejection (GUI only)."""
    global _RETRY_PENDING, _RETRY_ATTEMPTS
    if bpy.app.background or _RETRY_PENDING or _RETRY_RUNNING:
        return
    _RETRY_ATTEMPTS = _RETRY_MAX
    _RETRY_PENDING = True
    try:
        bpy.app.timers.register(_retry_apply, first_interval=_RETRY_INTERVAL, persistent=True)
    except Exception:  # noqa: BLE001
        _RETRY_PENDING = False


def _retry_apply():
    global _RETRY_PENDING, _RETRY_RUNNING, _RETRY_ATTEMPTS
    _RETRY_PENDING = False
    _RETRY_RUNNING = True
    try:
        context = bpy.context
        tab = current_tab(context)
        for screen in studio_screens():
            apply_screen(screen, context, tab)
    except Exception:  # noqa: BLE001
        pass
    finally:
        _RETRY_RUNNING = False
    try:
        _RETRY_ATTEMPTS -= 1
        context = bpy.context
        tab = current_tab(context)
        if _RETRY_ATTEMPTS > 0 and _needs_retry(context, tab):
            _RETRY_PENDING = True
            bpy.app.timers.register(
                _retry_apply, first_interval=_RETRY_INTERVAL, persistent=True
            )
    except Exception:  # noqa: BLE001
        pass
    return None


def _needs_retry(context, tab: str) -> bool:
    context_str, _pin = tab_target(tab, context)
    for screen in studio_screens():
        for area in getattr(screen, "areas", ()):
            if not is_project_area(screen, area):
                continue
            space = getattr(area.spaces, "active", None)
            if space is None or getattr(space, "type", "") != "PROPERTIES":
                continue
            if getattr(space, "context", None) != context_str:
                return True
    return False


def _on_tab_changed(self, context) -> None:
    global _UPDATING
    if _UPDATING:
        return
    _UPDATING = True
    try:
        tab = str(self.project_tab)
        for screen in studio_screens():
            apply_screen(screen, context, tab)
    except Exception:  # noqa: BLE001
        pass
    finally:
        _UPDATING = False


def _on_cameras_index(self, context) -> None:
    """Select the matching camera object as ``scene.camera`` (real camera data)."""
    camera_tab.select_camera_from_index(int(self.cameras_index), context)


def _on_camera_locked(self, context) -> None:
    """Write the lock to the active camera object (``plinth_locked`` + lock flags)."""
    camera_tab.apply_lock(bool(self.camera_locked), context)


def _library_category_updated(self, context) -> None:
    """Apply a Library category button to the Studio Asset Browser's params (spec §2.1)."""
    try:
        asset_browser.apply_category(context, self.library_category)
    except Exception:  # noqa: BLE001 - never break a property update
        pass


class PLINTH_PG_window(bpy.types.PropertyGroup):
    """``wm.plinth_ui``: Studio UI-only state (never a render input)."""

    project_tab: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Tab",
        description="Project tab shown in the Properties editor",
        items=_TAB_ITEMS,
        default=TAB_SCENE,
        update=_on_tab_changed,
    )
    cameras_index: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Active Camera Row",
        description="Selected row of the Cameras list (mirrors scene.camera)",
        default=0,
        min=0,
        update=_on_cameras_index,
    )
    camera_locked: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Lock camera",
        description=(
            "Lock the active camera object against transforms (Free camera can't be locked)"
        ),
        default=False,
        update=_on_camera_locked,
    )
    in_scene_material_index: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="In this Scene Material",
        description="Selected row of the In this scene materials list",
        default=0,
        min=0,
    )
    material_page: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Page", items=material_tab.PAGE_ITEMS
    )
    material_view: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="View", items=material_tab.VIEW_ITEMS, default=material_tab.VIEW_GRID
    )
    material_filter: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Filter",
        description="Show only materials with this in their name",
        options={"TEXTEDIT_UPDATE"},
    )
    material_icon_size: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Thumbnail size", default=4.0, min=2.5, max=8.0
    )
    finish_proxy: bpy.props.PointerProperty(type=material_tab.PLINTH_PG_finish_proxy)  # type: ignore[valid-type]
    library_category: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Library Category",
        description="Which category of the Plinth asset library the Library shows",
        items=asset_browser.CATEGORY_ENUM_ITEMS,
        default="ALL",
        update=_library_category_updated,
    )
    drop_mode: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Drop applies to",
        description="What an asset dropped from the Library changes",
        items=asset_browser.DROP_MODE_ITEMS,
        default="replace",
    )
    environment_index: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Active Environment",
        description="Selected row of the Environments list (mirrors scene.world)",
        default=0,
        min=0,
        update=environment_tab.on_index_changed,
    )
    environment_brightness: bpy.props.FloatProperty(  # type: ignore[valid-type]
        name="Brightness (EV)",
        description="Stage 05 backdrop strength in EV; writes the world Background Strength",
        min=-10.0,
        max=10.0,
        soft_min=-6.0,
        soft_max=6.0,
        precision=2,
        get=environment_tab._get_brightness,
        set=environment_tab._set_brightness,
    )
    lighting_preset: bpy.props.EnumProperty(  # type: ignore[valid-type]
        name="Studio Preset",
        description="Stage 05 studio preset to apply to the lighting rig",
        items=lighting_tab.PRESET_ITEMS,
        default=lighting_tab.DEFAULT_PRESET,
    )
    lights_index: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Active Light Row",
        description="Selected row of the Lights list (index in scene.objects)",
        default=0,
        min=0,
    )
    lightmix_proxy: bpy.props.CollectionProperty(type=lighting_tab.PLINTH_PG_lightmix_item)  # type: ignore[valid-type]
    show: bpy.props.PointerProperty(type=screen_choices.PLINTH_PG_screen_choices)  # type: ignore[valid-type]


def _backing_scale(context) -> float:
    """Backing-pixel scale of the window (2.0 on Retina macOS, 1.0 elsewhere)."""
    try:
        from . import studio_draw

        scale = float(studio_draw.ui_scale(context) or 1.0)
    except Exception:  # noqa: BLE001
        scale = 1.0
    window = _context_window(context)
    screen = getattr(context, "screen", None)
    if window is not None and screen is not None:
        try:
            window_width = float(window.width)
            right_edge = 0.0
            for area in screen.areas:
                right_edge = max(right_edge, float(area.x) + float(area.width))
            if window_width > 0.0 and right_edge > 0.0:
                # Screen areas are in backing pixels while Window.width is in points; the
                # rightmost area edge over the window width is the Retina scale (2.0 here).
                scale = right_edge / window_width
        except Exception:  # noqa: BLE001
            pass
    return max(1.0, scale)


def _pt_width(context) -> float:
    region = getattr(context, "region", None)
    area = getattr(context, "area", None)
    if region is None or area is None:
        return 360.0
    width = float(getattr(region, "width", 0) or 0)
    if width <= 0.0:
        return 360.0
    return width / _backing_scale(context)


def _studio_poll() -> bool:
    try:
        from . import studio_shell

        return bool(studio_shell.is_studio_mode())
    except Exception:  # noqa: BLE001
        return False


def draw_tab_row(layout, context) -> None:
    """Draw the Project tabs with icon AND text label, filling the column width.

    At the 1440x900 Project column width the first six labels do not fit in one row: they are
    laid out as two rows of three equal-width buttons (a ``grid_flow`` of enum buttons, so
    Blender itself sizes and highlights them). A wide column gets one row of six. Render Queue
    has its own row under them.
    """
    try:
        ui = context.window_manager.plinth_ui
    except Exception:  # noqa: BLE001
        return
    rows = studio_core.project_tab_rows(_pt_width(context))
    if len(rows) == 1:
        row = layout.row(align=True)
    else:
        columns = max(len(tabs) for tabs in rows)
        row = layout.grid_flow(row_major=True, columns=columns, even_columns=True, even_rows=True)
    row.scale_y = TAB_ROW_SCALE_Y
    for tab in (tab for tabs in rows for tab in tabs):
        row.prop_enum(ui, "project_tab", tab)
    queue = layout.row()
    queue.scale_y = TAB_ROW_SCALE_Y
    queue.prop_enum(ui, "project_tab", TAB_RENDER, text=render_tab.tab_text())


def draw_project_tabs(self, context) -> None:
    """Draw the tab grid in the Studio Project area's first panel."""
    draw_tab_row(self.layout, context)
    if current_tab(context) == TAB_MATERIAL and not _has_active_object(context):
        # Blender has no Material context without an active object and shows another one.
        self.layout.label(text="Click a part to see its material", icon="INFO")


class _ProjectTabsPanel(bpy.types.Panel):
    """Headerless first panel of a Properties context: the Project tabs."""

    bl_label = "Project"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_options = {"HIDE_HEADER"}
    # Above every Plinth and stock panel (they start at 0 / 10).
    bl_order = -100

    @classmethod
    def poll(cls, context) -> bool:
        return _studio_poll()

    def draw(self, context) -> None:
        draw_project_tabs(self, context)


class PLINTH_PT_project_tabs_object(_ProjectTabsPanel):
    bl_idname = "PLINTH_PT_project_tabs_object"
    bl_context = "object"


class PLINTH_PT_project_tabs_scene(_ProjectTabsPanel):
    bl_idname = "PLINTH_PT_project_tabs_scene"
    bl_context = "scene"


class PLINTH_PT_project_tabs_material(_ProjectTabsPanel):
    bl_idname = "PLINTH_PT_project_tabs_material"
    bl_context = "material"


class PLINTH_PT_project_tabs_data(_ProjectTabsPanel):
    bl_idname = "PLINTH_PT_project_tabs_data"
    bl_context = "data"


class PLINTH_PT_project_tabs_world(_ProjectTabsPanel):
    bl_idname = "PLINTH_PT_project_tabs_world"
    bl_context = "world"


class PLINTH_PT_project_tabs_render(_ProjectTabsPanel):
    bl_idname = "PLINTH_PT_project_tabs_render"
    bl_context = "render"


class PLINTH_PT_project_tabs_output(_ProjectTabsPanel):
    bl_idname = "PLINTH_PT_project_tabs_output"
    bl_context = "output"


class PLINTH_PT_project_tabs_view_layer(_ProjectTabsPanel):
    bl_idname = "PLINTH_PT_project_tabs_view_layer"
    bl_context = "view_layer"


PROJECT_TAB_PANELS: tuple[type[bpy.types.Panel], ...] = (
    PLINTH_PT_project_tabs_object,
    PLINTH_PT_project_tabs_scene,
    PLINTH_PT_project_tabs_material,
    PLINTH_PT_project_tabs_data,
    PLINTH_PT_project_tabs_world,
    PLINTH_PT_project_tabs_render,
    PLINTH_PT_project_tabs_output,
    PLINTH_PT_project_tabs_view_layer,
)

_CLASSES: tuple[type, ...] = (PLINTH_PG_window, *PROJECT_TAB_PANELS)
_WM_PROP = "plinth_ui"
_MSGBUS_OWNER = object()


def _on_target_changed(*_args) -> None:
    """Re-apply the active tab when the active object, scene camera or world changes."""
    if _UPDATING:
        return
    try:
        apply(bpy.context)
    except Exception:  # noqa: BLE001
        pass


def _subscribe_msgbus() -> None:
    try:
        for key in (
            (bpy.types.LayerObjects, "active"),
            (bpy.types.Scene, "camera"),
            (bpy.types.Scene, "world"),
        ):
            bpy.msgbus.subscribe_rna(
                key=key,
                owner=_MSGBUS_OWNER,
                args=(),
                notify=_on_target_changed,
                options={"PERSISTENT"},
            )
    except Exception:  # noqa: BLE001
        pass


def _unsubscribe_msgbus() -> None:
    try:
        bpy.msgbus.clear_by_owner(_MSGBUS_OWNER)
    except Exception:  # noqa: BLE001
        pass


def resubscribe_msgbus() -> None:
    """Subscribe again after a file load; without this the Scene tab ignores selection."""
    _unsubscribe_msgbus()
    _subscribe_msgbus()


def register() -> None:
    for cls in _CLASSES:
        if not getattr(cls, "is_registered", False):
            try:
                bpy.utils.register_class(cls)
            except Exception:  # noqa: BLE001
                pass
    if not hasattr(bpy.types.WindowManager, _WM_PROP):
        bpy.types.WindowManager.plinth_ui = bpy.props.PointerProperty(  # type: ignore[attr-defined]
            type=PLINTH_PG_window
        )
    _subscribe_msgbus()


def unregister() -> None:
    _unsubscribe_msgbus()
    if hasattr(bpy.types.WindowManager, _WM_PROP):
        try:
            delattr(bpy.types.WindowManager, _WM_PROP)
        except Exception:  # noqa: BLE001
            pass
    for cls in reversed(_CLASSES):
        if getattr(cls, "is_registered", False):
            try:
                bpy.utils.unregister_class(cls)
            except Exception:  # noqa: BLE001
                pass
