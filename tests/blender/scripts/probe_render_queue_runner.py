# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless probe: the render queue runner, with a small stand-in for the rendering Blender.

Run as: blender -b --factory-startup --python probe_render_queue_runner.py -- <extension module>
Prints one ``RENDER_QUEUE_RUNNER_<name>_OK`` line for each group of checks. The probe starts
itself again, with a role, where a check needs a second Blender.
"""

from __future__ import annotations

import importlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import bpy

MODULE, *ROLE = sys.argv[sys.argv.index("--") + 1 :]
FINISHED = {"FINISHED"}
CRASH_EXIT = 9

core = importlib.import_module(f"{MODULE}.core.render_queue")
store_module = importlib.import_module(f"{MODULE}.render_queue.store")
runner = importlib.import_module(f"{MODULE}.render_queue.runner")
keep_awake = importlib.import_module(f"{MODULE}.render_queue.keep_awake")

# Writes status.json the way the real one does. The first word of a job's name says what happens;
# "slow" waits until a file with the job's name appears in the folder of open gates.
FAKE_WORKER = """
import json, os, signal, sys, time
from pathlib import Path

folder = Path(sys.argv[sys.argv.index("--") + 1])
job = json.loads((folder / "job.json").read_text())["job"]
how = job["name"].split()[0]


def write(**values):
    temporary = folder / "status.json.tmp"
    temporary.write_text(json.dumps({"pid": os.getpid(), **values}))
    os.replace(temporary, folder / "status.json")


if how == "silent":
    sys.exit(0)
if how == "memory":
    print("System is out of GPU memory")
    sys.exit(1)
write(state="RENDERING", progress=0.5, remaining=30.0, text="Sample 2 of 4")
if how == "crash":
    os.abort()
if how == "killed":
    os.kill(os.getpid(), signal.SIGKILL)
if how == "fail":
    write(state="FAILED", message="The camera is missing.")
    sys.exit(1)
(folder / "out").mkdir(exist_ok=True)
(folder / "out" / "half.png").write_text("half")
while how == "slow" and not (Path(os.environ["PLINTH_PROBE_GATES"]) / job["name"]).exists():
    time.sleep(0.02)
write(state="DONE", output=str(folder / "out" / "half.png"), seconds=1.5, warnings=["One label"])
"""


def _wait_for(check: Callable[[], Any], what: str, timeout: float = 20.0) -> Any:
    deadline = time.monotonic() + timeout
    while not (value := check()):
        assert time.monotonic() < deadline, f"took too long: {what}"
        time.sleep(0.03)
    return value


def _tick_until(check: Callable[[], Any], what: str) -> Any:
    def step() -> Any:
        runner.tick()
        return check()

    return _wait_for(step, what)


def _use(root: Path) -> Any:
    """Point the runner at a queue of its own, as a freshly opened Blender would find it."""
    store = store_module.Store(root)
    runner._store = store
    runner._run = runner._live = None
    runner._elsewhere = False
    runner._stamp = (-1, -1)
    (root / "gates").mkdir(exist_ok=True)
    os.environ["PLINTH_PROBE_GATES"] = str(root / "gates")
    fake = root / "fake_worker.py"
    fake.write_text(FAKE_WORKER)
    runner._command = lambda snapshot, folder: [sys.executable, str(fake), "--", str(folder)]
    return store


def _fresh() -> Any:
    return _use(Path(tempfile.mkdtemp(prefix="plinth-runner-")))


def _add(store: Any, *names: str) -> list[str]:
    snapshot = store.snapshot_path("frozen")
    snapshot.write_bytes(b"stand-in")
    jobs = [
        core.Job(uid=core.new_uid(), name=name, snapshot="frozen", scene="Scene")
        for name in names
    ]
    with runner.edit() as queue:
        for job in jobs:
            queue.add(job)
    return [job.uid for job in jobs]


def _open_gate(store: Any, name: str) -> None:
    (Path(os.environ["PLINTH_PROBE_GATES"]) / name).touch()


def _job(uid: str) -> Any:
    return runner.queue().find(uid)


def _states() -> list[str]:
    return [job.state for job in runner.queue().jobs]


def _rendering(uid: str) -> bool:
    live = runner.live()
    return live is not None and live.uid == uid and live.text == "Sample 2 of 4"


def _is_gone(pid: int, mark: str) -> bool:
    return runner.process_mark(pid) != mark


def _second_blender(role: str, root: Path) -> subprocess.Popen[str]:
    command = [bpy.app.binary_path, "-b", "--factory-startup", "--python-exit-code", "1"]
    command += ["--python", __file__, "--", MODULE, role, str(root)]
    process = subprocess.Popen(command, stdout=subprocess.PIPE, text=True)
    assert process.stdout is not None
    for line in process.stdout:
        if line.startswith("SECOND_BLENDER_READY"):
            return process
    raise AssertionError(f"the second Blender ended with {process.wait()}")


def second_blender(role: str, root: Path) -> None:
    """The other Blender: run the queue, then crash, or go on until told to quit."""
    store = _use(root)
    runner.register()
    runner.start()
    _tick_until(lambda: runner.live() and runner.live().text == "Sample 2 of 4", "second start")
    print("SECOND_BLENDER_READY", flush=True)
    if role == "crash":
        os._exit(CRASH_EXIT)  # no handler runs, as in a crash
    _tick_until(lambda: (store.snapshot_path("frozen").parent / "quit").exists(), "quit")


def check_command() -> None:
    command = runner._command(Path("/queue/snapshots/a.blend"), Path("/queue/jobs/b"))
    head = [bpy.app.binary_path, "-b", "--factory-startup", "--disable-autoexec"]
    assert command[:4] == head, command
    assert command[4] == str(Path("/queue/snapshots/a.blend"))
    assert command[5:8] == ["--python-exit-code", "1", "--python"]
    assert Path(command[8]).name == "worker.py" and Path(command[8]).is_file()
    assert command[9:] == ["--", str(Path("/queue/jobs/b"))]
    paths = bpy.context.preferences.filepaths
    paths.use_scripts_auto_execute = True
    assert runner._command(Path("a"), Path("b"))[3] == "--enable-autoexec"
    paths.use_scripts_auto_execute = False
    print("RENDER_QUEUE_RUNNER_COMMAND_OK")


def check_results() -> None:
    store = _fresh()
    # What happens to each render, and the message that says so.
    expected = {
        "finish 1": "",
        "fail": "The camera is missing.",
        "crash": runner.CRASHED,
        "memory": runner.OUT_OF_MEMORY,
        "silent": runner.STOPPED_EARLY,
        "finish 2": "",
    }
    if os.name != "nt":
        expected["killed"] = runner.ENDED_FROM_OUTSIDE
    uids = _add(store, *expected)
    assert runner.tick() == runner.IDLE_INTERVAL
    assert not runner.is_running(), "nothing renders before it is asked for"
    runner.start()
    assert runner.is_running() and runner.tick() == runner.BUSY_INTERVAL
    _tick_until(lambda: not runner.is_running(), "the whole queue")
    assert {job.name: job.message for job in runner.queue().jobs} == expected
    for job in runner.queue().jobs:
        assert job.state == (core.FAILED if job.message else core.DONE), job
    assert _job(uids[0]).seconds == 1.5 and _job(uids[0]).warnings == ["One label"]
    assert _job(uids[0]).output.endswith("half.png")
    assert runner.live() is None and store.read_runner() == {}

    # Blender itself can't be started, and the frozen scene has gone.
    command = runner._command
    unable, missing, last = _add(store, "finish 3", "finish 4", "finish 5")
    assert not runner.is_running(), "adding a render does not start it"
    with runner.edit() as queue:
        queue.find(missing).snapshot = "nowhere"
    runner._command = lambda snapshot, folder: ["/no/such/blender"]
    runner.start()
    runner._command = command
    _tick_until(lambda: not runner.is_running(), "the rest of the queue")
    assert "could not be started" in _job(unable).message, _job(unable).message
    assert _job(missing).message == runner.COPY_MISSING
    assert _job(last).state == core.DONE
    print("RENDER_QUEUE_RUNNER_RESULTS_OK")


def check_changes() -> None:
    store = _fresh()
    first, second, third, fourth = _add(store, "slow 1", "finish 2", "finish 3", "finish 4")
    runner.start()
    _tick_until(lambda: _rendering(first), "the first render")
    live = runner.live()
    assert (live.number, live.total, live.progress, live.remaining) == (1, 4, 0.5, 30.0), live
    redraws: list[int] = []
    redraw, runner._redraw = runner._redraw, lambda: redraws.append(1)
    runner.tick()
    runner.tick()
    assert not redraws, "nothing changed, so nothing is drawn again"
    with runner.edit() as queue:
        queue.find(first).enabled = False  # does not stop the one that is rendering
        queue.find(second).enabled = False
        queue.move(fourth, -1)
        queue.remove(third)
    assert redraws, "a change is drawn at once"
    runner._redraw = redraw
    (added,) = _add(store, "finish 5")
    runner.tick()
    assert runner.is_running() and runner.live().total == 3, runner.live()
    _open_gate(store, "slow 1")
    _tick_until(lambda: not runner.is_running(), "the changed queue")
    states = {uid: _job(uid).state for uid in (first, second, fourth, added)}
    done = core.DONE
    assert states == {first: done, second: core.WAITING, fourth: done, added: done}, states
    print("RENDER_QUEUE_RUNNER_CHANGES_OK")


def check_stop() -> None:
    store = _fresh()
    first, second = _add(store, "slow 1", "finish 2")
    runner.start()
    _tick_until(lambda: _rendering(first), "the render to stop")
    process = runner._run.process
    if os.name != "nt":
        assert os.getpriority(os.PRIO_PROCESS, process.pid) == runner.NICE
        assert os.getpgid(process.pid) == process.pid != os.getpgid(0)
    runner.stop()
    assert not runner.is_running() and runner.live() is None
    assert _is_gone(process.pid, process.mark)
    assert _states() == [core.WAITING, core.WAITING]
    assert runner.queue().next_job().uid == first
    assert not store.job_dir(first).exists() or not any(store.job_dir(first).iterdir())
    assert store.read_runner() == {}
    runner.tick()
    assert not runner.is_running(), "it stays stopped"
    _open_gate(store, "slow 1")
    runner.start()
    _tick_until(lambda: not runner.is_running(), "the queue after a stop")
    assert _states() == [core.DONE, core.DONE]
    print("RENDER_QUEUE_RUNNER_STOP_OK")


def check_new_file() -> None:
    """File > New: let go, come back, and also find the render by its process id alone."""
    store = _fresh()
    first, second, third = _add(store, "slow 1", "slow 2", "crash 3")
    runner.register()
    runner.start()
    _tick_until(lambda: _rendering(first), "the first render")
    pid = runner._run.process.pid
    runner.unregister()
    assert bpy.ops.wm.read_homefile(use_empty=True) == FINISHED
    runner.register()
    runner.tick()
    assert runner.is_running() and runner._run.process.pid == pid
    _open_gate(store, "slow 1")
    _tick_until(lambda: _rendering(second), "the queue to go on")

    process = runner._run.process
    runner.unregister()
    # Nothing in memory, as after an update of the extension; and it ends in the meantime.
    popen = process._process
    runner._run = runner._live = None
    runner._stamp = (-1, -1)
    _open_gate(store, "slow 2")
    _wait_for(lambda: store.read_status(second).get("state") == core.DONE, "the second render")
    runner.register()
    runner.tick()
    assert _job(second).state == core.DONE, _states()
    _tick_until(lambda: not runner.is_running(), "the end of the queue")
    assert _job(third).message == runner.CRASHED, _job(third)
    popen.returncode = 0
    runner.unregister()
    print("RENDER_QUEUE_RUNNER_NEW_FILE_OK")


def check_live_view() -> None:
    store = _fresh()
    folder = Path(tempfile.mkdtemp(prefix="plinth-runner-files-"))
    runner.register()
    scene = bpy.context.scene
    kept = bpy.data.scenes.new("Kept paused")
    window = bpy.context.window_manager.windows[0]
    with bpy.context.temp_override(window=window, area=window.screen.areas[0]):
        kept.cycles.preview_pause = True
    _add(store, "slow 1")
    with runner.edit() as queue:
        queue.options.pause_live_view = True
    runner.start()
    assert scene.cycles.preview_pause and kept.cycles.preview_pause
    with runner.edit() as queue:
        queue.options.pause_live_view = False
    runner.tick()
    assert not scene.cycles.preview_pause and kept.cycles.preview_pause, "switched during a run"
    with runner.edit() as queue:
        queue.options.pause_live_view = True
    runner.tick()
    assert scene.cycles.preview_pause

    path = str(folder / "saved.blend")
    assert bpy.ops.wm.save_as_mainfile(filepath=path) == FINISHED
    assert scene.cycles.preview_pause, "paused again after the save"
    assert bpy.ops.wm.open_mainfile(filepath=path) == FINISHED
    scene = bpy.context.scene
    assert scene.cycles.preview_pause, "a file opened during a run is paused too"
    copy = scene.copy()
    assert copy.cycles.preview_pause
    bpy.ops.ed.undo_push(message="During the run")
    runner.stop()
    assert not scene.cycles.preview_pause, "the file kept its own setting"
    assert not copy.cycles.preview_pause, "a copy made during a run does not stay paused"
    assert bpy.data.scenes["Kept paused"].cycles.preview_pause
    name = scene.name
    bpy.ops.ed.undo_push(message="After the run")
    assert bpy.ops.ed.undo() == FINISHED
    assert not bpy.data.scenes[name].cycles.preview_pause, "undo does not pause it again"
    runner.unregister()
    print("RENDER_QUEUE_RUNNER_LIVE_VIEW_OK")


def check_keep_awake_on_windows() -> None:
    """Windows is asked directly, without a helper program."""
    store = _fresh()
    asked: list[int] = []
    set_state = keep_awake._set_windows_state
    keep_awake._set_windows_state = lambda state: (asked.append(state), set_state(state))
    awake = keep_awake._ES_CONTINUOUS | keep_awake._ES_SYSTEM_REQUIRED
    _add(store, "slow 1")
    runner.start()
    assert asked == [awake], asked
    for keep in (False, True):
        with runner.edit() as queue:
            queue.options.keep_awake = keep
        runner.tick()
    runner.stop()
    assert asked == [awake, keep_awake._ES_CONTINUOUS] * 2, asked
    keep_awake._set_windows_state = set_state
    print("RENDER_QUEUE_RUNNER_KEEP_AWAKE_OK")


def check_keep_awake() -> None:
    store = _fresh()
    helper_command = keep_awake.helper_command
    keep_awake.helper_command = lambda platform, pid: [
        sys.executable, "-c", "import sys; sys.stdin.read()"
    ]
    _add(store, "slow 1")
    runner.start()
    helper = keep_awake._helper
    assert helper is not None and helper.poll() is None
    with runner.edit() as queue:
        queue.options.keep_awake = False
    runner.tick()
    assert helper.poll() is not None and keep_awake._helper is None, "switched during a run"
    with runner.edit() as queue:
        queue.options.keep_awake = True
    runner.tick()
    helper = keep_awake._helper
    runner.stop()
    assert helper.poll() is not None
    keep_awake.helper_command = helper_command
    print("RENDER_QUEUE_RUNNER_KEEP_AWAKE_OK")


def check_elsewhere() -> None:
    store = _fresh()
    root = store.snapshot_path("frozen").parents[1]
    first, second = _add(store, "slow 1", "finish 2")
    other = _second_blender("quit", root)
    try:
        runner.tick()
        assert runner.runs_elsewhere() and not runner.is_running()
        _tick_until(lambda: _rendering(first), "the progress of the other Blender")
        assert (runner.live().number, runner.live().total) == (1, 2)
        before = store.read_runner()
        # A beat that is late does not matter while the other Blender is open.
        store.write_runner({**before, "beat": 0.0})
        runner.start()
        assert runner.runs_elsewhere() and not runner.is_running(), "one run at a time"
        runner.stop()
        worker = store.read_runner()["worker_pid"], store.read_runner()["worker_mark"]
        assert not _is_gone(*worker), "stop here does not stop the other one"
        (store.snapshot_path("frozen").parent / "quit").touch()
        assert other.wait(timeout=30) == 0
    finally:
        other.kill()
        other.stdout.close()
    assert _is_gone(*worker), "nothing renders on after quitting"
    runner.tick()
    assert not runner.runs_elsewhere() and not runner.is_running()
    assert _states() == [core.WAITING, core.WAITING]
    print("RENDER_QUEUE_RUNNER_ELSEWHERE_OK")


def _crash_a_blender_during(*names: str) -> tuple[Any, list[str], dict[str, Any]]:
    store = _fresh()
    uids = _add(store, *names)
    other = _second_blender("crash", store.snapshot_path("frozen").parents[1])
    assert other.wait(timeout=30) == CRASH_EXIT
    other.stdout.close()
    left = store.read_runner()
    assert not _is_gone(left["worker_pid"], left["worker_mark"]), "its render goes on"
    runner.tick()
    assert runner.runs_elsewhere(), "its last beat is too fresh to be sure"
    store.write_runner({**left, "beat": time.time() - 60.0})
    return store, uids, left


def check_crashed_blender() -> None:
    # Its render still runs: watched again, and the queue goes on.
    store, (first, second), left = _crash_a_blender_during("slow 1", "finish 2")
    runner.tick()
    assert runner.is_running() and runner._run.process.pid == left["worker_pid"]
    assert not runner.runs_elsewhere()
    _open_gate(store, "slow 1")
    _tick_until(lambda: not runner.is_running(), "the queue of a crashed Blender")
    assert _states() == [core.DONE, core.DONE]

    # Its render has finished: only the result is written down.
    store, (first, second), left = _crash_a_blender_during("slow 1", "finish 2")
    _open_gate(store, "slow 1")
    _wait_for(lambda: _is_gone(left["worker_pid"], left["worker_mark"]), "the render to end")
    runner.tick()
    assert not runner.is_running() and _states() == [core.DONE, core.WAITING], _states()

    # Its render died too, and the process id now belongs to another program.
    store, (first, second), left = _crash_a_blender_during("slow 1", "finish 2")
    runner.RenderProcess(left["worker_pid"], left["worker_mark"]).kill()
    _wait_for(lambda: _is_gone(left["worker_pid"], left["worker_mark"]), "the render to die")
    store.write_runner({**store.read_runner(), "worker_pid": os.getppid()})
    runner.tick()
    assert not runner.is_running() and _states() == [core.WAITING, core.WAITING], _states()
    assert store.read_runner() == {}
    runner.tick()
    assert not runner.is_running(), "opening Blender never starts a render"
    print("RENDER_QUEUE_RUNNER_CRASHED_BLENDER_OK")


if ROLE:
    second_blender(ROLE[0], Path(ROLE[1]))
else:
    tempfile.tempdir = tempfile.mkdtemp(prefix="plinth-runner-probe-")
    try:
        check_command()
        check_results()
        check_changes()
        check_stop()
        check_new_file()
        check_live_view()
        if os.name == "nt":
            check_keep_awake_on_windows()
        else:
            check_keep_awake()
        check_elsewhere()
        check_crashed_blender()
    finally:
        runner.stop()
        shutil.rmtree(tempfile.tempdir, ignore_errors=True)
