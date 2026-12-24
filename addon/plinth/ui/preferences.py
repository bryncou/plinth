# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Plinth add-on preferences: worker status, repair and memory cap (Stage 02)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import bpy

from ..importers import bootstrap

ADDON_ID = (__package__ or "plinth").rsplit(".", 1)[0]
_WORKER_INSTALL_STATE: dict[str, Any] = {
    "active": False,
    "done": False,
    "message": "",
    "stage": "",
    "error": None,
    "python": "",
}
_WORKER_INSTALL_POLL: Callable[[], float | None] | None = None
_WORKER_INSTALL_PROGRESS_LISTENERS: list[Callable[[str], None]] = []
_WORKER_INSTALL_DONE_LISTENERS: list[Callable[[BaseException | None], None]] = []

SETUP_TEXT_ONE = "Plinth needs a one-time download to read STEP and IGES files."
SETUP_TEXT_TWO = "About 80 MB to download, up to 450 MB on disk."

InstallProgress = Callable[[str], None]
InstallDone = Callable[[BaseException | None], None]


def worker_install_progress_word(stage: str) -> str:
    """Plain words for the status text and the setup popup, never raw pip lines."""
    if str(stage) == "install":
        return "Downloading CAD import..."
    return "Checking..."


def redraw_windows() -> None:
    """Ask every window to repaint so status text and popups update at once."""
    try:
        for window in bpy.context.window_manager.windows:
            for area in window.screen.areas:
                area.tag_redraw()
    except Exception:  # noqa: BLE001
        pass


def run_install_poll() -> float | None:
    """Run one main-thread step of the shared install; tests drive the timer with this."""
    poll = _WORKER_INSTALL_POLL
    if poll is None:
        return None
    return poll()


def _install_timer() -> float | None:
    return run_install_poll()


def start_worker_install(
    *,
    repair: bool = False,
    consent: bool = True,
    on_progress: InstallProgress | None = None,
    on_done: InstallDone | None = None,
) -> bool:
    """Start the one shared background worker install; False if one already runs.

    The worker thread only writes the state dict. A persistent timer polls it on the
    main thread, passes a plain-words status to ``on_progress`` and calls
    ``on_done(error)`` once when the install ends. Persistent, because the install must
    finish and clean up even if the user opens another file while it runs.
    """
    global _WORKER_INSTALL_STATE, _WORKER_INSTALL_POLL
    if _WORKER_INSTALL_STATE.get("active"):
        # A second caller joins the running install so it still sees progress and the end.
        if on_progress is not None:
            _WORKER_INSTALL_PROGRESS_LISTENERS.append(on_progress)
        if on_done is not None:
            _WORKER_INSTALL_DONE_LISTENERS.append(on_done)
        return False
    _WORKER_INSTALL_PROGRESS_LISTENERS[:] = [on_progress] if on_progress is not None else []
    _WORKER_INSTALL_DONE_LISTENERS[:] = [on_done] if on_done is not None else []
    _WORKER_INSTALL_STATE = {
        "active": True,
        "done": False,
        "message": "Starting worker environment setup…",
        "stage": "",
        "error": None,
        "python": "",
    }

    def _progress(payload: dict[str, Any]) -> None:
        # Runs on the worker thread: only touch the state dict, never Blender.
        _WORKER_INSTALL_STATE["stage"] = str(payload.get("stage") or "")
        _WORKER_INSTALL_STATE["message"] = str(payload.get("message") or "")

    thread, state = bootstrap.run_bootstrap_in_thread(
        progress=_progress,
        consent=True if consent else None,
        consent_cb=(lambda: bool(consent)),
        repair=bool(repair),
    )
    _WORKER_INSTALL_STATE["thread"] = thread

    def _tick() -> float | None:
        global _WORKER_INSTALL_STATE, _WORKER_INSTALL_POLL
        stage = str(_WORKER_INSTALL_STATE.get("stage") or "")
        if stage:
            word = worker_install_progress_word(stage)
            for listener in list(_WORKER_INSTALL_PROGRESS_LISTENERS):
                try:
                    listener(word)
                except Exception:  # noqa: BLE001
                    pass
        if not state.get("done"):
            try:
                wm = bpy.context.window_manager
                if wm is not None:
                    wm.progress_update(30)
            except Exception:  # noqa: BLE001
                pass
            return 0.15
        _WORKER_INSTALL_POLL = None
        error = state.get("error")
        _WORKER_INSTALL_STATE.update(
            active=False,
            done=True,
            python=str(state.get("python") or ""),
            error=error,
        )
        _WORKER_INSTALL_STATE["message"] = str(error) if error is not None else "Worker ready"
        try:
            wm = bpy.context.window_manager
            if wm is not None:
                wm.progress_update(100)
                wm.progress_end()
        except Exception:  # noqa: BLE001
            pass
        redraw_windows()
        listeners = list(_WORKER_INSTALL_DONE_LISTENERS)
        _WORKER_INSTALL_DONE_LISTENERS[:] = []
        _WORKER_INSTALL_PROGRESS_LISTENERS[:] = []
        for done_listener in listeners:
            try:
                done_listener(error)
            except Exception:  # noqa: BLE001
                pass
        return None

    _WORKER_INSTALL_POLL = _tick
    try:
        wm = bpy.context.window_manager
        if wm is not None:
            wm.progress_begin(0, 100)
            wm.progress_update(0)
    except Exception:  # noqa: BLE001
        pass
    try:
        bpy.app.timers.register(_install_timer, first_interval=0.1, persistent=True)
    except Exception:  # noqa: BLE001
        pass
    return True


class PLINTH_OT_install_worker(bpy.types.Operator):
    """Install or repair the private OCP worker environment."""

    bl_idname = "plinth.install_worker"
    bl_label = "Set Up CAD Import"
    bl_description = "Download the one-time CAD import worker to read STEP and IGES files"
    bl_options = {"REGISTER"}

    repair: bpy.props.BoolProperty(  # type: ignore[valid-type]
        name="Repair",
        description="Recreate the worker venv from scratch",
        default=False,
    )

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(
            self, width=420, confirm_text="Download"
        )

    def draw(self, context):
        layout = self.layout
        for line in (SETUP_TEXT_ONE, SETUP_TEXT_TWO):
            layout.label(text=line)
        layout.prop(self, "repair")
        status = bootstrap.worker_status()
        layout.label(text=f"Venv: {status.get('venv', '')}")

    def execute(self, context):
        started = start_worker_install(repair=bool(self.repair), consent=True)
        if not started:
            self.report({"INFO"}, "Plinth CAD worker setup is already running")
            return {"FINISHED"}
        self.report({"INFO"}, "Setting up Plinth CAD import…")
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

    def draw(self, context):
        layout = self.layout
        status = bootstrap.worker_status()
        box = layout.box()
        box.label(text="Set Up CAD import", icon="IMPORT")
        row = box.row(align=True)
        icon = "CHECKMARK" if status.get("ready") else "ERROR"
        row.label(
            text=f"Worker status: {'Ready' if status.get('ready') else 'Not installed'}",
            icon=icon,
        )
        row.operator("plinth.install_worker", text="Set Up CAD Import", icon="FILE_REFRESH")
        box.label(text=f"Worker venv: {status.get('venv', '')}")
        state = worker_install_state()
        if state.get("active") and state.get("stage"):
            box.label(text=worker_install_progress_word(str(state.get("stage"))))
        elif state.get("message"):
            box.label(text=str(state.get("message")))
        layout.prop(self, "memory_limit_mb")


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

