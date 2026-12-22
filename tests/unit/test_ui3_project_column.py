# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""ui-v3 KeyShot layout: fixed Project column layout rules (pure core logic).

Bryn's decision: the Scene Outliner stays at the top of the Project column on every tab at a
fixed 30% of the column height (no tab-driven collapse or area_move); the six Project tabs
are the first row of the Properties area directly under it, always icon + text label, as two
rows of three at the 1440x900 Project column width.
"""

from __future__ import annotations

import importlib
import sys

from helpers import EXTENSION_DIR

if str(EXTENSION_DIR) not in sys.path:
    sys.path.insert(0, str(EXTENSION_DIR))
studio = importlib.import_module("plinth.core.studio")
REPO_ROOT = EXTENSION_DIR.parents[1]


def test_outliner_is_a_fixed_thirty_percent_on_every_tab() -> None:
    assert studio.PROJECT_OUTLINER_FRACTION == 0.30
    total = 1660
    assert round(total * studio.PROJECT_OUTLINER_FRACTION) == 498
    # The startup generator uses the same fixed share for the saved Studio layout.
    make_startup = (REPO_ROOT / "tools" / "make_startup.py").read_text(encoding="utf-8")
    assert "OUTLINER_FRACTION = 0.30" in make_startup
    # No collapse / area_move machinery remains in the Project tab module.
    project_tabs = (EXTENSION_DIR / "ui" / "project_tabs.py").read_text(encoding="utf-8")
    for removed in (
        "area_move",
        "apply_outliner_size",
        "outliner_target_height",
        "_request_outliner_resize",
        "draw_outliner_header",
    ):
        assert removed not in project_tabs, removed


def test_tabs_are_two_rows_of_three_at_the_studio_column_width() -> None:
    rows = studio.project_tab_rows(340.0)
    assert rows == (
        ("SCENE", "MATERIAL", "CAMERA"),
        ("ENVIRONMENT", "LIGHTING", "IMAGE"),
    )
    assert [tab for row in rows for tab in row] == [
        "SCENE",
        "MATERIAL",
        "CAMERA",
        "ENVIRONMENT",
        "LIGHTING",
        "IMAGE",
    ]
    assert all(len(row) == 3 for row in rows)


def test_wide_column_uses_one_row_of_all_six_tabs() -> None:
    rows = studio.project_tab_rows(studio.PROJECT_TAB_ONE_ROW_MIN_WIDTH_PT)
    assert len(rows) == 1 and len(rows[0]) == 6
    assert rows[0] == ("SCENE", "MATERIAL", "CAMERA", "ENVIRONMENT", "LIGHTING", "IMAGE")


def test_project_tabs_are_drawn_in_studio_properties_with_icons_and_labels() -> None:
    text = (EXTENSION_DIR / "ui" / "project_tabs.py").read_text(encoding="utf-8")
    assert "def draw_tab_row" in text
    assert "grid_flow" in text and "expand=True" in text
    assert "icon_only" not in text
    for label in ("Scene", "Material", "Camera", "Environment", "Lighting", "Image"):
        assert f'"{label}"' in text
    # Seven context panels (object, scene, material, data, world, render, output) draw the
    # tabs as the first thing in the Properties region, Studio only.
    for context in ("object", "scene", "material", "data", "world", "render", "output"):
        assert f'bl_context = "{context}"' in text
    assert "PROJECT_TAB_PANELS" in text
    assert 'bl_region_type = "WINDOW"' in text
    # Studio keeps the Properties header region (Blender 5.2 draws its context
    # breadcrumb/pin row at the top of the panels region) and replaces the stock header draw
    # with the six labelled Project tabs, so the tabs are the first thing under the Outliner,
    # above the context row. The vertical nav bar is hidden; stock Blender and Open in
    # Blender get the stock header, nav bar and header draw back (restored on teardown).
    contract = (EXTENSION_DIR / "ui" / "screen_contract.py").read_text(encoding="utf-8")
    assert '"show_region_header": True' in contract
    shell = (EXTENSION_DIR / "ui" / "studio_shell.py").read_text(encoding="utf-8")
    assert "class PLINTH_HT_properties_header" in shell
    assert 'bl_space_type = "PROPERTIES"' in shell
    assert 'bl_app_override.class_filter(bpy.types.Header, bl_space_type="PROPERTIES")' in shell
    assert "cls.draw = PLINTH_HT_properties_header.draw" in shell
    assert "project_tabs.draw_header_tabs(self.layout, context)" in shell
    assert "_PATCHED_HEADERS.append((cls, cls.draw))" in shell
    assert "def _restore_stock_headers" in shell
    project_tabs_text = (EXTENSION_DIR / "ui" / "project_tabs.py").read_text(encoding="utf-8")
    assert "def draw_header_tabs(layout, context)" in project_tabs_text
    assert 'bl_space_type="OUTLINER"' not in shell
    assert "_make_outliner_header_draw" not in shell
