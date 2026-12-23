# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""ui-v3 KeyShot layout: Library category grid, header and Library column width (pure).

Bryn's ask: the Library category buttons (All, Materials, Environments, Lighting, Backplates,
Models, Favourites) are big labelled buttons (icon AND name) like the six Project tabs, drawn
as the first Plinth panel of the Studio Asset Browser's catalog (TOOLS) region; the old
icon-only category buttons are gone from the one-row Library header; the Library column is
30% of the window at 1440x900 with the catalog tree and two thumbnail columns.
"""

from __future__ import annotations

import re

from helpers import EXTENSION_DIR, REPO_ROOT

ASSET_BROWSER = EXTENSION_DIR / "ui" / "asset_browser.py"
INIT = EXTENSION_DIR / "ui" / "__init__.py"
MAKE_STARTUP = REPO_ROOT / "tools" / "make_startup.py"
CONTRACT = EXTENSION_DIR / "ui" / "screen_contract.py"


def test_library_categories_are_a_labelled_grid_panel_in_the_catalog_region() -> None:
    text = ASSET_BROWSER.read_text(encoding="utf-8")
    assert "def draw_category_grid" in text
    assert "grid_flow" in text and "prop_enum" in text
    assert 'flow.prop_enum(ui, "library_category", key)' in text
    assert "CATEGORY_GRID_COLUMNS = 2" in text or "CATEGORY_GRID_COLUMNS = 3" in text
    assert "CATEGORY_GRID_SCALE_Y = 1.3" in text
    assert "icon_only" not in text.split("class PLINTH_PT_library_categories", 1)[1].split(
        "def draw_asset_header", 1
    )[0]
    # A FILE_BROWSER / TOOLS panel, headerless, first Plinth panel, Studio-only poll.
    panel = text.split("class PLINTH_PT_library_categories", 1)[1].split(
        "def draw_asset_header", 1
    )[0]
    assert 'bl_space_type = "FILE_BROWSER"' in panel
    assert 'bl_region_type = "TOOLS"' in panel
    assert 'bl_options = {"HIDE_HEADER"}' in panel
    assert "bl_order = -100" in panel
    assert "return is_plinth_asset_browser(context)" in panel
    assert "draw_category_grid(self.layout, context)" in panel
    # Registered with the add-on (unregistered with it too, so plain Blender sees no grid).
    assert "*asset_browser.asset_browser_panel_classes" in INIT.read_text(encoding="utf-8")
    assert "asset_browser_panel_classes: tuple[type[Any], ...] = (" in text


def test_all_named_categories_and_all_are_in_the_enum_grid() -> None:
    text = ASSET_BROWSER.read_text(encoding="utf-8")
    # All + the seven categories, each with an icon and a readable label (never icon-only).
    assert '("ALL", "All", "Show every asset in the current library", "ASSET_MANAGER", 0)' in text
    expected = {
        "MATERIALS": ("Materials", "MATERIAL"),
        "ENVIRONMENTS": ("Environments", "WORLD"),
        "LIGHTING": ("Lighting", "LIGHT"),
        "BACKPLATES": ("Backplates", "IMAGE_BACKGROUND"),
        "MODELS": ("Models", "OBJECT_DATA"),
        "COLOURS": ("Colours", "COLOR"),
    }
    for key, (label, icon) in expected.items():
        assert f'"id": "{key}"' in text, key
        assert f'"label": "{label}"' in text, (key, label)
        assert f'"icon": "{icon}"' in text, (key, icon)
    assert '"id": "FAVOURITES"' in text and '"icon": favourites.ICON_ON' in text
    # The enum items built from those buttons carry both label and icon.
    assert "CATEGORY_ENUM_ITEMS" in text
    assert '("ALL", "All"' in text


def test_library_header_keeps_search_display_and_import_but_no_category_buttons() -> None:
    text = ASSET_BROWSER.read_text(encoding="utf-8")
    header = text.split("def draw_asset_header", 1)[1].split(
        "def draw_display_popover_extra", 1
    )[0]
    # The old icon-only category row is gone from the header.
    for removed in ("CATEGORY_OPERATOR_CLASSES", "categories.operator", "NARROW_CATEGORY_SCALE"):
        assert removed not in header, removed
    # Search, Display (with Drop applies to), the catalog-tree choice and Import stay.
    assert 'search.prop(params, "filter_search"' in header
    assert 'row.popover(panel="FILEBROWSER_PT_display"' in header
    assert 'row.prop(ui.show, "lib_folders", icon="OUTLINER", text="")' in header
    assert 'row.operator("screen.region_toggle"' not in header
    assert 'row.operator("plinth.import_cad"' in header
    # Still one single header row.
    assert header.count("layout.row(") == 1
    assert "layout.grid_flow" not in header and "layout.column" not in header
    assert "narrow = 0 < width < NARROW_WIDTH" in header


def test_library_column_is_thirty_percent_with_smaller_thumbnails() -> None:
    startup = MAKE_STARTUP.read_text(encoding="utf-8")
    match = re.search(r"^LEFT_FRACTION = ([0-9.]+)", startup, re.MULTILINE)
    assert match is not None
    fraction = float(match.group(1))
    assert abs(fraction - 0.30) < 0.005, fraction
    assert "LEFT_FRACTION = 0.30" in startup
    # 30% of 1440 px is 432 px (was 540 px).
    assert round(fraction * 1440) == 432
    contract = CONTRACT.read_text(encoding="utf-8")
    assert '"display_size": 64' in contract
    assert '"display_type": "THUMBNAIL"' in contract
    # The runtime contract applies the smaller display_size too.
    assert '"display_size"' in contract
    assert 'int(settings.get("display_size", 0))' in contract
