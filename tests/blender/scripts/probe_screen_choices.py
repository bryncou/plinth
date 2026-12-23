# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless probe for Choose What Shows: top row, Library grid/dropdown, contract and reset.

Run as: blender -b --factory-startup --python probe_screen_choices.py -- <extension module>
Prints SCREEN_CHOICES_OK on success. Uses the harness's throw-away BLENDER_USER_RESOURCES and
puts the saved choices back afterwards.
"""

from __future__ import annotations

import importlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import bpy


def _module_arg() -> str:
    raw = sys.argv
    values = raw[raw.index("--") + 1 :] if "--" in raw else []
    if not values:
        raise SystemExit("usage: ... -- <extension module>")
    return values[0]


class _Row:
    """Records what a header, menu, grid or panel draws, in order."""

    def __init__(self) -> None:
        self.widgets: list[tuple[str, str, dict]] = []
        self.calls: list[tuple[tuple, dict]] = []
        self.separators: list[str] = []
        self.grid_kwargs: dict | None = None

    def operator(self, idname: str, *args, **kwargs):
        self.widgets.append(("operator", idname, kwargs))
        self.calls.append(((idname, *args), kwargs))
        return SimpleNamespace()

    def menu(self, idname: str, *args, **kwargs):
        self.widgets.append(("menu", idname, kwargs))
        self.calls.append(((idname, *args), kwargs))
        return SimpleNamespace()

    def separator(self, *args, **kwargs):
        kind = args[0] if args else kwargs.get("type", "")
        self.widgets.append(("separator", str(kind), {}))
        self.separators.append(str(kind))

    def label(self, *_args, **_kwargs):
        return None

    def prop(self, *args, **kwargs):
        name = str(args[1]) if len(args) > 1 else ""
        self.widgets.append(("prop", name, kwargs))
        self.calls.append((args, kwargs))
        return SimpleNamespace()

    def prop_enum(self, *args, **kwargs):
        key = str(args[2]) if len(args) > 2 else ""
        self.widgets.append(("prop_enum", key, kwargs))
        self.calls.append((args, kwargs))

    def row(self, *_args, **_kwargs):
        return self

    def popover(self, *args, **kwargs):
        self.widgets.append(("popover", str(kwargs.get("panel", "")), kwargs))
        self.calls.append((args, kwargs))
        return SimpleNamespace()

    def grid_flow(self, **kwargs):
        self.grid_kwargs = kwargs
        return self


def _draw_top(shell, scene) -> tuple[_Row, _Row]:
    left = _Row()
    shell.PLINTH_HT_topbar._draw_left(
        SimpleNamespace(row=lambda *_a, **_kw: left), SimpleNamespace(scene=scene)
    )
    right = _Row()
    shell.PLINTH_HT_topbar._draw_right(SimpleNamespace(row=lambda *_a, **_kw: right))
    return left, right


def _assert_menu_entry(shell, present: bool) -> None:
    layout = _Row()
    shell.PLINTH_MT_app.draw(
        SimpleNamespace(layout=layout), SimpleNamespace(scene=bpy.context.scene)
    )
    ids = [idname for _kind, idname, _kwargs in layout.widgets]
    if present:
        assert "plinth.screen_choices_show" in ids, ids
        entry = next(
            kwargs
            for _kind, idname, kwargs in layout.widgets
            if idname == "plinth.screen_choices_show"
        )
        assert entry.get("text") == "Choose What Shows...", entry
    else:
        assert "plinth.screen_choices_show" not in ids, ids
def main() -> None:
    module_name = _module_arg()
    result = bpy.ops.preferences.addon_enable(module=module_name)
    assert result == {"FINISHED"}, result
    shell = importlib.import_module(f"{module_name}.ui.studio_shell")
    contract = importlib.import_module(f"{module_name}.ui.screen_contract")
    asset_browser = importlib.import_module(f"{module_name}.ui.asset_browser")
    screen_choices = importlib.import_module(f"{module_name}.ui.screen_choices")
    choices_core = importlib.import_module(f"{module_name}.core.screen_choices")

    temp_resources = os.environ.get("BLENDER_USER_RESOURCES")
    assert temp_resources, "probe must run with a throw-away BLENDER_USER_RESOURCES"
    choices_path = screen_choices._path().resolve()
    assert Path(temp_resources).resolve() in choices_path.parents, choices_path
    original_file = choices_path.read_text(encoding="utf-8") if choices_path.is_file() else None
    original_values = dict(screen_choices.choices())

    try:
        assert bpy.ops.plinth.open_studio() == {"FINISHED"}
        window = bpy.context.window_manager.windows[0]
        wm = bpy.context.window_manager
        screen = window.screen

        # Every choice exists on wm.plinth_ui.show with defaults as in the brief.
        show = wm.plinth_ui.show
        assert isinstance(show, screen_choices.PLINTH_PG_screen_choices)
        for key in choices_core.DEFAULTS:
            assert hasattr(show, key), key
        # The panel is registered in Studio only and the override filter keeps it.
        panel = screen_choices.PLINTH_PT_screen_choices
        assert panel.is_registered
        assert panel.bl_space_type == "TOPBAR" and panel.bl_region_type == "HEADER"
        assert panel.bl_ui_units_x == 18
        import bl_app_override

        assert panel in list(bl_app_override.class_filter(bpy.types.Panel))
        _assert_menu_entry(shell, True)

        scene = bpy.context.scene
        scene.render.engine = "CYCLES"
        top_keys = [choice.key for choice in choices_core.choices_in(choices_core.GROUP_TOP)]

        # All top row choices off draws none of the eight; no separator line either.
        for key in top_keys:
            setattr(show, key, False)
        left, right = _draw_top(shell, scene)
        drawn = [idname for kind, idname, _kw in left.widgets if kind != "separator"]
        drawn += [idname for kind, idname, _kw in right.widgets if kind != "separator"]
        for wanted in (
            "plinth.select",
            "plinth.move",
            "plinth.place_highlight",
            "plinth.cam_select",
            "PLINTH_MT_camera_target",
            "plinth.cam_frame",
            "plinth.cam_walk",
            "wm.search_menu",
        ):
            assert wanted not in drawn, (wanted, drawn)
        assert "LINE" not in left.separators, left.widgets

        # All on draws all eight in the v11 order, Search before Add to Queue on the right.
        for key in top_keys:
            setattr(show, key, True)
        left, right = _draw_top(shell, scene)
        left_widgets = [(kind, idname) for kind, idname, _kw in left.widgets]
        expected_left = [
            ("menu", "PLINTH_MT_app"),
            ("menu", "PLINTH_MT_project"),
            ("menu", "TOPBAR_MT_file_import"),
            ("separator", "LINE"),
            ("operator", "plinth.select"),
            ("operator", "plinth.move"),
            ("operator", "plinth.place_highlight"),
            ("operator", "plinth.cam_select"),
            ("menu", "PLINTH_MT_camera_target"),
            ("operator", "plinth.cam_frame"),
            ("operator", "plinth.cam_walk"),
        ]
        assert left_widgets == expected_left, left_widgets
        right_widgets = [(kind, idname) for kind, idname, _kw in right.widgets]
        assert right_widgets == [
            ("operator", "wm.search_menu"),
            ("operator", "plinth.add_render"),
            ("operator", "render.render"),
        ], right_widgets
        labels = {idname: kwargs.get("text") for _k, idname, kwargs in left.widgets}
        assert labels["plinth.place_highlight"] == "Place Highlight", labels
        assert labels["PLINTH_MT_camera_target"] == "Set target", labels


        # Category grid and dropdown entries follow the ticks.
        context = SimpleNamespace(window_manager=wm)
        grid = _Row()
        asset_browser.draw_category_grid(grid, context)
        assert [args[2] for args, _kw in grid.calls] == [
            "ALL",
            "MATERIALS",
            "COLOURS",
            "ENVIRONMENTS",
            "LIGHTING",
            "BACKPLATES",
            "MODELS",
            "FAVOURITES",
        ], grid.calls

        show.lib_models = False
        show.lib_colours = False
        grid = _Row()
        asset_browser.draw_category_grid(grid, context)
        assert [args[2] for args, _kw in grid.calls] == [
            "ALL",
            "MATERIALS",
            "ENVIRONMENTS",
            "LIGHTING",
            "BACKPLATES",
            "FAVOURITES",
        ], grid.calls
        menu_layout = _Row()
        asset_browser.PLINTH_MT_library_category.draw(
            SimpleNamespace(layout=menu_layout), context
        )
        assert [args[2] for args, _kw in menu_layout.calls] == [
            "ALL",
            "MATERIALS",
            "ENVIRONMENTS",
            "LIGHTING",
            "BACKPLATES",
            "FAVOURITES",
        ], menu_layout.calls

        # Unticking the active category goes back to All.
        wm.plinth_ui.library_category = "MODELS"
        assert wm.plinth_ui.library_category == "MODELS"
        show.lib_models = True
        show.lib_models = False
        assert wm.plinth_ui.library_category == "ALL", wm.plinth_ui.library_category

        # With no category ticked there is no grid and no dropdown.
        for button in asset_browser.CATEGORY_BUTTONS:
            setattr(show, choices_core.category_choice_key(button["id"]), False)
        grid = _Row()
        asset_browser.draw_category_grid(grid, context)
        assert grid.grid_kwargs is None, grid.grid_kwargs
        assert not grid.calls
        menu_layout = _Row()
        asset_browser.PLINTH_MT_library_category.draw(
            SimpleNamespace(layout=menu_layout), context
        )
        assert not menu_layout.calls

        # The header: tree control is the lib_folders choice; with Folder list off and a
        # ticked category a dropdown starts the row; none ticked means no dropdown.
        params = SimpleNamespace(asset_library_reference="Plinth Finishes", filter_search="")

        def header_row():
            layout = _Row()
            header_context = SimpleNamespace(
                space_data=SimpleNamespace(params=params),
                region=SimpleNamespace(width=864),
                window_manager=wm,
            )
            asset_browser.draw_asset_header(layout, header_context)
            return layout

        show.lib_folders = True
        show.lib_materials = True
        row = header_row()
        prop_ids = [idname for kind, idname, _kw in row.widgets if kind == "prop"]
        assert "lib_folders" in prop_ids, row.widgets
        assert not any(
            kind == "menu" and idname == "PLINTH_MT_library_category"
            for kind, idname, _kw in row.widgets
        ), row.widgets
        show.lib_folders = False
        row = header_row()
        assert row.widgets[0][0] == "menu", row.widgets
        assert row.widgets[0][1] == "PLINTH_MT_library_category", row.widgets
        assert row.widgets[0][2].get("text") == "All", row.widgets[0][2]
        wm.plinth_ui.library_category = "MATERIALS"
        row = header_row()
        assert row.widgets[0][2].get("text") == "Materials", row.widgets[0][2]
        for button in asset_browser.CATEGORY_BUTTONS:
            setattr(show, choices_core.category_choice_key(button["id"]), False)
        row = header_row()
        assert not any(
            kind == "menu" and idname == "PLINTH_MT_library_category"
            for kind, idname, _kw in row.widgets
        ), row.widgets

        # Add to Favourites button follows its choice; the right-click entry stays.
        for button in asset_browser.CATEGORY_BUTTONS:
            setattr(show, choices_core.category_choice_key(button["id"]), True)
        panel_layout = _Row()
        asset_browser.PLINTH_PT_library_categories.draw(
            SimpleNamespace(layout=panel_layout), SimpleNamespace(window_manager=wm, asset=None)
        )
        assert any(
            kind == "operator" and idname == "plinth.library_favourite"
            for kind, idname, _kw in panel_layout.widgets
        ), panel_layout.widgets
        show.lib_add_favourite = False
        panel_layout = _Row()
        asset_browser.PLINTH_PT_library_categories.draw(
            SimpleNamespace(layout=panel_layout), SimpleNamespace(window_manager=wm, asset=None)
        )
        assert not any(
            kind == "operator" and idname == "plinth.library_favourite"
            for kind, idname, _kw in panel_layout.widgets
        ), panel_layout.widgets
        favourites = importlib.import_module(f"{module_name}.ui.favourites")
        assert hasattr(favourites, "_draw_context_menu")

        # Trap 3: with Folder list off, re-applying the contract leaves the column closed.
        show.lib_folders = False
        library = contract.library_area(screen)
        assert library is not None
        library_space = library.spaces.active
        assert library_space.show_region_toolbar is False, "setter did not close the column"
        assert contract.library_space_flags()["show_region_toolbar"] is False
        contract.apply(screen)
        library_area = contract.library_area(screen)
        assert library_area.spaces.active.show_region_toolbar is False, (
            "contract reopened the column"
        )
        assert contract._region_matches(library_area, contract.ROLE_LIBRARY)
        show.lib_folders = True
        contract.apply(screen)
        library_area = contract.library_area(screen)
        assert library_area.spaces.active.show_region_toolbar is True
        assert contract._region_matches(library_area, contract.ROLE_LIBRARY)

        # Reset puts every choice back to its default.
        show.top_move = True
        show.lib_models = False
        assert bpy.ops.plinth.screen_choices_reset() == {"FINISHED"}
        for key, default in choices_core.DEFAULTS.items():
            assert getattr(show, key) is default, (key, getattr(show, key), default)

        # Open in Blender leaves no panel, menu entry or property drawing behind.
        assert bpy.ops.plinth.open_in_blender() == {"FINISHED"}
        assert not panel.is_registered
        assert not screen_choices.PLINTH_OT_screen_choices_show.is_registered
        assert not screen_choices.PLINTH_OT_screen_choices_reset.is_registered
        _assert_menu_entry(shell, False)
        assert panel not in list(bl_app_override.class_filter(bpy.types.Panel))
        assert bpy.ops.plinth.back_to_studio() == {"FINISHED"}
        assert panel.is_registered
        _assert_menu_entry(shell, True)

        # Choices survive loading another project (checked in a fresh Blender process).
        show.top_move = True
        show.lib_models = False
        show.lib_folders = False
        temp_dir = Path(tempfile.mkdtemp(prefix="plinth-screen-choices-"))
        try:
            project = temp_dir / "other.blend"
            assert bpy.ops.wm.save_as_mainfile(filepath=str(project), copy=True) == {
                "FINISHED"
            }
            loader = Path(__file__).with_name("probe_screen_choices_load.py")
            environment = os.environ.copy()
            environment["BLENDER_USER_RESOURCES"] = str(temp_resources)
            result = subprocess.run(
                [
                    str(bpy.app.binary_path),
                    "-b",
                    "--factory-startup",
                    "--python-exit-code",
                    "1",
                    "--python",
                    str(loader),
                    "--",
                    module_name,
                    str(project),
                ],
                env=environment,
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
            output = (result.stdout or "") + "\n" + (result.stderr or "")
            assert result.returncode == 0, f"project load failed {result.returncode}\n{output}"
            assert "SCREEN_CHOICES_LOAD_OK" in output, output
            assert "Traceback" not in output, output
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
    finally:
        # Put the choices back exactly as they were.
        state = screen_choices.choices()
        state.clear()
        state.update(original_values)
        if original_file is None:
            if choices_path.is_file():
                choices_path.unlink()
        else:
            choices_path.write_text(original_file, encoding="utf-8")
        screen_choices._set_folders_visible(original_values.get("lib_folders", True))
        try:
            bpy.context.window_manager.plinth_ui.library_category = "ALL"
        except Exception:  # noqa: BLE001
            pass
    print("SCREEN_CHOICES_OK", flush=True)


if __name__ == "__main__":
    main()


