# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""The Plinth Library header for Blender's real Asset Browser (Stage 01b Step B).

The Library area is a real Asset Browser (``browse_mode='ASSETS'``) browsing the bundled
Plinth asset library. Plinth adds one header row (layout-spec §2.1):

* Blender's own **library dropdown** (Plinth Finishes / All / My Finishes / user libraries);
* the **category row** — Materials, Environments, Lighting, Backplates, Models and the
  ★ Favourites toggle, one aligned row of buttons (labelled, or icon-only in a narrow
  Library). Each button sets ``params.catalog_id`` to that category's root catalog and
  ``params.filter_asset_id`` to its ID type;
* Blender's own **search** field and **Display** popover, and the catalog-tree toggle;
* the **Drop applies to** setting (This part / All parts with the same finish / A new
  copy), drawn inside the Display popover so the header row has room for every icon-only
  button at full size;
* the **Import** button (``plinth.import_cad``).

The row never wraps. When the Library area is narrow every button is icon-only
(``text=""`` / ``icon_only=True``) with its name in the tooltip: the category buttons are
one aligned row of icon-only operators (``prop_enum`` has no ``icon_only`` and draws the
enum label even when ``text=""``), and each is at least one full icon wide (the row is not
scaled down, so the icon never overlaps its neighbour). "Drop applies to" lives in
Blender's Display popover (the stock ``FILEBROWSER_PT_display`` panel is wrapped to append
it in Studio) so the header row has room for the full-size category icons. The stock Asset
Browser header is replaced (Stage 01 mechanism, the same way the Studio top bar and
viewport header are) because an *appended* row would be clipped off the right edge of a
300 px Library; the replacement still uses only Blender's own widgets and Blender's own
dropdowns.
"""

from __future__ import annotations

from typing import Any, TypedDict

import bpy

from ..core import catalog as catalog_core
from ..core import drops as drops_core

# The asset tag used for favourites (Blender has no native favourites; spec §2.1).
FAVOURITE_TAG = "Favourite"

# Width (in pixels of the rendered header, i.e. 2x points on a Retina display) below which
# the header row drops the word labels and uses icon-only buttons. The default 300 px
# Library area is 593 px wide here and a 400 px Library is ~793 px; the icon row is ~560 px,
# the labelled row needs ~1290 px (measured on 5.2.2).
NARROW_WIDTH = 1300

# ``scale_x`` of the category icon row in narrow mode. Every icon-only button must be at
# least one full icon wide (the icon is not scaled with the row): shrinking the row to 0.85
# (26 px buttons) or 0.7 (17 px) drew the icons on top of their neighbours. With the Drop
# applies to setting moved into the Display popover the row fits at 1.0 (38 px buttons).
NARROW_CATEGORY_SCALE = 1.0

# Blender's own search field width in the header, in UI units (20 pt = 40 px each at 2x).
# 3.1 units (124 px) fits the magnifier icon and the full "Search" placeholder; 2.8 clipped
# it to "Searc".
NARROW_SEARCH_UNITS = 3.1
WIDE_SEARCH_UNITS = 4.0


class CategoryButton(TypedDict):
    """One button of the Library header's category row."""

    id: str
    category: str
    label: str
    icon: str
    filters: tuple[str, ...]


# The category row, in display order (spec §2.1). ``filters`` names the ID-type flags of
# FileAssetSelectParams.filter_asset_id (a struct of booleans, not an enum) each button sets.
CATEGORY_BUTTONS: tuple[CategoryButton, ...] = (
    {
        "id": "MATERIALS",
        "category": catalog_core.CATEGORY_MATERIALS,
        "label": "Materials",
        "icon": "MATERIAL",
        "filters": ("material",),
    },
    {
        "id": "ENVIRONMENTS",
        "category": catalog_core.CATEGORY_ENVIRONMENTS,
        "label": "Environments",
        "icon": "WORLD",
        "filters": ("world",),
    },
    {
        "id": "LIGHTING",
        "category": catalog_core.CATEGORY_LIGHTING,
        "label": "Lighting",
        "icon": "LIGHT",
        "filters": ("group",),
    },
    {
        "id": "BACKPLATES",
        "category": catalog_core.CATEGORY_BACKPLATES,
        "label": "Backplates",
        "icon": "IMAGE_BACKGROUND",
        "filters": ("world",),
    },
    {
        "id": "MODELS",
        "category": catalog_core.CATEGORY_MODELS,
        "label": "Models",
        "icon": "OBJECT_DATA",
        "filters": ("object", "group"),
    },
    {
        "id": "FAVOURITES",
        "category": "",
        "label": "Favourites",
        "icon": "BOOKMARKS",
        "filters": ("all",),
    },
)

# Items for ``wm.plinth_ui.library_category`` (Blender's expanded-enum toggle row).
CATEGORY_ENUM_ITEMS: tuple[tuple[str, str, str, str, int], ...] = (
    ("ALL", "All", "Show every asset in the current library", "ASSET_MANAGER", 0),
) + tuple(
    (button["id"], button["label"], f"Show {button['label']}", button["icon"], index + 1)
    for index, button in enumerate(CATEGORY_BUTTONS)
)

# Items for ``wm.plinth_ui.drop_mode``: the "Drop applies to" dropdown (spec §2.1).
DROP_MODE_ITEMS: tuple[tuple[str, str, str, str, int], ...] = (
    (
        drops_core.MODE_REPLACE,
        "This part",
        "Drop changes only the part (or slot) it lands on",
        "OBJECT_DATA",
        0,
    ),
    (
        drops_core.MODE_LINKED,
        "All parts with the same finish",
        "Drop replaces that finish on every part using it",
        "LINKED",
        1,
    ),
    (
        drops_core.MODE_UNIQUE,
        "A new copy",
        "Drop gives that part its own copy of the material",
        "COPY_ID",
        2,
    ),
)


# The non-experimental FileAssetSelectIDFilter booleans (Blender 5.2.2).
ID_FILTER_FLAGS: tuple[str, ...] = (
    "filter_action",
    "filter_brush",
    "filter_group",
    "filter_material",
    "filter_node_tree",
    "filter_object",
    "filter_scene",
    "filter_world",
)

# Short labels for the one-row header dropdown (the enum items keep the full wording).
DROP_MODE_SHORT_LABELS: dict[str, str] = {
    drops_core.MODE_REPLACE: "This part",
    drops_core.MODE_LINKED: "Same finish",
    drops_core.MODE_UNIQUE: "New copy",
}

DROP_MODE_ICONS: dict[str, str] = {item[0]: item[3] for item in DROP_MODE_ITEMS}


def drop_mode_text(mode: str, narrow: bool = True) -> str:
    """Return the text of the "Drop applies to" header dropdown for a drop mode."""
    short = DROP_MODE_SHORT_LABELS.get(str(mode), str(mode))
    return short if narrow else f"Drop applies to: {short}"


def drop_mode_icon(mode: str) -> str:
    """Return the icon of the "Drop applies to" header dropdown for a drop mode."""
    return DROP_MODE_ICONS.get(str(mode), "OBJECT_DATA")


def button_for(key: str) -> CategoryButton | None:
    """Return the category button definition for an enum key, or ``None`` for All."""
    text = str(key or "").upper()
    for button in CATEGORY_BUTTONS:
        if button["id"] == text:
            return button
    return None


def category_target(key: str) -> tuple[str, tuple[str, ...]]:
    """Return ``(catalog_id, id_filters)`` a category button sets.

    ``id_filters`` is a tuple of :data:`ID_FILTER_FLAGS` short names; ``("all",)`` enables
    every ID type (All and Favourites). ``ALL`` clears the catalog; ``FAVOURITES`` keeps
    every catalog visible and leaves the Asset Browser's own search to filter on the
    ``Favourite`` asset tag.
    """
    button_for_key = button_for(key)
    if button_for_key is None or button_for_key["id"] == "FAVOURITES":
        return "", ("all",)
    return catalog_core.root_uuid(button_for_key["category"]), tuple(button_for_key["filters"])


def id_filter_flags(names: tuple[str, ...]) -> set[str]:
    """Return the ``FileAssetSelectIDFilter`` attribute names for short filter names."""
    if not names or "all" in names:
        return set(ID_FILTER_FLAGS)
    wanted = {f"filter_{name}" for name in names}
    return {flag for flag in ID_FILTER_FLAGS if flag in wanted}


def _apply_id_filters(params, names: tuple[str, ...]) -> None:
    """Set every ``filter_asset_id`` boolean: only ``names`` on, the rest off."""
    id_filter = params.filter_asset_id
    wanted = id_filter_flags(names)
    for flag in ID_FILTER_FLAGS:
        try:
            setattr(id_filter, flag, flag in wanted)
        except Exception:  # noqa: BLE001 - a flag may not exist on another Blender build
            pass


def catalog_id_for_path(catalog_path: str) -> str:
    """Return the catalog UUID of a catalog path (e.g. ``Materials/Plastics``), or ``""``."""
    for spec in catalog_core.catalog_specs():
        if spec.path == catalog_path:
            return spec.uuid
    return ""


def _is_studio() -> bool:
    try:
        from . import studio_shell

        return bool(studio_shell.is_studio_mode())
    except Exception:  # noqa: BLE001
        return False


def is_plinth_asset_browser(context) -> bool:
    """Whether ``context`` is a Plinth Asset Browser in the Studio workspace."""
    if not _is_studio():
        return False
    space = getattr(context, "space_data", None)
    if space is None or getattr(space, "type", None) != "FILE_BROWSER":
        return False
    if str(getattr(space, "browse_mode", "") or "") != "ASSETS":
        return False
    screen = getattr(context, "screen", None)
    if screen is not None:
        try:
            workspace = bpy.data.workspaces.get("Studio")
            if workspace is not None and any(s == screen for s in workspace.screens):
                return True
            areas = [getattr(area, "type", "") for area in screen.areas]
            return "VIEW_3D" in areas and "FILE_BROWSER" in areas
        except Exception:  # noqa: BLE001
            return False
    return True


def studio_asset_space(context=None):
    """Return the Studio Library's File Browser space (or ``None``)."""
    ctx = context if context is not None else bpy.context
    space = getattr(ctx, "space_data", None)
    if (
        space is not None
        and getattr(space, "type", None) == "FILE_BROWSER"
        and str(getattr(space, "browse_mode", "") or "") == "ASSETS"
    ):
        return space
    try:
        from . import screen_contract

        for screen in screen_contract._studio_screens():  # noqa: SLF001 - Studio screen list
            area = screen_contract.library_area(screen)
            if area is None:
                continue
            candidate = area.spaces.active
            if candidate is not None and candidate.type == "FILE_BROWSER":
                return candidate
    except Exception:  # noqa: BLE001
        pass
    return None


def asset_params(context=None):
    """Return the Studio Asset Browser's ``FileAssetSelectParams`` (or ``None``)."""
    space = studio_asset_space(context)
    return getattr(space, "params", None) if space is not None else None


def _redraw(context=None) -> None:
    ctx = context if context is not None else bpy.context
    try:
        screen = getattr(ctx, "screen", None)
        if screen is not None:
            for area in screen.areas:
                area.tag_redraw()
    except Exception:  # noqa: BLE001
        pass


def apply_category(context, key: str) -> dict[str, Any]:
    """Set the Asset Browser catalog and ID-type filter for a category button."""
    text = str(key or "ALL").upper()
    if text != "ALL" and button_for(text) is None:
        text = "ALL"
    catalog_id, filters = category_target(text)
    result: dict[str, Any] = {
        "key": text,
        "catalog_id": catalog_id,
        "filters": list(filters),
        "applied": False,
    }
    params = asset_params(context)
    if params is None:
        return result
    try:
        params.catalog_id = catalog_id
        params.asset_catalog_visibility = "CATALOG" if catalog_id else "ALL"
        _apply_id_filters(params, filters)
        if text == "FAVOURITES":
            params.filter_search = FAVOURITE_TAG
        elif text == "ALL":
            params.filter_search = ""
        result["applied"] = True
    except Exception:  # noqa: BLE001 - never break the header on a different Blender build
        result["applied"] = False
    _redraw(context)
    return result


def select_catalog(context, catalog_path: str) -> bool:
    """Select one catalog of the Plinth library by path (e.g. ``Materials/Plastics``)."""
    catalog_id = catalog_id_for_path(catalog_path)
    params = asset_params(context)
    if not catalog_id or params is None:
        return False
    try:
        params.catalog_id = catalog_id
        params.asset_catalog_visibility = "CATALOG"
        _redraw(context)
        return True
    except Exception:  # noqa: BLE001
        return False


def draw_asset_header(layout, context) -> None:
    """Draw the one-row Plinth Library header (spec §2.1) with Blender's own widgets.

    Left to right: the library dropdown, the category toggle row (Materials ... Favourites),
    Blender's search field, its Display popover (which also holds "Drop applies to") and
    catalog tree toggle, and the Import button. In a narrow Library (the default 300 px area)
    the word labels drop away and every button is an icon with a tooltip; each icon-only
    button is at least one full icon wide (``NARROW_CATEGORY_SCALE = 1.0``) and the search
    field has a fixed ``ui_units_x`` so nothing expands and pushes the Import button off the
    right edge.
    """
    params = getattr(getattr(context, "space_data", None), "params", None)
    if params is None:
        return
    region = getattr(context, "region", None)
    width = int(getattr(region, "width", 0) or 0)
    narrow = 0 < width < NARROW_WIDTH
    wm = getattr(context, "window_manager", None)
    ui = getattr(wm, "plinth_ui", None) if wm is not None else None
    current = str(getattr(ui, "library_category", "ALL")) if ui is not None else "ALL"
    row = layout.row(align=True)
    # Blender's own library dropdown: Plinth Finishes, All, My Finishes and user libraries.
    if narrow:
        row.prop(params, "asset_library_reference", text="", icon="ASSET_MANAGER", icon_only=True)
    else:
        row.prop(params, "asset_library_reference", text="")
    # The category row. Narrow: one aligned row of icon-only buttons (operators, names in
    # the tooltips); wide: labelled buttons. Blender's own toggle-row look either way. Each
    # icon-only button is at least one full icon wide (scale_x 1.0: never narrower than the
    # icon it draws).
    categories = row.row(align=True)
    if narrow:
        categories.scale_x = NARROW_CATEGORY_SCALE
    for button, operator_class in zip(CATEGORY_BUTTONS, CATEGORY_OPERATOR_CLASSES, strict=True):
        categories.operator(
            operator_class.bl_idname,
            text="" if narrow else button["label"],
            icon=button["icon"],
            depress=current == button["id"],
        )
    # "Drop applies to" is not in the header row: it lives in the Display popover
    # (``draw_display_popover_extra``) so the category icon-only buttons have room for a
    # full icon each.
    # Blender's own search field (fixed width), Display popover and catalog-tree toggle.
    search = row.row(align=True)
    search.ui_units_x = NARROW_SEARCH_UNITS if narrow else WIDE_SEARCH_UNITS
    search.prop(params, "filter_search", text="", icon="VIEWZOOM")
    row.popover(panel="FILEBROWSER_PT_display", text="", icon="IMAGE_DATA")
    toggle = row.operator("screen.region_toggle", text="", icon="OUTLINER")
    toggle.region_type = "TOOLS"
    # Import (Stage 02 CAD import) lives in the Library header.
    row.operator("plinth.import_cad", text="" if narrow else "Import", icon="IMPORT")


def draw_display_popover_extra(layout, context) -> None:
    """Draw the "Drop applies to" setting inside Blender's Display popover (Plinth only)."""
    if not is_plinth_asset_browser(context):
        return
    wm = getattr(context, "window_manager", None)
    ui = getattr(wm, "plinth_ui", None) if wm is not None else None
    if ui is None or not hasattr(ui, "drop_mode"):
        return
    layout.separator()
    layout.label(text="Drop applies to")
    layout.prop(ui, "drop_mode", expand=True)


def make_filebrowser_display_draw(original):
    """Wrap a stock ``FILEBROWSER_PT_display.draw``: add Plinth's setting in Studio."""

    def draw(self, context):
        original(self, context)
        try:
            draw_display_popover_extra(self.layout, context)
        except Exception:  # noqa: BLE001 - never break Blender's Display popover
            pass

    draw.__name__ = "plinth_filebrowser_display_draw"
    return draw


def make_filebrowser_header_draw(original):
    """Wrap a stock ``FILEBROWSER_HT_header.draw``: Plinth row in Studio, stock elsewhere."""

    def draw(self, context):
        try:
            if is_plinth_asset_browser(context):
                draw_asset_header(self.layout, context)
                return
        except Exception:  # noqa: BLE001 - never break Blender's header
            pass
        return original(self, context)

    draw.__name__ = "plinth_filebrowser_header_draw"
    return draw


class PLINTH_OT_library_category(bpy.types.Operator):
    """Set the Library category filter (Materials, Environments, Lighting, ...)."""

    bl_idname = "plinth.library_category"
    bl_label = "Library Category"
    bl_description = "Show this category of the Plinth asset library"
    bl_options = {"REGISTER"}

    category: bpy.props.StringProperty(name="Category", default="ALL")  # type: ignore[valid-type]

    def execute(self, context):
        key = str(self.category or "ALL").upper()
        wm = getattr(context, "window_manager", None) or bpy.context.window_manager
        try:
            wm.plinth_ui.library_category = key
        except Exception:  # noqa: BLE001
            pass
        outcome = apply_category(context, key)
        self.report({"INFO"}, f"Library category {key}: catalog {outcome['catalog_id'] or 'all'}")
        return {"FINISHED"}


def category_operator_id(button: CategoryButton) -> str:
    """Return the operator id of one category button (icon-only button, named tooltip)."""
    return f"plinth.library_category_{button['id'].lower()}"


def _make_category_operator(button: CategoryButton) -> type[Any]:
    """Return a per-category operator so its icon-only button's tooltip names the category."""
    key = button["id"]
    label = button["label"]

    class _CategoryOperator(PLINTH_OT_library_category):
        bl_idname = category_operator_id(button)
        bl_label = label
        bl_description = f"Show {label} in the Plinth Library"

        def execute(self, context):
            self.category = key
            return PLINTH_OT_library_category.execute(self, context)

    name = f"PLINTH_OT_library_category_{key.lower()}"
    _CategoryOperator.__name__ = name
    _CategoryOperator.__qualname__ = name
    return _CategoryOperator


# One operator per category button (Materials ... Favourites), in display order.
CATEGORY_OPERATOR_CLASSES: tuple[type[Any], ...] = tuple(
    _make_category_operator(button) for button in CATEGORY_BUTTONS
)

asset_browser_operator_classes: tuple[type[Any], ...] = (
    PLINTH_OT_library_category,
    *CATEGORY_OPERATOR_CLASSES,
)
