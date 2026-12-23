# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Second Blender process: loading a saved project keeps the Choose What Shows choices.

Run as: blender -b --factory-startup --python probe_screen_choices_load.py --
       <extension module> <project path>
"""

from __future__ import annotations

import importlib
import sys

import bpy


def main() -> None:
    raw = sys.argv
    values = raw[raw.index("--") + 1 :] if "--" in raw else []
    module_name, project_path = values[0], values[1]
    assert bpy.ops.preferences.addon_enable(module=module_name) == {"FINISHED"}
    assert bpy.ops.wm.open_mainfile(filepath=project_path) == {"FINISHED"}
    assert bpy.data.filepath == project_path, bpy.data.filepath
    screen_choices = importlib.import_module(f"{module_name}.ui.screen_choices")
    choices_core = importlib.import_module(f"{module_name}.core.screen_choices")
    contract = importlib.import_module(f"{module_name}.ui.screen_contract")
    assert screen_choices._path().is_file(), "the choices file was not read from the user folder"
    show = bpy.context.window_manager.plinth_ui.show
    for key in choices_core.DEFAULTS:
        assert hasattr(show, key), key
    assert show.top_move is True, "top_move did not survive opening another project"
    assert show.lib_models is False, "lib_models did not survive opening another project"
    assert show.lib_folders is False, "lib_folders did not survive opening another project"
    # Starting Studio with the saved Folder list choice leaves the Library column closed.
    assert bpy.ops.plinth.open_studio() == {"FINISHED"}
    library_area = contract.library_area(bpy.context.window_manager.windows[0].screen)
    assert library_area is not None
    assert library_area.spaces.active.show_region_toolbar is False
    print("SCREEN_CHOICES_LOAD_OK", flush=True)


if __name__ == "__main__":
    main()
