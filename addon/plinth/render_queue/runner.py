# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Runs the render queue: one invisible Blender at a time, watched from a timer.

Everything happens on the main thread. ``tick()`` is one step; the timer calls it, and tests call
it themselves. What a run needs is on disk (``runner.json``), so it can be picked up again after
File > New, which turns every add-on off and on, and after a crash of Blender.

``queue()`` and ``live()`` only hand out what the last step read, because panels call them while
drawing.
"""

from __future__ import annotations

import ctypes
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import traceback
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import bpy

from ..core import render_queue as core
from ..importers import client, process_limit
from . import keep_awake

if TYPE_CHECKING:
    from .store import Store

BUSY_INTERVAL = 0.5
IDLE_INTERVAL = 2.0
BEAT_INTERVAL = 3.0
# A beat younger than this is proof enough that the other Blender is there. An older one is not
# proof that it has gone: a busy Blender runs no timers.
BEAT_FRESH = 6.0
# After its result is in, a render gets this long to close down before it is ended.
CLOSING_TIME = 15.0
# The exit code of a process that was found again by its id and is not our own child.
UNKNOWN_EXIT = 1_000_000
NICE = 10
LOG_TAIL_BYTES = 20_000
# How Blender and Cycles say it: "Malloc returns null", "System is out of GPU memory".
_NO_MEMORY = re.compile(r"alloc returns null|out of [\w ]*memory", re.IGNORECASE)

OUT_OF_MEMORY = (
    "The computer ran out of memory. Close other programs or choose a smaller size, "
    "then render it again."
)
ENDED_FROM_OUTSIDE = (
    "The render was ended from outside Plinth, most likely because the computer ran out of "
    "memory. Close other programs or choose a smaller size, then render it again."
)
CRASHED = "Blender crashed during this render. Render it again, or open the project and check it."
STOPPED_EARLY = "The render stopped before the image was finished. Render it again."
COPY_MISSING = "The scene saved for this render is gone. Add the render to the queue again."


@dataclass(frozen=True)
class Live:
    """The render in progress, for drawing."""

    uid: str
    progress: float
    remaining: float | None
    text: str
    number: int
    total: int


class RenderProcess:
    """The invisible Blender of one render, started here or found again by its process id.

    It has the methods of ``subprocess.Popen`` that ``process_limit.kill_process_tree`` uses.
    """

    def __init__(
        self, pid: int, mark: str, process: subprocess.Popen[bytes] | None = None
    ) -> None:
        self.pid = pid
        self.mark = mark
        self.returncode: int | None = None
        self._process = process

    def poll(self) -> int | None:
        """The exit code, or None while it runs."""
        if self._process is not None:
            self.returncode = self._process.poll()
        elif self.returncode is None:
            self.returncode = _exit_code(self.pid, self.mark)
        return self.returncode

    def kill(self) -> None:
        os.kill(self.pid, getattr(signal, "SIGKILL", signal.SIGTERM))

    def wait(self, timeout: float) -> int:
        deadline = time.monotonic() + timeout
        while (code := self.poll()) is None:
            if time.monotonic() > deadline:
                raise subprocess.TimeoutExpired("render", timeout)
            time.sleep(0.02)
        return code


@dataclass
class _Run:
    """What this Blender is rendering right now."""

    finished: int = 0
    uid: str = ""
    process: RenderProcess | None = None
    closing_since: float | None = None
    beat: float = 0.0


_store: Store | None = None
_queue = core.Queue()
_stamp: tuple[int, int] = (-1, -1)
_live: Live | None = None
_run: _Run | None = None
_elsewhere = False
_own_mark = ""
# Scene session uid -> its own "Pause Preview" value. Kept after the run, for undo.
_live_view_before: dict[int, bool] = {}
_live_view_paused = False


# --- processes -----------------------------------------------------------------------------------


def _windows_mark(pid: int) -> str:
    windll: Any = getattr(ctypes, "WinDLL", None)
    if windll is None:
        return ""
    kernel32 = windll("kernel32")
    kernel32.OpenProcess.restype = ctypes.c_void_p
    handle = ctypes.c_void_p(kernel32.OpenProcess(0x1000, False, pid))  # may ask, not change
    if not handle:
        return ""
    try:
        code = ctypes.c_ulong()
        times = [ctypes.c_ulonglong() for _ in range(4)]
        kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        still_active = 259
        if code.value != still_active:
            return ""
        kernel32.GetProcessTimes(handle, *(ctypes.byref(value) for value in times))
        return str(times[0].value)
    finally:
        kernel32.CloseHandle(handle)


def _proc_mark(pid: int) -> str:
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(errors="replace")
    except OSError:
        return ""
    # The program's name is in brackets and may hold spaces; the other fields follow it.
    fields = stat.rpartition(")")[2].split()
    return "" if fields[0] == "Z" else fields[19]


def _ps_mark(pid: int) -> str:
    result = subprocess.run(
        # One -o for each: on macOS the rest of an -o after "=" is the title of that column.
        ["/bin/ps", "-o", "stat=", "-o", "lstart=", "-p", str(pid)],
        # The same text whatever language and time zone each Blender was started with.
        env={"LC_ALL": "C", "TZ": "UTC"},
        capture_output=True,
        text=True,
        check=False,
    )
    state, _, started = result.stdout.strip().partition(" ")
    return "" if state.startswith("Z") else started.strip()


def process_mark(pid: int) -> str:
    """When a running process was started, as the system tells it; "" when it is not running.

    Process ids are used again after a while. The id together with this is one process for sure.
    A finished process whose exit code nobody asked for yet (a zombie) is not running.
    """
    if pid <= 0:
        return ""
    if os.name == "nt":
        return _windows_mark(pid)
    return _proc_mark(pid) if Path("/proc/self/stat").exists() else _ps_mark(pid)


def _exit_code(pid: int, mark: str) -> int | None:
    if sys.platform != "win32":
        try:
            done, status = os.waitpid(pid, os.WNOHANG)
        except ChildProcessError:
            pass  # Started by a Blender that has gone.
        else:
            return os.waitstatus_to_exitcode(status) if done else None
    return None if process_mark(pid) == mark else UNKNOWN_EXIT


def failure_message(code: int, log: str) -> str:
    """Why a render ended without a result, in plain words."""
    if _NO_MEMORY.search(log) or client._is_memory_failure_text(log):
        return OUT_OF_MEMORY
    if code == -9:
        return ENDED_FROM_OUTSIDE
    if client._died_by_signal_or_abort(code):
        return CRASHED
    return STOPPED_EARLY


def _log_tail(uid: str) -> str:
    try:
        with store().log_path(uid).open("rb") as log:
            log.seek(0, os.SEEK_END)
            log.seek(max(0, log.tell() - LOG_TAIL_BYTES))
            return log.read().decode("utf-8", errors="replace")
    except FileNotFoundError:
        return ""


def _command(snapshot: Path, job_folder: Path) -> list[str]:
    trusted = bpy.context.preferences.filepaths.use_scripts_auto_execute
    return [
        bpy.app.binary_path,
        "-b",
        "--factory-startup",
        "--enable-autoexec" if trusted else "--disable-autoexec",
        str(snapshot),
        "--python-exit-code",
        "1",
        "--python",
        str(Path(__file__).with_name("worker.py")),
        "--",
        str(job_folder),
    ]


def _launch(job: core.Job) -> RenderProcess:
    from .snapshot import device_settings

    extra = {"device": device_settings(), "thumbnail": str(store().thumbnail_path(job.uid))}
    job_folder = store().write_job(job, extra).parent
    environment = {
        key: value
        for key, value in os.environ.items()
        if key not in {"PYTHONHOME", "PYTHONPATH"}
    }
    options = process_limit.popen_memory_kwargs(None)
    if os.name == "nt":
        options["creationflags"] = (
            getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0)
            | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
        )
    with store().log_path(job.uid).open("wb") as log:
        process = subprocess.Popen(
            _command(store().snapshot_path(job.snapshot), job_folder),
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            env=environment,
            **options,
        )
    if sys.platform != "win32":
        # Raising a priority is not allowed, so never above that of this Blender.
        nice = max(NICE, os.getpriority(os.PRIO_PROCESS, 0))
        try:
            os.setpriority(os.PRIO_PGRP, process.pid, nice)
        except ProcessLookupError:
            pass  # It ended at once; the next step says why.
    return RenderProcess(process.pid, process_mark(process.pid), process)


# --- the list ------------------------------------------------------------------------------------


def store() -> Store:
    global _store
    if _store is None:
        from .store import default_store

        _store = default_store()
    return _store


def queue() -> core.Queue:
    """The list as last read, for drawing. Change it with :func:`edit` only."""
    return _queue


def refresh() -> None:
    """Read the list again if it changed on disk."""
    global _queue, _stamp
    stamp = store().stamp()
    if stamp != _stamp:
        _queue = store().load()
        _stamp = stamp
        _redraw()


@contextmanager
def edit() -> Iterator[core.Queue]:
    """Change the list; it is saved when the block ends."""
    with store().edit() as changed:
        yield changed
    refresh()


def live() -> Live | None:
    """The render in progress, here or in another open Blender, for drawing."""
    return _live


def is_running() -> bool:
    return _run is not None


def runs_elsewhere() -> bool:
    return _elsewhere


def _redraw() -> None:
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "PROPERTIES":
                area.tag_redraw()


def _show(new: Live | None, *, elsewhere: bool = False) -> None:
    global _live, _elsewhere
    if (new, elsewhere) != (_live, _elsewhere):
        _live, _elsewhere = new, elsewhere
        _redraw()


def _live_from(uid: str, status: dict[str, Any], finished: int) -> Live:
    waiting = _queue.counts().waiting
    return Live(
        uid=uid,
        progress=float(status.get("progress") or 0.0),
        remaining=status.get("remaining"),
        text=str(status.get("text") or ""),
        number=finished + 1,
        total=finished + 1 + waiting,
    )


# --- which Blender runs the queue ----------------------------------------------------------------


def _mark() -> str:
    global _own_mark
    if not _own_mark:
        _own_mark = process_mark(os.getpid())
    return _own_mark


def _is_ours(data: dict[str, Any]) -> bool:
    return data.get("pid") == os.getpid() and data.get("mark") == _mark()


def _is_elsewhere(data: dict[str, Any]) -> bool:
    """Whether another open Blender is running the queue. Slow or busy still counts as open."""
    if not data or _is_ours(data):
        return False
    if abs(time.time() - data.get("beat", 0.0)) < BEAT_FRESH:
        return True
    return process_mark(data.get("pid", 0)) == data.get("mark")


def _write_runner(run: _Run) -> None:
    run.beat = time.monotonic()
    store().write_runner(
        {
            "pid": os.getpid(),
            "mark": _mark(),
            "worker_pid": run.process.pid if run.process else 0,
            "worker_mark": run.process.mark if run.process else "",
            "job": run.uid,
            "finished": run.finished,
            "beat": time.time(),
        }
    )


def _settle(job: core.Job) -> None:
    """Bring a job up to date that was rendering when its Blender went away."""
    status = store().read_status(job.uid)
    if status.get("state") in {core.DONE, core.FAILED}:
        _apply_result(job, status)
    else:
        job.state = core.WAITING
        shutil.rmtree(store().job_dir(job.uid), ignore_errors=True)


def _pick_up() -> None:
    """Take over what a Blender left behind: this one before File > New, or one that crashed.

    A render that still runs is watched again and the queue goes on after it. Otherwise only its
    result is written down: opening Blender never starts a render.
    """
    global _run
    with edit() as changed:
        data = store().read_runner()
        if _is_elsewhere(data):
            return  # Another open Blender was quicker.
        uid, process = data.get("job", ""), None
        if data.get("worker_pid"):
            process = RenderProcess(data["worker_pid"], data["worker_mark"])
        goes_on = _is_ours(data) or (process is not None and process.poll() is None)
        for job in changed.jobs:
            watched = goes_on and process is not None and job.uid == uid
            if job.state == core.RENDERING and not watched:
                _settle(job)
        if goes_on:
            _run = _Run(finished=data["finished"], uid=uid, process=process)
            _write_runner(_run)
        else:
            store().clear_runner()


# --- running -------------------------------------------------------------------------------------


def start() -> None:
    """Run the queue in this Blender, unless it runs already, here or in another one."""
    global _run
    tick()
    if _run is not None or _elsewhere:
        return
    with edit() as changed:
        if _is_elsewhere(store().read_runner()) or changed.next_job() is None:
            return
        _run = _Run()
        _write_runner(_run)
    tick()
    _schedule(BUSY_INTERVAL)


def stop() -> None:
    """End the render in progress and the run. The render goes back to waiting."""
    run = _run
    if run is None:
        return
    process_limit.kill_process_tree(run.process)  # type: ignore[arg-type]
    with edit() as changed:
        job = changed.find(run.uid)
        if job is not None and job.state == core.RENDERING:
            _settle(job)
    _end_run()


def _end_run() -> None:
    global _run, _live
    _run = _live = None
    store().clear_runner()
    keep_awake.stop()
    _pause_live_view(False)
    _redraw()


def tick() -> float:
    """One step of the queue. Returns the seconds until the next one."""
    refresh()
    if _run is None:
        _watch()
    if _run is not None:
        _step(_run)
    return BUSY_INTERVAL if _run is not None or _elsewhere else IDLE_INTERVAL


def _watch() -> None:
    """See whether another Blender runs the queue, or left something behind."""
    data = store().read_runner()
    if _is_elsewhere(data):
        job = _queue.find(data.get("job", ""))
        shown = None
        if job is not None and job.state == core.RENDERING:
            shown = _live_from(job.uid, store().read_status(job.uid), data.get("finished", 0))
        _show(shown, elsewhere=True)
        return
    _show(None)
    if data or any(job.state == core.RENDERING for job in _queue.jobs):
        _pick_up()


def _step(run: _Run) -> None:
    if time.monotonic() - run.beat > BEAT_INTERVAL:
        _write_runner(run)
    if _queue.options.keep_awake:
        keep_awake.start()
    else:
        keep_awake.stop()
    _pause_live_view(_queue.options.pause_live_view)
    if run.process is not None and not _look_at(run, run.process):
        return
    _begin_next(run)


def _look_at(run: _Run, process: RenderProcess) -> bool:
    """Follow the render in progress. True when it is over and its Blender has gone."""
    # In this order: what is written before the process ends is there once it has ended.
    code = process.poll()
    if run.closing_since is None:
        status = store().read_status(run.uid)
        if status.get("state") not in {core.DONE, core.FAILED}:
            if code is None:
                # However long it takes. Loading or denoising a big image reports nothing for
                # minutes, so only a process that has gone counts as a failure.
                _show(_live_from(run.uid, status, run.finished))
                return False
            message = failure_message(code, _log_tail(run.uid))
            status = {"state": core.FAILED, "message": message}
        _record(run, status)
    if code is None:
        closing = time.monotonic() - (run.closing_since or 0.0)
        if closing < CLOSING_TIME:
            return False
        process_limit.kill_process_tree(process)  # type: ignore[arg-type]
    return True


def _apply_result(job: core.Job, status: dict[str, Any]) -> None:
    job.state = status["state"]
    job.message = str(status.get("message") or "")
    job.output = str(status.get("output") or "")
    job.seconds = float(status.get("seconds") or 0.0)
    job.warnings = [str(text) for text in status.get("warnings") or ()]


def _record(run: _Run, status: dict[str, Any]) -> None:
    with edit() as changed:
        job = changed.find(run.uid)
        if job is not None:
            _apply_result(job, status)
    run.finished += 1
    run.closing_since = time.monotonic()
    _show(None)


def _begin_next(run: _Run) -> None:
    run.uid, run.process, run.closing_since = "", None, None
    with edit() as changed:
        job = changed.next_job()
        if job is not None:
            job.state = core.RENDERING
            job.message = ""
            job.warnings = []
    if job is None:
        _end_run()
        store().collect_garbage()
        return
    run.uid = job.uid
    if not store().snapshot_path(job.snapshot).is_file():
        _record(run, {"state": core.FAILED, "message": COPY_MISSING})
        return
    try:
        run.process = _launch(job)
    except Exception as error:  # noqa: BLE001 - may cost this render, never the whole queue
        if not isinstance(error, OSError):
            traceback.print_exc()
        reason = getattr(error, "strerror", None) or str(error)
        message = f"Blender could not be started for this render: {reason}. Render it again."
        _record(run, {"state": core.FAILED, "message": message})
        return
    _write_runner(run)
    _show(_live_from(run.uid, {}, run.finished))


# --- the live view -------------------------------------------------------------------------------


def _pause_live_view(paused: bool) -> None:
    """Pause the live view of every open scene, or put each scene's own setting back."""
    global _live_view_paused
    if paused or _live_view_paused:
        _set_live_view(paused)
    _live_view_paused = paused


def _set_live_view(paused: bool, *, just_loaded: bool = False) -> None:
    # A scene that turns up while all are paused is a copy of one, unless it came with a file.
    copies = _live_view_paused and not just_loaded
    window = bpy.context.window_manager.windows[0]
    # Cycles redraws ``context.area`` when this changes, and a timer or a handler has none.
    with bpy.context.temp_override(window=window, area=window.screen.areas[0]):
        for scene in bpy.data.scenes:
            cycles = getattr(scene, "cycles", None)
            if cycles is None:
                continue
            own = _live_view_before.get(scene.session_uid, cycles.preview_pause and not copies)
            if paused:
                _live_view_before[scene.session_uid] = own
            # Only when it differs: writing it makes Blender redraw and restart the live view.
            if cycles.preview_pause != (paused or own):
                cycles.preview_pause = paused or own


# --- Blender's timer and handlers ----------------------------------------------------------------


def _timer() -> float:
    try:
        return tick()
    except OSError:
        # A full disk or a folder that is out of reach for a moment must not end the queue.
        traceback.print_exc()
        return IDLE_INTERVAL


def _schedule(first: float) -> None:
    if bpy.app.background:
        return
    if bpy.app.timers.is_registered(_timer):
        bpy.app.timers.unregister(_timer)
    bpy.app.timers.register(_timer, first_interval=first, persistent=True)


@bpy.app.handlers.persistent
def _on_exit(*_args: Any) -> None:
    stop()


@bpy.app.handlers.persistent
def _before_save(*_args: Any) -> None:
    """The person's file keeps its own setting, also when it is saved during a run."""
    if _live_view_paused:
        _set_live_view(False)


@bpy.app.handlers.persistent
def _after_save_or_undo(*_args: Any) -> None:
    """Undo can bring back a setting from before the run, and after the run one from during it."""
    if _live_view_before:
        _set_live_view(_live_view_paused)


@bpy.app.handlers.persistent
def _after_load(*_args: Any) -> None:
    if _live_view_paused:
        _set_live_view(True, just_loaded=True)


def _handlers() -> tuple[tuple[list[Any], Any], ...]:
    handlers = bpy.app.handlers
    return (
        (handlers.exit_pre, _on_exit),
        (handlers.save_pre, _before_save),
        (handlers.save_post, _after_save_or_undo),
        (handlers.save_post_fail, _after_save_or_undo),
        (handlers.load_post, _after_load),
        (handlers.undo_post, _after_save_or_undo),
        (handlers.redo_post, _after_save_or_undo),
    )


def register() -> None:
    """Start watching the queue. A render that is still running is picked up again."""
    for handlers, handler in _handlers():
        if handler not in handlers:
            handlers.append(handler)
    _schedule(0.1)


def unregister() -> None:
    """Let go without ending the render: File > New turns every add-on off and on."""
    for handlers, handler in _handlers():
        if handler in handlers:
            handlers.remove(handler)
    if bpy.app.timers.is_registered(_timer):
        bpy.app.timers.unregister(_timer)
    keep_awake.stop()
    _pause_live_view(False)
