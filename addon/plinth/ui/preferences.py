# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Plinth add-on preferences: worker status, repair and memory cap (Stage 02)."""

from __future__ import annotations

from typing import Any

import bpy

from ..core import studio as studio_core
from ..importers import bootstrap
from . import icons

ADDON_ID = (__package__ or "plinth").rsplit(".", 1)[0]
_WORKER_INSTALL_STATE: dict[str, Any] = {
    "active": False,
    "done": False,
    "message": "",
    "error": None,
    "python": "",
}


class PLINTH_OT_install_worker(bpy.types.Operator):
    """Install or repair the private OCP worker environment."""

    bl_idname = "plinth.install_worker"
    bl_label = "Install / Repair worker"
    bl_description = "Create the private Python 3.12 worker venv and install the locked OCP runtime"
    bl_options = {"REGISTER"}

    allow_network: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Download from PyPI",
        description="Allow downloading the hash-locked OCP runtime from PyPI when no wheels exist",
        default=False,
    )
    repair: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Repair",
        description="Recreate the worker venv from scratch",
        default=False,
    )

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=420)

    def draw(self, context):
        layout = self.layout
        layout.label(text="Install the Plinth CAD worker (CPython 3.12 + OCP)")
        layout.prop(self, "allow_network")
        layout.prop(self, "repair")
        status = bootstrap.worker_status()
        layout.label(text=f"Venv: {status.get('venv', '')}")

    def execute(self, context):
        global _WORKER_INSTALL_STATE
        _WORKER_INSTALL_STATE = {
            "active": True,
            "done": False,
            "message": "Starting worker environment setup…",
            "error": None,
            "python": "",
        }
        wm = getattr(context, "window_manager", None)

        def _progress(payload: dict[str, Any]) -> None:
            _WORKER_INSTALL_STATE["message"] = str(payload.get("message") or "")

        thread, state = bootstrap.run_bootstrap_in_thread(
            progress=_progress,
            consent=True if self.allow_network else None,
            consent_cb=(lambda: bool(self.allow_network)),
            repair=bool(self.repair),
        )

        def _finish_timer() -> float | None:
            global _WORKER_INSTALL_STATE
            if not state.get("done"):
                return 0.15
            _WORKER_INSTALL_STATE.update(
                active=False,
                done=True,
                python=str(state.get("python") or ""),
                error=state.get("error"),
            )
            if state.get("error") is not None:
                _WORKER_INSTALL_STATE["message"] = str(state["error"])
            else:
                _WORKER_INSTALL_STATE["message"] = "Worker ready"
            try:
                if wm is not None:
                    wm.progress_end()
            except Exception:  # noqa: BLE001
                pass
            try:
                for window in bpy.context.window_manager.windows:
                    for area in window.screen.areas:
                        area.tag_redraw()
            except Exception:  # noqa: BLE001
                pass
            return None

        try:
            if wm is not None:
                wm.progress_begin(0, 100)
        except Exception:  # noqa: BLE001
            pass
        try:
            bpy.app.timers.register(_finish_timer, first_interval=0.1, persistent=True)
        except Exception:  # noqa: BLE001
            pass
        self.report({"INFO"}, "Installing Plinth CAD worker…")
        _ = thread
        return {"FINISHED"}


class PLINTH_AddonPreferences(bpy.types.AddonPreferences):
    """Preferences panel for the importer worker and memory cap."""

    bl_idname = ADDON_ID

    memory_limit_mb: bpy.props.IntProperty(  # type: ignore[valid-type]
        name="Worker Memory Limit (MB)",
        description="Maximum memory the out-of-process CAD worker may use; default 8000 MB",
        default=8000,
        min=256,
        max=131072,
    )

    # Stage 01b requirement 11: per-workspace toolbar ticks live in the add-on preferences, so
    # they are never written into the .blend and stock Blender is unaffected. One
    # comma-separated string per Plinth task workspace.
    plinth_toolbar_studio: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Studio toolbar",
        description="Task buttons shown in the Studio workspace toolbar strip",
        default=studio_core.default_toolbar_string(studio_core.STUDIO_TASK),
    )
    plinth_toolbar_setup: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Set up toolbar",
        description="Task buttons shown in the Set up workspace toolbar strip",
        default=studio_core.default_toolbar_string("setup"),
    )
    plinth_toolbar_finishes: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Finishes toolbar",
        description="Task buttons shown in the Finishes workspace toolbar strip",
        default=studio_core.default_toolbar_string("finishes"),
    )
    plinth_toolbar_lighting: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Lighting toolbar",
        description="Task buttons shown in the Lighting workspace toolbar strip",
        default=studio_core.default_toolbar_string("lighting"),
    )
    plinth_toolbar_shots: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Shots & Output toolbar",
        description="Task buttons shown in the Shots & Output workspace toolbar strip",
        default=studio_core.default_toolbar_string("shots"),
    )
    plinth_toolbar_graph: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Graph toolbar",
        description="Task buttons shown in the Graph workspace toolbar strip",
        default=studio_core.default_toolbar_string("graph"),
    )
    plinth_saved_layouts: bpy.props.StringProperty(  # type: ignore[valid-type]
        name="Saved layouts",
        description="Workspace layouts saved with Save layout as… (comma-separated names)",
        default="",
    )

    def draw(self, context):
        layout = self.layout
        status = bootstrap.worker_status()
        box = layout.box()
        box.label(text="CAD importer worker", icon=icons.icon("worker"))
        row = box.row(align=True)
        icon = icons.icon("worker_ready") if status.get("ready") else icons.icon("worker_missing")
        row.label(
            text=f"Worker status: {'Ready' if status.get('ready') else 'Not installed'}",
            icon=icon,
        )
        row.operator(
            "plinth.install_worker",
            text="Install / Repair worker",
            icon=icons.icon("install_worker"),
        )
        box.label(text=f"Worker venv: {status.get('venv', '')}")
        if _WORKER_INSTALL_STATE.get("message"):
            box.label(text=_WORKER_INSTALL_STATE.get("message", ""))
        layout.prop(self, "memory_limit_mb")
        box = layout.box()
        box.label(text="Toolbar strip", icon=icons.icon("toolbar_options"))
        for _name, task in studio_core.TASK_WORKSPACES:
            column = box.column(align=True)
            column.label(text=studio_core.workspace_name_for_task(task) or task)
            row = column.row(align=True)
            enabled = set(studio_core.toolbar_from_string(getattr(self, toolbar_prop(task))))
            for tool_key, label, _operator, _concept in studio_core.TOOLBAR_TOOLS:
                toggle = row.operator(
                    "plinth.toggle_toolbar_tool",
                    text=label,
                    depress=tool_key in enabled,
                    icon=icons.icon(
                        "rule_set_active" if tool_key in enabled else "rule_set_inactive"
                    ),
                )
                toggle.workspace_task = task
                toggle.tool = tool_key


def toolbar_prop(task: str) -> str:
    """Add-on preference attribute holding the toolbar ticks for a task key."""
    return f"plinth_toolbar_{task}"


preferences_classes: tuple[type[Any], ...] = (
    PLINTH_OT_install_worker,
    PLINTH_AddonPreferences,
)


def worker_install_state() -> dict[str, Any]:
    return dict(_WORKER_INSTALL_STATE)


def memory_limit_from_preferences(context: Any = None) -> int:
    try:
        prefs = getattr(getattr(bpy.context, "preferences", None), "addons", None)
        if prefs is not None:
            addon = prefs.get(ADDON_ID)
            if addon is not None and getattr(addon, "preferences", None) is not None:
                value = int(getattr(addon.preferences, "memory_limit_mb", 8000))
                if value > 0:
                    return value
    except Exception:  # noqa: BLE001
        pass
    _ = context
    return 8000
