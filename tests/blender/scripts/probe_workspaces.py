# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless probe for Stage 01b task workspaces, the workspace dropdown and the toolbar strip.

Run as: blender -b --factory-startup --python probe_workspaces.py -- <extension module> <blend>
Prints WORKSPACES_PROBE_OK on success; any failed assertion exits non-zero.
"""

from __future__ import annotations

import importlib
import sys
from types import SimpleNamespace

import bpy


def _args() -> list[str]:
    raw = sys.argv
    return raw[raw.index("--") + 1 :] if "--" in raw else []


def _modules(module_name: str):
    core = importlib.import_module(f"{module_name}.core.studio")
    workspaces = importlib.import_module(f"{module_name}.ui.workspaces")
    shell = importlib.import_module(f"{module_name}.ui.studio_shell")
    return core, workspaces, shell


LOCK_ATTRS = (
    ("apps", "show_corner_split"),
    ("apps", "show_regions_visibility_toggle"),
    ("apps", "show_edge_resize"),
    ("system", "use_region_overlap"),
)


def _lock_values() -> dict[str, bool]:
    prefs = bpy.context.preferences
    return {
        f"{group}.{attr}": bool(getattr(getattr(prefs, group), attr)) for group, attr in LOCK_ATTRS
    }


def _rna_defaults() -> dict[str, bool]:
    prefs = bpy.context.preferences
    return {
        f"{group}.{attr}": bool(
            getattr(getattr(prefs, group).bl_rna.properties[attr], "default", False)
        )
        for group, attr in LOCK_ATTRS
    }


def _check_layout_locks_pre_template() -> None:
    """Criterion 5: with --factory-startup and no template the values are Blender defaults."""
    values = _lock_values()
    assert values == _rna_defaults(), (values, _rna_defaults())


def _check_layout_locks_active(shell) -> None:
    """Criterion 6: the layout is locked inside Plinth Studio and restored on escape."""
    assert shell.is_template_active() and shell.is_studio_mode()
    assert shell.layout_locks_active() is True
    values = _lock_values()
    assert values["system.use_region_overlap"] is True, values
    assert values["apps.show_edge_resize"] is True, values
    assert values["apps.show_corner_split"] is False, values
    assert values["apps.show_regions_visibility_toggle"] is False, values
    defaults = _rna_defaults()
    assert bpy.ops.plinth.open_in_blender() == {"FINISHED"}
    assert _lock_values() == defaults, (_lock_values(), defaults)
    assert shell.layout_locks_active() is False
    assert bpy.ops.plinth.back_to_studio() == {"FINISHED"}
    assert shell.layout_locks_active() is True
    assert _lock_values()["apps.show_corner_split"] is False


def _check_workspaces(core, workspaces) -> dict[str, tuple[int, ...]]:
    names = {workspace.name for workspace in bpy.data.workspaces}
    for name in (
        "Studio",
        "Set up",
        "Finishes",
        "Lighting",
        "Shots & Output",
        "Graph",
        "Layout",
    ):
        assert name in names, f"missing workspace {name!r}: {sorted(names)}"
    widths: dict[str, tuple[int, ...]] = {}
    for name, task in core.TASK_WORKSPACES:
        workspace = bpy.data.workspaces[name]
        assert workspaces.active_task(SimpleNamespace(workspace=workspace)) == task, name
        assert len(workspace.screens) == 1, name
        screen = workspace.screens[0]
        assert screen.name == name, (name, screen.name)
        areas = list(screen.areas)
        assert len(areas) == 4, (name, len(areas))
        assert [area.type for area in areas[1:]] == ["VIEW_3D"] * 3, name
        expected_centre = "NODE_EDITOR" if task == "graph" else "VIEW_3D"
        assert areas[0].type == expected_centre, (name, areas[0].type)
        # The toolbar strip lives in the centre area's header region.
        assert any(getattr(space, "show_region_header", False) for space in areas[0].spaces), (
            f"{name}: centre header hidden"
        )
        widths[task] = tuple(area.width for area in areas)
    # Each workspace has its own panel sizes: switching workspaces changes the layout.
    assert len(set(widths.values())) > 1, widths
    assert widths["lighting"] != widths["setup"], widths
    # The Graph centre is Blender's own Shader Editor, unchanged.
    graph_screen = bpy.data.workspaces["Graph"].screens[0]
    node_area = next(area for area in graph_screen.areas if area.type == "NODE_EDITOR")
    space = next(item for item in node_area.spaces if item.type == "NODE_EDITOR")
    assert space.tree_type == "ShaderNodeTree", space.tree_type
    return widths


def _check_switching(core, workspaces) -> None:
    """Switching workspaces changes the layout and the toolbar's default buttons.

    Headless Blender defers the window's workspace swap (there is no UI event loop), so the
    active-workspace read-back is checked through the task mapping that drives the layout and
    toolbar; the switch operator itself is checked for its FINISHED/CANCELLED contract.
    """
    geometries: dict[str, tuple[tuple[int, int, int, int], ...]] = {}
    toolbars: dict[str, list[str]] = {}
    for name, task in core.TASK_WORKSPACES:
        assert bpy.ops.plinth.switch_workspace(workspace=name) == {"FINISHED"}
        workspace = bpy.data.workspaces[name]
        assert workspaces.active_task(SimpleNamespace(workspace=workspace)) == task, name
        screen = workspace.screens[0]
        geometries[task] = tuple((area.x, area.y, area.width, area.height) for area in screen.areas)
        toolbars[task] = workspaces.toolbar_tools(task)
    assert len(set(geometries.values())) > 1, geometries
    assert len({tuple(tools) for tools in toolbars.values()}) > 1, toolbars
    studio_ws = bpy.data.workspaces["Studio"]
    assert workspaces.active_task(SimpleNamespace(workspace=studio_ws)) == core.STUDIO_TASK
    # The workspace dropdown lists the task workspaces and the save/update layout entries.
    assert "Set up" in [name for name, _task in core.TASK_WORKSPACES]
    for operator_id in ("save_workspace_layout", "update_workspace_layout"):
        assert hasattr(bpy.ops.plinth, operator_id), operator_id
    try:
        bpy.ops.plinth.switch_workspace(workspace="No such workspace")
    except RuntimeError:
        pass  # the operator reports an ERROR and cancels
    else:
        raise AssertionError("switch_workspace accepted a missing workspace")


def _check_graph_material(core, workspaces) -> None:
    obj = bpy.data.objects["Speaker Body"]
    bpy.context.view_layer.objects.active = obj
    material = obj.active_material
    assert material is not None and material.node_tree is not None
    assert bpy.ops.plinth.switch_workspace(workspace="Graph") == {"FINISHED"}
    screen = bpy.data.workspaces["Graph"].screens[0]
    node_area = next(area for area in screen.areas if area.type == "NODE_EDITOR")
    space = next(item for item in node_area.spaces if item.type == "NODE_EDITOR")
    assert space.node_tree == material.node_tree, (space.node_tree, material.node_tree)
    assert space.shader_type == "OBJECT"


def _check_toolbar(core, workspaces) -> None:
    defaults = {task: workspaces.toolbar_tools(task) for task in core.TASK_KEYS}
    for task, tools in defaults.items():
        assert set(tools) <= set(core.TOOLBAR_TOOL_KEYS), (task, tools)
    # Per-workspace defaults: Lighting offers Add light / Place highlight; Set up offers Import.
    assert "add_light" in defaults["lighting"] and "place_highlight" in defaults["lighting"]
    assert "import" in defaults["setup"]
    assert defaults["lighting"] != defaults["setup"], defaults
    # Switching workspaces changes the toolbar's default buttons.
    lighting = bpy.data.workspaces["Lighting"]
    screen = lighting.screens[0]
    centre = screen.areas[0]
    fake = SimpleNamespace(area=centre, screen=screen, workspace=lighting, scene=bpy.context.scene)
    drawn: list[str] = []

    class _Row:
        def operator(self, idname, *args, **kwargs):
            drawn.append(idname)
            return SimpleNamespace()

        def menu(self, *args, **kwargs):
            return None

        def separator(self, *args, **kwargs):
            return None

    layout = SimpleNamespace(row=lambda **kwargs: _Row())
    assert workspaces.draw_toolbar(fake, layout) is True
    assert "plinth.place_highlight" in drawn, drawn
    assert "plinth.import_cad" not in drawn, drawn
    # Tick a button for Lighting: stored in the add-on preferences, not in the .blend.
    before = workspaces.toolbar_tools("lighting")
    assert bpy.ops.plinth.toggle_toolbar_tool(workspace_task="lighting", tool="frame") == {
        "FINISHED"
    }
    after = workspaces.toolbar_tools("lighting")
    assert "frame" in after and after != before, (before, after)
    prefs = workspaces.addon_preferences()
    assert prefs is not None and "frame" in prefs.plinth_toolbar_lighting
    assert "plinth_toolbar_lighting" not in bpy.context.scene.keys()
    for cls in workspaces.workspaces_classes:
        if hasattr(cls, "bl_options"):
            assert "UNDO" in cls.bl_options, f"{cls.__name__} is not undoable"


def _check_properties_panel(core, module_name: str) -> None:
    """Requirement 7: the task workspaces show Blender's own Properties panel."""
    panel_module = importlib.import_module(f"{module_name}.ui.properties_panel")
    panel = bpy.types.PLINTH_PT_properties
    assert panel.bl_space_type == "VIEW_3D"
    assert panel.bl_region_type == "UI"
    assert panel.bl_category == "Properties"
    assert panel.is_registered
    # Family colour-tag icons follow the finish name (Blender's COLORSET_* icons).
    assert panel_module.family_concept("Polished Aluminium") == "family_metal"
    assert panel_module.family_concept("Gloss Paint Black") == "family_paint"
    assert panel_module.family_concept("Clear PC") == "family_glass"
    assert panel_module.family_concept("Something Else") == "family_other"
    for name, _task in core.TASK_WORKSPACES:
        screen = bpy.data.workspaces[name].screens[0]
        centre, bottom, left, right = list(screen.areas)
        assert any(getattr(space, "show_region_ui", False) for space in right.spaces), (
            f"{name}: Properties sidebar hidden"
        )
        assert not any(getattr(space, "show_region_ui", False) for space in left.spaces), (
            f"{name}: library dock should not show the N-panel"
        )
    studio_screen = bpy.data.workspaces["Studio"].screens[0]
    studio_right = list(studio_screen.areas)[3]
    assert not any(getattr(space, "show_region_ui", False) for space in studio_right.spaces), (
        "Studio keeps its GPU Inspector"
    )
    for operator_id in (
        "properties_row",
        "properties_slider",
        "properties_type",
        "open_graph_workspace",
    ):
        assert hasattr(bpy.ops.plinth, operator_id), operator_id
    for cls in panel_module.properties_panel_classes:
        if hasattr(cls, "bl_options"):
            assert "UNDO" in cls.bl_options, f"{cls.__name__} is not undoable"
    # Open graph from Properties switches to the Graph workspace's Shader Editor.
    obj = bpy.data.objects["Speaker Body"]
    bpy.context.view_layer.objects.active = obj
    assert bpy.ops.plinth.open_graph_workspace() == {"FINISHED"}
    screen = bpy.data.workspaces["Graph"].screens[0]
    node_area = next(area for area in screen.areas if area.type == "NODE_EDITOR")
    space = next(item for item in node_area.spaces if item.type == "NODE_EDITOR")
    assert space.node_tree == obj.active_material.node_tree


def _check_ui_pass_fixes(core, workspaces, shell, module_name: str) -> None:
    """Review fixes 1-4: Properties default tab, no doubled assets, focus, Rendered view."""
    library = importlib.import_module(f"{module_name}.ui.library")
    panel_module = importlib.import_module(f"{module_name}.ui.properties_panel")
    lighting_inspector = importlib.import_module(f"{module_name}.ui.lighting_inspector")

    # Fix 2: Plinth Finishes is 66 and "All assets" is not doubled by Plinth Lighting.
    index = library.get_index(force=True)
    source_names = {source.name for source in index.sources}
    assert "Plinth Lighting" in source_names, sorted(source_names)
    plinth = [asset for asset in index.assets if asset.library == "Plinth Finishes"]
    assert len(plinth) == 66, len(plinth)
    finishes_paths = {str(asset.path) for asset in plinth}
    assert len(finishes_paths) == 1, finishes_paths
    # Every finish is listed once: Plinth Lighting scans the same bundled assets folder, so
    # before the fix it listed the finishes.blend materials a second time under its own name.
    by_path = [asset for asset in index.assets if str(asset.path) in finishes_paths]
    assert len(by_path) == 66, (len(by_path), [a.library for a in by_path][:5])
    other_libraries = [a for a in by_path if a.library != "Plinth Finishes"]
    assert not other_libraries, [a.library for a in other_libraries][:5]
    assert len({asset.key for asset in index.assets}) == len(index.assets)
    library.focus_tab("Finishes")
    tab_assets = library.library_core.tab_assets("Finishes", index.assets)
    assert library.all_assets_count() == len(tab_assets), (
        library.all_assets_count(),
        len(tab_assets),
    )
    assert library.all_assets_count() < 2 * 66, library.all_assets_count()
    folders = library.folders_for_tab()
    assert any(folder.library == "Plinth Finishes" and folder.count == 66 for folder in folders), (
        [(folder.library, folder.count) for folder in folders]
    )

    # Fix 3: Lighting focuses the Lighting Library tab and Properties Lights section;
    # Finishes focuses the Finishes Library tab and the finish controls.
    assert workspaces.focus_for_task("lighting") == {
        "library_tab": "Lighting",
        "properties_section": "lights",
    }, workspaces.focus_for_task("lighting")
    assert workspaces.focus_for_task("finishes") == {
        "library_tab": "Finishes",
        "properties_section": "finish",
    }, workspaces.focus_for_task("finishes")
    assert bpy.ops.plinth.switch_workspace(workspace="Lighting") == {"FINISHED"}
    assert library.state().tab == "Lighting", library.state().tab
    assert panel_module.focused_section() == "lights", panel_module.focused_section()
    assert bpy.ops.plinth.switch_workspace(workspace="Finishes") == {"FINISHED"}
    assert library.state().tab == "Finishes", library.state().tab
    assert panel_module.focused_section() == "finish", panel_module.focused_section()
    # Properties shows finish controls, Lights and Scene / Output sections.
    assert panel_module.focused_section() == "finish"
    lights = lighting_inspector.lights_model(bpy.context)
    scene = lighting_inspector.scene_model(bpy.context)
    assert lights.section == "Lights", lights.section
    assert scene.section == "Scene / Output", scene.section
    assert scene.controls, "Scene / Output has no controls"
    assert hasattr(panel_module, "set_focused_section") and hasattr(panel_module, "focused_section")

    # Fix 1: every task workspace's right viewport shows the Properties sidebar category.
    for name, _task in core.TASK_WORKSPACES:
        screen = bpy.data.workspaces[name].screens[0]
        right = list(screen.areas)[3]
        assert any(getattr(space, "show_region_ui", False) for space in right.spaces), name
        assert any(region.type == "UI" for region in right.regions), name
        assert hasattr(shell, "apply_workspace_viewports")
        assert hasattr(shell, "_set_sidebar_category")

    # Fix 4: the centre viewport opens in Rendered (Cycles) shading in every task workspace.
    for name, task in core.TASK_WORKSPACES:
        assert bpy.ops.plinth.switch_workspace(workspace=name) == {"FINISHED"}
        screen = bpy.data.workspaces[name].screens[0]
        if task == "graph":
            preview = list(screen.areas)[2]
            assert preview.spaces.active.shading.type == "RENDERED", (
                name,
                preview.spaces.active.shading.type,
            )
        else:
            centre = list(screen.areas)[0]
            assert centre.spaces.active.shading.type == "RENDERED", (
                name,
                centre.spaces.active.shading.type,
            )
    assert hasattr(panel_module, "focused_section")


def _check_saved_layout(workspaces, blend_path: str) -> None:
    assert bpy.ops.plinth.switch_workspace(workspace="Lighting") == {"FINISHED"}
    assert bpy.ops.plinth.save_workspace_layout(layout_name="Lit layout") == {"FINISHED"}
    assert bpy.data.workspaces.get("Lit layout") is not None
    assert "Lit layout" in workspaces.saved_layouts(), workspaces.saved_layouts()
    assert bpy.ops.plinth.update_workspace_layout(layout_name="Lit layout") == {"FINISHED"}
    assert bpy.data.workspaces.get("Lit layout") is not None
    assert bpy.ops.wm.save_as_mainfile(filepath=blend_path) == {"FINISHED"}
    assert bpy.ops.wm.save_userpref() == {"FINISHED"}


def main() -> None:
    args = _args()
    if len(args) < 2:
        raise SystemExit("usage: ... -- <extension module> <blend path>")
    module_name, blend_path = args[0], args[1]
    assert bpy.ops.preferences.addon_enable(module=module_name) == {"FINISHED"}
    core, workspaces, shell = _modules(module_name)
    _check_layout_locks_pre_template()
    assert bpy.ops.wm.read_homefile(app_template=core.TEMPLATE_ID, load_ui=True) == {"FINISHED"}
    assert shell.is_template_active() and shell.is_studio_mode()
    _check_layout_locks_active(shell)
    _check_workspaces(core, workspaces)
    _check_switching(core, workspaces)
    _check_graph_material(core, workspaces)
    _check_toolbar(core, workspaces)
    _check_properties_panel(core, module_name)
    _check_ui_pass_fixes(core, workspaces, shell, module_name)
    _check_saved_layout(workspaces, blend_path)
    print("WORKSPACES_PROBE_OK", flush=True)


if __name__ == "__main__":
    main()
