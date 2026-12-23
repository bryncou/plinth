# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Open a part's material in every way Plinth offers, in a real Studio window.

Covers what the headless suite cannot: the double-click on a part, and the Material Graph in its
own window (it follows the pick and is never laid out as a Studio, also after a reload).
Run it like ``gui_pick_and_highlight.py``, which also provides the helpers. Exit status 0 and
``EDIT_MATERIAL_OK`` mean every step held.
"""

import importlib
import os
import sys
import tempfile

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gui_pick_and_highlight as gui  # noqa: E402  (also opens the Studio and starts `steps`)

FINISHED = {"FINISHED"}


def ui():
    return bpy.context.window_manager.plinth_ui


def inspector():
    return importlib.import_module(f"{gui.MODULE}.ui.finish_inspector")


def editors():
    return sorted(area.ui_type for area in gui.window().screen.areas)


def run_in_studio(operator, *args, **options):
    with bpy.context.temp_override(window=gui.window()):
        return operator(*args, **options)


def double_click(spot):
    """A click, then what Studio binds to the second one: simulated events can't be double."""
    gui.tap("LEFTMOUSE", spot)
    yield
    area, region = gui.viewport()
    with bpy.context.temp_override(window=gui.window(), area=area, region=region):
        bpy.ops.plinth.material_edit_at("INVOKE_DEFAULT")
    yield


def steps():
    driver = gui.at(gui.spot_on("Speaker Driver", 0.5, 0.0, 0.5))
    body = gui.at(gui.spot_on("Speaker Body", 0.5, 0.5, 1.0))
    studio = editors()

    # 1. Double-click a part. The face under the pointer decides which of its materials.
    second = bpy.data.materials.new("Second Slot")
    mesh = gui.part("Speaker Driver").data
    mesh.materials.append(second)
    for face in mesh.polygons:
        face.material_index = 1
    yield
    yield from double_click(driver)
    assert gui.picked() == ("Speaker Driver", ["Speaker Driver"]), gui.picked()
    assert ui().project_tab == "MATERIAL"
    assert gui.part("Speaker Driver").active_material == second

    # A double-click beside the product opens nothing.
    ui().project_tab = "SCENE"
    yield from double_click(gui.background())
    assert ui().project_tab == "SCENE"

    # 2. Double-click a thumbnail. One click only chooses it.
    shell = gui.part("Speaker Body").active_material
    choose = bpy.ops.plinth.material_choose
    assert run_in_studio(choose, "INVOKE_DEFAULT", material=shell.name) == FINISHED
    assert bpy.data.materials[ui().in_scene_material_index] == shell
    assert ui().project_tab == "SCENE"
    assert run_in_studio(choose, "INVOKE_DEFAULT", material=shell.name) == FINISHED
    yield
    assert ui().project_tab == "MATERIAL"
    assert gui.picked()[0] == "Speaker Body", gui.picked()

    # 3 and 4. Edit Material in the scene tree's menu and in the part's properties.
    ui().project_tab = "SCENE"
    yield
    assert run_in_studio(bpy.ops.plinth.part_edit_finish) == FINISHED
    yield
    assert ui().project_tab == "MATERIAL"

    # The Material Graph is a window beside an unchanged Studio.
    for _again in range(2):
        assert run_in_studio(bpy.ops.plinth.open_graph) == FINISHED
        for _wait in range(4):
            yield
        assert len(bpy.context.window_manager.windows) == 2
        assert editors() == studio, editors()
    space = inspector().graph_window().screen.areas[0].spaces.active
    assert space.edit_tree == shell.node_tree
    gui.tap("LEFTMOUSE", driver)
    for _wait in range(4):  # the editor looks up its material when it draws
        yield
    assert space.edit_tree == second.node_tree, "the graph does not follow the pick"
    gui.tap("LEFTMOUSE", body)
    for _wait in range(4):  # the editor looks up its material when it draws
        yield
    assert space.edit_tree == shell.node_tree, gui.picked()

    # Blender saves open windows in the file; the graph comes back beside a complete Studio.
    path = os.path.join(tempfile.mkdtemp(), "graph.blend")
    assert run_in_studio(bpy.ops.wm.save_as_mainfile, filepath=path) == FINISHED
    assert run_in_studio(bpy.ops.wm.open_mainfile, filepath=path) == FINISHED
    for _wait in range(12):
        yield
    assert inspector().graph_window() is not None
    assert editors() == studio, editors()


gui.steps = steps
gui.OK_MESSAGE = "EDIT_MATERIAL_OK"
