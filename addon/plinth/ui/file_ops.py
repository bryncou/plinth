# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""File menu operators for two-way .blend files (Stage 01c)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import bpy
from bpy_extras.io_utils import ExportHelper, ImportHelper

from ..core import compat as compat_core
from . import icons

_FILE_MENU_FUNC: Any = None


class PLINTH_OT_open_blend(bpy.types.Operator, ImportHelper):
    """Open an ordinary .blend in Plinth Studio (normal Ctrl+O also works)."""

    bl_idname = "plinth.open_blend"
    bl_label = compat_core.OPEN_BLEND_LABEL
    bl_description = "Open a .blend file; ordinary files are adopted without changing them"
    bl_options = {"REGISTER", "UNDO"}
    filename_ext = ".blend"
    filter_glob: bpy.props.StringProperty(default="*.blend", options={"HIDDEN"})  # type: ignore[valid-type]

    def execute(self, context):
        filepath = str(self.filepath or "")
        if not filepath:
            self.report({"ERROR"}, "No .blend file selected")
            return {"CANCELLED"}
        try:
            result = bpy.ops.wm.open_mainfile(filepath=filepath)
        except Exception as exc:  # noqa: BLE001
            self.report({"ERROR"}, f"Could not open {filepath}: {exc}")
            return {"CANCELLED"}
        if result != {"FINISHED"}:
            self.report({"ERROR"}, f"Could not open {filepath}")
            return {"CANCELLED"}
        if bpy.app.background:
            shell = sys.modules.get(f"{__package__}.studio_shell")
            if shell is not None and shell.is_studio_mode():
                try:
                    shell.activate_active_window()
                except Exception:  # noqa: BLE001
                    pass
        return {"FINISHED"}


class PLINTH_OT_save_as_package(bpy.types.Operator, ExportHelper):
    """Save a copy with external images and HDRIs packed into the .blend."""

    bl_idname = "plinth.save_as_package"
    bl_label = compat_core.SAVE_AS_PACKAGE_LABEL
    bl_description = "Save as a self-contained .blend with images and HDRIs packed"
    bl_options = {"REGISTER", "UNDO"}
    filename_ext = ".blend"
    filter_glob: bpy.props.StringProperty(default="*.blend", options={"HIDDEN"})  # type: ignore[valid-type]

    def execute(self, context):
        raw_filepath = str(self.filepath or "")
        if not raw_filepath:
            self.report({"ERROR"}, "No package filepath selected")
            return {"CANCELLED"}
        filepath = package_path(raw_filepath)
        from . import file_compat

        try:
            base_dir = str(Path(filepath).resolve().parent)
            # Pack while paths still resolve relative to the current file, then make the
            # remaining (for example missing) paths relative to the package destination.
            packed = file_compat.pack_external_images()
            file_compat.relativize_external_paths(base_dir)
            try:
                result = bpy.ops.wm.save_as_mainfile(
                    filepath=filepath, copy=False, relative_remap=False
                )
            except TypeError:
                result = bpy.ops.wm.save_as_mainfile(filepath=filepath, copy=False)
        except Exception as exc:  # noqa: BLE001
            self.report({"ERROR"}, f"Could not save package: {exc}")
            return {"CANCELLED"}
        if result != {"FINISHED"}:
            self.report({"ERROR"}, f"Could not save package to {filepath}")
            return {"CANCELLED"}
        self.report({"INFO"}, f"Saved package with {len(packed)} packed images")
        return {"FINISHED"}


file_operator_classes: tuple[type[Any], ...] = (
    PLINTH_OT_open_blend,
    PLINTH_OT_save_as_package,
)


def _file_menu_callback(self, _context) -> None:
    layout = self.layout
    layout.separator()
    layout.operator(
        "plinth.open_blend", text=compat_core.OPEN_BLEND_LABEL, icon=icons.icon("open_blend")
    )
    layout.operator("wm.append", text=compat_core.APPEND_BLEND_LABEL)
    layout.operator(
        "plinth.save_as_package",
        text=compat_core.SAVE_AS_PACKAGE_LABEL,
        icon=icons.icon("save_package"),
    )


def register_menu() -> None:
    """Append the Plinth file entries to Blender's stock File menu (idempotent)."""
    global _FILE_MENU_FUNC
    if _FILE_MENU_FUNC is not None:
        return
    try:
        bpy.types.TOPBAR_MT_file.append(_file_menu_callback)
        _FILE_MENU_FUNC = _file_menu_callback
    except Exception:  # noqa: BLE001
        _FILE_MENU_FUNC = None


def unregister_menu() -> None:
    """Remove the appended File menu entries (idempotent)."""
    global _FILE_MENU_FUNC
    func = _FILE_MENU_FUNC
    _FILE_MENU_FUNC = None
    if func is None:
        return
    try:
        bpy.types.TOPBAR_MT_file.remove(func)
    except Exception:  # noqa: BLE001
        pass


def file_menu_labels() -> tuple[str, ...]:
    """Return the labels of the Plinth File menu entries (used by tests)."""
    return (
        compat_core.OPEN_BLEND_LABEL,
        compat_core.APPEND_BLEND_LABEL,
        compat_core.SAVE_AS_PACKAGE_LABEL,
    )


def package_path(filepath: str) -> str:
    """Normalize a package output path to end in ``.blend``."""
    return filepath if filepath.lower().endswith(".blend") else f"{filepath}.blend"
